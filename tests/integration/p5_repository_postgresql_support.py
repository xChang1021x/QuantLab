"""Identity-guarded PostgreSQL 17 runtime fixture for P5 Repository tests.

This module is opt-in only. It never falls back to application settings or the
Migration Harness environment, and it does not implement a production
Repository or SQLAlchemy Unit of Work adapter.
"""

from __future__ import annotations

import json
import os
import subprocess
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Connection, Engine, create_engine, event, inspect, text
from sqlalchemy.engine import URL, make_url
from sqlalchemy.pool import NullPool

from backend.app.db.models.migration_plan import MIGRATION_TABLES
from tests.integration.p5_postgresql_support import (
    compare_schema_descriptions,
    normalized_orm_schema_description,
    normalized_schema_description,
)

ROOT = Path(__file__).parents[2]
RUNTIME_SCOPE = "p5-05-05-04-00"
RUNTIME_DATABASE_ENV = "QUANTLAB_P5_REPOSITORY_TEST_DATABASE_URL"
RUNTIME_SCOPE_ENV = "QUANTLAB_P5_REPOSITORY_TEST_SCOPE"
RUNTIME_RESOURCE_ENV = "QUANTLAB_P5_REPOSITORY_TEST_RESOURCE_ID"
RUNTIME_CONTAINER_ENV = "QUANTLAB_P5_REPOSITORY_TEST_CONTAINER_NAME"
RUNTIME_CONTAINER_ID_ENV = "QUANTLAB_P5_REPOSITORY_TEST_CONTAINER_ID"
RUNTIME_DATABASE_NAME_ENV = "QUANTLAB_P5_REPOSITORY_TEST_DATABASE_NAME"
RUNTIME_DATABASE_USER_ENV = "QUANTLAB_P5_REPOSITORY_TEST_DATABASE_USER"
RUNTIME_HOST_PORT_ENV = "QUANTLAB_P5_REPOSITORY_TEST_HOST_PORT"
RUNTIME_CLUSTER_ID_ENV = "QUANTLAB_P5_REPOSITORY_TEST_CLUSTER_ID"
RUNTIME_DATABASE_OID_ENV = "QUANTLAB_P5_REPOSITORY_TEST_DATABASE_OID"
RUNTIME_CONTEXT_ENV = "QUANTLAB_P5_REPOSITORY_TEST_DOCKER_CONTEXT"
RUNTIME_ENDPOINT_ENV = "QUANTLAB_P5_REPOSITORY_TEST_DOCKER_ENDPOINT"
RUNTIME_IMAGE_ID_ENV = "QUANTLAB_P5_REPOSITORY_TEST_IMAGE_ID"
RUNTIME_ALLOW_ENV = "QUANTLAB_P5_ALLOW_REPOSITORY_RUNTIME_TESTS"
EXPECTED_HEAD = "0011_numeric_finite_checks"
DATABASE_PREFIX = "quantlab_p5_repository_test_"
EXPECTED_DOCKER_CONTEXT = "desktop-linux"
EXPECTED_DOCKER_ENDPOINT = "npipe:////./pipe/dockerDesktopLinuxEngine"
EXPECTED_SEARCH_PATH = '"$user", public'
REQUIRED_RUNTIME_TESTS = tuple(
    f"tests.integration.test_p5_repository_runtime_fixture::{name}"
    for name in (
        "test_runtime_schema_and_identity",
        "test_direct_engine_connection_is_identity_guarded",
        "test_commit_visibility_and_rollback",
        "test_atomic_rollback_and_savepoint",
        "test_read_committed_row_lock_and_statement_timeout",
        "test_unique_constraint_sqlstate_and_diagnostic",
        "test_session_close_rolls_back_uncommitted_write",
        "test_concurrent_unique_insert_has_one_winner",
        "test_sqlstate_matrix_and_negative_database_probes",
        "test_decimal_roundtrip_matrix_and_reject_before_bind",
        "test_decimal_boundaries_and_driver_behavior",
        "test_timestamp_and_canonical_jsonb_roundtrip",
        "test_cross_process_commit_visibility",
    )
)
REQUIRED_RUNTIME_TESTS += (
    "tests.integration.test_p5_sqlalchemy_uow_adapter::test_sqlalchemy_uow_commit_rollback_and_context_exit",
    "tests.integration.test_p5_sqlalchemy_uow_adapter::test_sqlalchemy_flush_failure_preserves_typed_error_and_poisoning",
    "tests.integration.test_p5_sqlalchemy_uow_adapter::test_sqlalchemy_repository_operation_failure_blocks_followup_sql",
    "tests.integration.test_p5_sqlalchemy_uow_adapter::test_sqlalchemy_transaction_settings_and_independent_resources",
    "tests.integration.test_p5_sqlalchemy_uow_adapter::test_sqlalchemy_final_flush_persists_changes_after_earlier_flush",
    "tests.integration.test_p5_sqlalchemy_uow_adapter::test_sqlalchemy_transaction_identity_change_fails_closed",
    "tests.integration.test_p5_sqlalchemy_uow_adapter::test_sqlalchemy_external_commit_is_unknown_and_persisted",
    "tests.integration.test_p5_sqlalchemy_uow_adapter::test_sqlalchemy_external_rollback_close_and_replacement_are_unknown",
    "tests.integration.test_p5_sqlalchemy_uow_adapter::test_sqlalchemy_connection_invalidation_fails_closed",
    "tests.integration.test_p5_sqlalchemy_uow_adapter::test_sqlalchemy_session_ownership_and_terminal_state_are_one_shot",
    "tests.integration.test_p5_sqlalchemy_uow_adapter::test_sqlalchemy_simulated_commit_response_loss_is_unknown",
    "tests.integration.test_p5_exact_decimal_bind::test_exact_decimal_bind_roundtrip_for_zero_and_trailing_zero_values",
    "tests.integration.test_p5_repository_runtime_fixture::test_sqlalchemy_adapter_exact_bind_matrix_immediate_readback",
    "tests.integration.test_p5_repository_runtime_fixture::test_sqlalchemy_adapter_reject_before_bind_does_not_execute_sql",
)
REQUIRED_RUNTIME_TESTS += tuple(
    f"tests.integration.test_p5_reference_repositories::{name}"
    for name in (
        "test_reference_visibility_and_replays",
        "test_reference_conflict_abandons_batch",
        "test_reference_schema_only_calendar_probes",
        "test_reference_unknown_blocks_followup",
        "test_reference_instrument_concurrency",
        "test_reference_strategy_concurrency",
        "test_reference_session_concurrency",
    )
)
DISALLOWED_QUERY_KEYS = frozenset(
    {
        "database",
        "dbname",
        "host",
        "hostaddr",
        "port",
        "service",
        "user",
        "options",
        "sslmode",
        "target_session_attrs",
    }
)
DISALLOWED_LIBPQ_ENV_KEYS = frozenset(
    {
        "PGHOST",
        "PGHOSTADDR",
        "PGPORT",
        "PGDATABASE",
        "PGUSER",
        "PGPASSWORD",
        "PGPASSFILE",
        "PGSERVICE",
        "PGSERVICEFILE",
        "PGOPTIONS",
        "PGSSLMODE",
        "PGAPPNAME",
        "PGTARGETSESSIONATTRS",
        "PGCHANNELBINDING",
        "PGREQUIREAUTH",
    }
)
EXPECTED_TABLES = frozenset(
    table for revision, tables in MIGRATION_TABLES.items() if revision != "0010" for table in tables
)


