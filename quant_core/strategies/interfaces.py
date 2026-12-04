"""Strategy interfaces shared by research, backtest, and paper trading."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Protocol

from quant_core.data.contracts import Instrument, MarketBar, Timeframe
from quant_core.research.datasets import ResearchDataset


class SignalAction(StrEnum):
    """Strategy intent, deliberately separate from broker order actions."""

    HOLD = "hold"
    TARGET_FLAT = "target_flat"
    TARGET_LONG = "target_long"
    TARGET_SHORT = "target_short"


@dataclass(frozen=True, slots=True)
class StrategyContext:
    """Point-in-time inputs supplied to a strategy evaluation."""

    instrument: Instrument
    timeframe: Timeframe
    as_of: datetime
    bars: tuple[MarketBar, ...]
    dataset_id: str
    data_version: str

    def __post_init__(self) -> None:
        """Reject data that is not usable at the evaluation time."""

        _validate_utc(self.as_of, "as_of")
        if not self.dataset_id.strip():
            raise ValueError("dataset_id must not be empty")
        if not self.data_version.strip():
            raise ValueError("data_version must not be empty")

        previous_timestamp: datetime | None = None
        for index, bar in enumerate(self.bars):
            if bar.instrument != self.instrument:
                raise ValueError(f"bars[{index}] instrument does not match context")
            if bar.timeframe is not self.timeframe:
                raise ValueError(f"bars[{index}] timeframe does not match context")
            if bar.available_at > self.as_of:
                raise ValueError(f"bars[{index}] is not available at context as_of")
            if previous_timestamp is not None and bar.timestamp <= previous_timestamp:
                raise ValueError("context bars must be strictly chronological")
            previous_timestamp = bar.timestamp

    @classmethod
    def from_dataset(
        cls,
        dataset: ResearchDataset,
        instrument: Instrument,
        timeframe: Timeframe,
        *,
        as_of: datetime,
        start: datetime | None = None,
        end: datetime | None = None,
    ) -> "StrategyContext":
        """Create a point-in-time context from a dataset view."""

        return cls(
            instrument=instrument,
            timeframe=timeframe,
            as_of=as_of,
            bars=dataset.get_bars(
                instrument,
                timeframe,
                as_of=as_of,
                start=start,
                end=end,
            ),
            dataset_id=dataset.dataset_id,
            data_version=dataset.data_version,
        )


@dataclass(frozen=True, slots=True)
class StrategySignal:
    """A strategy intent that an execution layer may later evaluate."""

    instrument: Instrument
    action: SignalAction
    as_of: datetime
    reason: str = ""

    def __post_init__(self) -> None:
        """Require a UTC decision time and normalize explanatory text."""

        _validate_utc(self.as_of, "as_of")
        object.__setattr__(self, "reason", self.reason.strip())


class Strategy(Protocol):
    """Protocol implemented by reusable strategy logic."""

    @property
    def name(self) -> str:
        """Return the stable strategy name."""

    @property
    def version(self) -> str:
        """Return the strategy version used for reproducibility."""

    def evaluate(self, context: StrategyContext) -> StrategySignal:
        """Evaluate one point-in-time context and return strategy intent."""


def _validate_utc(value: datetime, field_name: str) -> None:
    """Require an aware UTC datetime for strategy inputs and outputs."""

    if value.tzinfo is None or value.utcoffset() != timedelta(0):
        raise ValueError(f"{field_name} must be an aware UTC datetime")
