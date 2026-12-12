"""Typed, deterministic canonical bytes for the persistence boundary."""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from enum import Enum
from typing import Final, cast
from uuid import UUID

from backend.app.persistence.errors import (
    CanonicalSerializationFailure,
    UnsupportedSerializationType,
    UnsupportedSerializationVersion,
)
from backend.app.persistence.validation.financial_fields import (
    DECIMAL_NUMERIC_IDENTITY_POLICY_VERSION,
)

CANONICAL_SERIALIZER_VERSION: Final = "persistence-canonical-v1"
MAX_CANONICAL_DEPTH: Final = 64
MAX_CANONICAL_DECIMAL_DIGITS: Final = 100_000

_TypedValue = dict[str, object]


def _typed(type_code: str, value: object) -> _TypedValue:
    """Build a typed scalar/value envelope."""

    return {"t": type_code, "v": value}


def _validate_text(value: str) -> str:
    """Reject strings that cannot be represented as valid UTF-8."""

    try:
        value.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise CanonicalSerializationFailure("text is not valid UTF-8") from exc
    return value


def _canonical_decimal(value: Decimal) -> str:
    """Format a finite Decimal without context operations or huge expansion."""

    if type(value) is not Decimal or not value.is_finite():
        raise CanonicalSerializationFailure("Decimal must be finite")
    sign, digits, exponent_value = value.as_tuple()
    exponent = cast(int, exponent_value)
    if not any(digits):
        return "0"
    effective_digits = list(digits)
    while effective_digits and effective_digits[-1] == 0:
        effective_digits.pop()
        exponent += 1
    integer_digits = max(len(effective_digits) + exponent, 0)
    fractional_digits = max(-exponent, 0)
    output_digits = max(integer_digits, 1) + fractional_digits
    if output_digits > MAX_CANONICAL_DECIMAL_DIGITS:
        raise CanonicalSerializationFailure("Decimal expansion exceeds safety limit")
    coefficient = "".join(str(digit) for digit in effective_digits)
    if exponent >= 0:
        result = coefficient + ("0" * exponent)
    elif integer_digits > 0:
        split = integer_digits
        result = coefficient[:split] + "." + coefficient[split:]
    else:
        result = "0." + ("0" * (-exponent - len(coefficient))) + coefficient
    return ("-" if sign else "") + result


def _enum_type_name(value: Enum) -> str:
    """Return a stable declared enum namespace without using repr."""

    enum_type = type(value)
    return f"{enum_type.__module__}.{enum_type.__qualname__}"


def _encode(value: object, *, active: set[int], depth: int) -> _TypedValue:
    """Encode one supported value recursively with cycle and depth guards."""

    if depth > MAX_CANONICAL_DEPTH:
        raise CanonicalSerializationFailure("canonical value nesting is too deep")
    if value is None:
        return _typed("null", None)
    if isinstance(value, bool):
        return _typed("bool", value)
    if type(value) is int:
        return _typed("int", value)
    if type(value) is str:
        return _typed("text", _validate_text(value))
    if type(value) is Decimal:
        return _typed("decimal", _canonical_decimal(value))
    if isinstance(value, UUID):
        return _typed("uuid", str(value).lower())
    if isinstance(value, datetime):
        if value.tzinfo is None:
            raise CanonicalSerializationFailure("datetime must be timezone-aware")
        try:
            offset = value.utcoffset()
        except (OverflowError, OSError, ValueError) as exc:
            raise CanonicalSerializationFailure("datetime timezone is invalid") from exc
        if offset is None:
            raise CanonicalSerializationFailure("datetime must be timezone-aware")
        try:
            normalized_value = value.astimezone(UTC)
        except (OverflowError, OSError, ValueError) as exc:
            raise CanonicalSerializationFailure("datetime UTC conversion failed") from exc
        normalized = normalized_value.isoformat(timespec="microseconds").replace(
            "+00:00", "Z"
        )
        return _typed("datetime", normalized)
    if isinstance(value, date):
        return _typed("date", value.isoformat())
    if isinstance(value, Enum):
        enum_type = type(value)
        enum_type_name = _enum_type_name(value)
        if enum_type.__module__ == "__main__" or "<locals>" in enum_type.__qualname__:
            raise UnsupportedSerializationType("Enum namespace is not stable")
        if type(value.value) not in (str, int):
            raise UnsupportedSerializationType("Enum value type is not supported")
        return {
            "t": "enum",
            "n": _validate_text(enum_type_name),
            "v": _encode(value.value, active=active, depth=depth + 1),
        }
    if isinstance(value, Mapping):
        value_id = id(value)
        if value_id in active:
            raise CanonicalSerializationFailure("cyclic mapping is not supported")
        active.add(value_id)
        try:
            pairs: list[list[object]] = []
            seen_keys: set[str] = set()
            for key, item in value.items():
                if type(key) is not str:
                    raise UnsupportedSerializationType("mapping keys must be strings")
                if key in seen_keys:
                    raise CanonicalSerializationFailure("duplicate mapping key")
                seen_keys.add(key)
                pairs.append(
                    [
                        _validate_text(key),
                        _encode(item, active=active, depth=depth + 1),
                    ]
                )
            pairs.sort(key=lambda pair: cast(str, pair[0]))
            return {"t": "map", "v": pairs}
        finally:
            active.remove(value_id)
    if isinstance(value, (list, tuple)):
        value_id = id(value)
        if value_id in active:
            raise CanonicalSerializationFailure("cyclic sequence is not supported")
        active.add(value_id)
        try:
            return {
                "t": "list",
                "v": [_encode(item, active=active, depth=depth + 1) for item in value],
            }
        finally:
            active.remove(value_id)
    if isinstance(value, float):
        raise UnsupportedSerializationType("float is not supported")
    raise UnsupportedSerializationType(f"unsupported value type: {type(value).__name__}")


