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


class PersistenceValidationError(PersistenceError):
    """A value cannot satisfy the persistence contract."""


class PersistenceIntegrityError(PersistenceError):
    """Read-back or immutable-fact integrity verification failed."""


class UnsupportedSerializationType(PersistenceError):
    """A value type is outside the approved canonical serialization contract."""


class UnsupportedSerializationVersion(PersistenceError):
    """A serializer or identity version is not supported by this runtime."""


class IdentityVersionConflict(PersistenceError):
    """A persistence identity was requested under incompatible versions."""


class CanonicalSerializationFailure(PersistenceError):
    """A supported value cannot be represented by the canonical serializer."""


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

    def __init__(
        self,
        message: str,
        *,
        evidence_confirmed: bool = False,
        diagnostic: PersistenceDiagnostic | None = None,
    ) -> None:
        super().__init__(message, diagnostic=diagnostic)
        self.evidence_confirmed = evidence_confirmed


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


class VersionConflictError(ConcurrencyConflictError):
    """An expected durable version or state predicate was stale."""


class ReconciliationRequiredError(PersistenceError):
    """The original durable outcome must be reconciled before proceeding."""


SQLSTATE_ERROR_TYPES: dict[str, type[PersistenceError]] = {
    "23502": ConstraintViolationError,
    "23503": ConstraintViolationError,
    "23505": ConstraintViolationError,
    "23514": ConstraintViolationError,
    "22001": PersistenceValidationError,
    "22003": PersistenceValidationError,
    "40P01": ConcurrencyConflictError,
    "40001": ConcurrencyConflictError,
    "55P03": ConcurrencyConflictError,
    "57014": PersistenceUnavailableError,
}


def error_type_for_sqlstate(sqlstate: str) -> type[PersistenceError]:
    """Return a deterministic offline SQLSTATE classification."""

    return SQLSTATE_ERROR_TYPES.get(sqlstate, TransactionFailureError)


def build_sqlstate_error(
    sqlstate: str,
    message: str,
    *,
    diagnostic: PersistenceDiagnostic | None = None,
) -> PersistenceError:
    """Build a typed error without importing a database driver."""

    error_type = error_type_for_sqlstate(sqlstate)
    return error_type(message, diagnostic=diagnostic)


__all__ = [
    "CommitNotAppliedError",
    "CommitUnknownError",
    "ConcurrencyConflictError",
    "CanonicalSerializationFailure",
    "ConstraintViolationError",
    "build_sqlstate_error",
    "error_type_for_sqlstate",
    "IdentityConflictError",
    "IdentityVersionConflict",
    "InvalidLifecycleError",
    "NotFoundError",
    "PersistenceDiagnostic",
    "PersistenceError",
    "PersistenceIntegrityError",
    "PersistenceUnavailableError",
    "PersistenceValidationError",
    "UnsupportedSerializationType",
    "UnsupportedSerializationVersion",
    "ReconciliationRequiredError",
    "RepositoryClosedError",
    "SQLSTATE_ERROR_TYPES",
    "TransactionFailureError",
    "VersionConflictError",
]
