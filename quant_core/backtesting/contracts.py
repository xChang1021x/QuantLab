"""Framework-independent contracts for backtest event and execution semantics."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from enum import StrEnum

from quant_core.backtesting.execution_events import OpeningEvent
from quant_core.data.contracts import Instrument, MarketBar, Timeframe


class OrderSide(StrEnum):
    """Trade direction used by cost models and execution contracts."""

    BUY = "buy"
    SELL = "sell"


@dataclass(frozen=True, slots=True)
class BacktestSignal:
    """A strategy signal tied to the completed bar that produced it."""

    source_bar: MarketBar
    decision_time: datetime

    def __post_init__(self) -> None:
        """Require a UTC decision after the source bar is available."""

        _validate_utc(self.decision_time, "decision_time")
        if self.source_bar.available_at > self.decision_time:
            raise ValueError("source bar is not available at decision_time")

    @property
    def signal_available_at(self) -> datetime:
        """Return the instant at which this signal may enter execution flow."""

        return self.decision_time


@dataclass(frozen=True, slots=True)
class ExecutionReference:
    """The reference price and event time selected by an execution policy."""

    bar: MarketBar | OpeningEvent
    execution_time: datetime
    reference_price: Decimal

    def __post_init__(self) -> None:
        """Validate the execution event and its Decimal reference price."""

        _validate_utc(self.execution_time, "execution_time")
        if not self.reference_price.is_finite():
            raise ValueError("reference_price must be finite")
        if self.reference_price <= Decimal("0"):
            raise ValueError("reference_price must be positive")
        expected_price = self.bar.open if isinstance(self.bar, MarketBar) else self.bar.open_price
        if self.reference_price != expected_price:
            raise ValueError("execution reference price must equal the event open")


@dataclass(frozen=True, slots=True)
class ExecutionPolicy:
    """Named policy for next-eligible-bar-open market execution."""

    name: str = "next_eligible_bar_open"
    version: str = "1.0.0"

    def __post_init__(self) -> None:
        """Allow only the approved initial OHLC execution semantics."""

        name = self.name.strip()
        version = self.version.strip()
        if name != "next_eligible_bar_open":
            raise ValueError("only next_eligible_bar_open is supported in P4-01")
        if not version:
            raise ValueError("execution policy version must not be empty")
        object.__setattr__(self, "name", name)
        object.__setattr__(self, "version", version)

    def validate_eligibility(
        self,
        signal: BacktestSignal,
        execution_bar: MarketBar,
        *,
        execution_time: datetime,
    ) -> ExecutionReference:
        """Validate a later bar-open opportunity without running an event loop."""

        _validate_utc(execution_time, "execution_time")
        if execution_time <= signal.signal_available_at:
            raise ValueError("execution event must occur after signal availability")
        if execution_bar.instrument != signal.source_bar.instrument:
            raise ValueError("execution bar instrument does not match source bar")
        if execution_bar.timeframe is not signal.source_bar.timeframe:
            raise ValueError("execution bar timeframe does not match source bar")
        if execution_bar.timestamp <= signal.source_bar.timestamp:
            raise ValueError("execution bar must be later than the source bar")
        if execution_time >= execution_bar.timestamp:
            raise ValueError("next-bar-open execution must occur before bar completion")
        return ExecutionReference(
            bar=execution_bar,
            execution_time=execution_time,
            reference_price=execution_bar.open,
        )

    def validate_opening_event(
        self,
        *,
        instrument: Instrument,
        timeframe: Timeframe,
        created_at: datetime,
        eligible_after: datetime,
        source_bar_id: str | None,
        source_bar_end_at: datetime | None,
        opening_event: OpeningEvent,
    ) -> ExecutionReference:
        """Validate a raw opening opportunity without exposing complete OHLCV."""

        _validate_utc(created_at, "created_at")
        _validate_utc(eligible_after, "eligible_after")
        if opening_event.instrument != instrument:
            raise ValueError("opening event instrument does not match order")
        if opening_event.timeframe is None or opening_event.timeframe is not timeframe:
            raise ValueError("opening event timeframe does not match order")
        if opening_event.open_event_at <= eligible_after:
            raise ValueError("opening event must be after order eligibility")
        if opening_event.open_event_at < created_at:
            raise ValueError("opening event cannot precede order creation")
        if source_bar_id is not None and source_bar_id == opening_event.source_bar_id:
            raise ValueError("opening event must belong to a different source bar")
        if source_bar_end_at is None:
            raise ValueError("source bar boundary is required for opening execution")
        if opening_event.bar_end_at <= source_bar_end_at:
            raise ValueError("opening event must belong to a later bar")
        if opening_event.available_at > opening_event.open_event_at:
            raise ValueError("opening price is not available at the open event")
        return ExecutionReference(
            bar=opening_event,
            execution_time=opening_event.open_event_at,
            reference_price=opening_event.open_price,
        )


def _validate_utc(value: datetime, field_name: str) -> None:
    """Require an aware UTC datetime for event ordering."""

    if value.tzinfo is None or value.utcoffset() != timedelta(0):
        raise ValueError(f"{field_name} must be an aware UTC datetime")
