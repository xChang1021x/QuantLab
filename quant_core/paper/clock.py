"""UTC-aware paper clock boundary and causal timestamp checks."""

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol, runtime_checkable

from quant_core.paper.errors import ContractViolation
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
