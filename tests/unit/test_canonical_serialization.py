"""Tests for the P4-06-07 canonical serialization adapter."""

import json
from datetime import UTC, datetime, timedelta, timezone
from decimal import Decimal
from enum import StrEnum

import pytest

from quant_core.backtesting.reproducibility import canonical_json, canonicalize


class FixtureState(StrEnum):
    """Stable enum used to verify value serialization."""

    READY = "ready"


def test_canonical_json_normalizes_supported_nested_values() -> None:
    """Decimals, UTC timestamps, enums, tuples, and Unicode stay deterministic."""

    first = {
        "unicode": "量化",
        "decimal": Decimal("1.2300"),
        "timestamp": datetime(2026, 1, 1, 8, tzinfo=timezone(timedelta(hours=8))),
        "enum": FixtureState.READY,
        "none": None,
        "tuple": (Decimal("2"), True),
    }
    second = {
        "tuple": (Decimal("2"), True),
        "none": None,
        "enum": "ready",
        "timestamp": datetime(2026, 1, 1, tzinfo=UTC),
        "decimal": Decimal("1.2300"),
        "unicode": "量化",
    }
    assert canonical_json(first) == canonical_json(second)
    parsed = json.loads(canonical_json(first))
    assert parsed["decimal"] == "1.2300"
    assert parsed["timestamp"] == "2026-01-01T00:00:00+00:00"
    assert parsed["enum"] == "ready"
    assert parsed["tuple"] == ["2", True]


def test_canonical_json_rejects_ambiguous_values() -> None:
    """Naive times, non-finite numbers, and unordered collections are rejected."""

    with pytest.raises(ValueError, match="timezone-aware"):
        canonicalize(datetime(2026, 1, 1))
    with pytest.raises(ValueError, match="finite"):
        canonicalize(Decimal("NaN"))
    with pytest.raises(ValueError, match="finite"):
        canonicalize(float("inf"))
    with pytest.raises(TypeError, match="unordered"):
        canonicalize({"unordered"})