def canonical_payload(fields: Mapping[str, object]) -> dict[str, object]:
    """Build the exact versioned typed envelope without serializing it yet."""

    if not isinstance(fields, Mapping):
        raise UnsupportedSerializationType("canonical fields must be a mapping")
    encoded_fields: dict[str, _TypedValue] = {}
    seen_keys: set[str] = set()
    for key, value in fields.items():
        if type(key) is not str:
            raise UnsupportedSerializationType("canonical field keys must be strings")
        if key in seen_keys:
            raise CanonicalSerializationFailure("duplicate canonical field key")
        seen_keys.add(key)
        encoded_fields[_validate_text(key)] = _encode(value, active=set(), depth=0)
    return {"schema": CANONICAL_SERIALIZER_VERSION, "fields": encoded_fields}


def canonical_json(fields: Mapping[str, object]) -> str:
    """Return deterministic canonical JSON text for a typed field mapping."""

    try:
        return json.dumps(
            canonical_payload(fields),
            ensure_ascii=True,
            separators=(",", ":"),
            sort_keys=True,
            allow_nan=False,
        )
    except (TypeError, ValueError) as exc:
        raise CanonicalSerializationFailure("canonical JSON serialization failed") from exc


def canonical_bytes(fields: Mapping[str, object]) -> bytes:
    """Return the exact UTF-8 bytes used by the persistence serializer."""

    return canonical_json(fields).encode("utf-8")


@dataclass(frozen=True, slots=True)
class CanonicalPersistenceSerializer:
    """Immutable facade for the approved persistence serializer version."""

    version: str = CANONICAL_SERIALIZER_VERSION
    decimal_policy_version: str = DECIMAL_NUMERIC_IDENTITY_POLICY_VERSION

    def __post_init__(self) -> None:
        if self.version != CANONICAL_SERIALIZER_VERSION:
            raise UnsupportedSerializationVersion(
                f"unsupported serializer version: {self.version}"
            )
        if self.decimal_policy_version != DECIMAL_NUMERIC_IDENTITY_POLICY_VERSION:
            raise UnsupportedSerializationVersion(
                f"unsupported Decimal identity policy version: {self.decimal_policy_version}"
            )

    def payload(self, fields: Mapping[str, object]) -> dict[str, object]:
        """Return the typed envelope."""

        return canonical_payload(fields)

    def json(self, fields: Mapping[str, object]) -> str:
        """Return canonical JSON text."""

        return canonical_json(fields)

    def bytes(self, fields: Mapping[str, object]) -> bytes:
        """Return canonical UTF-8 bytes."""

        return canonical_bytes(fields)


__all__ = [
    "CANONICAL_SERIALIZER_VERSION",
    "CanonicalPersistenceSerializer",
    "MAX_CANONICAL_DECIMAL_DIGITS",
    "MAX_CANONICAL_DEPTH",
    "canonical_bytes",
    "canonical_json",
    "canonical_payload",
]