class RuntimeSecurityError(RuntimeError):
    """Raised when a runtime target cannot be proven to be owned and safe."""


class DockerInspectionStatus(StrEnum):
    """Classify Docker inspect results without conflating errors and absence."""

    EXISTS = "EXISTS"
    ABSENT = "ABSENT"
    FAILED = "FAILED"
    INVALID = "INVALID"


@dataclass(frozen=True, slots=True)
class RuntimeConfig:
    """Validated, redacted-independent configuration for one test database."""

    url: URL
    scope: str
    resource_id: str
    container_name: str
    container_id: str
    database_name: str
    database_user: str
    host_port: int
    cluster_id: str
    database_oid: int
    docker_context: str
    docker_endpoint: str
    image_id: str


@dataclass(frozen=True, slots=True)
class ConnectionIdentity:
    """Database identity observed on the exact Connection under test."""

    database_name: str
    current_user: str
    session_user: str
    server_version_num: int
    server_port: int
    server_address: str
    schema_name: str
    search_path: str
    backend_pid: int
    database_oid: int
    cluster_id: str


def validate_runtime_url(
    url: URL,
    *,
    expected_database: str,
    expected_user: str,
    expected_host_port: int,
) -> None:
    """Reject URL targets and query overrides that can escape loopback scope."""

    if url.drivername != "postgresql+psycopg":
        raise RuntimeSecurityError("runtime URL must use the psycopg PostgreSQL driver")
    if url.host != "127.0.0.1":
        raise RuntimeSecurityError("runtime database host must be explicit 127.0.0.1")
    if not url.password:
        raise RuntimeSecurityError("runtime URL must contain a password")
    if url.port != expected_host_port:
        raise RuntimeSecurityError("runtime URL port does not match the owned mapping")
    if url.database != expected_database or not expected_database.startswith(DATABASE_PREFIX):
        raise RuntimeSecurityError("runtime URL database is not the owned database")
    if url.username != expected_user:
        raise RuntimeSecurityError("runtime URL user does not match the owned user")
    if url.query or set(url.query).intersection(DISALLOWED_QUERY_KEYS):
        raise RuntimeSecurityError("runtime URL contains unapproved query parameters")


