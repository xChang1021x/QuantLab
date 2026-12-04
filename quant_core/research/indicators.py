"""Indicator contracts and a minimal point-in-time reference indicator."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Protocol

from quant_core.data.contracts import Instrument, MarketBar, Timeframe
from quant_core.research.datasets import ResearchDataset


@dataclass(frozen=True, slots=True)
class IndicatorContext:
    """Point-in-time bars supplied to an indicator calculation."""

    instrument: Instrument
    timeframe: Timeframe
    as_of: datetime
    bars: tuple[MarketBar, ...]
    dataset_id: str
    data_version: str

    def __post_init__(self) -> None:
        """Reject bars that are unavailable or inconsistent with the context."""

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
            if bar.metadata.data_version != self.data_version:
                raise ValueError(f"bars[{index}] data_version does not match context")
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
    ) -> "IndicatorContext":
        """Create an indicator context from a point-in-time dataset view."""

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
class IndicatorResult:
    """A reproducible indicator output tied to its point-in-time inputs."""

    name: str
    version: str
    parameters: tuple[tuple[str, str], ...]
    instrument: Instrument
    timeframe: Timeframe
    as_of: datetime
    value: Decimal | None
    input_end_timestamp: datetime | None
    dataset_id: str
    data_version: str

    def __post_init__(self) -> None:
        """Validate result identity and timestamps."""

        if not self.name.strip():
            raise ValueError("name must not be empty")
        if not self.version.strip():
            raise ValueError("version must not be empty")
        if not self.dataset_id.strip():
            raise ValueError("dataset_id must not be empty")
        if not self.data_version.strip():
            raise ValueError("data_version must not be empty")
        _validate_utc(self.as_of, "as_of")
        if self.input_end_timestamp is not None:
            _validate_utc(self.input_end_timestamp, "input_end_timestamp")
            if self.input_end_timestamp > self.as_of:
                raise ValueError("input_end_timestamp must not be after as_of")
        if self.value is not None and not isinstance(self.value, Decimal):
            raise TypeError("indicator value must use Decimal")


class Indicator(Protocol):
    """Protocol for deterministic, point-in-time indicator calculations."""

    @property
    def name(self) -> str:
        """Return the stable indicator name."""

    @property
    def version(self) -> str:
        """Return the implementation version."""

    def calculate(self, context: IndicatorContext) -> IndicatorResult:
        """Calculate one output from the supplied point-in-time context."""


@dataclass(frozen=True, slots=True)
class SimpleMovingAverage:
    """A minimal Decimal close-price SMA used to verify the indicator contract."""

    period: int

    def __post_init__(self) -> None:
        """Require a positive lookback period."""

        if isinstance(self.period, bool) or self.period <= 0:
            raise ValueError("period must be a positive integer")

    @property
    def name(self) -> str:
        """Return the stable indicator name."""

        return "simple_moving_average"

    @property
    def version(self) -> str:
        """Return the implementation version."""

        return "1.0.0"

    def calculate(self, context: IndicatorContext) -> IndicatorResult:
        """Calculate the SMA from only bars available in the context."""

        input_bars = context.bars[-self.period :]
        value: Decimal | None = None
        input_end_timestamp: datetime | None = None
        if len(input_bars) == self.period:
            value = sum((bar.close for bar in input_bars), Decimal("0")) / Decimal(
                self.period
            )
            input_end_timestamp = input_bars[-1].timestamp

        return IndicatorResult(
            name=self.name,
            version=self.version,
            parameters=(("period", str(self.period)),),
            instrument=context.instrument,
            timeframe=context.timeframe,
            as_of=context.as_of,
            value=value,
            input_end_timestamp=input_end_timestamp,
            dataset_id=context.dataset_id,
            data_version=context.data_version,
        )


def _validate_utc(value: datetime, field_name: str) -> None:
    """Require an aware UTC datetime for indicator contexts and results."""

    if value.tzinfo is None or value.utcoffset() != timedelta(0):
        raise ValueError(f"{field_name} must be an aware UTC datetime")
