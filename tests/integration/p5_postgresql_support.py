"""Opt-in, identity-guarded PostgreSQL support for P5 migration tests."""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Connection, Engine, create_engine, inspect, text
from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import SQLAlchemyError

from backend.app.db.models.migration_plan import MIGRATION_TABLES

ROOT = Path(__file__).parents[2]
TEST_DATABASE_ENV = "QUANTLAB_P5_TEST_DATABASE_URL"
DIRECT_DATABASE_ENV = "QUANTLAB_P5_TEST_DIRECT_DATABASE_URL"
TEST_SCOPE_ENV = "QUANTLAB_P5_TEST_SCOPE"
TEST_CONTAINER_ENV = "QUANTLAB_P5_TEST_CONTAINER_NAME"
TEST_CONTAINER_ID_ENV = "QUANTLAB_P5_TEST_CONTAINER_ID"
TEST_RESOURCE_ID_ENV = "QUANTLAB_P5_TEST_RESOURCE_ID"
TEST_DATABASE_NAME_ENV = "QUANTLAB_P5_TEST_DATABASE_NAME"
TEST_DATABASE_USER_ENV = "QUANTLAB_P5_TEST_DATABASE_USER"
DIRECT_DATABASE_NAME_ENV = "QUANTLAB_P5_TEST_DIRECT_DATABASE_NAME"
ALLOW_DESTRUCTIVE_ENV = "QUANTLAB_P5_ALLOW_DESTRUCTIVE_MIGRATION_TESTS"
EXPECTED_SCOPE = "p5-05-04-02"
DATABASE_PREFIX = "quantlab_p5_migration_test_"
DISALLOWED_URL_QUERY_KEYS = frozenset(
    {"database", "dbname", "host", "hostaddr", "port", "service", "user"}
)
MUST_TABLES = frozenset(
    table
    for revision, tables in MIGRATION_TABLES.items()
    if revision != "0010"
    for table in tables
)


class HarnessSecurityError(RuntimeError):
    """Raised when a PostgreSQL test target cannot be proven safe."""


def require_destructive_authorization() -> None:
    """Require an explicit process-local authorization for all write tests."""

    if os.environ.get(ALLOW_DESTRUCTIVE_ENV) != "1":
        raise HarnessSecurityError(
            f"{ALLOW_DESTRUCTIVE_ENV}=1 is required for PostgreSQL write tests"
        )


def _required_url(environment_name: str = TEST_DATABASE_ENV) -> URL:
    raw_url = os.environ.get(environment_name)
    if not raw_url:
        pytest.skip(f"{environment_name} is not set; PostgreSQL integration is NOT_VERIFIED")
    return make_url(raw_url)


def validate_url_target(
    url: URL,
    *,
    expected_database: str,
    expected_user: str,
    expected_host_port: int,
) -> None:
    """Reject URL targets that can escape the owned loopback database."""

    if url.host not in {"127.0.0.1", "localhost"}:
        raise HarnessSecurityError("P5 integration tests require a loopback database host")
    if url.port != expected_host_port:
        raise HarnessSecurityError("database URL port does not match the owned Docker mapping")
    if url.database != expected_database or not expected_database.startswith(DATABASE_PREFIX):
        raise HarnessSecurityError("database URL does not match the expected dedicated database")
    if url.username != expected_user:
        raise HarnessSecurityError("database URL user does not match the expected test user")
    query_keys = {key.lower() for key in url.query}
    redirected_keys = query_keys & DISALLOWED_URL_QUERY_KEYS
    if redirected_keys:
        raise HarnessSecurityError("database URL contains an unapproved target-redirection option")


def validate_container_identity(
    payload: Mapping[str, Any],
    *,
    container_name: str,
    container_id: str,
    resource_id: str,
    expected_host_port: int,
) -> None:
    """Validate Docker identity, label, state and loopback port mapping."""

    actual_id = str(payload.get("Id", ""))
    if not actual_id or actual_id != container_id:
        raise HarnessSecurityError("Docker container ID does not match the owned resource")
    actual_name = str(payload.get("Name", "")).lstrip("/")
    if actual_name != container_name:
        raise HarnessSecurityError("Docker container name does not match the declared resource")
    labels = payload.get("Config", {}).get("Labels", {})
    if labels.get("quantlab.test_scope") != EXPECTED_SCOPE:
        raise HarnessSecurityError("Docker container scope label does not match this task")
    if labels.get("quantlab.test_resource_id") != resource_id:
        raise HarnessSecurityError("Docker container resource identity does not match")
    if payload.get("State", {}).get("Running") is not True:
        raise HarnessSecurityError("declared Docker container is not running")

    port_bindings = payload.get("NetworkSettings", {}).get("Ports", {}).get("5432/tcp") or []
    matching_bindings = {
        (binding.get("HostIp"), int(binding.get("HostPort", "0")))
        for binding in port_bindings
    }
    if ("127.0.0.1", expected_host_port) not in matching_bindings:
        raise HarnessSecurityError("PostgreSQL port mapping is not the owned loopback mapping")