def validate_runtime_environment(environment: Mapping[str, str]) -> None:
    """Validate required runtime variables without reading application config."""

    required = {
        RUNTIME_DATABASE_ENV,
        RUNTIME_SCOPE_ENV,
        RUNTIME_RESOURCE_ENV,
        RUNTIME_CONTAINER_ENV,
        RUNTIME_CONTAINER_ID_ENV,
        RUNTIME_DATABASE_NAME_ENV,
        RUNTIME_DATABASE_USER_ENV,
        RUNTIME_HOST_PORT_ENV,
        RUNTIME_CLUSTER_ID_ENV,
        RUNTIME_DATABASE_OID_ENV,
        RUNTIME_CONTEXT_ENV,
        RUNTIME_ENDPOINT_ENV,
        RUNTIME_IMAGE_ID_ENV,
    }
    missing = sorted(key for key in required if not environment.get(key))
    if missing:
        raise RuntimeSecurityError(f"runtime configuration is incomplete: {', '.join(missing)}")
    if environment[RUNTIME_SCOPE_ENV] != RUNTIME_SCOPE:
        raise RuntimeSecurityError("runtime scope does not match this work package")
    if environment.get(RUNTIME_ALLOW_ENV) != "1":
        raise RuntimeSecurityError(f"{RUNTIME_ALLOW_ENV}=1 is required for runtime tests")
    for key in environment:
        if key.startswith("PG") or key in DISALLOWED_LIBPQ_ENV_KEYS:
            raise RuntimeSecurityError(f"unapproved libpq override is present: {key}")
    if environment.get("DOCKER_HOST") or environment.get("DOCKER_CONTEXT"):
        raise RuntimeSecurityError("Docker redirection environment is not allowed")
    if environment[RUNTIME_CONTEXT_ENV] != EXPECTED_DOCKER_CONTEXT:
        raise RuntimeSecurityError("runtime Docker context is not approved")
    if environment[RUNTIME_ENDPOINT_ENV] != EXPECTED_DOCKER_ENDPOINT:
        raise RuntimeSecurityError("runtime Docker endpoint is not approved")
    if not environment[RUNTIME_IMAGE_ID_ENV].startswith("sha256:"):
        raise RuntimeSecurityError("runtime image identity must be a content-addressed ID")
    try:
        port = int(environment[RUNTIME_HOST_PORT_ENV])
        database_oid = int(environment[RUNTIME_DATABASE_OID_ENV])
    except ValueError as exc:
        raise RuntimeSecurityError("runtime port and database OID must be integers") from exc
    if not 1024 <= port <= 65535 or database_oid <= 0:
        raise RuntimeSecurityError("runtime port or database OID is outside the safe range")
    url = make_url(environment[RUNTIME_DATABASE_ENV])
    validate_runtime_url(
        url,
        expected_database=environment[RUNTIME_DATABASE_NAME_ENV],
        expected_user=environment[RUNTIME_DATABASE_USER_ENV],
        expected_host_port=port,
    )


