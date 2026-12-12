"""Strict, context-independent Decimal validation for persistence boundaries."""

from __future__ import annotations

from decimal import Decimal
from typing import Final, cast

from backend.app.persistence.errors import PersistenceIntegrityError, PersistenceValidationError
from backend.app.persistence.validation.financial_fields import (
    FinancialFieldPolicy,
    NumericStoragePolicy,
    SignPolicy,
    get_financial_field_policy,
)


class _ExpectedValueUnspecified:
    """Sentinel type distinguishing omitted expected values from SQL NULL."""


EXPECTED_VALUE_UNSPECIFIED: Final = _ExpectedValueUnspecified()


def _is_zero(value: Decimal) -> bool:
    """Return zero status without performing a context-sensitive operation."""

    return not any(value.as_tuple().digits)


def _effective_digits(value: Decimal) -> tuple[int, int, bool]:
    """Return effective coefficient length, exponent and zero status."""

    sign, digits, exponent_value = value.as_tuple()
    del sign
    exponent = cast(int, exponent_value)
    if not any(digits):
        return 0, 0, True
    effective_length = len(digits)
    while effective_length > 0 and digits[effective_length - 1] == 0:
        effective_length -= 1
        exponent += 1
    return effective_length, exponent, False


def _validate_exact_shape(
    value: Decimal, storage_policy: NumericStoragePolicy, identity: str
) -> None:
    """Reject values that cannot fit the fixed NUMERIC precision and scale."""

    effective_length, exponent, is_zero = _effective_digits(value)
    if is_zero:
        return

    fractional_digits = max(-exponent, 0)
    integer_digits = max(effective_length + exponent, 0)
    if fractional_digits > storage_policy.scale:
        raise PersistenceValidationError(
            f"{identity} exceeds scale {storage_policy.scale}"
        )
    if integer_digits > storage_policy.integer_digits:
        raise PersistenceValidationError(
            f"{identity} exceeds integer precision {storage_policy.integer_digits}"
        )
    if integer_digits + fractional_digits > storage_policy.precision:
        raise PersistenceValidationError(
            f"{identity} exceeds precision {storage_policy.precision}"
        )


def _validate_sign(value: Decimal, policy: FinancialFieldPolicy) -> None:
    """Apply only the sign rules that are independent of record context."""

    if policy.sign_policy is SignPolicy.CONTEXT_REQUIRED:
        return
    is_zero = _is_zero(value)
    is_negative = value.as_tuple().sign == 1 and not is_zero
    if policy.sign_policy is SignPolicy.NON_NEGATIVE and is_negative:
        raise PersistenceValidationError(f"{policy.identity} must be non-negative")
    if policy.sign_policy is SignPolicy.POSITIVE and (is_negative or is_zero):
        raise PersistenceValidationError(f"{policy.identity} must be positive")


def validate_decimal(
    value: Decimal | None,
    policy: FinancialFieldPolicy | NumericStoragePolicy,
) -> Decimal | None:
    """Validate one Decimal against an immutable financial field policy."""

    if value is None:
        if isinstance(policy, FinancialFieldPolicy) and policy.nullable:
            return None
        identity = policy.identity if isinstance(policy, FinancialFieldPolicy) else policy.name
        raise PersistenceValidationError(f"{identity} is not nullable")
    identity = policy.identity if isinstance(policy, FinancialFieldPolicy) else policy.name
    if type(value) is not Decimal:
        raise PersistenceValidationError(f"{identity} requires Decimal")
    if not value.is_finite():
        raise PersistenceValidationError(f"{identity} must be finite")
    storage_policy = (
        policy.storage_policy if isinstance(policy, FinancialFieldPolicy) else policy
    )
    _validate_exact_shape(value, storage_policy, identity)
    if isinstance(policy, FinancialFieldPolicy):
        _validate_sign(value, policy)
    return value


def validate_financial_field(
    table_name: str,
    field_name: str,
    value: Decimal | None,
) -> Decimal | None:
    """Validate a registered table/column without defaulting unknown fields."""

    return validate_decimal(value, get_financial_field_policy(table_name, field_name))


def validate_decimal_readback(
    value: Decimal | None,
    policy: FinancialFieldPolicy,
    *,
    expected_value: Decimal | None | _ExpectedValueUnspecified = EXPECTED_VALUE_UNSPECIFIED,
) -> Decimal | None:
    """Validate read-back and distinguish omitted, NULL and Decimal expectations."""

    try:
        actual = validate_decimal(value, policy)
    except PersistenceIntegrityError:
        raise
    except PersistenceValidationError as exc:
        raise PersistenceIntegrityError(
            f"{policy.identity} read-back violates persistence contract"
        ) from exc

    if expected_value is EXPECTED_VALUE_UNSPECIFIED:
        return actual
    if expected_value is None:
        if actual is not None:
            raise PersistenceIntegrityError(
                f"{policy.identity} read-back value is not the expected NULL"
            )
        return None
    expected_decimal = cast(Decimal, expected_value)
    try:
        expected = validate_decimal(expected_decimal, policy)
    except PersistenceValidationError as exc:
        raise PersistenceValidationError(
            f"{policy.identity} expected value violates caller contract"
        ) from exc
    if actual is None or expected is None or actual != expected:
        raise PersistenceIntegrityError(
            f"{policy.identity} read-back value differs from expected"
        )
    return actual


__all__ = [
    "validate_decimal",
    "validate_decimal_readback",
    "validate_financial_field",
    "EXPECTED_VALUE_UNSPECIFIED",
]
