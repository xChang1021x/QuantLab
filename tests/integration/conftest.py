"""Fixtures for PostgreSQL-backed integration tests."""

from collections.abc import Iterator

import pytest
from sqlalchemy.orm import Session

from backend.app.db.session import SessionLocal, check_database_connection
from tests.integration.p5_postgresql_support import (
    direct_upgrade_database,  # noqa: F401
    empty_migration_database,  # noqa: F401
    isolated_constraint_connection,  # noqa: F401
    migrated_head_database,  # noqa: F401
    p5_connection,  # noqa: F401
    verified_test_engine,  # noqa: F401
)
from tests.integration.p5_repository_postgresql_support import (
    repository_runtime_config,  # noqa: F401
    repository_runtime_connection,  # noqa: F401
    repository_runtime_engine,  # noqa: F401
)


@pytest.fixture
def database_session() -> Iterator[Session]:
    """Yield a database session, or skip when PostgreSQL is unavailable."""

    if not check_database_connection():
        pytest.skip("PostgreSQL is unavailable for database integration tests")

    session = SessionLocal()
    try:
        yield session
    finally:
        session.rollback()
        session.close()
