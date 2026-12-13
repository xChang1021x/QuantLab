"""Explicit database-independent Unit of Work lifecycle.

The backend protocol is intentionally tiny so tests can use a fake transaction
implementation. SQLAlchemy and PostgreSQL adapters remain separate from the
domain contracts and are injected at the infrastructure boundary.
"""

import weakref
from dataclasses import dataclass, replace
from enum import StrEnum
from threading import RLock
from typing import Literal, Protocol

from backend.app.persistence.contracts.dtos import PersistenceIdentity
from backend.app.persistence.errors import (
    CommitNotAppliedError,
    CommitUnknownError,
    ConcurrencyConflictError,
    InvalidLifecycleError,
    PersistenceDiagnostic,
    PersistenceError,
    RepositoryClosedError,
    TransactionFailureError,
)


class ResourceLifecycle(StrEnum):
    """Local resource ownership state."""

    NEW = "NEW"
    ACTIVE = "ACTIVE"
    CLOSED = "CLOSED"


class TransactionOutcome(StrEnum):
    """Database transaction result, independent from resource cleanup."""

    NOT_STARTED = "NOT_STARTED"
    IN_PROGRESS = "IN_PROGRESS"
    COMMITTED = "COMMITTED"
    ROLLED_BACK = "ROLLED_BACK"
    FAILED = "FAILED"
    UNKNOWN = "UNKNOWN"


class CommitReceiptOutcome(StrEnum):
    """Safe classification returned by a commit attempt."""

    COMMITTED = "COMMITTED"
    DEFINITELY_NOT_COMMITTED = "DEFINITELY_NOT_COMMITTED"
    UNKNOWN = "UNKNOWN"


class TransactionBackend(Protocol):
    """Injected transaction port owned by exactly one Unit of Work."""

    def begin(self) -> None:
        """Begin the backend transaction."""

    def flush(self) -> None:
        """Flush staged work without claiming durable commit."""

    def commit(self) -> None:
        """Commit once, or raise a classifiable persistence error."""

    def rollback(self) -> None:
        """Attempt local transaction rollback."""

    def close(self) -> None:
        """Release backend resources."""


class TransactionBackendFactory(Protocol):
    """Factory contract for producing an exclusive backend per UoW."""

    def __call__(self) -> TransactionBackend:
        """Return a fresh, exclusively owned backend."""


@dataclass(frozen=True, slots=True)
class CommitReceipt:
    """Immutable evidence returned or retained after a commit attempt."""

    outcome: CommitReceiptOutcome
    phase: str
    reconciliation_required: bool
    correlation_identity: PersistenceIdentity | None = None
    diagnostic: PersistenceDiagnostic | None = None


@dataclass(frozen=True, slots=True)
class ErrorEvidence:
    """Sanitized primary failure evidence retained after propagation."""

    exception_type: str
    phase: str
    diagnostic: PersistenceDiagnostic | None


@dataclass(frozen=True, slots=True)
class CleanupDiagnostic:
    """Observable result of one local cleanup operation."""

    operation: str
    succeeded: bool
    exception_type: str | None
    diagnostic: PersistenceDiagnostic | None


# Weak references prevent the ownership registry from retaining every backend
# ever created. Entries remain while the backend is alive, including after its
# UoW closes, so a still-referenced terminal backend cannot be reused.
_CLAIMED_BACKENDS: dict[int, weakref.ReferenceType[TransactionBackend]] = {}
_CLAIM_LOCK = RLock()


def _claim_backend(backend: TransactionBackend) -> None:
    backend_id = id(backend)
    with _CLAIM_LOCK:
        existing = _CLAIMED_BACKENDS.get(backend_id)
        if existing is not None:
            if existing() is backend:
                raise ConcurrencyConflictError(
                    "transaction backend is already claimed by another Unit of Work"
                )
            _CLAIMED_BACKENDS.pop(backend_id, None)
        try:

            def on_collect(released: weakref.ReferenceType[TransactionBackend]) -> None:
                _release_backend_reference(backend_id, released)

            reference = weakref.ref(backend, on_collect)
        except TypeError as exc:
            raise ConcurrencyConflictError(
                "transaction backend must support weak references"
            ) from exc
        _CLAIMED_BACKENDS[backend_id] = reference


def _release_backend_reference(
    backend_id: int, released: weakref.ReferenceType[TransactionBackend]
) -> None:
    """Remove only the weak-reference entry that was actually collected."""

    with _CLAIM_LOCK:
        if _CLAIMED_BACKENDS.get(backend_id) is released:
            _CLAIMED_BACKENDS.pop(backend_id, None)


