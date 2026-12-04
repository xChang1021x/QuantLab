"""Reproducible strategy version and parameter records."""

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class StrategyParameters:
    """Immutable, deterministically serialized strategy parameters."""

    items: tuple[tuple[str, str], ...] = ()

    def __post_init__(self) -> None:
        """Normalize and validate parameter names and serialized values."""

        normalized = tuple((name.strip(), value) for name, value in self.items)
        names = [name for name, _ in normalized]
        if any(not name for name in names):
            raise ValueError("parameter names must not be empty")
        if any(not isinstance(value, str) for _, value in normalized):
            raise TypeError("parameter values must be serialized strings")
        if len(set(names)) != len(names):
            raise ValueError("parameter names must be unique")
        if normalized != tuple(sorted(normalized)):
            raise ValueError("parameters must be sorted by name")
        object.__setattr__(self, "items", normalized)

    @classmethod
    def from_mapping(cls, values: Mapping[str, Any]) -> "StrategyParameters":
        """Serialize JSON-compatible parameter values in stable key order."""

        items = tuple(
            (name, _serialize_value(value)) for name, value in sorted(values.items())
        )
        return cls(items=items)

    @property
    def canonical_json(self) -> str:
        """Return a stable JSON object representation of the record."""

        return json.dumps(
            dict(self.items),
            ensure_ascii=True,
            separators=(",", ":"),
            sort_keys=True,
        )


@dataclass(frozen=True, slots=True)
class StrategyDefinition:
    """Stable strategy identity plus its serialized parameter record."""

    name: str
    version: str
    parameters: StrategyParameters = StrategyParameters()

    def __post_init__(self) -> None:
        """Require stable, non-empty strategy identity fields."""

        name = self.name.strip()
        version = self.version.strip()
        if not name:
            raise ValueError("strategy name must not be empty")
        if not version:
            raise ValueError("strategy version must not be empty")
        object.__setattr__(self, "name", name)
        object.__setattr__(self, "version", version)

    @property
    def strategy_id(self) -> str:
        """Return a human-readable stable strategy identity."""

        return f"{self.name}@{self.version}"

    @property
    def canonical_json(self) -> str:
        """Return a stable JSON representation for persistence or hashing."""

        return json.dumps(
            {
                "name": self.name,
                "parameters": dict(self.parameters.items),
                "version": self.version,
            },
            ensure_ascii=True,
            separators=(",", ":"),
            sort_keys=True,
        )


@dataclass(frozen=True, slots=True)
class StrategyRunIdentity:
    """Reproducible identity for a strategy run before execution exists."""

    strategy: StrategyDefinition
    dataset_id: str
    data_version: str

    def __post_init__(self) -> None:
        """Require dataset identity to be present and immutable."""

        dataset_id = self.dataset_id.strip()
        data_version = self.data_version.strip()
        if not dataset_id:
            raise ValueError("dataset_id must not be empty")
        if not data_version:
            raise ValueError("data_version must not be empty")
        object.__setattr__(self, "dataset_id", dataset_id)
        object.__setattr__(self, "data_version", data_version)

    @property
    def canonical_json(self) -> str:
        """Return a stable JSON representation of all run inputs."""

        return json.dumps(
            {
                "data_version": self.data_version,
                "dataset_id": self.dataset_id,
                "strategy": json.loads(self.strategy.canonical_json),
            },
            ensure_ascii=True,
            separators=(",", ":"),
            sort_keys=True,
        )

    @property
    def fingerprint(self) -> str:
        """Return a deterministic SHA-256 fingerprint of the run identity."""

        return hashlib.sha256(self.canonical_json.encode("utf-8")).hexdigest()


def _serialize_value(value: Any) -> str:
    """Serialize one parameter value without accepting non-JSON values."""

    try:
        return json.dumps(
            value,
            allow_nan=False,
            ensure_ascii=True,
            separators=(",", ":"),
            sort_keys=True,
        )
    except (TypeError, ValueError) as exc:
        raise TypeError("strategy parameter values must be JSON-serializable") from exc