def validate_docker_context(context_payload: Mapping[str, Any], context_name: str) -> None:
    """Allow only the explicitly verified local Docker Desktop endpoint."""

    if context_name != EXPECTED_DOCKER_CONTEXT:
        raise RuntimeSecurityError("runtime fixture requires the local desktop-linux context")
    endpoint = context_payload.get("Endpoints", {}).get("docker", {}).get("Host")
    if endpoint != EXPECTED_DOCKER_ENDPOINT:
        raise RuntimeSecurityError("Docker endpoint is not the local Docker Desktop named pipe")


def validate_container_identity(
    payload: Mapping[str, Any],
    *,
    container_name: str,
    container_id: str,
    resource_id: str,
    image_id: str,
    host_port: int | None,
) -> None:
    """Validate full container identity, port binding and temporary storage."""

    if payload.get("Id") != container_id:
        raise RuntimeSecurityError("container ID does not match the owned resource")
    if str(payload.get("Name", "")).lstrip("/") != container_name:
        raise RuntimeSecurityError("container name does not match the owned resource")
    if payload.get("Image") != image_id:
        raise RuntimeSecurityError("container image ID does not match postgres:17")
    labels = payload.get("Config", {}).get("Labels", {})
    if labels.get("quantlab.test_scope") != RUNTIME_SCOPE:
        raise RuntimeSecurityError("container scope label does not match")
    if labels.get("quantlab.test_resource_id") != resource_id:
        raise RuntimeSecurityError("container resource label does not match")
    if payload.get("State", {}).get("Running") is not True:
        raise RuntimeSecurityError("owned PostgreSQL container is not running")
    ports = payload.get("NetworkSettings", {}).get("Ports", {})
    if set(ports) != {"5432/tcp"}:
        raise RuntimeSecurityError("container has an unexpected published port")
    bindings = ports.get("5432/tcp") or []
    if len(bindings) != 1 or bindings[0].get("HostIp") != "127.0.0.1":
        raise RuntimeSecurityError("PostgreSQL mapping is not a unique loopback mapping")
    actual_port = int(bindings[0].get("HostPort", "0"))
    if host_port is not None and actual_port != host_port:
        raise RuntimeSecurityError("PostgreSQL mapping differs from the owned port")
    mounts = payload.get("Mounts", [])
    if mounts:
        raise RuntimeSecurityError("runtime container has an unexpected Docker mount")
    tmpfs = payload.get("HostConfig", {}).get("Tmpfs", {})
    if set(tmpfs) != {"/var/lib/postgresql/data"}:
        raise RuntimeSecurityError("runtime container storage is not the declared tmpfs")
    if tmpfs["/var/lib/postgresql/data"] != "rw,noexec,nosuid":
        raise RuntimeSecurityError("runtime tmpfs options are unexpected")


