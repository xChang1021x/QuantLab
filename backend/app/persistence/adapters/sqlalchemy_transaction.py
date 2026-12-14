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


def _claim_session(session: Session) -> Engine:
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
    if getattr(session, "binds", None) or getattr(session, "_Session__binds", None):
        raise ConcurrencyConflictError("multi-bind SQLAlchemy Sessions are not supported")
    if bool(getattr(session, "autocommit", False)):
        raise ConcurrencyConflictError("autocommit SQLAlchemy Sessions are not supported")
    configured_isolation = bind.get_execution_options().get("isolation_level")
    dialect_isolation = getattr(bind.dialect, "_on_connect_isolation_level", None)
    if any(
        isinstance(value, str) and value.upper() == "AUTOCOMMIT"
        for value in (configured_isolation, dialect_isolation)
    ):
        raise ConcurrencyConflictError("AUTOCOMMIT Engines are not supported")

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
    return bind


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
        self._engine = _claim_session(session)
        self._session = session
        self._lock_timeout_ms = lock_timeout_ms
        self._statement_timeout_ms = statement_timeout_ms
        self._state = BackendState.NEW
        self._begin_attempted = False
        self._rollback_attempted = False
        self._commit_invoked = False
        self._root_transaction: Any | None = None
        self._root_connection_transaction: Any | None = None
        self._connection: Connection | None = None
        self._ownership_lost = False

    @property
    def state(self) -> BackendState:
        """Return the adapter's one-shot state for diagnostics and tests."""

        return self._state

    @property
    def engine(self) -> Engine:
        """Return the already verified bound Engine without creating one."""

        return self._engine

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
            self._root_connection_transaction = self._connection.get_transaction()
            if self._root_connection_transaction is None:
                raise TransactionFailureError("SQLAlchemy connection transaction was not created")
            self._assert_supported_connection()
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
        if self._ownership_lost:
            raise CommitUnknownError(
                "cannot rollback after SQLAlchemy transaction ownership was lost",
                diagnostic=PersistenceDiagnostic(
                    transaction_phase="ROLLBACK",
                    commit_uncertain=True,
                    original_exception_type="TransactionOwnershipLost",
                ),
            )
        if self._state is BackendState.ACTIVE:
            self._assert_actual_transaction("ROLLBACK")
        elif self._state is BackendState.FAILED and self._root_transaction is not None:
            # A failed ORM flush can deactivate the root in place. External
            # commit/rollback instead removes or replaces the Session root.
            if self._session.get_transaction() is not self._root_transaction:
                self._raise_transaction_ownership_loss("ROLLBACK")
            if self._connection is not None:
                current = self._connection.get_transaction()
                if current is not self._root_connection_transaction and (
                    current is not None or self._session.is_active
                ):
                    self._raise_transaction_ownership_loss("ROLLBACK")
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
            if self._session.get_bind() is not self._engine:
                self._raise_transaction_ownership_loss(phase)
            current = self._session.get_transaction()
            session_active = self._session.is_active
            connection_transaction = (
                None if self._connection is None else self._connection.get_transaction()
            )
        except BaseException as exc:
            if isinstance(exc, CommitUnknownError):
                raise
            self._poison_from_exception(exc, commit_uncertain=self._commit_invoked)
            if isinstance(exc, Exception):
                raise CommitUnknownError(
                    "SQLAlchemy transaction ownership could not be verified",
                    diagnostic=PersistenceDiagnostic(
                        transaction_phase=phase,
                        commit_uncertain=True,
                        original_exception_type=type(exc).__name__,
                    ),
                ) from None
            raise
        if (
            current is not self._root_transaction
            or connection_transaction is not self._root_connection_transaction
            or not session_active
        ):
            self._raise_transaction_ownership_loss(phase)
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

    def _check_reference_session(self) -> None:
        """Accept only the audited single-engine, non-routing Session contract."""
        self._require_active("REFERENCE")
        session = self._session
        if (
            getattr(session.get_bind, "__func__", None) is not Session.get_bind
            or getattr(session.execute, "__func__", None) is not Session.execute
            or getattr(session, "_Session__binds", None)
            or session.bind is not self._engine
            or session.in_nested_transaction()
            or self._connection is None
            or self._connection.engine is not self._engine
            or self._connection.in_nested_transaction()
            or any(
                getattr(self._connection.dispatch, name)
                for name in (
                    "begin",
                    "commit",
                    "rollback",
                    "before_execute",
                    "before_cursor_execute",
                )
            )
            or session.new
            or session.dirty
            or session.deleted
            or any(
                getattr(session.dispatch, name)
                for name in (
                    "do_orm_execute",
                    "before_commit",
                    "after_commit",
                    "after_begin",
                    "before_flush",
                    "after_flush",
                    "after_transaction_create",
                    "after_transaction_end",
                    "after_rollback",
                )
            )
        ):
            raise ConcurrencyConflictError("unsupported reference Session configuration")

    def _assert_supported_connection(self) -> None:
        if self._connection is None:
            raise TransactionFailureError("SQLAlchemy connection is not available")
        isolation_level = self._connection.get_isolation_level()
        if isolation_level.upper() == "AUTOCOMMIT" or (
            isinstance(self._connection, Connection)
            and getattr(self._connection.connection.driver_connection, "autocommit", False)
        ):
            raise ConcurrencyConflictError("AUTOCOMMIT connections are not supported")

    def _raise_transaction_ownership_loss(self, phase: str) -> None:
        self._ownership_lost = True
        self._poison_from_exception(
            exc=InvalidLifecycleError("SQLAlchemy transaction identity changed"),
            commit_uncertain=True,
        )
        raise CommitUnknownError(
            "SQLAlchemy transaction ownership was lost; outcome is unknown",
            diagnostic=PersistenceDiagnostic(
                transaction_phase=phase,
                commit_uncertain=True,
                rollback_confirmed=False,
                original_exception_type="TransactionOwnershipLost",
            ),
        )


__all__ = [
    "BackendState",
    "LOCK_TIMEOUT_MS",
    "SQLAlchemyTransactionBackend",
    "STATEMENT_TIMEOUT_MS",
    "SessionFactory",
]
