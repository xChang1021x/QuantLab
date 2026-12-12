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
from pathlib import Path
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Connection, Engine, create_engine, inspect, text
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
RUNTIME_ALLOW_ENV = "QUANTLAB_P5_ALLOW_REPOSITORY_RUNTIME_TESTS"
EXPECTED_HEAD = "0011_numeric_finite_checks"
DATABASE_PREFIX = "quantlab_p5_repository_test_"
DISALLOWED_QUERY_KEYS = frozenset(
    {"database", "dbname", "host", "hostaddr", "port", "service", "user"}
)
EXPECTED_TABLES = frozenset(
    table for revision, tables in MIGRATION_TABLES.items() if revision != "0010" for table in tables
)


class RuntimeSecurityError(RuntimeError):
    """Raised when a runtime target cannot be proven to be owned and safe."""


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


@dataclass(frozen=True, slots=True)
class ConnectionIdentity:
    """Database identity observed on the exact Connection under test."""

    database_name: str
    current_user: str
    session_user: str
    server_version_num: int
    server_port: int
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
    if url.host not in {"127.0.0.1", "localhost"}:
        raise RuntimeSecurityError("runtime database host must be loopback")
    if url.port != expected_host_port:
        raise RuntimeSecurityError("runtime URL port does not match the owned mapping")
    if url.database != expected_database or not expected_database.startswith(DATABASE_PREFIX):
        raise RuntimeSecurityError("runtime URL database is not the owned database")
    if url.username != expected_user:
        raise RuntimeSecurityError("runtime URL user does not match the owned user")
    if set(url.query).intersection(DISALLOWED_QUERY_KEYS):
        raise RuntimeSecurityError("runtime URL contains target-redirection query options")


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
    }
    missing = sorted(key for key in required if not environment.get(key))
    if missing:
        raise RuntimeSecurityError(f"runtime configuration is incomplete: {', '.join(missing)}")
    if environment[RUNTIME_SCOPE_ENV] != RUNTIME_SCOPE:
        raise RuntimeSecurityError("runtime scope does not match this work package")
    if environment.get(RUNTIME_ALLOW_ENV) != "1":
        raise RuntimeSecurityError(f"{RUNTIME_ALLOW_ENV}=1 is required for runtime tests")
    for key in ("PGHOST", "PGHOSTADDR", "PGPORT", "PGDATABASE", "PGUSER", "PGSERVICE"):
        if environment.get(key):
            raise RuntimeSecurityError(f"unapproved libpq override is present: {key}")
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

    if context_name != "desktop-linux":
        raise RuntimeSecurityError("runtime fixture requires the local desktop-linux context")
    endpoint = context_payload.get("Endpoints", {}).get("docker", {}).get("Host")
    if endpoint != "npipe:////./pipe/dockerDesktopLinuxEngine":
        raise RuntimeSecurityError("Docker endpoint is not the local Docker Desktop named pipe")


def validate_container_identity(
    payload: Mapping[str, Any],
    *,
    container_name: str,
    container_id: str,
    resource_id: str,
    image_id: str,
    host_port: int,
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
    ports = payload.get("NetworkSettings", {}).get("Ports", {}).get("5432/tcp") or []
    bindings = {(item.get("HostIp"), int(item.get("HostPort", "0"))) for item in ports}
    if ("127.0.0.1", host_port) not in bindings:
        raise RuntimeSecurityError("PostgreSQL mapping is not the owned loopback mapping")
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
    )


def _docker_inspect(container: str) -> dict[str, Any]:
    result = subprocess.run(
        ["docker", "inspect", "--format", "{{json .}}", container],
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

    payload = _docker_inspect(config.container_id)
    image_result = subprocess.run(
        ["docker", "image", "inspect", "postgres:17", "--format", "{{.Id}}"],
        check=False,
        capture_output=True,
        text=True,
        timeout=10,
    )
    if image_result.returncode != 0:
        raise RuntimeSecurityError("postgres:17 image identity could not be verified")
    validate_container_identity(
        payload,
        container_name=config.container_name,
        container_id=config.container_id,
        resource_id=config.resource_id,
        image_id=image_result.stdout.strip(),
        host_port=config.host_port,
    )
    return payload


def _identity_query(connection: Connection) -> ConnectionIdentity:
    row = connection.execute(
        text(
            "SELECT current_database(), current_user, session_user, "
            "current_setting('server_version_num'), inet_server_port(), "
            "current_schema(), current_setting('search_path'), pg_backend_pid(), "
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
        schema_name=str(row[5]),
        search_path=str(row[6]),
        backend_pid=int(row[7]),
        database_oid=int(row[8]),
        cluster_id=str(row[9]),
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
        "schema": identity.schema_name != "public",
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
    return create_engine(
        config.url,
        poolclass=NullPool,
        connect_args={"connect_timeout": 5, "application_name": RUNTIME_SCOPE},
    )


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
            if current_revision(connection) is not None:
                raise RuntimeSecurityError("runtime database was not empty before migration")
        verify_owned_container(config)
        with engine.begin() as connection:
            verify_connection_identity(connection, config)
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
            value = connection.execute(text("SELECT pg_backend_pid(), current_database()")).one()
            print(json.dumps({"backend_pid": int(value[0]), "database": str(value[1])}))
        return 0
    finally:
        engine.dispose()


def _initialize() -> int:
    initialize_runtime_schema(_required_runtime_config())
    return 0


if __name__ == "__main__":
    if len(os.sys.argv) != 2 or os.sys.argv[1] not in {"--initialize", "--worker"}:
        raise SystemExit("use --initialize or --worker")
    raise SystemExit(_initialize() if os.sys.argv[1] == "--initialize" else _worker())


__all__ = [
    "ConnectionIdentity",
    "EXPECTED_HEAD",
    "EXPECTED_TABLES",
    "RUNTIME_ALLOW_ENV",
    "RUNTIME_CLUSTER_ID_ENV",
    "RUNTIME_CONTAINER_ENV",
    "RUNTIME_CONTAINER_ID_ENV",
    "RUNTIME_DATABASE_ENV",
    "RUNTIME_DATABASE_NAME_ENV",
    "RUNTIME_DATABASE_OID_ENV",
    "RUNTIME_DATABASE_USER_ENV",
    "RUNTIME_HOST_PORT_ENV",
    "RUNTIME_RESOURCE_ENV",
    "RUNTIME_SCOPE",
    "RUNTIME_SCOPE_ENV",
    "RuntimeConfig",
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
    "verify_owned_container",
    "verify_schema",
]