def _required_runtime_config(environment: Mapping[str, str] | None = None) -> RuntimeConfig:
    values = dict(os.environ if environment is None else environment)
    validate_runtime_environment(values)
    return RuntimeConfig(
        url=make_url(values[RUNTIME_DATABASE_ENV]),
        scope=values[RUNTIME_SCOPE_ENV],
        resource_id=values[RUNTIME_RESOURCE_ENV],
        container_name=values[RUNTIME_CONTAINER_ENV],
        container_id=values[RUNTIME_CONTAINER_ID_ENV],
        database_name=values[RUNTIME_DATABASE_NAME_ENV],
        database_user=values[RUNTIME_DATABASE_USER_ENV],
        host_port=int(values[RUNTIME_HOST_PORT_ENV]),
        cluster_id=values[RUNTIME_CLUSTER_ID_ENV],
        database_oid=int(values[RUNTIME_DATABASE_OID_ENV]),
        docker_context=values[RUNTIME_CONTEXT_ENV],
        docker_endpoint=values[RUNTIME_ENDPOINT_ENV],
        image_id=values[RUNTIME_IMAGE_ID_ENV],
    )


def _docker_command(config: RuntimeConfig, args: list[str]) -> list[str]:
    return ["docker", "--host", config.docker_endpoint, *args]


def _docker_inspect(config: RuntimeConfig, container: str) -> dict[str, Any]:
    result = subprocess.run(
        _docker_command(config, ["inspect", "--format", "{{json .}}", container]),
        check=False,
        capture_output=True,
        text=True,
        timeout=10,
    )
    if result.returncode != 0:
        raise RuntimeSecurityError("owned container could not be inspected")
    payload = json.loads(result.stdout)
    if not isinstance(payload, dict):
        raise RuntimeSecurityError("Docker inspect returned invalid identity data")
    return payload


def verify_owned_container(config: RuntimeConfig) -> dict[str, Any]:
    """Revalidate the complete target before every migration or DML operation."""

    payload = _docker_inspect(config, config.container_id)
    validate_container_identity(
        payload,
        container_name=config.container_name,
        container_id=config.container_id,
        resource_id=config.resource_id,
        image_id=config.image_id,
        host_port=config.host_port,
    )
    return payload


def _identity_query(connection: Connection) -> ConnectionIdentity:
    row = connection.execute(
        text(
            "SELECT current_database(), current_user, session_user, "
            "current_setting('server_version_num'), inet_server_port(), "
            "inet_server_addr(), current_schema(), "
            "current_setting('search_path'), pg_backend_pid(), "
            "(SELECT oid FROM pg_database WHERE datname = current_database()), "
            "(SELECT system_identifier::text FROM pg_control_system())"
        )
    ).one()
    return ConnectionIdentity(
        database_name=str(row[0]),
        current_user=str(row[1]),
        session_user=str(row[2]),
        server_version_num=int(row[3]),
        server_port=int(row[4]),
        server_address=str(row[5]),
        schema_name=str(row[6]),
        search_path=str(row[7]),
        backend_pid=int(row[8]),
        database_oid=int(row[9]),
        cluster_id=str(row[10]),
    )


def verify_connection_identity(connection: Connection, config: RuntimeConfig) -> ConnectionIdentity:
    """Verify identity on the exact Connection that will execute SQL."""

    identity = _identity_query(connection)
    mismatches = {
        "database": identity.database_name != config.database_name,
        "current_user": identity.current_user != config.database_user,
        "session_user": identity.session_user != config.database_user,
        "server_version": identity.server_version_num // 10_000 != 17,
        "server_port": identity.server_port != 5432,
        "server_address": not identity.server_address,
        "schema": identity.schema_name != "public",
        "search_path": identity.search_path != EXPECTED_SEARCH_PATH,
        "database_oid": identity.database_oid != config.database_oid,
        "cluster_id": identity.cluster_id != config.cluster_id,
    }
    failed_fields = [field for field, failed in mismatches.items() if failed]
    if failed_fields:
        raise RuntimeSecurityError(
            "PostgreSQL connection identity does not match the owned target: "
            + ", ".join(failed_fields)
        )
    return identity


def make_runtime_engine(config: RuntimeConfig) -> Engine:
    """Create a NullPool engine so every checkout can be verified directly."""

    verify_owned_container(config)
    engine = create_engine(
        config.url,
        poolclass=NullPool,
        connect_args={"connect_timeout": 5, "application_name": RUNTIME_SCOPE},
    )

    def guard(connection: Connection) -> None:
        """Reject every direct Engine.connect() that is not identity verified."""

        verify_owned_container(config)
        verify_connection_identity(connection, config)

    event.listen(engine, "engine_connect", guard)
    return engine


