"""Exact, bounded Decimal representations for DBAPI binding."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import cast

from backend.app.persistence.errors import PersistenceValidationError
from backend.app.persistence.validation import (
    FinancialFieldPolicy,
    NumericStoragePolicy,
    get_financial_field_policy,
    validate_decimal,
)


@dataclass(frozen=True, slots=True)
class ExactBindRepresentation:
    """Original and driver-safe values, without changing domain evidence."""

    original: Decimal | None
    bind_value: Decimal | None


def _bounded_decimal(value: Decimal) -> Decimal:
    """Remove redundant coefficient zeros without context or string expansion."""

    sign, digits, exponent = value.as_tuple()
    if not any(digits):
        return Decimal((sign, (0,), 0))
    mutable_digits = list(digits)
    adjusted_exponent = cast(int, exponent)
    while mutable_digits and mutable_digits[-1] == 0:
        mutable_digits.pop()
        adjusted_exponent += 1
    return Decimal((sign, tuple(mutable_digits), adjusted_exponent))


def prepare_numeric_bind(
    value: Decimal | None,
    policy: FinancialFieldPolicy | NumericStoragePolicy,
) -> Decimal | None:
    """Validate and return an exact, DBAPI-safe Decimal representation."""

    validated = validate_decimal(value, policy)
    if validated is None:
        return None
    bind_value = _bounded_decimal(validated)
    try:
        validate_decimal(bind_value, policy)
    except PersistenceValidationError:
        raise
    if bind_value != validated:
        raise PersistenceValidationError("Decimal bind representation changed its value")
    return bind_value


def prepare_financial_bind(
    table_name: str,
    field_name: str,
    value: Decimal | None,
) -> Decimal | None:
    """Prepare a registered financial field for exact SQL binding."""

    policy = get_financial_field_policy(table_name, field_name)
    return prepare_numeric_bind(value, policy)


def prepare_financial_bind_evidence(
    table_name: str,
    field_name: str,
    value: Decimal | None,
) -> ExactBindRepresentation:
    """Return explicit original/bind evidence for audit-focused tests."""

    return ExactBindRepresentation(
        original=value,
        bind_value=prepare_financial_bind(table_name, field_name, value),
    )


__all__ = [
    "ExactBindRepresentation",
    "prepare_financial_bind",
    "prepare_financial_bind_evidence",
    "prepare_numeric_bind",
]
