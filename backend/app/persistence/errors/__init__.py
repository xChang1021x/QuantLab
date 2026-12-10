"""Typed persistence errors with sanitized, structured diagnostics."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class PersistenceDiagnostic:
    """Safe diagnostic context retained by a persistence error."""

    transaction_phase: str
    sqlstate: str | None = None
    constraint_name: str | None = None
    table_name: str | None = None
    schema_name: str | None = None
    business_identity: tuple[tuple[str, str], ...] = ()
    rollback_confirmed: bool = False
    commit_uncertain: bool = False
    original_exception_type: str | None = None


class PersistenceError(Exception):
    """Base class for errors crossing the persistence boundary."""

    def __init__(
        self,
        message: str,
        *,
        diagnostic: PersistenceDiagnostic | None = None,
    ) -> None:
        super().__init__(message)
        self.diagnostic = diagnostic


class IdentityConflictError(PersistenceError):
    """An existing identity has different immutable content."""


class ConstraintViolationError(PersistenceError):
    """A persistence constraint rejected the operation."""


class ConcurrencyConflictError(PersistenceError):
    """A lock, version, or expected-state check failed."""


class TransactionFailureError(PersistenceError):
    """A transaction operation failed with a classified outcome."""


class CommitNotAppliedError(TransactionFailureError):
    """The caller has reliable evidence that commit was not applied."""


class CommitUnknownError(PersistenceError):
    """Commit result cannot be determined and requires reconciliation."""


class PersistenceUnavailableError(PersistenceError):
    """The persistence backend is unavailable."""


class InvalidLifecycleError(PersistenceError):
    """A Unit of Work operation is invalid for its current state."""


class RepositoryClosedError(InvalidLifecycleError):
    """A Repository handle was used after its Unit of Work ended."""


class NotFoundError(PersistenceError):
    """The requested persistence record does not exist."""


__all__ = [
    "CommitNotAppliedError",
    "CommitUnknownError",
    "ConcurrencyConflictError",
    "ConstraintViolationError",
    "IdentityConflictError",
    "InvalidLifecycleError",
    "NotFoundError",
    "PersistenceDiagnostic",
    "PersistenceError",
    "PersistenceUnavailableError",
    "RepositoryClosedError",
    "TransactionFailureError",
]