def verified_connection(engine: Engine, config: RuntimeConfig) -> Connection:
    """Open and verify one connection before returning it to the caller."""

    verify_owned_container(config)
    connection = engine.connect()
    try:
        verify_connection_identity(connection, config)
        connection.rollback()
    except BaseException:
        connection.close()
        raise
    return connection


def current_revision(connection: Connection) -> str | None:
    """Read the single Alembic revision without modifying the database."""

    if not inspect(connection).has_table("alembic_version"):
        return None
    versions = connection.execute(text("SELECT version_num FROM alembic_version")).scalars().all()
    if len(versions) != 1:
        raise RuntimeSecurityError("runtime Alembic revision state is ambiguous")
    return str(versions[0])


def verify_schema(connection: Connection) -> None:
    """Verify head, approved tables and ORM schema semantics."""

    if current_revision(connection) != EXPECTED_HEAD:
        raise RuntimeSecurityError("runtime database is not at the approved Alembic head")
    tables = set(
        connection.execute(
            text(
                "SELECT table_name FROM information_schema.tables "
                "WHERE table_schema = 'public' AND table_name <> 'alembic_version'"
            )
        ).scalars()
    )
    if tables != EXPECTED_TABLES:
        raise RuntimeSecurityError("runtime table set differs from the approved schema")
    differences = compare_schema_descriptions(
        normalized_schema_description(connection), normalized_orm_schema_description()
    )
    if differences:
        raise RuntimeSecurityError(
            "runtime schema differs from ORM metadata: " + "; ".join(differences[:5])
        )


def verify_empty_schema(connection: Connection, config: RuntimeConfig) -> None:
    """Reject any user state before the first migration DDL is attempted."""

    verify_owned_container(config)
    verify_connection_identity(connection, config)
    if current_revision(connection) is not None:
        raise RuntimeSecurityError("runtime database already has an Alembic revision")
    schemas = set(
        connection.execute(
            text(
                "SELECT nspname FROM pg_namespace "
                "WHERE nspname NOT IN ('pg_catalog','information_schema','pg_toast','public') "
                "AND nspname NOT LIKE 'pg_temp_%' AND nspname NOT LIKE 'pg_toast_temp_%'"
            )
        ).scalars()
    )
    if schemas:
        raise RuntimeSecurityError("runtime database has unexpected user schemas")
    objects = set(
        connection.execute(
            text(
                "SELECT c.relname || ':' || c.relkind::text "
                "FROM pg_class AS c JOIN pg_namespace AS n ON n.oid=c.relnamespace "
                "WHERE n.nspname='public' AND c.relkind IN ('r','p','v','m','S')"
            )
        ).scalars()
    )
    if objects:
        raise RuntimeSecurityError("runtime database has unexpected public schema objects")
    connection.rollback()


def alembic_config(connection: Connection) -> Config:
    """Inject the already verified Connection into Alembic."""

    config = Config(str(ROOT / "alembic.ini"))
    config.attributes["connection"] = connection
    return config


def initialize_runtime_schema(config: RuntimeConfig) -> None:
    """Upgrade the new owned database through the existing migration chain."""

    engine = make_runtime_engine(config)
    try:
        with verified_connection(engine, config) as connection:
            verify_empty_schema(connection, config)
            with connection.begin():
                command.upgrade(alembic_config(connection), "head")
        with verified_connection(engine, config) as connection:
            verify_schema(connection)
    finally:
        engine.dispose()


def cleanup_identity_payload(
    payload: Mapping[str, Any],
    *,
    config: RuntimeConfig,
    image_id: str,
    host_port: int,
) -> None:
    """Pure validation helper used by cleanup safety unit tests."""

    validate_container_identity(
        payload,
        container_name=config.container_name,
        container_id=config.container_id,
        resource_id=config.resource_id,
        image_id=image_id,
        host_port=host_port,
    )


