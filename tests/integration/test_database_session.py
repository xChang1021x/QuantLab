"""Integration tests for the SQLAlchemy database session harness."""

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

pytestmark = pytest.mark.integration


def test_database_session_executes_select_one(database_session: Session) -> None:
    """The integration fixture provides a usable request-style session."""

    result = database_session.execute(text("SELECT 1"))

    assert result.scalar_one() == 1
