"""Offline tests for mapper and exact Decimal binding primitives."""

from datetime import UTC, datetime, timedelta, timezone
from decimal import Decimal

import pytest

from backend.app.persistence.errors import PersistenceValidationError
from backend.app.persistence.mappers import (
    normalize_utc_datetime,
    prepare_financial_bind,
    prepare_numeric_bind,
    validate_text_identity,
    validate_utc_datetime,
)
from backend.app.persistence.validation import BPS_POLICY, FINANCIAL_NUMERIC_POLICY


@pytest.mark.parametrize(
    "value",
    [
        Decimal("1"),
        Decimal("1.00000000000"),
        Decimal("1.230000000000"),
        Decimal("0E-100000"),
        Decimal("0E+100000"),
        Decimal("-0.00"),
        Decimal("9999999999999999999999999999.9999999999"),
    ],
)
def test_exact_bind_is_decimal_bounded_and_value_preserving(value: Decimal) -> None:
    original = value
    bound = prepare_financial_bind("paper_accounts", "cash_balance", value)
    assert type(bound) is Decimal
    assert bound == original
    assert value is original


def test_exact_bind_supports_independent_bps_policy_without_schema_column() -> None:
    bound = prepare_numeric_bind(Decimal("10.1234560000"), BPS_POLICY)
    assert bound == Decimal("10.123456")
    assert FINANCIAL_NUMERIC_POLICY.precision == 38


@pytest.mark.parametrize(
    "value",
    [Decimal("NaN"), Decimal("Infinity"), Decimal("0.00000000001"), Decimal("1E+28")],
)
def test_exact_bind_rejects_invalid_values_without_rounding(value: Decimal) -> None:
    with pytest.raises(PersistenceValidationError):
        prepare_financial_bind("paper_accounts", "cash_balance", value)


def test_exact_bind_rejects_wrong_types_and_unknown_fields() -> None:
    with pytest.raises(PersistenceValidationError):
        prepare_financial_bind("paper_accounts", "cash_balance", 1)  # type: ignore[arg-type]
    with pytest.raises(PersistenceValidationError):
        prepare_financial_bind("unknown", "value", Decimal("1"))


def test_text_identity_does_not_strip_or_normalize() -> None:
    assert validate_text_identity("order-1") == "order-1"
    with pytest.raises(PersistenceValidationError):
        validate_text_identity(" order-1")


def test_utc_mapping_requires_aware_time_and_preserves_exact_instant() -> None:
    value = datetime(2026, 1, 1, 12, 0, tzinfo=timezone(timedelta(hours=2)))
    assert validate_utc_datetime(value) is value
    assert normalize_utc_datetime(value) == datetime(2026, 1, 1, 10, 0, tzinfo=UTC)
    with pytest.raises(PersistenceValidationError):
        validate_utc_datetime(datetime(2026, 1, 1, 12, 0))
