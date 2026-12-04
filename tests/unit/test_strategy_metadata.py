"""Tests for reproducible strategy version and parameter records."""

import pytest

from quant_core.strategies import (
    StrategyDefinition,
    StrategyParameters,
    StrategyRunIdentity,
)


def test_strategy_parameters_are_canonical_and_ordered() -> None:
    """Equivalent mappings produce one stable serialized parameter record."""

    first = StrategyParameters.from_mapping({"period": 20, "threshold": 1.5})
    second = StrategyParameters.from_mapping({"threshold": 1.5, "period": 20})

    assert first == second
    assert first.items == (("period", "20"), ("threshold", "1.5"))
    assert first.canonical_json == '{"period":"20","threshold":"1.5"}'


def test_strategy_run_identity_includes_version_parameters_and_data() -> None:
    """A run fingerprint changes when a reproducibility input changes."""

    definition = StrategyDefinition(
        name="moving_average",
        version="2.1.0",
        parameters=StrategyParameters.from_mapping({"period": 20}),
    )
    identity = StrategyRunIdentity(definition, "daily-snapshot", "prices-v3")
    changed = StrategyRunIdentity(
        StrategyDefinition(
            name="moving_average",
            version="2.1.0",
            parameters=StrategyParameters.from_mapping({"period": 21}),
        ),
        "daily-snapshot",
        "prices-v3",
    )

    assert definition.strategy_id == "moving_average@2.1.0"
    assert identity.fingerprint == identity.fingerprint
    assert identity.fingerprint != changed.fingerprint
    assert '"data_version":"prices-v3"' in identity.canonical_json


def test_strategy_metadata_rejects_invalid_records() -> None:
    """Empty identities, duplicate names, and non-JSON values are rejected."""

    with pytest.raises(ValueError, match="strategy name"):
        StrategyDefinition(name=" ", version="1.0.0")
    with pytest.raises(ValueError, match="unique"):
        StrategyParameters((("period", "20"), ("period", "21")))
    with pytest.raises(TypeError, match="JSON-serializable"):
        StrategyParameters.from_mapping({"period": object()})
