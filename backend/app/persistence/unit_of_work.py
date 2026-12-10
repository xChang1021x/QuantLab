"""Explicit database-independent Unit of Work lifecycle.

The backend protocol is intentionally tiny so tests can use a fake transaction
implementation. SQLAlchemy and PostgreSQL adapters are future work.
"""

from dataclasses import dataclass
from enum import StrEnum
from typing import Literal, Protocol

from backend.app.persistence.contracts.dtos import PersistenceIdentity
from backend.app.persistence.errors import (
    CommitNotAppliedError,
    CommitUnknownError,
    InvalidLifecycleError,
    PersistenceDiagnostic,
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


@dataclass(frozen=True, slots=True)
class CommitReceipt:
    """Immutable evidence returned or retained after a commit attempt."""

    outcome: CommitReceiptOutcome
    phase: str
    reconciliation_required: bool
    correlation_identity: PersistenceIdentity | None = None
    diagnostic: PersistenceDiagnostic | None = None


class UnitOfWork:
    """Own one injected transaction backend and expose explicit lifecycle rules."""

    def __init__(
        self,
        backend: TransactionBackend,
        *,
        correlation_identity: PersistenceIdentity | None = None,
    ) -> None:
        self._backend = backend
        self._resource = ResourceLifecycle.NEW
        self._outcome = TransactionOutcome.NOT_STARTED
        self._commit_started = False
        self._rollback_attempted = False
        self._commit_receipt: CommitReceipt | None = None
        self._correlation_identity = correlation_identity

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

    def begin(self) -> None:
        """Begin the transaction exactly once."""

        self._require_resource(ResourceLifecycle.NEW)
        try:
            self._backend.begin()
        except Exception as exc:
            self._outcome = TransactionOutcome.FAILED
            raise TransactionFailureError(
                "transaction begin failed",
                diagnostic=self._diagnostic("BEGIN", exc),
            ) from None
        self._resource = ResourceLifecycle.ACTIVE
        self._outcome = TransactionOutcome.IN_PROGRESS

    def flush(self) -> None:
        """Flush staged work without turning it into a durable commit."""

        self._require_active_transaction()
        try:
            self._backend.flush()
        except Exception as exc:
            self._outcome = TransactionOutcome.FAILED
            raise TransactionFailureError(
                "transaction flush failed",
                diagnostic=self._diagnostic("FLUSH", exc),
            ) from None

    def commit(self) -> CommitReceipt:
        """Attempt one commit and preserve unknown outcomes fail-closed."""

        self._require_active_transaction()
        if self._commit_started:
            raise InvalidLifecycleError("commit may be attempted only once")
        self._commit_started = True

        try:
            self._backend.commit()
        except CommitNotAppliedError as exc:
            self._outcome = TransactionOutcome.FAILED
            receipt = CommitReceipt(
                outcome=CommitReceiptOutcome.DEFINITELY_NOT_COMMITTED,
                phase="COMMIT",
                reconciliation_required=False,
                correlation_identity=self._correlation_identity,
                diagnostic=exc.diagnostic,
            )
            self._commit_receipt = receipt
            raise
        except CommitUnknownError as exc:
            self._outcome = TransactionOutcome.UNKNOWN
            receipt = CommitReceipt(
                outcome=CommitReceiptOutcome.UNKNOWN,
                phase="COMMIT",
                reconciliation_required=True,
                correlation_identity=self._correlation_identity,
                diagnostic=exc.diagnostic,
            )
            self._commit_receipt = receipt
            raise
        except Exception as exc:
            self._outcome = TransactionOutcome.UNKNOWN
            diagnostic = self._diagnostic("COMMIT", exc, commit_uncertain=True)
            receipt = CommitReceipt(
                outcome=CommitReceiptOutcome.UNKNOWN,
                phase="COMMIT",
                reconciliation_required=True,
                correlation_identity=self._correlation_identity,
                diagnostic=diagnostic,
            )
            self._commit_receipt = receipt
            raise CommitUnknownError(
                "commit result is unknown and requires reconciliation",
                diagnostic=diagnostic,
            ) from None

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
        except Exception as exc:
            if prior_unknown:
                raise TransactionFailureError(
                    "rollback cleanup failed; commit remains unknown",
                    diagnostic=self._diagnostic(
                        "ROLLBACK",
                        exc,
                        rollback_confirmed=False,
                        commit_uncertain=True,
                    ),
                ) from None
            self._outcome = TransactionOutcome.FAILED
            raise TransactionFailureError(
                "transaction rollback failed",
                diagnostic=self._diagnostic("ROLLBACK", exc),
            ) from None

        if not prior_unknown:
            self._outcome = TransactionOutcome.ROLLED_BACK

    def close(self) -> None:
        """Release resources without erasing a transaction outcome."""

        if self._resource is ResourceLifecycle.CLOSED:
            return
        rollback_error: TransactionFailureError | None = None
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
            except TransactionFailureError as exc:
                rollback_error = exc
        try:
            self._backend.close()
        except Exception as exc:
            self._resource = ResourceLifecycle.CLOSED
            cleanup_error = TransactionFailureError(
                "transaction resource cleanup failed",
                diagnostic=self._diagnostic(
                    "CLOSE",
                    exc,
                    commit_uncertain=self._outcome is TransactionOutcome.UNKNOWN,
                ),
            )
            if rollback_error is not None:
                raise rollback_error from None
            raise cleanup_error from None

        self._resource = ResourceLifecycle.CLOSED
        if rollback_error is not None:
            raise rollback_error

    def assert_repository_usable(self) -> None:
        """Guard a Repository operation against an ended or inactive UoW."""

        if self._resource is ResourceLifecycle.CLOSED:
            raise RepositoryClosedError("Repository is bound to a closed Unit of Work")
        if (
            self._resource is not ResourceLifecycle.ACTIVE
            or self._outcome is not TransactionOutcome.IN_PROGRESS
        ):
            raise InvalidLifecycleError(
                "Repository requires an active, uncommitted Unit of Work"
            )

    def __enter__(self) -> "UnitOfWork":
        """Begin on context entry; never commit implicitly on exit."""

        try:
            self.begin()
        except Exception:
            try:
                self.close()
            except Exception:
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

        cleanup_error: Exception | None = None
        try:
            if (
                self._resource is ResourceLifecycle.ACTIVE
                and self._outcome
                in {TransactionOutcome.IN_PROGRESS, TransactionOutcome.FAILED}
            ):
                self.rollback()
        except Exception as error:
            cleanup_error = error
        finally:
            try:
                self.close()
            except Exception as error:
                if cleanup_error is None:
                    cleanup_error = error

        if cleanup_error is not None and exc_value is None:
            raise cleanup_error
        return False

    def _require_resource(self, expected: ResourceLifecycle) -> None:
        if self._resource is not expected:
            raise InvalidLifecycleError(
                f"operation requires resource state {expected.value}"
            )

    def _require_active_transaction(self) -> None:
        if self._resource is ResourceLifecycle.CLOSED:
            raise RepositoryClosedError("Unit of Work is closed")
        if (
            self._resource is not ResourceLifecycle.ACTIVE
            or self._outcome is not TransactionOutcome.IN_PROGRESS
        ):
            raise InvalidLifecycleError(
                "operation requires an active transaction"
            )

    def _diagnostic(
        self,
        phase: str,
        exc: Exception,
        *,
        rollback_confirmed: bool = False,
        commit_uncertain: bool = False,
    ) -> PersistenceDiagnostic:
        return PersistenceDiagnostic(
            transaction_phase=phase,
            rollback_confirmed=rollback_confirmed,
            commit_uncertain=commit_uncertain,
            original_exception_type=type(exc).__name__,
        )
