"""Injected SQLAlchemy transaction backend with one-shot ownership semantics."""

from __future__ import annotations

import weakref
from collections.abc import Callable, Mapping
from enum import StrEnum
from threading import RLock
from typing import Any

from sqlalchemy import Engine
from sqlalchemy.engine import Connection, Result
from sqlalchemy.orm import Session
from sqlalchemy.sql import Executable

from backend.app.persistence.errors import (
    CommitNotAppliedError,
    CommitUnknownError,
    ConcurrencyConflictError,
    InvalidLifecycleError,
    PersistenceDiagnostic,
    PersistenceError,
    PersistenceUnavailableError,
    TransactionFailureError,
)
from backend.app.persistence.errors.postgresql import adapt_postgresql_error
from backend.app.persistence.unit_of_work import TransactionBackend

SessionFactory = Callable[[], Session]

LOCK_TIMEOUT_MS = 2000
STATEMENT_TIMEOUT_MS = 10000

_SESSION_CLAIMS: dict[int, weakref.ReferenceType[Session]] = {}
_SESSION_CLAIM_LOCK = RLock()


class BackendState(StrEnum):
    """One-shot adapter state, independent from the enclosing UoW."""

    NEW = "NEW"
    ACTIVE = "ACTIVE"
    FAILED = "FAILED"
    COMMITTED = "COMMITTED"
    ROLLED_BACK = "ROLLED_BACK"
    UNKNOWN = "UNKNOWN"
    CLOSED = "CLOSED"


def _claim_session(session: Session) -> None:
    """Claim a Session without retaining it after garbage collection."""

    try:
        if session.in_transaction() or session.in_nested_transaction():
            raise ConcurrencyConflictError("cannot adopt an active SQLAlchemy Session")
        bind = session.get_bind()
    except PersistenceError:
        raise
    except Exception as exc:
        raise ConcurrencyConflictError("SQLAlchemy Session binding could not be verified") from exc
    if not isinstance(bind, Engine):
        raise ConcurrencyConflictError("SQLAlchemy Session must be bound to one explicit Engine")
    configured_bind = getattr(session, "bind", None)
    if configured_bind is not None and configured_bind is not bind:
        raise ConcurrencyConflictError("SQLAlchemy Session bind is not deterministic")
    if getattr(session, "binds", None):
        raise ConcurrencyConflictError("multi-bind SQLAlchemy Sessions are not supported")
    if bool(getattr(session, "autocommit", False)):
        raise ConcurrencyConflictError("autocommit SQLAlchemy Sessions are not supported")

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


def _release_session_reference(session_id: int, released: weakref.ReferenceType[Session]) -> None:
    with _SESSION_CLAIM_LOCK:
        if _SESSION_CLAIMS.get(session_id) is released:
            _SESSION_CLAIMS.pop(session_id, None)


