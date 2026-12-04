"""Provider-independent research dataset interfaces and snapshot storage."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Protocol

from quant_core.data.contracts import Instrument, MarketBar, Timeframe


class ResearchDataset(Protocol):
    """Read-only dataset interface consumed by research and strategies."""

    @property
    def dataset_id(self) -> str:
        """Return the stable dataset identifier."""

    @property
    def data_version(self) -> str:
        """Return the immutable data version for reproducibility."""

    def get_bars(
        self,
        instrument: Instrument,
        timeframe: Timeframe,
        *,
        as_of: datetime,
        start: datetime | None = None,
        end: datetime | None = None,
    ) -> tuple[MarketBar, ...]:
        """Return only bars available at ``as_of`` in the optional time window."""


@dataclass(frozen=True, slots=True)
class InMemoryResearchDataset:
    """Immutable research snapshot useful for tests and local exploration."""

    dataset_id: str
    data_version: str
    bars: tuple[MarketBar, ...]

    def __post_init__(self) -> None:
        """Validate snapshot identity, provenance, and per-series ordering."""

        dataset_id = self.dataset_id.strip()
        data_version = self.data_version.strip()
        if not dataset_id:
            raise ValueError("dataset_id must not be empty")
        if not data_version:
            raise ValueError("data_version must not be empty")
        object.__setattr__(self, "dataset_id", dataset_id)
        object.__setattr__(self, "data_version", data_version)
        object.__setattr__(self, "bars", tuple(self.bars))

        previous_by_series: dict[tuple[Instrument, Timeframe], MarketBar] = {}
        for index, bar in enumerate(self.bars):
            if bar.metadata.data_version != data_version:
                raise ValueError(
                    f"bars[{index}] data_version does not match dataset data_version"
                )
            series_key = (bar.instrument, bar.timeframe)
            previous = previous_by_series.get(series_key)
            if previous is not None:
                if bar.timestamp <= previous.timestamp:
                    raise ValueError(
                        f"bars[{index}] timestamps must be strictly increasing per series"
                    )
                if bar.available_at < previous.available_at:
                    raise ValueError(
                        f"bars[{index}] availability times must be non-decreasing per series"
                    )
            previous_by_series[series_key] = bar

    def get_bars(
        self,
        instrument: Instrument,
        timeframe: Timeframe,
        *,
        as_of: datetime,
        start: datetime | None = None,
        end: datetime | None = None,
    ) -> tuple[MarketBar, ...]:
        """Return a point-in-time view without exposing future bars."""

        _validate_utc(as_of, "as_of")
        if start is not None:
            _validate_utc(start, "start")
        if end is not None:
            _validate_utc(end, "end")
        if start is not None and end is not None and start >= end:
            raise ValueError("start must be earlier than end")

        return tuple(
            bar
            for bar in self.bars
            if bar.instrument == instrument
            and bar.timeframe is timeframe
            and bar.available_at <= as_of
            and (start is None or bar.timestamp >= start)
            and (end is None or bar.timestamp < end)
        )


def _validate_utc(value: datetime, field_name: str) -> None:
    """Require an aware UTC datetime for a dataset query."""

    if value.tzinfo is None or value.utcoffset() != timedelta(0):
        raise ValueError(f"{field_name} must be an aware UTC datetime")
