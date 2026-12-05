"""UTC-aware paper clock boundary and causal timestamp checks."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Protocol, runtime_checkable

from quant_core.paper.errors import ContractViolation
from quant_core.paper.market_events import MarketEvent
from quant_core.paper.types import validate_utc_datetime


@runtime_checkable
class PaperClock(Protocol):
    """Synchronous clock port supplied by an application/runtime adapter."""

    def now(self) -> datetime:
        """Return the current processing time as aware UTC."""


@dataclass(frozen=True, slots=True)
class ClockObservation:
    """A validated processing-time observation for an available event."""

    processing_time: datetime
    available_at: datetime

    def __post_init__(self) -> None:
        """Reject naive, non-UTC, or future-unavailable observations."""

        validate_utc_datetime(self.processing_time, "processing_time")
        validate_utc_datetime(self.available_at, "available_at")
        if self.available_at > self.processing_time:
            raise ContractViolation("available_at must not be after processing_time")


def validate_available_at(available_at: datetime, processing_time: datetime) -> None:
    """Validate that an event is available at the supplied processing time."""

    ClockObservation(processing_time=processing_time, available_at=available_at)


class DeterministicPaperClock:
    """Manually advanced UTC clock for deterministic event tests."""

    def __init__(self, start: datetime) -> None:
        """Create a clock at an explicit UTC instant."""

        self._current = validate_utc_datetime(start, "start")

    def now(self) -> datetime:
        """Return the current deterministic processing time."""

        return self._current

    def set(self, value: datetime) -> None:
        """Set processing time explicitly; backward movement is rejected."""

        value = validate_utc_datetime(value, "value")
        if value < self._current:
            raise ContractViolation("deterministic clock cannot move backwards")
        self._current = value

    def advance(self, delta: timedelta) -> datetime:
        """Advance by a non-negative duration and return the new time."""

        if delta < timedelta(0):
            raise ContractViolation("deterministic clock delta must be non-negative")
        self._current += delta
        return self._current

    def release_available(self, events: Sequence[MarketEvent]) -> tuple[MarketEvent, ...]:
        """Return only events available at ``now`` in caller-provided order."""

        return tuple(event for event in events if event.available_at <= self._current)
