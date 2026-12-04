"""Explicit diagnostics for unsupported or ambiguous OHLC intrabar behavior."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum

from quant_core.data.contracts import Instrument, Timeframe


class IntrabarAmbiguityAction(StrEnum):
    """Allowed deterministic responses to an ambiguity diagnostic."""

    REJECT = "reject"
    CONSERVATIVE = "conservative"


@dataclass(frozen=True, slots=True)
class IntrabarAmbiguityPolicy:
    """Named/versioned policy without inventing an OHLC price path."""

    action: IntrabarAmbiguityAction = IntrabarAmbiguityAction.REJECT
    name: str = "reject_intrabar_ambiguity"
    version: str = "1.0.0"

    def __post_init__(self) -> None:
        """Validate the supported ambiguity policy identity."""

        name = self.name.strip()
        version = self.version.strip()
        if name != "reject_intrabar_ambiguity":
            raise ValueError("only reject_intrabar_ambiguity is supported in P4-01")
        if not version:
            raise ValueError("intrabar policy version must not be empty")
        object.__setattr__(self, "name", name)
        object.__setattr__(self, "version", version)


@dataclass(frozen=True, slots=True)
class IntrabarAmbiguityDiagnostic:
    """Immutable evidence that OHLC cannot determine an intrabar sequence."""

    instrument: Instrument
    timeframe: Timeframe
    bar_timestamp: datetime
    reason: str
    policy: IntrabarAmbiguityPolicy
    conditions: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        """Require a timestamped, explicit diagnostic without a chosen path."""

        if self.bar_timestamp.tzinfo is None or self.bar_timestamp.utcoffset() != timedelta(0):
            raise ValueError("bar_timestamp must be an aware UTC datetime")
        reason = self.reason.strip()
        if not reason:
            raise ValueError("ambiguity reason must not be empty")
        conditions = tuple(condition.strip() for condition in self.conditions)
        if any(not condition for condition in conditions):
            raise ValueError("ambiguity conditions must not be empty")
        if len(set(conditions)) != len(conditions):
            raise ValueError("ambiguity conditions must be unique")
        object.__setattr__(self, "reason", reason)
        object.__setattr__(self, "conditions", conditions)
