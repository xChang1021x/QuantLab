"""Offline SQLSTATE and structured persistence error contracts."""

import pytest

from backend.app.persistence.errors import (
    ConcurrencyConflictError,
    ConstraintViolationError,
    PersistenceDiagnostic,
    PersistenceIntegrityError,
    PersistenceUnavailableError,
    PersistenceValidationError,
    TransactionFailureError,
    VersionConflictError,
    build_sqlstate_error,
    error_type_for_sqlstate,
)


@pytest.mark.parametrize(
    ("sqlstate", "error_type"),
    [
        ("23502", ConstraintViolationError),
        ("23503", ConstraintViolationError),
        ("23505", ConstraintViolationError),
        ("23514", ConstraintViolationError),
        ("22001", PersistenceValidationError),
        ("22003", PersistenceValidationError),
        ("40P01", ConcurrencyConflictError),
        ("40001", ConcurrencyConflictError),
        ("55P03", ConcurrencyConflictError),
        ("57014", PersistenceUnavailableError),
    ],
)
def test_sqlstate_classification_is_database_driver_independent(
    sqlstate: str, error_type: type[Exception]
) -> None:
    diagnostic = PersistenceDiagnostic(
        transaction_phase="FLUSH",
        sqlstate=sqlstate,
        constraint_name="safe_constraint",
        table_name="safe_table",
        business_identity=(("account_id", "account-1"),),
    )

    assert error_type_for_sqlstate(sqlstate) is error_type
    error = build_sqlstate_error(
        sqlstate,
        "sanitized persistence failure",
        diagnostic=diagnostic,
    )
    assert type(error) is error_type
    assert error.diagnostic == diagnostic


def test_unknown_sqlstate_falls_back_to_transaction_failure() -> None:
    assert error_type_for_sqlstate("99999") is TransactionFailureError


def test_version_conflict_and_integrity_errors_remain_distinct_types() -> None:
    assert issubclass(VersionConflictError, ConcurrencyConflictError)
    assert not issubclass(PersistenceIntegrityError, PersistenceValidationError)