def inspect_owned_container() -> None:
    """Inspect the declared container without printing Docker output or secrets."""

    container_name = os.environ.get(TEST_CONTAINER_ENV)
    container_id = os.environ.get(TEST_CONTAINER_ID_ENV)
    resource_id = os.environ.get(TEST_RESOURCE_ID_ENV)
    if not container_name or not container_id or not resource_id:
        raise HarnessSecurityError("container name, container ID and resource ID are required")
    try:
        result = subprocess.run(
            ["docker", "inspect", "--format", "{{json .}}", container_name],
            check=False,
            capture_output=True,
            text=True,
            timeout=5,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise HarnessSecurityError("Docker resource ownership could not be verified") from exc
    if result.returncode != 0:
        raise HarnessSecurityError("the declared P5 test container could not be inspected")
    try:
        payload = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise HarnessSecurityError("Docker inspect returned invalid identity data") from exc
    expected_port = int(os.environ["QUANTLAB_P5_TEST_HOST_PORT"])
    validate_container_identity(
        payload,
        container_name=container_name,
        container_id=container_id,
        resource_id=resource_id,
        expected_host_port=expected_port,
    )


def validate_identity_values(
    row: tuple[Any, ...], *, expected_database: str, expected_user: str
) -> None:
    """Validate database identity returned by PostgreSQL itself."""

    database_name, current_user, server_version, server_address, server_port = row
    if database_name != expected_database:
        raise HarnessSecurityError("current_database() does not match the expected database")
    if current_user != expected_user:
        raise HarnessSecurityError("current_user does not match the expected test user")
    if not str(server_version).startswith("PostgreSQL 17."):
        raise HarnessSecurityError("PostgreSQL major version is not exactly 17")
    if not server_address or int(server_port) != 5432:
        raise HarnessSecurityError("PostgreSQL server topology does not match the container")


def _expected_database(environment_name: str) -> str:
    if environment_name == DIRECT_DATABASE_ENV:
        value = os.environ.get(DIRECT_DATABASE_NAME_ENV)
    else:
        value = os.environ.get(TEST_DATABASE_NAME_ENV)
    if not value:
        raise HarnessSecurityError("expected dedicated database name is not configured")
    return value


def _verify_environment(environment_name: str = TEST_DATABASE_ENV) -> URL:
    url = _required_url(environment_name)
    require_destructive_authorization()
    if os.environ.get(TEST_SCOPE_ENV) != EXPECTED_SCOPE:
        raise HarnessSecurityError(f"{TEST_SCOPE_ENV} must equal {EXPECTED_SCOPE!r}")
    expected_database = _expected_database(environment_name)
    expected_user = os.environ.get(TEST_DATABASE_USER_ENV)
    host_port = os.environ.get("QUANTLAB_P5_TEST_HOST_PORT")
    if not expected_user or not host_port:
        raise HarnessSecurityError("expected test user and host port are required")
    validate_url_target(
        url,
        expected_database=expected_database,
        expected_user=expected_user,
        expected_host_port=int(host_port),
    )
    inspect_owned_container()
    return url


def _verify_runtime_target(environment_name: str = TEST_DATABASE_ENV) -> URL:
    """Revalidate the complete Docker and PostgreSQL target before destructive DDL."""

    return _verify_environment(environment_name)


def _verify_identity(
    connection: Connection,
    *,
    require_empty: bool = False,
    environment_name: str = TEST_DATABASE_ENV,
) -> None:
    expected_database = _expected_database(environment_name)
    expected_user = os.environ.get(TEST_DATABASE_USER_ENV)
    if not expected_database or not expected_user:
        raise HarnessSecurityError("database identity expectations are not configured")
    row = connection.execute(
        text(
            "SELECT current_database(), current_user, version(), "
            "inet_server_addr()::text, inet_server_port()"
        )
    ).one()
    validate_identity_values(
        tuple(row), expected_database=expected_database, expected_user=expected_user
    )

    if require_empty:
        business_tables = public_tables(connection)
        if business_tables:
            raise HarnessSecurityError(f"test database is not empty: {sorted(business_tables)!r}")


def _engine_from_environment(environment_name: str = TEST_DATABASE_ENV) -> Engine:
    url = _verify_environment(environment_name)
    engine = create_engine(
        url,
        pool_pre_ping=True,
        connect_args={"connect_timeout": 5, "application_name": "quantlab-p5-05-04-02"},
    )
    try:
        with engine.connect() as connection:
            _verify_identity(connection, environment_name=environment_name)
    except SQLAlchemyError:
        engine.dispose()
        raise
    return engine


@pytest.fixture(scope="session")
def verified_test_engine() -> Iterator[Engine]:
    """Provide only the explicitly declared, owned PostgreSQL test database."""

    engine = _engine_from_environment()
    try:
        yield engine
    finally:
        engine.dispose()


def reset_to_baseline(engine: Engine, environment_name: str = TEST_DATABASE_ENV) -> None:
    """Safely return an owned database to the empty baseline, or fail closed."""

    _verify_runtime_target(environment_name)
    with engine.connect() as connection:
        _verify_identity(connection, environment_name=environment_name)
        current = current_revision(connection)
    if current is None:
        run_upgrade(engine, "0001_baseline", environment_name=environment_name)
    elif current != "0001_baseline":
        run_downgrade(engine, "0001_baseline", environment_name=environment_name)
    with engine.connect() as connection:
        _verify_identity(connection, environment_name=environment_name)
        if current_revision(connection) != "0001_baseline":
            raise HarnessSecurityError("database did not reach the verified baseline")
        if public_tables(connection):
            raise HarnessSecurityError("business tables remain at the verified baseline")


def require_migration_head(connection: Connection) -> None:
    """Fail closed when a head-prepared fixture does not actually reach head."""

    if current_revision(connection) != "0011_numeric_finite_checks":
        raise HarnessSecurityError("head fixture did not reach the approved migration head")


@pytest.fixture(scope="module")
def empty_migration_database(verified_test_engine: Engine) -> Iterator[Engine]:
    """Prepare an independent baseline database for lifecycle tests."""

    reset_to_baseline(verified_test_engine)
    try:
        yield verified_test_engine
    finally:
        reset_to_baseline(verified_test_engine)


@pytest.fixture(scope="module")
def migrated_head_database(verified_test_engine: Engine) -> Iterator[Engine]:
    """Prepare an independent head database for schema and constraint tests."""

    reset_to_baseline(verified_test_engine)
    run_upgrade(verified_test_engine, "head")
    with verified_test_engine.connect() as connection:
        _verify_identity(connection)
        require_migration_head(connection)
    try:
        yield verified_test_engine
    finally:
        reset_to_baseline(verified_test_engine)


@pytest.fixture(scope="module")
def direct_upgrade_database() -> Iterator[Engine]:
    """Prepare an independently declared database for direct head upgrade."""

    engine = _engine_from_environment(DIRECT_DATABASE_ENV)
    reset_to_baseline(engine, environment_name=DIRECT_DATABASE_ENV)
    try:
        yield engine
    finally:
        reset_to_baseline(engine, environment_name=DIRECT_DATABASE_ENV)
        engine.dispose()


@pytest.fixture
def isolated_constraint_connection(migrated_head_database: Engine) -> Iterator[Connection]:
    """Provide an isolated transaction on a fixture-prepared head database."""

    with migrated_head_database.connect() as connection:
        transaction = connection.begin()
        try:
            yield connection
        finally:
            transaction.rollback()


@pytest.fixture
def p5_connection(isolated_constraint_connection: Connection) -> Iterator[Connection]:
    """Backward-compatible name for the independently prepared constraint connection."""

    yield isolated_constraint_connection


def alembic_config(connection: Connection) -> Config:
    """Build Alembic config using an already verified SQLAlchemy connection."""

    config = Config(str(ROOT / "alembic.ini"))
    config.attributes["connection"] = connection
    return config


def run_upgrade(
    engine: Engine, revision: str, *, environment_name: str = TEST_DATABASE_ENV
) -> None:
    """Run an Alembic upgrade in an explicitly owned transaction."""

    _verify_runtime_target(environment_name)
    with engine.begin() as connection:
        _verify_identity(connection, environment_name=environment_name)
        command.upgrade(alembic_config(connection), revision)


def run_downgrade(
    engine: Engine, revision: str, *, environment_name: str = TEST_DATABASE_ENV
) -> None:
    """Run an Alembic downgrade in an explicitly owned transaction."""

    _verify_runtime_target(environment_name)
    with engine.begin() as connection:
        _verify_identity(connection, environment_name=environment_name)
        command.downgrade(alembic_config(connection), revision)


def current_revision(connection: Connection) -> str | None:
    """Return one Alembic version, rejecting an ambiguous version table."""

    if not inspect(connection).has_table("alembic_version"):
        return None
    versions = connection.execute(text("SELECT version_num FROM alembic_version")).scalars().all()
    if len(versions) > 1:
        raise HarnessSecurityError("Alembic version state is ambiguous")
    return versions[0] if versions else None


def public_tables(connection: Connection) -> set[str]:
    """Return public tables excluding Alembic bookkeeping."""

    return set(
        connection.execute(
            text(
                "SELECT table_name FROM information_schema.tables "
                "WHERE table_schema = 'public' AND table_name <> 'alembic_version'"
            )
        ).scalars()
    )


def normalize_sql_expression(expression: object | None) -> str | None:
    """Normalize PostgreSQL/SQLAlchemy expressions for semantic comparisons."""

    if expression is None:
        return None
    raw = str(expression).strip()
    had_check_wrapper = re.match(r"^\s*check\s*\(", raw, flags=re.I) is not None
    raw = re.sub(r"^\s*check\s*\(", "", raw, count=1, flags=re.I)
    if had_check_wrapper and raw.endswith(")"):
        raw = raw[:-1]

    # PostgreSQL emits casts and keywords in a form that differs from the
    # SQLAlchemy source expression. Tokenize quoted literals so normalization
    # never changes case-sensitive payload values.
    tokens = re.split(r"('(?:''|[^'])*')", raw)
    for index in range(0, len(tokens), 2):
        token = tokens[index]
        token = re.sub(r"\s*::\s*[a-z_][a-z0-9_]*(?:\s*\[\])?", "", token, flags=re.I)
        token = re.sub(r"\bTRIM\s*\(\s*BOTH\s+FROM\s+", "trim(", token, flags=re.I)
        tokens[index] = token.lower()
    normalized = "".join(tokens)
    normalized = re.sub(
        r"(\(?[a-z_][a-z0-9_.]*\)?)\s*=\s*any\s*\(*\s*array\s*\[([^\]]*)\]\s*\)",
        r"\1 in (\2)",
        normalized,
        flags=re.I,
    )
    normalized = re.sub(r"\s*,\s*", ",", normalized)
    normalized = re.sub(r"\s*([()])\s*", r"\1", normalized)
    tokens = re.split(r"('(?:''|[^'])*')", normalized)
    for index in range(0, len(tokens), 2):
        token = tokens[index]
        for keyword in ("and", "or", "in", "is", "not", "null"):
            token = re.sub(rf"(?<![a-z0-9_]){keyword}(?![a-z0-9_])", f" {keyword} ", token)
        token = re.sub(r"\s*(<>|<=|>=|=)\s*", r" \1 ", token)
        tokens[index] = token
    normalized = re.sub(r"\s+", " ", "".join(tokens)).strip()

    def strip_outer(value: str) -> str:
        while value.startswith("(") and value.endswith(")"):
            depth = 0
            quoted = False
            enclosed = True
            for position, character in enumerate(value):
                if character == "'":
                    quoted = not quoted
                elif not quoted and character == "(":
                    depth += 1
                elif not quoted and character == ")":
                    depth -= 1
                    if depth == 0 and position != len(value) - 1:
                        enclosed = False
                        break
            if not enclosed:
                break
            value = value[1:-1].strip()
        return value

    normalized = re.sub(
        r"\(\s*([a-z_][a-z0-9_.]*\s+is\s+(?:not\s+)?null)\s*\)",
        r"\1",
        normalized,
    )
    normalized = re.sub(
        r"\(\s*([a-z_][a-z0-9_.]*\s+not\s+in\s+\([^()]*\))\s*\)",
        r"\1",
        normalized,
    )
    normalized = re.sub(
        r"(?<![a-z0-9_])\(([a-z_][a-z0-9_.]*)\)", r"\1", normalized
    )
    if " in (" in normalized and not normalized.endswith(")"):
        normalized += ")"
    open_count = normalized.count("(")
    close_count = normalized.count(")")
    if close_count > open_count and normalized.endswith(")"):
        normalized = normalized[: -(close_count - open_count)]
    return strip_outer(normalized)


def normalize_default_clause(default: object | None) -> str | None:
    """Normalize SQLAlchemy DefaultClause and Inspector default values alike."""

    if default is None:
        return None
    return normalize_sql_expression(getattr(default, "arg", default))


def _type_description(column_type: object) -> dict[str, object | None]:
    type_name = re.sub(r"\s+", "", str(column_type).upper())
    if type_name == "DATETIME" and bool(getattr(column_type, "timezone", False)):
        type_name = "TIMESTAMPWITHTIMEZONE"
    return {
        "type": type_name,
        "precision": getattr(column_type, "precision", None),
        "scale": getattr(column_type, "scale", None),
        "length": getattr(column_type, "length", None),
    }


def _normalized_index_details(connection: Connection, table_name: str) -> list[dict[str, object]]:
    """Read PostgreSQL index keys, direction, uniqueness and predicates."""

    rows = connection.execute(
        text(
            "SELECT idx.relname AS name, am.amname AS method, i.indisunique, "
            "EXISTS (SELECT 1 FROM pg_constraint c "
            "WHERE c.conindid = i.indexrelid AND c.contype IN ('p', 'u')) "
            "AS constraint_backing, "
            "pg_get_expr(i.indpred, i.indrelid) AS predicate, "
            "array_agg(pg_get_indexdef(i.indexrelid, key_no, true) "
            "ORDER BY key_no) AS keys "
            "FROM pg_index i "
            "JOIN pg_class idx ON idx.oid = i.indexrelid "
            "JOIN pg_am am ON am.oid = idx.relam "
            "JOIN pg_class tbl ON tbl.oid = i.indrelid "
            "JOIN pg_namespace ns ON ns.oid = tbl.relnamespace "
            "CROSS JOIN LATERAL generate_series(1, i.indnkeyatts) AS keys(key_no) "
            "WHERE ns.nspname = 'public' AND tbl.relname = :table_name "
            "GROUP BY idx.relname, am.amname, i.indisunique, i.indexrelid, i.indpred, i.indrelid"
        ),
        {"table_name": table_name},
    ).mappings()
    return [
        {
            "name": row["name"],
            "method": row["method"],
            "keys": [normalize_sql_expression(key) for key in (row["keys"] or [])],
            "unique": bool(row["indisunique"]),
            "predicate": normalize_sql_expression(row["predicate"]),
        }
        for row in rows
        if not row["constraint_backing"]
    ]


def normalized_schema_description(connection: Connection) -> dict[str, object]:
    """Return a complete normalized description of the live PostgreSQL schema."""

    inspector = inspect(connection)
    inventory: dict[str, object] = {}
    for table_name in sorted(public_tables(connection)):
        columns = []
        for column in inspector.get_columns(table_name, schema="public"):
            columns.append(
                {
                    "name": column["name"],
                    "type": _type_description(column["type"]),
                    "nullable": bool(column["nullable"]),
                    "default": normalize_default_clause(column.get("default")),
                }
            )
        pk = inspector.get_pk_constraint(table_name, schema="public")
        foreign_keys = [
            {
                "name": foreign_key.get("name"),
                "local_columns": tuple(foreign_key.get("constrained_columns") or ()),
                "target_table": foreign_key.get("referred_table"),
                "target_columns": tuple(foreign_key.get("referred_columns") or ()),
                "on_delete": (foreign_key.get("options") or {}).get("ondelete"),
                "on_update": (foreign_key.get("options") or {}).get("onupdate"),
            }
            for foreign_key in inspector.get_foreign_keys(table_name, schema="public")
        ]
        uniques = [
            {
                "name": constraint.get("name"),
                "columns": tuple(constraint.get("column_names") or ()),
            }
            for constraint in inspector.get_unique_constraints(table_name, schema="public")
        ]
        checks = [
            {
                "name": constraint.get("name"),
                "expression": normalize_sql_expression(constraint.get("sqltext")),
            }
            for constraint in inspector.get_check_constraints(table_name, schema="public")
        ]
        inventory[table_name] = {
            "columns": sorted(columns, key=lambda item: str(item["name"])),
            "primary_key": {
                "name": None if pk.get("name") == f"{table_name}_pkey" else pk.get("name"),
                "columns": tuple(pk.get("constrained_columns") or ()),
            },
            "foreign_keys": sorted(foreign_keys, key=lambda item: str(item["name"])),
            "unique_constraints": sorted(uniques, key=lambda item: str(item["name"])),
            "check_constraints": sorted(checks, key=lambda item: str(item["name"])),
            "indexes": sorted(
                _normalized_index_details(connection, table_name),
                key=lambda item: str(item["name"]),
            ),
        }
    return inventory


def normalized_orm_schema_description() -> dict[str, object]:
    """Return the same normalized shape from the authoritative ORM metadata."""

    import backend.app.db.models  # noqa: F401  # register all model tables
    from backend.app.db.base import Base

    inventory: dict[str, object] = {}
    for table_name in sorted(Base.metadata.tables):
        table = Base.metadata.tables[table_name]
        columns = [
            {
                "name": column.name,
                "type": _type_description(column.type),
                "nullable": bool(column.nullable),
                "default": normalize_default_clause(column.server_default),
            }
            for column in table.columns
        ]
        foreign_keys = [
            {
                "name": constraint.name,
                "local_columns": tuple(element.parent.name for element in constraint.elements),
                "target_table": constraint.elements[0].target_fullname.split(".")[-2],
                "target_columns": tuple(
                    element.target_fullname.split(".")[-1] for element in constraint.elements
                ),
                "on_delete": constraint.elements[0].ondelete,
                "on_update": constraint.elements[0].onupdate,
            }
            for constraint in table.foreign_key_constraints
        ]
        uniques = [
            {
                "name": constraint.name,
                "columns": tuple(column.name for column in constraint.columns),
            }
            for constraint in table.constraints
            if constraint.__class__.__name__ == "UniqueConstraint"
        ]
        checks = [
            {
                "name": constraint.name,
                "expression": normalize_sql_expression(constraint.sqltext),
            }
            for constraint in table.constraints
            if constraint.__class__.__name__ == "CheckConstraint"
        ]
        indexes = []
        for index in table.indexes:
            postgresql_options = index.dialect_options.get("postgresql", {})
            indexes.append(
                {
                    "name": index.name,
                    "method": postgresql_options.get("using", "btree"),
                    "keys": [
                        normalize_sql_expression(str(expression))
                        for expression in index.expressions
                    ],
                    "unique": bool(index.unique),
                    "predicate": normalize_sql_expression(postgresql_options.get("where")),
                }
            )
        inventory[table_name] = {
            "columns": sorted(columns, key=lambda item: str(item["name"])),
            "primary_key": {
                "name": None,
                "columns": tuple(column.name for column in table.primary_key.columns),
            },
            "foreign_keys": sorted(foreign_keys, key=lambda item: str(item["name"])),
            "unique_constraints": sorted(uniques, key=lambda item: str(item["name"])),
            "check_constraints": sorted(checks, key=lambda item: str(item["name"])),
            "indexes": sorted(indexes, key=lambda item: str(item["name"])),
        }
    return inventory


def compare_schema_descriptions(
    actual: Mapping[str, object], expected: Mapping[str, object]
) -> list[str]:
    """Return semantic schema differences instead of comparing constraint names only."""

    differences: list[str] = []

    def compare(actual_value: object, expected_value: object, path: str) -> None:
        if isinstance(actual_value, Mapping) and isinstance(expected_value, Mapping):
            for key in sorted(set(actual_value) | set(expected_value), key=str):
                if key not in actual_value:
                    differences.append(f"{path}.{key}: missing actual value")
                elif key not in expected_value:
                    differences.append(f"{path}.{key}: unexpected actual value")
                else:
                    compare(actual_value[key], expected_value[key], f"{path}.{key}")
        elif actual_value != expected_value:
            differences.append(f"{path}: actual={actual_value!r}, expected={expected_value!r}")

    compare(actual, expected, "schema")
    return differences


def schema_fingerprint(connection: Connection) -> str:
    """Return a SHA-256 fingerprint of the normalized live schema."""

    inventory = normalized_schema_description(connection)
    encoded = json.dumps(inventory, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def assert_integrity_failure(
    connection: Connection,
    statement: str,
    parameters: dict[str, Any],
    constraint_name: str,
    sqlstate: str = "23514",
) -> None:
    """Assert one PostgreSQL constraint failure without poisoning the transaction."""

    with pytest.raises(SQLAlchemyError) as caught:
        with connection.begin_nested():
            connection.execute(text(statement), parameters)
    original = caught.value.orig
    assert getattr(original, "sqlstate", None) == sqlstate
    assert getattr(getattr(original, "diag", None), "constraint_name", None) == constraint_name