class SQLAlchemyTransactionBackend(TransactionBackend):
    """Own one explicit SQLAlchemy Session and one root transaction."""

    def __init__(
        self,
        session: Session,
        *,
        lock_timeout_ms: int = LOCK_TIMEOUT_MS,
        statement_timeout_ms: int = STATEMENT_TIMEOUT_MS,
    ) -> None:
        if not isinstance(session, Session):
            raise TypeError("SQLAlchemyTransactionBackend requires a Session")
        if (lock_timeout_ms, statement_timeout_ms) != (
            LOCK_TIMEOUT_MS,
            STATEMENT_TIMEOUT_MS,
        ):
            raise ValueError(
                "production transaction settings are fixed; use a separate test backend"
            )
        _claim_session(session)
        self._session = session
        self._lock_timeout_ms = lock_timeout_ms
        self._statement_timeout_ms = statement_timeout_ms
        self._state = BackendState.NEW
        self._begin_attempted = False
        self._rollback_attempted = False
        self._commit_invoked = False
        self._root_transaction: Any | None = None
        self._connection: Connection | None = None

    @property
    def state(self) -> BackendState:
        """Return the adapter's one-shot state for diagnostics and tests."""

        return self._state

    @property
    def engine(self) -> Engine:
        """Return the already verified bound Engine without creating one."""

        bind = self._session.get_bind()
        if not isinstance(bind, Engine):
            raise InvalidLifecycleError("SQLAlchemy Session is not bound to an Engine")
        return bind

    def begin(self) -> None:
        if self._state is not BackendState.NEW or self._begin_attempted:
            raise InvalidLifecycleError("SQLAlchemy transaction begin is not available")
        self._begin_attempted = True
        try:
            self._session.begin()
            self._root_transaction = self._session.get_transaction()
            if self._root_transaction is None:
                raise TransactionFailureError("SQLAlchemy root transaction was not created")
            self._connection = self._session.connection()
            self._assert_actual_transaction("BEGIN")
            self._connection.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL READ COMMITTED")
            self._connection.exec_driver_sql(
                f"SET LOCAL lock_timeout = '{self._lock_timeout_ms}ms'"
            )
            self._connection.exec_driver_sql(
                f"SET LOCAL statement_timeout = '{self._statement_timeout_ms}ms'"
            )
            self._state = BackendState.ACTIVE
        except BaseException as exc:
            self._poison_from_exception(exc, commit_uncertain=False)
            if isinstance(exc, Exception):
                raise adapt_postgresql_error(exc, phase="CONFIGURE_TRANSACTION") from None
            raise

    def flush(self) -> None:
        self._require_active("FLUSH")
        try:
            self._session.flush()
        except BaseException as exc:
            self._poison_from_exception(exc, commit_uncertain=False)
            if isinstance(exc, Exception):
                raise adapt_postgresql_error(exc, phase="FLUSH") from None
            raise
        self._assert_actual_transaction("FLUSH")

    def commit(self) -> None:
        self._require_active("COMMIT")
        try:
            # Always perform the final flush. Earlier success is not evidence
            # that no ORM state changed afterward.
            self._session.flush()
        except BaseException as exc:
            self._poison_from_exception(exc, commit_uncertain=False)
            if isinstance(exc, Exception):
                adapted = adapt_postgresql_error(exc, phase="FLUSH")
                raise CommitNotAppliedError(
                    "final flush failed before COMMIT was issued",
                    evidence_confirmed=True,
                    diagnostic=adapted.diagnostic,
                ) from None
            raise
        self._assert_actual_transaction("COMMIT")
        self._commit_invoked = True
        try:
            self._session.commit()
        except BaseException as exc:
            self._poison_from_exception(exc, commit_uncertain=True)
            if isinstance(exc, Exception):
                raise adapt_postgresql_error(
                    exc,
                    phase="COMMIT",
                    commit_uncertain=True,
                ) from None
            raise
        self._state = BackendState.COMMITTED

    def rollback(self) -> None:
        if self._state is BackendState.CLOSED:
            raise InvalidLifecycleError("cannot rollback a closed SQLAlchemy backend")
        if self._state is BackendState.NEW:
            raise InvalidLifecycleError("cannot rollback before begin")
        if self._state is BackendState.COMMITTED:
            raise InvalidLifecycleError("cannot rollback a committed SQLAlchemy backend")
        if self._state is BackendState.ROLLED_BACK or self._rollback_attempted:
            raise InvalidLifecycleError("SQLAlchemy backend rollback was already attempted")
        self._rollback_attempted = True
        prior_unknown = self._state is BackendState.UNKNOWN
        try:
            self._session.rollback()
        except BaseException as exc:
            self._poison_from_exception(exc, commit_uncertain=prior_unknown)
            if isinstance(exc, Exception):
                raise adapt_postgresql_error(
                    exc,
                    phase="ROLLBACK",
                    commit_uncertain=prior_unknown,
                ) from None
            raise
        if not prior_unknown:
            self._state = BackendState.ROLLED_BACK

    def close(self) -> None:
        if self._state is BackendState.CLOSED:
            return
        try:
            self._session.close()
        except BaseException as exc:
            self._state = BackendState.CLOSED
            if isinstance(exc, Exception):
                raise adapt_postgresql_error(exc, phase="CLOSE") from None
            raise
        self._state = BackendState.CLOSED

    def _execute(
        self,
        statement: Executable,
        parameters: Mapping[str, Any] | None = None,
    ) -> Result[Any]:
        """Execute one internal statement; callers must consume and close Result."""

        self._require_active("EXECUTE")
        try:
            if parameters is None:
                return self._session.execute(statement)
            return self._session.execute(statement, parameters)
        except BaseException as exc:
            self._poison_from_exception(exc, commit_uncertain=False)
            if isinstance(exc, Exception):
                raise adapt_postgresql_error(exc, phase="EXECUTE") from None
            raise

    def _poison_from_exception(self, exc: BaseException, *, commit_uncertain: bool) -> None:
        del exc
        self._state = BackendState.UNKNOWN if commit_uncertain else BackendState.FAILED

    def _require_active(self, phase: str) -> None:
        if self._state is BackendState.CLOSED:
            raise InvalidLifecycleError("SQLAlchemy transaction backend is closed")
        if self._state is not BackendState.ACTIVE:
            raise InvalidLifecycleError(f"SQLAlchemy transaction is not active for {phase}")
        self._assert_actual_transaction(phase)

    def _assert_actual_transaction(self, phase: str) -> None:
        if self._root_transaction is None:
            raise InvalidLifecycleError("SQLAlchemy root transaction identity is absent")
        try:
            current = self._session.get_transaction()
            session_active = self._session.is_active
        except BaseException as exc:
            self._poison_from_exception(exc, commit_uncertain=self._commit_invoked)
            if isinstance(exc, Exception):
                raise adapt_postgresql_error(
                    exc, phase=phase, commit_uncertain=self._commit_invoked
                ) from None
            raise
        if current is not self._root_transaction or not session_active:
            uncertain = self._commit_invoked
            self._poison_from_exception(
                exc=InvalidLifecycleError("transaction identity changed"),
                commit_uncertain=uncertain,
            )
            if uncertain:
                raise CommitUnknownError(
                    "SQLAlchemy transaction identity changed after COMMIT began",
                    diagnostic=PersistenceDiagnostic(
                        transaction_phase=phase,
                        commit_uncertain=True,
                        original_exception_type="TransactionIdentityChanged",
                    ),
                )
            raise InvalidLifecycleError("SQLAlchemy transaction identity changed")
        if self._connection is not None and self._connection.invalidated:
            self._poison_from_exception(
                exc=PersistenceUnavailableError("SQLAlchemy connection was invalidated"),
                commit_uncertain=self._commit_invoked,
            )
            if self._commit_invoked:
                raise CommitUnknownError(
                    "SQLAlchemy connection invalidated during commit",
                    diagnostic=PersistenceDiagnostic(
                        transaction_phase=phase,
                        commit_uncertain=True,
                        original_exception_type="ConnectionInvalidated",
                    ),
                )
            raise PersistenceUnavailableError(
                "SQLAlchemy connection was invalidated",
                diagnostic=PersistenceDiagnostic(
                    transaction_phase=phase,
                    original_exception_type="ConnectionInvalidated",
                ),
            )


__all__ = [
    "BackendState",
    "LOCK_TIMEOUT_MS",
    "SQLAlchemyTransactionBackend",
    "STATEMENT_TIMEOUT_MS",
    "SessionFactory",
]
