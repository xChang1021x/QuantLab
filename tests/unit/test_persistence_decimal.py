"""Pure-Python tests for the P5 Decimal storage policy and field registry."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation, localcontext

import pytest
from sqlalchemy import Numeric

import backend.app.db.models  # noqa: F401  # register approved ORM metadata
from backend.app.db.base import Base
from backend.app.persistence.errors import PersistenceIntegrityError, PersistenceValidationError
from backend.app.persistence.validation import (
    BPS_POLICY,
    FINANCIAL_FIELD_POLICIES,
    FINANCIAL_FIELD_POLICY_REGISTRY,
    SignPolicy,
    get_financial_field_policy,
    validate_decimal,
    validate_decimal_readback,
    validate_financial_field,
)


def test_financial_policy_registry_covers_exactly_28_fields() -> None:
    """The immutable registry matches the approved 28-column scope."""

    assert len(FINANCIAL_FIELD_POLICY_REGISTRY) == 28
    assert len(FINANCIAL_FIELD_POLICIES) == 28
    assert sum(policy.nullable for policy in FINANCIAL_FIELD_POLICY_REGISTRY) == 4
    assert all(
        policy.precision == 38 and policy.scale == 10
        for policy in FINANCIAL_FIELD_POLICY_REGISTRY
    )


def test_registry_matches_static_orm_numeric_metadata() -> None:
    """The registry covers every current NUMERIC(38,10) ORM column exactly once."""

    orm_fields = {
        (table.name, column.name)
        for table in Base.metadata.tables.values()
        for column in table.columns
        if isinstance(column.type, Numeric)
        and column.type.precision == 38
        and column.type.scale == 10
    }
    registry_fields = {
        (policy.table_name, policy.field_name) for policy in FINANCIAL_FIELD_POLICY_REGISTRY
    }
    assert orm_fields == registry_fields


@pytest.mark.parametrize(
    ("value", "accepted"),
    [
        (Decimal("1"), True),
        (Decimal("1.0"), True),
        (Decimal("1.00000000000"), True),
        (Decimal("1.230000000000"), True),
        (Decimal("0.0000000001"), True),
        (Decimal("0.00000000001"), False),
        (Decimal("1.12345678901"), False),
        (Decimal("1E+27"), True),
        (Decimal("1E+28"), False),
        (Decimal("0E-100000"), True),
        (Decimal("-0.00"), True),
        (Decimal("9999999999999999999999999999.9999999999"), True),
        (Decimal("10000000000000000000000000000"), False),
    ],
)
def test_numeric_38_10_exact_representability(value: Decimal, accepted: bool) -> None:
    """Fixed-scale storage accepts exact values and rejects non-representable values."""

    policy = get_financial_field_policy("paper_accounts", "cash_balance")
    if accepted:
        assert validate_decimal(value, policy) == value
    else:
        with pytest.raises(PersistenceValidationError):
            validate_decimal(value, policy)


def test_bps_policy_boundaries_are_available_without_an_orm_column() -> None:
    """The frozen BPS typmod is tested independently from current ORM metadata."""

    assert BPS_POLICY.precision == 12
    assert BPS_POLICY.scale == 6
    assert BPS_POLICY.integer_digits == 6
    assert validate_decimal(Decimal("999999.999999"), BPS_POLICY) == Decimal("999999.999999")
    assert validate_decimal(Decimal("0.000001"), BPS_POLICY) == Decimal("0.000001")
    with pytest.raises(PersistenceValidationError):
        validate_decimal(Decimal("1000000"), BPS_POLICY)
    with pytest.raises(PersistenceValidationError):
        validate_decimal(Decimal("0.0000001"), BPS_POLICY)


def test_all_field_policies_accept_a_context_appropriate_sample() -> None:
    """Every registered field can be checked without applying transaction rules."""

    for policy in FINANCIAL_FIELD_POLICY_REGISTRY:
        value = (
            Decimal("-1.25")
            if policy.sign_policy is SignPolicy.CONTEXT_REQUIRED
            else Decimal("1.25")
        )
        assert validate_decimal(value, policy) == value


@pytest.mark.parametrize(
    "value",
    [
        Decimal("NaN"),
        Decimal("-NaN123"),
        Decimal("sNaN"),
        Decimal("-sNaN123"),
        Decimal("Infinity"),
        Decimal("-Infinity"),
    ],
)
def test_non_finite_values_are_rejected_before_comparison(value: Decimal) -> None:
    """NaN variants and infinities cannot reach sign or shape checks."""

    policy = get_financial_field_policy("paper_accounts", "cash_balance")
    with pytest.raises(PersistenceValidationError):
        validate_decimal(value, policy)


@pytest.mark.parametrize("value", [True, 1, 1.0, "1", b"1", object()])
def test_financial_boundary_rejects_implicit_numeric_coercion(value: object) -> None:
    """The validator does not convert arbitrary Python values to Decimal."""

    policy = get_financial_field_policy("paper_accounts", "cash_balance")
    with pytest.raises(PersistenceValidationError):
        validate_decimal(value, policy)  # type: ignore[arg-type]


def test_nullable_and_unknown_field_policies_are_explicit() -> None:
    """Only registered nullable fields accept None; unknown columns fail closed."""

    nullable = get_financial_field_policy("risk_decisions", "quantity")
    assert validate_decimal(None, nullable) is None
    non_nullable = get_financial_field_policy("paper_accounts", "cash_balance")
    with pytest.raises(PersistenceValidationError):
        validate_decimal(None, non_nullable)
    with pytest.raises(PersistenceValidationError, match="unknown financial field policy"):
        validate_financial_field("paper_accounts", "not_a_field", Decimal("1"))


def test_sign_policies_are_field_specific() -> None:
    """Positive, non-negative and context-required fields do not share one rule."""

    with pytest.raises(PersistenceValidationError):
        validate_financial_field("paper_fills", "quantity", Decimal("0"))
    with pytest.raises(PersistenceValidationError):
        validate_financial_field("paper_positions", "quantity", Decimal("-1"))
    assert validate_financial_field("paper_ledger_entries", "cash_delta", Decimal("-1")) == Decimal(
        "-1"
    )


def test_validation_is_independent_of_ambient_decimal_context() -> None:
    """Changing precision, rounding and traps does not change exact validation."""

    policy = get_financial_field_policy("paper_accounts", "cash_balance")
    value = Decimal("9999999999999999999999999999.9999999999")
    with localcontext() as context:
        context.prec = 6
        context.rounding = "ROUND_DOWN"
        context.traps[InvalidOperation] = True
        before = (context.prec, context.rounding, dict(context.traps))
        assert validate_decimal(value, policy) == value
        after = (context.prec, context.rounding, dict(context.traps))
    assert after == before


def test_extreme_exponents_fail_closed_without_expanding_huge_strings() -> None:
    """Extreme non-zero exponents are classified structurally."""

    policy = get_financial_field_policy("paper_accounts", "cash_balance")
    with pytest.raises(PersistenceValidationError):
        validate_decimal(Decimal("1E+1000000"), policy)
    with pytest.raises(PersistenceValidationError):
        validate_decimal(Decimal("1E-1000000"), policy)
    assert validate_decimal(Decimal("0E-1000000"), policy) == Decimal("0E-1000000")


def test_readback_wraps_invalid_values_and_compares_numeric_value() -> None:
    """Read-back errors are integrity failures and legal trailing zeros compare equal."""

    policy = get_financial_field_policy("paper_accounts", "cash_balance")
    assert validate_decimal_readback(
        Decimal("1.0000000000"), policy, expected_value=Decimal("1.0")
    ) == Decimal("1.0000000000")
    with pytest.raises(PersistenceIntegrityError):
        validate_decimal_readback(Decimal("1.0000000001"), policy, expected_value=Decimal("1.0"))
    with pytest.raises(PersistenceIntegrityError):
        validate_decimal_readback(Decimal("NaN"), policy)
