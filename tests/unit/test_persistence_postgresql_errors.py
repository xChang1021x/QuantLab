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
    error = SimpleNamespace(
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
        original_exception_type="SimpleNamespace",
    )


def test_unknown_sqlstate_is_safe_transaction_failure() -> None:
    adapted = adapt_postgresql_error(SimpleNamespace(sqlstate=None), phase="EXECUTE")
    assert type(adapted) is TransactionFailureError
    assert adapted.diagnostic is not None
    assert adapted.diagnostic.sqlstate is None


def test_commit_uncertainty_overrides_sqlstate_classification() -> None:
    adapted = adapt_postgresql_error(
        SimpleNamespace(sqlstate="23505"),
        phase="COMMIT",
        commit_uncertain=True,
    )
    assert type(adapted) is CommitUnknownError
    assert adapted.diagnostic is not None
    assert adapted.diagnostic.commit_uncertain is True


def test_diagnostics_do_not_include_exception_text_or_sensitive_inputs() -> None:
    error = SimpleNamespace(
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
