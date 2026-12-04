"""Framework-independent contracts for backtest event and execution semantics."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from enum import StrEnum

from quant_core.data.contracts import MarketBar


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

    bar: MarketBar
    execution_time: datetime
    reference_price: Decimal

    def __post_init__(self) -> None:
        """Validate the execution event and its Decimal reference price."""

        _validate_utc(self.execution_time, "execution_time")
        if not self.reference_price.is_finite():
            raise ValueError("reference_price must be finite")
        if self.reference_price <= Decimal("0"):
            raise ValueError("reference_price must be positive")
        if self.reference_price != self.bar.open:
            raise ValueError("next-bar-open reference price must equal bar.open")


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


def _validate_utc(value: datetime, field_name: str) -> None:
    """Require an aware UTC datetime for event ordering."""

    if value.tzinfo is None or value.utcoffset() != timedelta(0):
        raise ValueError(f"{field_name} must be an aware UTC datetime")
