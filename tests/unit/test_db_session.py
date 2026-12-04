"""Unit tests for SQLAlchemy engine and session configuration."""

from collections.abc import Iterator

import pytest

from backend.app.db import session as db_session


def test_engine_configuration() -> None:
    """The engine uses the configured synchronous PostgreSQL connection pool."""

    assert db_session.engine.dialect.name == "postgresql"
    assert db_session.engine.dialect.driver == "psycopg"
    assert db_session.engine.pool._pre_ping is True
    assert db_session.engine.pool.size() == 5
    assert db_session.engine.pool._max_overflow == 10


def test_session_factory_configuration() -> None:
    """Sessions do not autoflush and retain loaded state after commit."""

    assert db_session.SessionLocal.kw["autoflush"] is False
    assert db_session.SessionLocal.kw["expire_on_commit"] is False


def test_get_db_closes_session(monkeypatch: pytest.MonkeyPatch) -> None:
    """The dependency closes its session when the consumer finishes."""

    class FakeSession:
        closed = False

        def close(self) -> None:
            self.closed = True

    session = FakeSession()
    monkeypatch.setattr(db_session, "SessionLocal", lambda: session)

    dependency: Iterator[FakeSession] = db_session.get_db()  # type: ignore[assignment]
    yielded_session = next(dependency)
    assert yielded_session is session
    assert session.closed is False

    with pytest.raises(StopIteration):
        next(dependency)
    assert session.closed is True
