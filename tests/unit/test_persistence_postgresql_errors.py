"""Offline tests for structured PostgreSQL error translation."""

from types import SimpleNamespace

import pytest

from backend.app.persistence.errors import (
    CommitUnknownError,
    ConcurrencyConflictError,
    ConstraintViolationError,
    PersistenceDiagnostic,
    PersistenceUnavailableError,
    PersistenceValidationError,
    TransactionFailureError,
)
from backend.app.persistence.errors.postgresql import adapt_postgresql_error


class StructuredFailure(Exception):
    """Exception-shaped structured DBAPI test double."""

    def __init__(self, *, sqlstate: str | None, diag: object | None = None) -> None:
        super().__init__("sensitive SQL parameter password=secret")
        self.sqlstate = sqlstate
        self.diag = diag


@pytest.mark.parametrize(
    ("sqlstate", "expected"),
    [
        ("23505", ConstraintViolationError),
        ("22003", PersistenceValidationError),
        ("55P03", ConcurrencyConflictError),
        ("57014", PersistenceUnavailableError),
    ],
)
def test_structured_sqlstate_and_diag_are_preserved(
    sqlstate: str, expected: type[Exception]
) -> None:
    error = StructuredFailure(
        sqlstate=sqlstate,
        diag=SimpleNamespace(
            constraint_name="safe_constraint",
            table_name="safe_table",
            schema_name="public",
        ),
    )
    adapted = adapt_postgresql_error(
        error,
        phase="FLUSH",
        business_identity=(
            ("account_id", "account-1"),
            ("unsafe", "must-not-leak"),
        ),
    )
    assert type(adapted) is expected
    assert adapted.diagnostic == PersistenceDiagnostic(
        transaction_phase="FLUSH",
        sqlstate=sqlstate,
        constraint_name="safe_constraint",
        table_name="safe_table",
        schema_name="public",
        business_identity=(("account_id", "account-1"),),
        original_exception_type="StructuredFailure",
    )


def test_unknown_sqlstate_is_safe_transaction_failure() -> None:
    adapted = adapt_postgresql_error(StructuredFailure(sqlstate=None), phase="EXECUTE")
    assert type(adapted) is TransactionFailureError
    assert adapted.diagnostic is not None
    assert adapted.diagnostic.sqlstate is None


def test_commit_uncertainty_overrides_sqlstate_classification() -> None:
    adapted = adapt_postgresql_error(
        StructuredFailure(sqlstate="23505"),
        phase="COMMIT",
        commit_uncertain=True,
    )
    assert type(adapted) is CommitUnknownError
    assert adapted.diagnostic is not None
    assert adapted.diagnostic.commit_uncertain is True


def test_diagnostics_do_not_include_exception_text_or_sensitive_inputs() -> None:
    error = StructuredFailure(
        sqlstate="23505",
        diag=SimpleNamespace(
            constraint_name="safe",
            table_name="safe",
            schema_name="public",
        ),
    )
    adapted = adapt_postgresql_error(
        error,
        phase="EXECUTE",
        business_identity=(("order_id", "order-1"),),
    )
    assert "password" not in repr(adapted.diagnostic).lower()
    assert "database_url" not in repr(adapted.diagnostic).lower()


@pytest.mark.parametrize("sqlstate", ["abcde", "1234", "12-45", "2350!"])
def test_invalid_sqlstate_is_not_fabricated(sqlstate: str) -> None:
    adapted = adapt_postgresql_error(StructuredFailure(sqlstate=sqlstate), phase="EXECUTE")
    assert adapted.diagnostic is not None
    assert adapted.diagnostic.sqlstate is None


def test_commit_uncertainty_overrides_existing_persistence_error() -> None:
    existing = ConstraintViolationError(
        "not safe to expose",
        diagnostic=PersistenceDiagnostic(
            transaction_phase="EXECUTE",
            sqlstate="23505",
            rollback_confirmed=True,
        ),
    )
    adapted = adapt_postgresql_error(
        existing,
        phase="COMMIT",
        commit_uncertain=True,
        rollback_confirmed=True,
    )
    assert type(adapted) is CommitUnknownError
    assert adapted.diagnostic is not None
    assert adapted.diagnostic.commit_uncertain is True
    assert adapted.diagnostic.rollback_confirmed is False
    assert adapted.diagnostic.sqlstate == "23505"


@pytest.mark.parametrize("interruption", [KeyboardInterrupt, SystemExit])
def test_control_flow_is_not_converted_by_error_adapter(
    interruption: type[BaseException],
) -> None:
    with pytest.raises(interruption):
        adapt_postgresql_error(interruption("stop"), phase="EXECUTE")
