"""Optional caller-supplied benchmark contracts for backtest results."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from enum import StrEnum

from quant_core.backtesting.analytics import (
    DailyEquityPoint,
    MetricStatus,
    MetricValue,
    PerformanceConfig,
    _annualized_growth,
    _metric,
    _valid_metric,
)
from quant_core.data.contracts import Instrument


class BenchmarkPriceType(StrEnum):
    """Price interpretation recorded for a benchmark sequence."""

    PRICE_ONLY = "price_only"
    NAV = "nav"


class FutureBenchmarkPriceError(ValueError):
    """Raised when a benchmark value was not available at the sample time."""


@dataclass(frozen=True, slots=True)
class BenchmarkConfig:
    """Identity and assumptions for one caller-supplied benchmark."""

    instrument: Instrument
    data_version: str
    start: date
    end: date
    initial_capital: Decimal
    price_type: BenchmarkPriceType = BenchmarkPriceType.PRICE_ONLY
    dividends_included: bool = False
    cost_assumption: str = "none"

    def __post_init__(self) -> None:
        """Require a finite interval and explicit benchmark assumptions."""

        data_version = self.data_version.strip()
        cost_assumption = self.cost_assumption.strip()
        if not data_version:
            raise ValueError("benchmark data_version must not be empty")
        if not isinstance(self.start, date) or isinstance(self.start, datetime):
            raise TypeError("benchmark start must be a date")
        if not isinstance(self.end, date) or isinstance(self.end, datetime):
            raise TypeError("benchmark end must be a date")
        if self.start > self.end:
            raise ValueError("benchmark start must not be after end")
        _validate_positive(self.initial_capital, "benchmark initial_capital")
        if not cost_assumption:
            raise ValueError("benchmark cost_assumption must not be empty")
        object.__setattr__(self, "data_version", data_version)
        object.__setattr__(self, "price_type", BenchmarkPriceType(self.price_type))
        object.__setattr__(self, "cost_assumption", cost_assumption)

    @property
    def canonical_mapping(self) -> dict[str, object]:
        """Return all assumptions that must affect a run fingerprint."""

        return {
            "cost_assumption": self.cost_assumption,
            "data_version": self.data_version,
            "dividends_included": self.dividends_included,
            "end": self.end.isoformat(),
            "initial_capital": format(self.initial_capital, "f"),
            "instrument": {
                "exchange": self.instrument.exchange,
                "symbol": self.instrument.symbol,
            },
            "price_type": self.price_type.value,
            "start": self.start.isoformat(),
        }


@dataclass(frozen=True, slots=True)
class BenchmarkSample:
    """One raw benchmark price or NAV with point-in-time availability."""

    trading_day: date
    price: Decimal
    price_time: datetime
    available_at: datetime
    complete: bool = True

    def __post_init__(self) -> None:
        """Reject invalid values and availability metadata."""

        if not isinstance(self.trading_day, date) or isinstance(self.trading_day, datetime):
            raise TypeError("benchmark trading_day must be a date")
        _validate_positive(self.price, "benchmark price")
        _validate_utc(self.price_time, "benchmark price_time")
        _validate_utc(self.available_at, "benchmark available_at")
        if self.available_at < self.price_time:
            raise ValueError("benchmark available_at must not precede price_time")
        if not isinstance(self.complete, bool):
            raise TypeError("complete must be bool")


@dataclass(frozen=True, slots=True)
class BenchmarkResult:
    """Aligned benchmark result with explicit price-only limitations."""

    status: MetricStatus
    config: BenchmarkConfig
    initial_value: MetricValue
    final_value: MetricValue
    total_return: MetricValue
    annualized_return: MetricValue
    excess_total_return: MetricValue
    diagnostics: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        """Normalize the status enum."""

        object.__setattr__(self, "status", MetricStatus(self.status))

    def canonical_mapping(self) -> dict[str, object]:
        """Return deterministic benchmark data for the result digest."""

        return {
            "annualized_return": self.annualized_return.canonical_mapping(),
            "config": self.config.canonical_mapping,
            "diagnostics": self.diagnostics,
            "excess_total_return": self.excess_total_return.canonical_mapping(),
            "final_value": self.final_value.canonical_mapping(),
            "initial_value": self.initial_value.canonical_mapping(),
            "status": self.status.value,
            "total_return": self.total_return.canonical_mapping(),
        }


def calculate_benchmark(
    daily_curve: tuple[DailyEquityPoint, ...],
    samples: tuple[BenchmarkSample, ...],
    *,
    config: BenchmarkConfig,
    performance_config: PerformanceConfig | None = None,
    strategy_total_return: MetricValue | None = None,
) -> BenchmarkResult:
    """Calculate a benchmark only on exactly aligned, available samples."""

    rules = performance_config or PerformanceConfig()
    _validate_samples(samples)
    if not daily_curve or not samples:
        return _unavailable(
            config,
            MetricStatus.INSUFFICIENT_DATA,
            "benchmark or strategy curve is empty",
        )
    strategy_days = tuple(point.trading_day for point in daily_curve)
    benchmark_days = tuple(point.trading_day for point in samples)
    if strategy_days != benchmark_days:
        return _unavailable(
            config,
            MetricStatus.INCOMPLETE,
            "benchmark dates must exactly match strategy daily valuation dates",
        )
    if strategy_days[0] != config.start or strategy_days[-1] != config.end:
        return _unavailable(
            config,
            MetricStatus.INCOMPLETE,
            "benchmark effective interval does not match the strategy curve",
        )
    for daily_point, sample in zip(daily_curve, samples, strict=False):
        if not sample.complete or not daily_point.complete:
            return _unavailable(config, MetricStatus.INCOMPLETE, "benchmark sample is incomplete")
        if sample.available_at > daily_point.as_of or sample.price_time > daily_point.as_of:
            raise FutureBenchmarkPriceError(
                f"benchmark price is unavailable on {daily_point.trading_day.isoformat()}"
            )

    initial = config.initial_capital
    final = initial * samples[-1].price / samples[0].price
    total = (final / initial) - Decimal("1")
    annualized = (
        _valid_metric(
            "benchmark_annualized_return",
            _annualized_growth(initial, final, len(samples) - 1, rules),
        )
        if len(samples) > 1
        else _metric(
            "benchmark_annualized_return",
            MetricStatus.INSUFFICIENT_DATA,
            "at least two benchmark samples are required",
        )
    )
    strategy_return = strategy_total_return or _metric(
        "total_return", MetricStatus.NOT_APPLICABLE, "strategy return was not supplied"
    )
    excess = _metric("benchmark_excess_total_return", MetricStatus.NOT_APPLICABLE)
    if strategy_return.status is MetricStatus.VALID and strategy_return.value is not None:
        excess = _valid_metric("benchmark_excess_total_return", total - strategy_return.value)
    diagnostics = (
        "benchmark price-only series is not a complete total-return series"
        if not config.dividends_included
        else "benchmark dividends are represented by the caller-supplied series",
    )
    return BenchmarkResult(
        status=MetricStatus.VALID,
        config=config,
        initial_value=_valid_metric("benchmark_initial_value", initial),
        final_value=_valid_metric("benchmark_final_value", final),
        total_return=_valid_metric("benchmark_total_return", total),
        annualized_return=annualized,
        excess_total_return=excess,
        diagnostics=diagnostics,
    )


def _unavailable(config: BenchmarkConfig, status: MetricStatus, diagnostic: str) -> BenchmarkResult:
    """Return a benchmark shape without filling missing values."""

    return BenchmarkResult(
        status=status,
        config=config,
        initial_value=_metric("benchmark_initial_value", status, diagnostic),
        final_value=_metric("benchmark_final_value", status, diagnostic),
        total_return=_metric("benchmark_total_return", status, diagnostic),
        annualized_return=_metric("benchmark_annualized_return", status, diagnostic),
        excess_total_return=_metric("benchmark_excess_total_return", status, diagnostic),
        diagnostics=(diagnostic,),
    )


def _validate_samples(samples: tuple[BenchmarkSample, ...]) -> None:
    """Require deterministic benchmark date ordering."""

    previous: date | None = None
    for sample in samples:
        if previous is not None and sample.trading_day <= previous:
            raise ValueError("benchmark trading days must be strictly increasing")
        previous = sample.trading_day


def _validate_utc(value: datetime, field_name: str) -> None:
    """Require an aware UTC datetime."""

    if value.tzinfo is None or value.utcoffset() != timedelta(0):
        raise ValueError(f"{field_name} must be an aware UTC datetime")


def _validate_positive(value: Decimal, field_name: str) -> None:
    """Require a finite positive Decimal."""

    if not isinstance(value, Decimal):
        raise TypeError(f"{field_name} must use Decimal")
    if not value.is_finite():
        raise ValueError(f"{field_name} must be finite")
    if value <= Decimal("0"):
        raise ValueError(f"{field_name} must be positive")
