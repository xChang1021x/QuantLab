"""Opt-in, identity-guarded PostgreSQL support for P5 migration tests."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import (
    CHAR,
    BigInteger,
    Connection,
    Date,
    DateTime,
    Engine,
    Numeric,
    String,
    Text,
    Time,
    create_engine,
    inspect,
    text,
)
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
    table for revision, tables in MIGRATION_TABLES.items() if revision != "0010" for table in tables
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
        (binding.get("HostIp"), int(binding.get("HostPort", "0"))) for binding in port_bindings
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


def prepare_verified_baseline(engine: Engine, environment_name: str = TEST_DATABASE_ENV) -> None:
    """Reset and independently prove an owned database is at empty baseline."""

    reset_to_baseline(engine, environment_name=environment_name)
    with engine.connect() as connection:
        _verify_identity(connection, environment_name=environment_name, require_empty=True)
        if current_revision(connection) != "0001_baseline":
            raise HarnessSecurityError("database was not prepared at the verified baseline")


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
    """Prepare an independently declared database for one test invocation."""

    engine = _engine_from_environment(DIRECT_DATABASE_ENV)
    prepare_verified_baseline(engine, environment_name=DIRECT_DATABASE_ENV)
    try:
        yield engine
    finally:
        prepare_verified_baseline(engine, environment_name=DIRECT_DATABASE_ENV)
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


_SqlToken = tuple[str, str]


def _tokenize_sql_expression(expression: str) -> list[_SqlToken]:
    """Tokenize the limited SQL expression grammar used by schema metadata."""

    tokens: list[_SqlToken] = []
    position = 0
    while position < len(expression):
        character = expression[position]
        if character.isspace():
            position += 1
            continue
        if character in {"'", '"'}:
            quote = character
            end = position + 1
            while end < len(expression):
                if expression[end] == quote:
                    if end + 1 < len(expression) and expression[end + 1] == quote:
                        end += 2
                        continue
                    end += 1
                    break
                end += 1
            tokens.append(("string" if quote == "'" else "identifier", expression[position:end]))
            position = end
            continue
        if expression.startswith("::", position):
            tokens.append(("operator", "::"))
            position += 2
            continue
        if expression[position : position + 2] in {"<=", ">=", "<>", "!=", "&&", "||"}:
            tokens.append(("operator", expression[position : position + 2]))
            position += 2
            continue
        if character.isalpha() or character == "_":
            end = position + 1
            while end < len(expression) and (
                expression[end].isalnum() or expression[end] in {"_", "$"}
            ):
                end += 1
            tokens.append(("word", expression[position:end].lower()))
            position = end
            continue
        if character == "." and (
            position + 1 >= len(expression) or not expression[position + 1].isdigit()
        ):
            tokens.append(("symbol", character))
            position += 1
            continue
        if character.isdigit() or character == ".":
            end = position + 1
            while end < len(expression) and (
                expression[end].isalnum() or expression[end] in {".", "+", "-"}
            ):
                end += 1
            tokens.append(("number", expression[position:end]))
            position = end
            continue
        tokens.append(("symbol", character))
        position += 1
    return tokens


def _matching_parenthesis(tokens: list[_SqlToken], opening: int) -> int | None:
    depth = 0
    for index in range(opening, len(tokens)):
        if tokens[index][1] == "(":
            depth += 1
        elif tokens[index][1] == ")":
            depth -= 1
            if depth == 0:
                return index
    return None


def _strip_redundant_parentheses(tokens: list[_SqlToken]) -> list[_SqlToken]:
    """Remove only parentheses proven to wrap one complete expression."""

    changed = True
    while changed and len(tokens) >= 2 and tokens[0][1] == "(":
        changed = False
        closing = _matching_parenthesis(tokens, 0)
        if closing == len(tokens) - 1:
            tokens = tokens[1:-1]
            changed = True
    index = 0
    while index < len(tokens):
        if tokens[index][1] != "(":
            index += 1
            continue
        closing = _matching_parenthesis(tokens, index)
        if closing is None:
            break
        inside = tokens[index + 1 : closing]
        contains_and = any(token[1] == "and" for token in inside)
        contains_or = any(token[1] == "or" for token in inside)
        top_level_boolean = contains_and or contains_or
        previous = tokens[index - 1][1] if index else None
        following = tokens[closing + 1][1] if closing + 1 < len(tokens) else None
        is_function_call = previous is not None and previous not in {
            "and",
            "or",
            "not",
            "in",
        }
        if inside and not top_level_boolean and not is_function_call:
            tokens = tokens[:index] + inside + tokens[closing + 1 :]
            continue
        if (
            inside
            and contains_and
            and not contains_or
            and (previous == "or" or following == "or")
            and previous != "not"
        ):
            tokens = tokens[:index] + inside + tokens[closing + 1 :]
            continue
        index = closing + 1
    return tokens


def _normalize_safe_sql_tokens(tokens: list[_SqlToken]) -> list[_SqlToken]:
    """Apply only explicitly supported, semantics-preserving rewrites."""

    result: list[_SqlToken] = []
    index = 0
    safe_text_casts = {"text", "bpchar", "varchar", "char"}
    while index < len(tokens):
        token = tokens[index]
        if (
            token[0] == "string"
            and index + 2 < len(tokens)
            and tokens[index + 1][1] == "::"
            and tokens[index + 2][1] in safe_text_casts
            and not (index + 3 < len(tokens) and tokens[index + 3][1] == "(")
        ):
            result.append(token)
            index += 3
            continue
        if (
            token[0] == "number"
            and index + 2 < len(tokens)
            and tokens[index + 1][1] == "::"
            and tokens[index + 2][1] == "numeric"
            and not (index + 3 < len(tokens) and tokens[index + 3][1] == "(")
        ):
            result.append(token)
            index += 3
            continue
        result.append(token)
        index += 1

    index = 0
    while index + 3 < len(result):
        if (
            result[index][1] == "trim"
            and result[index + 1][1] == "("
            and result[index + 2][1] == "both"
            and result[index + 3][1] == "from"
        ):
            result = result[: index + 2] + result[index + 4 :]
            continue
        index += 1

    index = 0
    while index + 4 < len(result):
        if result[index][1] in {"=", "<>"} and result[index + 1][1] in {"any", "all"}:
            opening = index + 2
            if result[opening][1] == "(" and result[opening + 1][1] == "array":
                array_opening = opening + 2
                if result[array_opening][1] == "[":
                    array_closing = next(
                        (
                            candidate
                            for candidate in range(array_opening + 1, len(result))
                            if result[candidate][1] == "]"
                        ),
                        None,
                    )
                    if array_closing is not None and array_closing + 1 < len(result):
                        if result[array_closing + 1][1] == ")":
                            operator = "in" if result[index][1] == "=" else "not in"
                            if result[index + 1][1] == "all" and result[index][1] != "<>":
                                operator = None
                            if operator is not None:
                                replacement = [("word", item) for item in operator.split()]
                                replacement += (
                                    [("symbol", "(")]
                                    + result[array_opening + 1 : array_closing]
                                    + [("symbol", ")")]
                                )
                                result = result[:index] + replacement + result[array_closing + 2 :]
                                index += len(replacement)
                                continue
        index += 1
    for index, (kind, value) in enumerate(result):
        if kind == "word":
            result[index] = (kind, value.lower())
    return _strip_redundant_parentheses(result)


def normalize_sql_expression(expression: object | None) -> str | None:
    """Canonicalize only the reviewed SQL expression subset safely."""

    if expression is None:
        return None
    tokens = _tokenize_sql_expression(str(expression).strip())
    if len(tokens) >= 3 and tokens[0][1] == "check" and tokens[1][1] == "(":
        closing = _matching_parenthesis(tokens, 1)
        if closing == len(tokens) - 1:
            tokens = tokens[2:-1]
    tokens = _normalize_safe_sql_tokens(tokens)
    return _serialize_sql_tokens(tokens)


def _serialize_sql_tokens(tokens: list[_SqlToken]) -> str:
    serialized = ""
    previous: str | None = None
    for _kind, value in tokens:
        if not serialized:
            serialized = value
        elif (
            value
            in {
                ")",
                "]",
                ",",
                "::",
            }
            or previous in {"(", "[", ",", "::"}
            or previous == "."
            or value == "."
            or value == "("
        ):
            serialized += value
        else:
            serialized += f" {value}"
        previous = value
    return serialized


def normalize_index_expression(expression: object | None, table_name: str) -> str | None:
    """Normalize an index key while removing only its ORM table qualifier.

    SQLAlchemy renders simple index columns as ``table.column`` while
    PostgreSQL's ``pg_get_indexdef`` returns ``column``.  Only an unquoted,
    exact table-name token followed by a dot is removed; quoted identifiers
    and string literals remain untouched.
    """

    if expression is None:
        return None
    tokens = _normalize_safe_sql_tokens(_tokenize_sql_expression(str(expression).strip()))
    table_token = table_name.lower()
    normalized: list[_SqlToken] = []
    index = 0
    while index < len(tokens):
        if (
            tokens[index] == ("word", table_token)
            and index + 2 < len(tokens)
            and tokens[index + 1][1] == "."
            and tokens[index + 2][0] in {"word", "identifier"}
        ):
            index += 2
            continue
        normalized.append(tokens[index])
        index += 1
    return _serialize_sql_tokens(normalized)


def normalize_default_clause(default: object | None) -> str | None:
    """Normalize SQLAlchemy DefaultClause and Inspector default values alike."""

    if default is None:
        return None
    return normalize_sql_expression(getattr(default, "arg", default))


def stable_schema_snapshot(description: Mapping[str, object]) -> dict[str, object]:
    """Canonicalize a catalog-only description without including business data."""

    encoded = json.dumps(description, sort_keys=True, default=str, separators=(",", ":"))
    return json.loads(encoded)


def _type_description(column_type: object) -> dict[str, object | None]:
    if isinstance(column_type, BigInteger):
        return {"type": "BIGINT"}
    if isinstance(column_type, DateTime):
        return {
            "type": "TIMESTAMP",
            "timezone": bool(getattr(column_type, "timezone", False)),
            "precision": getattr(column_type, "precision", None),
        }
    if isinstance(column_type, Time):
        return {
            "type": "TIME",
            "timezone": bool(getattr(column_type, "timezone", False)),
            "precision": getattr(column_type, "precision", None),
        }
    if isinstance(column_type, Date):
        return {"type": "DATE"}
    if isinstance(column_type, Numeric):
        return {
            "type": "NUMERIC",
            "precision": getattr(column_type, "precision", None),
            "scale": getattr(column_type, "scale", None),
        }
    if isinstance(column_type, Text):
        return {"type": "TEXT"}
    if isinstance(column_type, CHAR):
        return {"type": "CHAR", "length": getattr(column_type, "length", None)}
    if isinstance(column_type, String):
        return {"type": "VARCHAR", "length": getattr(column_type, "length", None)}
    return {"type": type(column_type).__name__.upper()}


def _normalized_index_details(connection: Connection, table_name: str) -> list[dict[str, object]]:
    """Read PostgreSQL index keys, direction, uniqueness and predicates."""

    rows = connection.execute(
        text(
            "SELECT idx.relname AS name, am.amname AS method, i.indisunique, "
            "i.indisvalid, i.indisready, "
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
            "keys": [normalize_index_expression(key, table_name) for key in (row["keys"] or [])],
            "unique": bool(row["indisunique"]),
            "valid": bool(row["indisvalid"]),
            "ready": bool(row["indisready"]),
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
        check_validation = {
            row["name"]: bool(row["validated"])
            for row in connection.execute(
                text(
                    "SELECT c.conname AS name, c.convalidated AS validated "
                    "FROM pg_constraint c JOIN pg_class t ON t.oid = c.conrelid "
                    "JOIN pg_namespace n ON n.oid = t.relnamespace "
                    "WHERE n.nspname = 'public' AND t.relname = :table_name "
                    "AND c.contype = 'c'"
                ),
                {"table_name": table_name},
            ).mappings()
        }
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
                "target_schema": foreign_key.get("referred_schema") or "public",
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
                "validated": check_validation.get(constraint.get("name"), True),
            }
            for constraint in inspector.get_check_constraints(table_name, schema="public")
        ]
        inventory[table_name] = {
            "columns": sorted(columns, key=lambda item: str(item["name"])),
            "primary_key": {
                "name": pk.get("name"),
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
                "target_schema": (
                    constraint.elements[0].target_fullname.split(".")[0]
                    if len(constraint.elements[0].target_fullname.split(".")) == 3
                    else "public"
                ),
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
                "validated": True,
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
                    "method": postgresql_options.get("using") or "btree",
                    "keys": [
                        normalize_index_expression(str(expression), table_name)
                        for expression in index.expressions
                    ],
                    "unique": bool(index.unique),
                    "valid": True,
                    "ready": True,
                    "predicate": normalize_sql_expression(postgresql_options.get("where")),
                }
            )
        inventory[table_name] = {
            "columns": sorted(columns, key=lambda item: str(item["name"])),
            "primary_key": {
                "name": table.primary_key.name,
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

    def compare_primary_key(
        actual_value: Mapping[str, object], expected_value: Mapping[str, object], path: str
    ) -> None:
        actual_name = actual_value.get("name")
        expected_name = expected_value.get("name")
        table_name = path.split(".")[-2]
        if expected_name is None:
            if actual_name not in {None, f"{table_name}_pkey"}:
                differences.append(
                    f"{path}.name: actual={actual_name!r}, expected unnamed or {table_name}_pkey"
                )
        elif actual_name != expected_name:
            differences.append(f"{path}.name: actual={actual_name!r}, expected={expected_name!r}")
        compare(actual_value.get("columns"), expected_value.get("columns"), f"{path}.columns")

    def compare(actual_value: object, expected_value: object, path: str) -> None:
        if isinstance(actual_value, Mapping) and isinstance(expected_value, Mapping):
            if path.endswith(".primary_key"):
                compare_primary_key(actual_value, expected_value, path)
                return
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
