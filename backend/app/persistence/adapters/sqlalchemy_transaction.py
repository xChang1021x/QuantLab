"""Injected SQLAlchemy transaction backend.

This adapter owns one explicitly supplied ``Session``. It never reads project
configuration, creates an Engine, or falls back to the application SessionLocal.
"""

from __future__ import annotations

import weakref
from collections.abc import Callable, Mapping
from threading import RLock
from typing import Any

from sqlalchemy import Engine
from sqlalchemy.engine import Result
from sqlalchemy.orm import Session
from sqlalchemy.sql import Executable

from backend.app.persistence.errors import (
    CommitNotAppliedError,
    ConcurrencyConflictError,
    InvalidLifecycleError,
)
from backend.app.persistence.errors.postgresql import adapt_postgresql_error
from backend.app.persistence.unit_of_work import TransactionBackend

SessionFactory = Callable[[], Session]

_SESSION_CLAIMS: dict[int, weakref.ReferenceType[Session]] = {}
_SESSION_CLAIM_LOCK = RLock()


def _claim_session(session: Session) -> None:
    """Claim a Session without retaining it after garbage collection."""

    if session.in_transaction() or session.in_nested_transaction():
        raise ConcurrencyConflictError("cannot adopt an active SQLAlchemy Session")
    session_id = id(session)
    with _SESSION_CLAIM_LOCK:
        existing = _SESSION_CLAIMS.get(session_id)
        if existing is not None:
            if existing() is session:
                raise ConcurrencyConflictError("SQLAlchemy Session is already owned")
            _SESSION_CLAIMS.pop(session_id, None)
        try:
            def on_collect(released: weakref.ReferenceType[Session]) -> None:
                _release_session_reference(session_id, released)

            reference = weakref.ref(session, on_collect)
        except TypeError as exc:
            raise ConcurrencyConflictError(
                "SQLAlchemy Session must support weak references"
            ) from exc
        _SESSION_CLAIMS[session_id] = reference


def _release_session_reference(
    session_id: int, released: weakref.ReferenceType[Session]
) -> None:
    with _SESSION_CLAIM_LOCK:
        if _SESSION_CLAIMS.get(session_id) is released:
            _SESSION_CLAIMS.pop(session_id, None)


class SQLAlchemyTransactionBackend(TransactionBackend):
    """One-shot transaction backend around one injected SQLAlchemy Session."""

    def __init__(
        self,
        session: Session,
        *,
        lock_timeout_ms: int = 2000,
        statement_timeout_ms: int = 10000,
    ) -> None:
        if not isinstance(session, Session):
            raise TypeError("SQLAlchemyTransactionBackend requires a Session")
        if lock_timeout_ms <= 0 or statement_timeout_ms <= 0:
            raise ValueError("transaction timeout values must be positive")
        _claim_session(session)
        self._session = session
        self._lock_timeout_ms = lock_timeout_ms
        self._statement_timeout_ms = statement_timeout_ms
        self._begun = False
        self._flushed = False
        self._closed = False
        self._poisoned = False

    @property
    def session(self) -> Session:
        """Return the owned Session for adapter-internal use only."""

        if self._closed:
            raise InvalidLifecycleError("SQLAlchemy transaction backend is closed")
        return self._session

    @property
    def engine(self) -> Engine:
        """Return the bound Engine without creating or selecting one."""

        bind = self._session.get_bind()
        if not isinstance(bind, Engine):
            raise InvalidLifecycleError("SQLAlchemy Session is not bound to an Engine")
        return bind

    def begin(self) -> None:
        if self._closed or self._begun:
            raise InvalidLifecycleError("SQLAlchemy transaction begin is not available")
        try:
            self._session.begin()
            connection = self._session.connection()
            connection.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL READ COMMITTED")
            connection.exec_driver_sql(
                f"SET LOCAL lock_timeout = '{self._lock_timeout_ms}ms'"
            )
            connection.exec_driver_sql(
                f"SET LOCAL statement_timeout = '{self._statement_timeout_ms}ms'"
            )
            self._begun = True
        except BaseException as exc:
            self._poisoned = True
            raise adapt_postgresql_error(exc, phase="CONFIGURE_TRANSACTION") from None

    def flush(self) -> None:
        self._require_active()
        try:
            self._session.flush()
            self._flushed = True
        except BaseException as exc:
            self._poisoned = True
            raise adapt_postgresql_error(exc, phase="FLUSH") from None

    def commit(self) -> None:
        self._require_active()
        if self._poisoned:
            raise InvalidLifecycleError("poisoned SQLAlchemy transaction cannot commit")
        if not self._flushed:
            try:
                self._session.flush()
                self._flushed = True
            except BaseException as exc:
                self._poisoned = True
                adapted = adapt_postgresql_error(exc, phase="FLUSH")
                raise CommitNotAppliedError(
                    "flush failed before COMMIT was issued",
                    evidence_confirmed=True,
                    diagnostic=adapted.diagnostic,
                ) from None
        try:
            self._session.commit()
        except BaseException as exc:
            self._poisoned = True
            raise adapt_postgresql_error(
                exc,
                phase="COMMIT",
                commit_uncertain=True,
            ) from None

    def rollback(self) -> None:
        if self._closed:
            raise InvalidLifecycleError("cannot rollback a closed SQLAlchemy backend")
        try:
            self._session.rollback()
        except BaseException as exc:
            self._poisoned = True
            raise adapt_postgresql_error(exc, phase="ROLLBACK") from None

    def close(self) -> None:
        if self._closed:
            return
        try:
            self._session.close()
        except BaseException as exc:
            self._closed = True
            raise adapt_postgresql_error(exc, phase="CLOSE") from None
        self._closed = True

    def execute(
        self,
        statement: Executable,
        parameters: Mapping[str, Any] | None = None,
    ) -> Result[Any]:
        """Execute a repository-owned statement and poison on database failure."""

        self._require_active()
        try:
            if parameters is None:
                return self._session.execute(statement)
            return self._session.execute(statement, parameters)
        except BaseException as exc:
            self._poisoned = True
            raise adapt_postgresql_error(exc, phase="EXECUTE") from None

    def _require_active(self) -> None:
        if self._closed or not self._begun:
            raise InvalidLifecycleError("SQLAlchemy transaction is not active")
        if self._poisoned:
            raise InvalidLifecycleError("SQLAlchemy transaction is poisoned")


__all__ = ["SQLAlchemyTransactionBackend", "SessionFactory"]
