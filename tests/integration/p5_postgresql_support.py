"""Opt-in, identity-guarded PostgreSQL support for P5 migration tests."""

from __future__ import annotations

import os
import subprocess
from collections.abc import Iterator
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
TEST_SCOPE_ENV = "QUANTLAB_P5_TEST_SCOPE"
TEST_CONTAINER_ENV = "QUANTLAB_P5_TEST_CONTAINER_NAME"
ALLOW_DESTRUCTIVE_ENV = "QUANTLAB_P5_ALLOW_DESTRUCTIVE_MIGRATION_TESTS"
EXPECTED_SCOPE = "p5-05-04-02"
DATABASE_PREFIX = "quantlab_p5_migration_test_"
MUST_TABLES = frozenset(
    table
    for revision, tables in MIGRATION_TABLES.items()
    if revision != "0010"
    for table in tables
)


def _required_url() -> URL:
    raw_url = os.environ.get(TEST_DATABASE_ENV)
    if not raw_url:
        pytest.skip(f"{TEST_DATABASE_ENV} is not set; PostgreSQL integration is NOT_VERIFIED")
    return make_url(raw_url)


def _verify_docker_resource() -> None:
    container_name = os.environ.get(TEST_CONTAINER_ENV)
    if not container_name:
        pytest.fail(
            f"{TEST_CONTAINER_ENV} is required to prove ownership of the destructive test target"
        )

    try:
        result = subprocess.run(
            [
                "docker",
                "inspect",
                "--format",
                "{{index .Config.Labels \"quantlab.test_scope\"}}|{{.State.Running}}",
                container_name,
            ],
            check=False,
            capture_output=True,
            text=True,
            timeout=5,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        pytest.fail(f"Docker resource ownership could not be verified: {type(exc).__name__}")

    if result.returncode != 0:
        pytest.fail("The declared P5 test container could not be inspected")
    scope, running = result.stdout.strip().split("|", maxsplit=1)
    if scope != EXPECTED_SCOPE or running != "true":
        pytest.fail("The declared PostgreSQL container is not the owned running P5 test resource")


def _verify_scope(url: URL) -> None:
    if os.environ.get(TEST_SCOPE_ENV) != EXPECTED_SCOPE:
        pytest.fail(f"{TEST_SCOPE_ENV} must equal {EXPECTED_SCOPE!r}")
    if url.host not in {"127.0.0.1", "localhost"}:
        pytest.fail("P5 integration tests require a loopback database host")
    if not url.database or not url.database.startswith(DATABASE_PREFIX):
        pytest.fail("P5 integration tests require a dedicated database name")
    if url.database == "quantlab":
        pytest.fail("The default QuantLab database is not an allowed P5 test target")
    _verify_docker_resource()


def _verify_identity(connection: Connection, *, require_empty: bool = False) -> None:
    row = connection.execute(
        text(
            "SELECT current_database(), current_user, version(), "
            "inet_server_addr()::text, inet_server_port()"
        )
    ).one()
    database_name, _user, server_version, _server_address, _server_port = row
    if not str(database_name).startswith(DATABASE_PREFIX):
        raise AssertionError("connected database is outside the dedicated P5 test namespace")
    if not str(server_version).startswith("PostgreSQL 17"):
        raise AssertionError(f"expected PostgreSQL 17, got {server_version!s}")

    if require_empty:
        business_tables = set(
            connection.execute(
                text(
                    "SELECT table_name FROM information_schema.tables "
                    "WHERE table_schema = 'public' AND table_name <> 'alembic_version'"
                )
            ).scalars()
        )
        if business_tables:
            raise AssertionError(f"test database is not empty: {sorted(business_tables)!r}")


def _engine_from_environment() -> Engine:
    url = _required_url()
    _verify_scope(url)
    engine = create_engine(
        url,
        pool_pre_ping=True,
        connect_args={"connect_timeout": 5, "application_name": "quantlab-p5-05-04-02"},
    )
    try:
        with engine.connect() as connection:
            _verify_identity(connection)
    except SQLAlchemyError:
        engine.dispose()
        raise
    return engine


@pytest.fixture(scope="session")
def p5_test_engine() -> Iterator[Engine]:
    """Provide only the explicitly declared, owned PostgreSQL test database."""

    engine = _engine_from_environment()
    try:
        yield engine
    finally:
        engine.dispose()


@pytest.fixture(scope="session")
def p5_migration_engine(p5_test_engine: Engine) -> Iterator[Engine]:
    """Provide a fresh database and clean it back to baseline after the suite."""

    if os.environ.get(ALLOW_DESTRUCTIVE_ENV) != "1":
        pytest.skip(
            f"{ALLOW_DESTRUCTIVE_ENV}=1 is required for upgrade/downgrade integration tests"
        )
    with p5_test_engine.connect() as connection:
        _verify_identity(connection, require_empty=True)
    try:
        yield p5_test_engine
    finally:
        with p5_test_engine.connect() as connection:
            _verify_identity(connection)
            current = current_revision(connection)
        if current and current != "0001_baseline":
            run_migration(p5_test_engine, "0001_baseline")
        with p5_test_engine.connect() as connection:
            _verify_identity(connection)
            _verify_no_business_tables(connection)


@pytest.fixture
def p5_connection(p5_test_engine: Engine) -> Iterator[Connection]:
    """Provide an isolated transaction for one constraint test."""

    with p5_test_engine.connect() as connection:
        transaction = connection.begin()
        try:
            yield connection
        finally:
            transaction.rollback()


def alembic_config(connection: Connection) -> Config:
    """Build an Alembic config using an already verified SQLAlchemy connection."""

    config = Config(str(ROOT / "alembic.ini"))
    config.attributes["connection"] = connection
    return config


def run_migration(engine: Engine, revision: str) -> None:
    """Run one online Alembic command against the verified test engine."""

    with engine.connect() as connection:
        _verify_identity(connection)
        command.upgrade(alembic_config(connection), revision)


def current_revision(connection: Connection) -> str | None:
    """Return the single Alembic version recorded by the test database."""

    if not inspect(connection).has_table("alembic_version"):
        return None
    return connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one_or_none()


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


def _verify_no_business_tables(connection: Connection) -> None:
    unexpected = public_tables(connection)
    if unexpected:
        raise AssertionError(f"business tables remain after downgrade: {sorted(unexpected)!r}")


def assert_integrity_failure(
    connection: Connection,
    statement: str,
    parameters: dict[str, Any],
    constraint_name: str,
    sqlstate: str = "23514",
) -> None:
    """Assert one PostgreSQL constraint failure without poisoning the outer transaction."""

    with pytest.raises(SQLAlchemyError) as caught:
        with connection.begin_nested():
            connection.execute(text(statement), parameters)
    original = caught.value.orig
    assert getattr(original, "sqlstate", None) == sqlstate
    assert getattr(getattr(original, "diag", None), "constraint_name", None) == constraint_name
