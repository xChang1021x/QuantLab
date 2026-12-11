"""Golden and negative tests for the P5 typed canonical serializer."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime, timedelta, timezone
from decimal import Decimal
from enum import StrEnum
from uuid import UUID

import pytest

from backend.app.persistence.errors import (
    CanonicalSerializationFailure,
    IdentityVersionConflict,
    UnsupportedSerializationType,
    UnsupportedSerializationVersion,
)
from backend.app.persistence.identity import compute_persistence_digest
from backend.app.persistence.serialization import (
    CANONICAL_SERIALIZER_VERSION,
    canonical_bytes,
    canonical_json,
)


class FixtureMode(StrEnum):
    """Stable enum for typed-envelope tests."""

    READY = "ready"


def test_golden_typed_payload_bytes_are_fixed() -> None:
    """Canonical bytes are asserted against a literal, not generated expected data."""

    fields = {
        "amount": Decimal("1.00"),
        "items": [1, None],
        "name": "量化",
        "ok": True,
    }
    expected = (
        '{"fields":{"amount":{"t":"decimal","v":"1"},'
        '"items":{"t":"list","v":[{"t":"int","v":1},{"t":"null","v":null}]},'
        '"name":{"t":"text","v":"\\u91cf\\u5316"},'
        '"ok":{"t":"bool","v":true}},'
        '"schema":"persistence-canonical-v1"}'
    )
    assert canonical_bytes(fields) == expected.encode("utf-8")
    assert json.loads(canonical_json(fields))["schema"] == CANONICAL_SERIALIZER_VERSION


def test_golden_digest_is_domain_separated() -> None:
    """The digest includes explicit version/domain boundaries and fixed bytes."""

    fields = {"amount": Decimal("1.00"), "name": "量化"}
    result = compute_persistence_digest(fields, domain="paper_fill")
    expected_input = result.digest_input
    assert result.digest == hashlib.sha256(expected_input).hexdigest()
    assert result.digest == "feb040aaf3cf687cd926c756d97ee3019db04addede8aa9f95b0c25edc2c566c"


def test_decimal_numeric_identity_normalizes_tail_zero_and_signed_zero() -> None:
    """Equivalent new persistence numeric identities share canonical bytes."""

    assert canonical_bytes({"amount": Decimal("1")}) == canonical_bytes(
        {"amount": Decimal("1.000")}
    )
    assert canonical_bytes({"amount": Decimal("-0.00")}) == canonical_bytes(
        {"amount": Decimal("0")}
    )


def test_original_evidence_must_be_supplied_separately() -> None:
    """Numeric normalization does not invent or erase a caller's evidence field."""

    payload = json.loads(
        canonical_json({"amount": Decimal("1.00"), "source_amount": "1.00"})
    )
    assert payload["fields"]["amount"]["v"] == "1"
    assert payload["fields"]["source_amount"]["v"] == "1.00"


def test_type_collisions_are_not_silently_equal() -> None:
    """Text, Decimal, bool, integer, null and datetime carry distinct type codes."""

    assert canonical_bytes({"value": "1"}) != canonical_bytes({"value": Decimal("1")})
    assert canonical_bytes({"value": True}) != canonical_bytes({"value": 1})
    assert canonical_bytes({"value": None}) != canonical_bytes({"value": "null"})
    assert canonical_bytes({"value": datetime(2026, 1, 1, tzinfo=UTC)}) != canonical_bytes(
        {"value": "2026-01-01T00:00:00Z"}
    )


def test_nested_order_and_mapping_insertion_order_are_deterministic() -> None:
    """Mapping keys sort while arrays preserve order."""

    first = {"b": {"z": 2, "a": 1}, "a": ["first", "second"]}
    second = {"a": ["first", "second"], "b": {"a": 1, "z": 2}}
    assert canonical_bytes(first) == canonical_bytes(second)
    assert canonical_bytes({"a": [1, 2]}) != canonical_bytes({"a": [2, 1]})


def test_datetime_uuid_enum_unicode_and_timezone_are_explicit() -> None:
    """Supported typed values have stable representations."""

    value = {
        "when": datetime(2026, 1, 1, 8, 0, tzinfo=timezone(timedelta(hours=8))),
        "uuid": UUID("12345678-1234-5678-1234-567812345678"),
        "mode": FixtureMode.READY,
        "text": "量化",
    }
    payload = json.loads(canonical_json(value))
    assert payload["fields"]["when"] == {"t": "datetime", "v": "2026-01-01T00:00:00.000000Z"}
    assert payload["fields"]["uuid"] == {"t": "uuid", "v": "12345678-1234-5678-1234-567812345678"}
    assert payload["fields"]["mode"]["t"] == "enum"


@pytest.mark.parametrize(
    ("value", "error_type"),
    [
        ({1: "not a string key"}, UnsupportedSerializationType),
        ({"value": 1.0}, UnsupportedSerializationType),
        ({"value": object()}, UnsupportedSerializationType),
        ({"value": Decimal("NaN")}, CanonicalSerializationFailure),
        ({"value": datetime(2026, 1, 1)}, CanonicalSerializationFailure),
    ],
)
def test_unsupported_or_invalid_values_fail_closed(
    value: object, error_type: type[Exception]
) -> None:
    """The serializer rejects unapproved values instead of coercing them."""

    with pytest.raises(error_type):
        canonical_bytes(value)  # type: ignore[arg-type]


def test_cycles_and_excessive_depth_are_rejected() -> None:
    """Cyclic and unbounded structures cannot cause recursive serialization."""

    cycle: list[object] = []
    cycle.append(cycle)
    with pytest.raises(CanonicalSerializationFailure):
        canonical_bytes({"cycle": cycle})
    nested: object = "leaf"
    for _ in range(70):
        nested = [nested]
    with pytest.raises(CanonicalSerializationFailure):
        canonical_bytes({"nested": nested})


def test_input_is_not_mutated_and_reserved_names_are_safe() -> None:
    """Envelope keys are structural and cannot be forged by user fields."""

    fields = {"schema": "user-schema", "fields": {"nested": Decimal("1.00")}}
    before = repr(fields)
    payload = json.loads(canonical_json(fields))
    assert payload["schema"] == CANONICAL_SERIALIZER_VERSION
    assert payload["fields"]["schema"]["v"] == "user-schema"
    assert repr(fields) == before


def test_unknown_versions_and_identity_components_fail_closed() -> None:
    """Version compatibility is explicit and never silently upgraded."""

    with pytest.raises(UnsupportedSerializationVersion):
        compute_persistence_digest({}, domain="x", serializer_version="future-v2")
    with pytest.raises(UnsupportedSerializationVersion):
        compute_persistence_digest({}, domain="x", identity_version="future-v2")
    with pytest.raises(IdentityVersionConflict):
        compute_persistence_digest({}, domain=" x")