class UnitOfWork:
    """Own one injected transaction backend and expose explicit lifecycle rules."""

    def __init__(
        self,
        backend: TransactionBackend,
        *,
        correlation_identity: PersistenceIdentity | None = None,
    ) -> None:
        _claim_backend(backend)
        self._backend = backend
        self._resource = ResourceLifecycle.NEW
        self._outcome = TransactionOutcome.NOT_STARTED
        self._begin_attempted = False
        self._commit_started = False
        self._rollback_attempted = False
        self._commit_receipt: CommitReceipt | None = None
        self._correlation_identity = correlation_identity
        self._primary_error: ErrorEvidence | None = None
        self._cleanup_diagnostics: list[CleanupDiagnostic] = []
        self._resource_release_confirmed = False

    @property
    def resource_lifecycle(self) -> ResourceLifecycle:
        """Return the local resource lifecycle."""

        return self._resource

    @property
    def transaction_outcome(self) -> TransactionOutcome:
        """Return the database transaction outcome."""

        return self._outcome

    @property
    def commit_receipt(self) -> CommitReceipt | None:
        """Return commit evidence, including after resources are closed."""

        return self._commit_receipt

    @property
    def primary_error(self) -> ErrorEvidence | None:
        """Return sanitized primary failure evidence."""

        return self._primary_error

    @property
    def cleanup_diagnostics(self) -> tuple[CleanupDiagnostic, ...]:
        """Return all cleanup outcomes without exposing raw backend errors."""

        return tuple(self._cleanup_diagnostics)

    @property
    def resource_release_confirmed(self) -> bool:
        """Whether the backend confirmed successful local resource release."""

        return self._resource_release_confirmed

    @property
    def backend(self) -> TransactionBackend:
        """Return the owned backend for internal adapter/guard binding."""

        return self._backend

    def begin(self) -> None:
        """Begin the transaction exactly once."""

        if (
            self._resource is not ResourceLifecycle.NEW
            or self._outcome is not TransactionOutcome.NOT_STARTED
            or self._begin_attempted
        ):
            raise InvalidLifecycleError("begin may be attempted only once from NEW/NOT_STARTED")
        self._begin_attempted = True
        try:
            self._backend.begin()
        except BaseException as exc:
            diagnostic = self._diagnostic("BEGIN", exc)
            self._outcome = TransactionOutcome.FAILED
            self._record_primary(type(exc).__name__, "BEGIN", diagnostic)
            if isinstance(exc, Exception):
                if isinstance(exc, PersistenceError):
                    raise exc
                raise TransactionFailureError(
                    "transaction begin failed",
                    diagnostic=diagnostic,
                ) from None
            raise
        self._resource = ResourceLifecycle.ACTIVE
        self._outcome = TransactionOutcome.IN_PROGRESS

    def flush(self) -> None:
        """Flush staged work without turning it into a durable commit."""

        self._require_active_transaction()
        try:
            self._backend.flush()
        except CommitUnknownError as exc:
            self._make_unknown_commit(exc, phase="FLUSH")
            raise
        except BaseException as exc:
            diagnostic = self._diagnostic("FLUSH", exc)
            self._outcome = TransactionOutcome.FAILED
            self._record_primary(type(exc).__name__, "FLUSH", diagnostic)
            if isinstance(exc, Exception):
                if isinstance(exc, PersistenceError):
                    raise exc
                raise TransactionFailureError(
                    "transaction flush failed",
                    diagnostic=diagnostic,
                ) from None
            raise

    def commit(self) -> CommitReceipt:
        """Attempt one commit and preserve unknown outcomes fail-closed."""

        self._require_active_transaction()
        if self._commit_started:
            raise InvalidLifecycleError("commit may be attempted only once")
        self._commit_started = True

        try:
            self._backend.commit()
        except CommitNotAppliedError as exc:
            if not exc.evidence_confirmed:
                unknown = self._make_unknown_commit(exc)
                raise unknown from None
            diagnostic = self._diagnostic("COMMIT", exc)
            self._outcome = TransactionOutcome.FAILED
            receipt = CommitReceipt(
                outcome=CommitReceiptOutcome.DEFINITELY_NOT_COMMITTED,
                phase="COMMIT",
                reconciliation_required=False,
                correlation_identity=self._correlation_identity,
                diagnostic=diagnostic,
            )
            self._commit_receipt = receipt
            self._record_primary(type(exc).__name__, "COMMIT", diagnostic)
            raise
        except CommitUnknownError as exc:
            raise self._make_unknown_commit(exc) from None
        except Exception as exc:
            unknown = self._make_unknown_commit(exc)
            raise unknown from None
        except BaseException as exc:
            diagnostic = self._diagnostic("COMMIT", exc, commit_uncertain=True)
            self._outcome = TransactionOutcome.UNKNOWN
            self._commit_receipt = CommitReceipt(
                outcome=CommitReceiptOutcome.UNKNOWN,
                phase="COMMIT",
                reconciliation_required=True,
                correlation_identity=self._correlation_identity,
                diagnostic=diagnostic,
            )
            self._record_primary(type(exc).__name__, "COMMIT", diagnostic)
            raise

        self._outcome = TransactionOutcome.COMMITTED
        receipt = CommitReceipt(
            outcome=CommitReceiptOutcome.COMMITTED,
            phase="COMMIT",
            reconciliation_required=False,
            correlation_identity=self._correlation_identity,
        )
        self._commit_receipt = receipt
        return receipt

    def rollback(self) -> None:
        """Rollback active work; UNKNOWN remains UNKNOWN after cleanup."""

        if self._resource is ResourceLifecycle.CLOSED:
            raise InvalidLifecycleError("cannot rollback a closed Unit of Work")
        if self._resource is ResourceLifecycle.NEW:
            raise InvalidLifecycleError("cannot rollback before begin")
        if self._outcome is TransactionOutcome.COMMITTED:
            raise InvalidLifecycleError("cannot rollback a committed transaction")
        if self._outcome is TransactionOutcome.ROLLED_BACK:
            raise InvalidLifecycleError("transaction is already rolled back")

        prior_unknown = self._outcome is TransactionOutcome.UNKNOWN
        self._rollback_attempted = True
        try:
            self._backend.rollback()
        except CommitUnknownError as exc:
            diagnostic = self._diagnostic("ROLLBACK", exc, commit_uncertain=True)
            self._record_cleanup("ROLLBACK", exc, diagnostic)
            self._make_unknown_commit(exc, phase="ROLLBACK")
            raise
        except BaseException as exc:
            diagnostic = self._diagnostic(
                "ROLLBACK",
                exc,
                commit_uncertain=prior_unknown,
            )
            self._record_cleanup("ROLLBACK", exc, diagnostic)
            if isinstance(exc, Exception):
                error = TransactionFailureError(
                    "rollback cleanup failed" if prior_unknown else "transaction rollback failed",
                    diagnostic=diagnostic,
                )
                if not prior_unknown:
                    self._outcome = TransactionOutcome.FAILED
                    if self._primary_error is None:
                        self._record_primary(type(error).__name__, "ROLLBACK", diagnostic)
                raise error from None
            raise

        if not prior_unknown:
            self._outcome = TransactionOutcome.ROLLED_BACK

    def close(self) -> None:
        """Release resources without erasing a transaction outcome."""

        if self._resource is ResourceLifecycle.CLOSED:
            return

        rollback_error: BaseException | None = None
        if (
            self._resource is ResourceLifecycle.ACTIVE
            and not self._rollback_attempted
            and self._outcome
            not in {
                TransactionOutcome.COMMITTED,
                TransactionOutcome.UNKNOWN,
                TransactionOutcome.ROLLED_BACK,
            }
        ):
            try:
                self.rollback()
            except BaseException as exc:
                rollback_error = exc

        try:
            self._backend.close()
        except BaseException as exc:
            diagnostic = self._diagnostic(
                "CLOSE",
                exc,
                commit_uncertain=self._outcome is TransactionOutcome.UNKNOWN,
            )
            self._record_cleanup("CLOSE", exc, diagnostic)
            if isinstance(exc, CommitUnknownError) or diagnostic.commit_uncertain:
                self._make_unknown_commit(exc, phase="CLOSE")
            self._resource = ResourceLifecycle.CLOSED
            self._resource_release_confirmed = False
            if rollback_error is not None:
                raise rollback_error from None
            if not isinstance(exc, Exception):
                raise
            if self._primary_error is not None:
                return
            if isinstance(exc, Exception):
                raise TransactionFailureError(
                    "transaction resource cleanup failed",
                    diagnostic=diagnostic,
                ) from None
            raise

        self._record_cleanup("CLOSE", None, None)
        self._resource = ResourceLifecycle.CLOSED
        self._resource_release_confirmed = True
        if rollback_error is not None:
            if self._primary_error is None:
                raise rollback_error

    def assert_repository_usable(self) -> None:
        """Guard a Repository operation against an ended or inactive UoW."""

        if self._resource is ResourceLifecycle.CLOSED:
            raise RepositoryClosedError("Repository is bound to a closed Unit of Work")
        if (
            self._resource is not ResourceLifecycle.ACTIVE
            or self._outcome is not TransactionOutcome.IN_PROGRESS
        ):
            raise InvalidLifecycleError("Repository requires an active, uncommitted Unit of Work")

    def assert_backend_owned(self, backend: TransactionBackend) -> None:
        """Require a repository/backend pair to belong to this UoW."""

        self.assert_repository_usable()
        if self._backend is not backend:
            raise ConcurrencyConflictError("backend is owned by another Unit of Work")

    def record_operation_failure(self, exc: BaseException, *, phase: str = "EXECUTE") -> None:
        """Poison the UoW after a database operation fails outside ``flush``."""

        if self._resource is ResourceLifecycle.CLOSED:
            raise RepositoryClosedError("Unit of Work is closed")
        if self._outcome in {
            TransactionOutcome.COMMITTED,
            TransactionOutcome.ROLLED_BACK,
            TransactionOutcome.UNKNOWN,
        }:
            return
        if (
            self._resource is not ResourceLifecycle.ACTIVE
            or self._outcome is not TransactionOutcome.IN_PROGRESS
        ):
            raise InvalidLifecycleError("operation failure requires an active transaction")
        diagnostic = self._diagnostic(phase, exc)
        if isinstance(exc, CommitUnknownError) or (
            diagnostic is not None and diagnostic.commit_uncertain
        ):
            self._outcome = TransactionOutcome.UNKNOWN
            self._commit_receipt = CommitReceipt(
                outcome=CommitReceiptOutcome.UNKNOWN,
                phase=phase,
                reconciliation_required=True,
                correlation_identity=self._correlation_identity,
                diagnostic=replace(diagnostic, commit_uncertain=True, rollback_confirmed=False),
            )
        else:
            self._outcome = TransactionOutcome.FAILED
        self._record_primary(type(exc).__name__, phase, diagnostic)

    def __enter__(self) -> "UnitOfWork":
        """Begin on context entry; never commit implicitly on exit."""

        try:
            self.begin()
        except BaseException:
            try:
                self.close()
            except BaseException:
                pass
            raise
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: object | None,
    ) -> Literal[False]:
        """Rollback uncommitted work and always release local resources."""

        cleanup_error: BaseException | None = None
        try:
            if (
                self._resource is ResourceLifecycle.ACTIVE
                and not self._rollback_attempted
                and self._outcome
                in {
                TransactionOutcome.IN_PROGRESS,
                TransactionOutcome.FAILED,
                }
            ):
                self.rollback()
        except BaseException as error:
            cleanup_error = error
        finally:
            try:
                self.close()
            except BaseException as error:
                if cleanup_error is None:
                    cleanup_error = error

        if cleanup_error is not None:
            if not isinstance(cleanup_error, Exception):
                raise cleanup_error from exc_value
            if exc_value is None:
                raise cleanup_error
        return False

    def _make_unknown_commit(
        self, exc: BaseException, *, phase: str = "COMMIT"
    ) -> CommitUnknownError:
        diagnostic = self._diagnostic(phase, exc, commit_uncertain=True)
        self._outcome = TransactionOutcome.UNKNOWN
        self._commit_receipt = CommitReceipt(
            outcome=CommitReceiptOutcome.UNKNOWN,
            phase="COMMIT",
            reconciliation_required=True,
            correlation_identity=self._correlation_identity,
            diagnostic=diagnostic,
        )
        error = CommitUnknownError(
            "commit result is unknown and requires reconciliation",
            diagnostic=diagnostic,
        )
        self._record_primary(type(exc).__name__, phase, diagnostic)
        return error

    def _record_primary(
        self,
        exception_type: str,
        phase: str,
        diagnostic: PersistenceDiagnostic | None,
    ) -> None:
        if self._primary_error is None:
            self._primary_error = ErrorEvidence(exception_type, phase, diagnostic)

    def _record_cleanup(
        self,
        operation: str,
        exc: BaseException | None,
        diagnostic: PersistenceDiagnostic | None,
    ) -> None:
        self._cleanup_diagnostics.append(
            CleanupDiagnostic(
                operation=operation,
                succeeded=exc is None,
                exception_type=None if exc is None else type(exc).__name__,
                diagnostic=diagnostic,
            )
        )

    def _diagnostic(
        self,
        phase: str,
        exc: BaseException,
        *,
        commit_uncertain: bool = False,
    ) -> PersistenceDiagnostic:
        supplied = exc.diagnostic if isinstance(exc, PersistenceError) else None
        if supplied is None:
            return PersistenceDiagnostic(
                transaction_phase=phase,
                commit_uncertain=commit_uncertain,
                original_exception_type=type(exc).__name__,
            )
        diagnostic = replace(
            supplied,
            transaction_phase=supplied.transaction_phase or phase,
            original_exception_type=(supplied.original_exception_type or type(exc).__name__),
        )
        if commit_uncertain:
            diagnostic = replace(
                diagnostic,
                commit_uncertain=True,
                rollback_confirmed=False,
            )
        return diagnostic

    def _require_active_transaction(self) -> None:
        if self._resource is ResourceLifecycle.CLOSED:
            raise RepositoryClosedError("Unit of Work is closed")
        if (
            self._resource is not ResourceLifecycle.ACTIVE
            or self._outcome is not TransactionOutcome.IN_PROGRESS
        ):
            raise InvalidLifecycleError("operation requires an active transaction")
