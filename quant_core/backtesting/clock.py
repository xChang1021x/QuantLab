"""Availability-driven event clock for historical backtest input."""

from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from datetime import datetime, timedelta

from quant_core.data.contracts import MarketBar


@dataclass(frozen=True, slots=True)
class MarketDataAvailable:
    """One immutable market-data availability event."""

    bar: MarketBar
    sequence: int

    def __post_init__(self) -> None:
        """Require a non-negative deterministic event sequence."""

        if self.sequence < 0:
            raise ValueError("event sequence must not be negative")

    @property
    def event_time(self) -> datetime:
        """Return the earliest time at which the bar may be consumed."""

        return self.bar.available_at


@dataclass(frozen=True, slots=True)
class AvailabilityEventClock:
    """Deterministic clock ordered by bar availability, not wall-clock steps."""

    bars: tuple[MarketBar, ...]

    def __post_init__(self) -> None:
        """Normalize input into a deterministic availability event sequence."""

        bars = tuple(self.bars)
        keys = [_bar_key(bar) for bar in bars]
        if len(set(keys)) != len(keys):
            raise ValueError("clock bars must not contain duplicate availability events")
        object.__setattr__(self, "bars", tuple(sorted(bars, key=_bar_key)))

    @classmethod
    def from_bars(cls, bars: Iterable[MarketBar]) -> "AvailabilityEventClock":
        """Build a clock from any finite collection of validated market bars."""

        return cls(tuple(bars))

    @property
    def events(self) -> tuple[MarketDataAvailable, ...]:
        """Return events with stable sequence numbers for equal-time ordering."""

        return tuple(
            MarketDataAvailable(bar=bar, sequence=index)
            for index, bar in enumerate(self.bars)
        )

    def events_between(
        self,
        *,
        start: datetime | None = None,
        end: datetime | None = None,
    ) -> tuple[MarketDataAvailable, ...]:
        """Return availability events in the half-open UTC interval ``[start, end)``."""

        if start is not None:
            _validate_utc(start, "start")
        if end is not None:
            _validate_utc(end, "end")
        if start is not None and end is not None and start >= end:
            raise ValueError("start must be earlier than end")
        return tuple(
            event
            for event in self.events
            if (start is None or event.event_time >= start)
            and (end is None or event.event_time < end)
        )

    def __iter__(self) -> Iterator[MarketDataAvailable]:
        """Iterate over all availability events in deterministic order."""

        return iter(self.events)


def _bar_key(bar: MarketBar) -> tuple[datetime, datetime, str, str, str]:
    """Return the documented availability and equal-time tie-break key."""

    return (
        bar.available_at,
        bar.timestamp,
        bar.instrument.exchange,
        bar.instrument.symbol,
        bar.timeframe.value,
    )


def _validate_utc(value: datetime, field_name: str) -> None:
    """Require an aware UTC datetime for clock filtering."""

    if value.tzinfo is None or value.utcoffset() != timedelta(0):
        raise ValueError(f"{field_name} must be an aware UTC datetime")
