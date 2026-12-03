"""PostgreSQL integration checks for the SQLAlchemy connection layer."""

import pytest

from backend.app.db.session import check_database_connection


@pytest.mark.integration
def test_database_connection_select_one() -> None:
    """Execute SELECT 1, or skip clearly when PostgreSQL is unavailable."""

    if not check_database_connection():
        pytest.skip("PostgreSQL is unavailable for the database integration test")
