"""Fixtures for PostgreSQL-backed integration tests."""

from collections.abc import Iterator

import pytest
from sqlalchemy.orm import Session

from backend.app.db.session import SessionLocal, check_database_connection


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