@pytest.fixture(scope="session")
def repository_runtime_config() -> RuntimeConfig:
    """Load explicit runtime configuration; ordinary pytest skips cleanly."""

    if not os.environ.get(RUNTIME_DATABASE_ENV):
        pytest.skip(
            f"{RUNTIME_DATABASE_ENV} is not set; PostgreSQL Repository runtime is NOT_VERIFIED"
        )
    return _required_runtime_config()


@pytest.fixture(scope="session")
def repository_runtime_engine(repository_runtime_config: RuntimeConfig) -> Iterator[Engine]:
    """Provide a verified, isolated engine without creating or migrating resources."""

    engine = make_runtime_engine(repository_runtime_config)
    try:
        with verified_connection(engine, repository_runtime_config) as connection:
            verify_schema(connection)
        yield engine
    finally:
        engine.dispose()


@pytest.fixture
def repository_runtime_connection(
    repository_runtime_engine: Engine, repository_runtime_config: RuntimeConfig
) -> Iterator[Connection]:
    """Provide one identity-verified NullPool connection."""

    connection = verified_connection(repository_runtime_engine, repository_runtime_config)
    try:
        yield connection
    finally:
        connection.close()


def _worker() -> int:
    config = _required_runtime_config()
    engine = make_runtime_engine(config)
    try:
        with verified_connection(engine, config) as connection:
            record_id = os.sys.argv[2]
            value = connection.execute(
                text(
                    "SELECT account_id, currency, cash_balance "
                    "FROM paper_accounts WHERE account_id=:id"
                ),
                {"id": record_id},
            ).first()
            identity = verify_connection_identity(connection, config)
            print(
                json.dumps(
                    {
                        "backend_pid": identity.backend_pid,
                        "child_pid": os.getpid(),
                        "database": identity.database_name,
                        "record_id": record_id,
                        "exists": value is not None,
                        "account_id": None if value is None else str(value[0]),
                        "currency": None if value is None else str(value[1]),
                        "cash_balance": None if value is None else str(value[2]),
                    }
                )
            )
        return 0
    finally:
        engine.dispose()


def _initialize() -> int:
    initialize_runtime_schema(_required_runtime_config())
    return 0


if __name__ == "__main__":
    if os.sys.argv[1:] == ["--initialize"]:
        raise SystemExit(_initialize())
    if len(os.sys.argv) == 3 and os.sys.argv[1] == "--worker":
        raise SystemExit(_worker())
    raise SystemExit("use --initialize or --worker RECORD_ID")


__all__ = [
    "ConnectionIdentity",
    "EXPECTED_HEAD",
    "EXPECTED_TABLES",
    "RUNTIME_ALLOW_ENV",
    "RUNTIME_CLUSTER_ID_ENV",
    "RUNTIME_CONTAINER_ENV",
    "RUNTIME_CONTAINER_ID_ENV",
    "RUNTIME_CONTEXT_ENV",
    "RUNTIME_DATABASE_ENV",
    "RUNTIME_DATABASE_NAME_ENV",
    "RUNTIME_DATABASE_OID_ENV",
    "RUNTIME_DATABASE_USER_ENV",
    "RUNTIME_ENDPOINT_ENV",
    "RUNTIME_HOST_PORT_ENV",
    "RUNTIME_RESOURCE_ENV",
    "RUNTIME_IMAGE_ID_ENV",
    "RUNTIME_SCOPE",
    "RUNTIME_SCOPE_ENV",
    "RuntimeConfig",
    "REQUIRED_RUNTIME_TESTS",
    "RuntimeSecurityError",
    "cleanup_identity_payload",
    "current_revision",
    "initialize_runtime_schema",
    "make_runtime_engine",
    "validate_container_identity",
    "validate_docker_context",
    "validate_runtime_environment",
    "validate_runtime_url",
    "verified_connection",
    "verify_connection_identity",
    "verify_empty_schema",
    "verify_owned_container",
    "verify_schema",
]
