"""Deterministic, Decimal-based performance analytics contracts."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal, localcontext
from enum import StrEnum


class MetricStatus(StrEnum):
    """Explicit state for a metric that may not be computable."""

    VALID = "valid"
    NOT_APPLICABLE = "not_applicable"
    INSUFFICIENT_DATA = "insufficient_data"
    INCOMPLETE = "incomplete"
    UNDEFINED = "undefined"


@dataclass(frozen=True, slots=True)
class MetricValue:
    """A metric value with an explicit computability status."""

    name: str
    status: MetricStatus
    value: Decimal | None = None
    diagnostic: str = ""

    def __post_init__(self) -> None:
        """Reject non-finite values and ambiguous metric states."""

        name = self.name.strip()
        if not name:
            raise ValueError("metric name must not be empty")
        status = MetricStatus(self.status)
        if self.value is not None:
            if not isinstance(self.value, Decimal):
                raise TypeError("metric values must use Decimal")
            if not self.value.is_finite():
                raise ValueError("metric values must be finite")
            if status is not MetricStatus.VALID:
                raise ValueError("non-valid metrics must not carry a numeric value")
        elif status is MetricStatus.VALID:
            raise ValueError("valid metrics must carry a numeric value")
        object.__setattr__(self, "name", name)
        object.__setattr__(self, "status", status)

    def canonical_mapping(self) -> dict[str, str | None]:
        """Return deterministic data suitable for a result digest."""

        return {
            "diagnostic": self.diagnostic,
            "name": self.name,
            "status": self.status.value,
            "value": None if self.value is None else format(self.value, "f"),
        }


@dataclass(frozen=True, slots=True)
class PerformanceConfig:
    """Immutable rules for sampling and annualized performance metrics."""

    sampling_strategy: str = "explicit_trading_day_eod"
    annualization_factor: int = 252
    risk_free_annual_rate: Decimal = Decimal("0")
    rules_version: str = "1.0.0"
    decimal_precision: int = 28
    rounding: str = "ROUND_HALF_EVEN"

    def __post_init__(self) -> None:
        """Validate the performance-rule identity and Decimal context."""

        sampling = self.sampling_strategy.strip()
        rules_version = self.rules_version.strip()
        rounding = self.rounding.strip().upper()
        if not sampling:
            raise ValueError("sampling_strategy must not be empty")
        if self.annualization_factor <= 0:
            raise ValueError("annualization_factor must be positive")
        if not isinstance(self.risk_free_annual_rate, Decimal):
            raise TypeError("risk_free_annual_rate must use Decimal")
        if not self.risk_free_annual_rate.is_finite():
            raise ValueError("risk_free_annual_rate must be finite")
        if self.risk_free_annual_rate <= Decimal("-1"):
            raise ValueError("risk_free_annual_rate must be greater than -1")
        if not rules_version:
            raise ValueError("rules_version must not be empty")
        if self.decimal_precision <= 0:
            raise ValueError("decimal_precision must be positive")
        if rounding not in {
            "ROUND_CEILING",
            "ROUND_DOWN",
            "ROUND_FLOOR",
            "ROUND_HALF_DOWN",
            "ROUND_HALF_EVEN",
            "ROUND_HALF_UP",
            "ROUND_UP",
            "ROUND_05UP",
        }:
            raise ValueError("rounding must be a supported Decimal rounding mode")
        object.__setattr__(self, "sampling_strategy", sampling)
        object.__setattr__(self, "rules_version", rules_version)
        object.__setattr__(self, "rounding", rounding)

    @property
    def canonical_mapping(self) -> dict[str, str | int]:
        """Return all performance dimensions included in run identity."""

        return {
            "annualization_factor": self.annualization_factor,
            "decimal_precision": self.decimal_precision,
            "risk_free_annual_rate": format(self.risk_free_annual_rate, "f"),
            "rounding": self.rounding,
            "rules_version": self.rules_version,
            "sampling_strategy": self.sampling_strategy,
        }

    @property
    def daily_risk_free_rate(self) -> Decimal:
        """Convert the annual risk-free rate to an effective daily rate."""

        if self.risk_free_annual_rate == Decimal("0"):
            return Decimal("0")
        return _power(
            Decimal("1") + self.risk_free_annual_rate,
            Decimal("1") / Decimal(self.annualization_factor),
            self.decimal_precision,
            self.rounding,
        ) - Decimal("1")


@dataclass(frozen=True, slots=True)
class EventEquityPoint:
    """Equity at a concrete event timestamp."""

    timestamp: datetime
    equity: Decimal
    complete: bool = True
    valuation_status: MetricStatus = MetricStatus.VALID
    snapshot_id: str = ""
    diagnostics: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        """Require an available UTC timestamp and positive finite equity."""

        _validate_utc(self.timestamp, "timestamp")
        _validate_positive(self.equity, "equity")
        if not isinstance(self.complete, bool):
            raise TypeError("complete must be bool")
        status = MetricStatus(self.valuation_status)
        if self.complete and status is not MetricStatus.VALID:
            raise ValueError("complete equity points must have VALID valuation status")
        if not self.complete and status is MetricStatus.VALID:
            status = MetricStatus.INCOMPLETE
        object.__setattr__(self, "valuation_status", status)


@dataclass(frozen=True, slots=True)
class DailyEquityPoint:
    """Explicit caller-supplied equity for one continuous trading day."""

    trading_day: date
    as_of: datetime
    equity: Decimal
    complete: bool = True
    valuation_status: MetricStatus = MetricStatus.VALID
    snapshot_id: str = ""
    diagnostics: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        """Reject inferred dates, invalid timestamps, and incomplete values."""

        if isinstance(self.trading_day, datetime) or not isinstance(self.trading_day, date):
            raise TypeError("trading_day must be a date, not a datetime")
        _validate_utc(self.as_of, "as_of")
        _validate_positive(self.equity, "equity")
        if not isinstance(self.complete, bool):
            raise TypeError("complete must be bool")
        status = MetricStatus(self.valuation_status)
        if self.complete and status is not MetricStatus.VALID:
            raise ValueError("complete equity points must have VALID valuation status")
        if not self.complete and status is MetricStatus.VALID:
            status = MetricStatus.INCOMPLETE
        object.__setattr__(self, "valuation_status", status)


@dataclass(frozen=True, slots=True)
class DailyReturn:
    """One explicitly aligned return between adjacent daily samples."""

    trading_day: date
    previous_day: date
    value: Decimal

    def __post_init__(self) -> None:
        """Require a finite return and distinct ordered sample dates."""

        if self.trading_day <= self.previous_day:
            raise ValueError("daily return dates must be strictly increasing")
        if not isinstance(self.value, Decimal):
            raise TypeError("daily return must use Decimal")
        if not self.value.is_finite():
            raise ValueError("daily return must be finite")

    def canonical_mapping(self) -> dict[str, str]:
        """Return deterministic data for a result digest."""

        return {
            "previous_day": self.previous_day.isoformat(),
            "trading_day": self.trading_day.isoformat(),
            "value": format(self.value, "f"),
        }


@dataclass(frozen=True, slots=True)
class PerformanceMetrics:
    """Complete metric bundle, including explicit undefined states."""

    status: MetricStatus
    initial_equity: MetricValue
    final_equity: MetricValue
    total_pnl: MetricValue
    total_return: MetricValue
    annualized_return: MetricValue
    daily_returns: tuple[DailyReturn, ...]
    annualized_volatility: MetricValue
    max_drawdown: MetricValue
    sharpe_ratio: MetricValue
    sortino_ratio: MetricValue
    calmar_ratio: MetricValue
    drawdown_peak_day: date | None
    drawdown_trough_day: date | None
    sampling_strategy: str
    annualization_factor: int
    risk_free_annual_rate: Decimal
    rules_version: str
    decimal_precision: int
    rounding: str
    diagnostics: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        """Normalize status and validate metric-rule metadata."""

        object.__setattr__(self, "status", MetricStatus(self.status))
        if not self.rules_version.strip():
            raise ValueError("rules_version must not be empty")
        if not self.sampling_strategy.strip():
            raise ValueError("sampling_strategy must not be empty")
        if self.annualization_factor <= 0:
            raise ValueError("annualization_factor must be positive")
        if not isinstance(self.risk_free_annual_rate, Decimal):
            raise TypeError("risk_free_annual_rate must use Decimal")
        if not self.risk_free_annual_rate.is_finite():
            raise ValueError("risk_free_annual_rate must be finite")
        if self.decimal_precision <= 0:
            raise ValueError("decimal_precision must be positive")

    def canonical_mapping(self) -> dict[str, object]:
        """Return deterministic metrics for result identity-independent hashing."""

        metric_names = (
            "initial_equity",
            "final_equity",
            "total_pnl",
            "total_return",
            "annualized_return",
            "annualized_volatility",
            "max_drawdown",
            "sharpe_ratio",
            "sortino_ratio",
            "calmar_ratio",
        )
        return {
            "annualized_return": self.annualized_return.canonical_mapping(),
            "annualized_volatility": self.annualized_volatility.canonical_mapping(),
            "calmar_ratio": self.calmar_ratio.canonical_mapping(),
            "decimal_precision": self.decimal_precision,
            "diagnostics": self.diagnostics,
            "drawdown_peak_day": (
                None if self.drawdown_peak_day is None else self.drawdown_peak_day.isoformat()
            ),
            "drawdown_trough_day": (
                None
                if self.drawdown_trough_day is None
                else self.drawdown_trough_day.isoformat()
            ),
            "daily_returns": tuple(item.canonical_mapping() for item in self.daily_returns),
            "final_equity": self.final_equity.canonical_mapping(),
            "initial_equity": self.initial_equity.canonical_mapping(),
            "max_drawdown": self.max_drawdown.canonical_mapping(),
            "rules_version": self.rules_version,
            "rounding": self.rounding,
            "sampling_strategy": self.sampling_strategy,
            "annualization_factor": self.annualization_factor,
            "risk_free_annual_rate": format(self.risk_free_annual_rate, "f"),
            "sharpe_ratio": self.sharpe_ratio.canonical_mapping(),
            "sortino_ratio": self.sortino_ratio.canonical_mapping(),
            "status": self.status.value,
            "total_pnl": self.total_pnl.canonical_mapping(),
            "total_return": self.total_return.canonical_mapping(),
            "metric_order": metric_names,
        }


def calculate_performance(
    daily_curve: tuple[DailyEquityPoint, ...],
    *,
    config: PerformanceConfig | None = None,
) -> PerformanceMetrics:
    """Calculate daily and annualized metrics without inferring missing samples."""

    rules = config or PerformanceConfig()
    _validate_daily_curve(daily_curve)
    if not daily_curve:
        return _unavailable_metrics(rules, MetricStatus.INSUFFICIENT_DATA, "daily curve is empty")
    if not all(point.complete for point in daily_curve):
        return _unavailable_metrics(
            rules,
            MetricStatus.INCOMPLETE,
            "one or more daily equity samples are incomplete",
        )

    initial = daily_curve[0]
    final = daily_curve[-1]
    returns = tuple(
        DailyReturn(
            trading_day=current.trading_day,
            previous_day=previous.trading_day,
            value=(current.equity / previous.equity) - Decimal("1"),
        )
        for previous, current in zip(daily_curve, daily_curve[1:], strict=False)
    )
    total_pnl = final.equity - initial.equity
    total_return = (final.equity / initial.equity) - Decimal("1")
    annualized = _metric("annualized_return", MetricStatus.INSUFFICIENT_DATA)
    if returns:
        annualized = _valid_metric(
            "annualized_return",
            _annualized_growth(initial.equity, final.equity, len(returns), rules),
        )

    peak = initial.equity
    peak_day = initial.trading_day
    max_drawdown = Decimal("0")
    trough_day = initial.trading_day
    for point in daily_curve:
        if point.equity > peak:
            peak = point.equity
            peak_day = point.trading_day
        drawdown = (peak - point.equity) / peak
        if drawdown > max_drawdown:
            max_drawdown = drawdown
            trough_day = point.trading_day

    max_dd = _valid_metric("max_drawdown", max_drawdown)
    volatility, sharpe, sortino = _risk_metrics(returns, rules)
    calmar = _metric("calmar_ratio", MetricStatus.UNDEFINED, "max drawdown is zero")
    if annualized.status is MetricStatus.VALID and max_drawdown > Decimal("0"):
        assert annualized.value is not None
        calmar = _valid_metric("calmar_ratio", annualized.value / max_drawdown)

    diagnostics = (f"valid_daily_return_periods={len(returns)}",)
    return PerformanceMetrics(
        status=MetricStatus.VALID,
        initial_equity=_valid_metric("initial_equity", initial.equity),
        final_equity=_valid_metric("final_equity", final.equity),
        total_pnl=_valid_metric("total_pnl", total_pnl),
        total_return=_valid_metric("total_return", total_return),
        annualized_return=annualized,
        daily_returns=returns,
        annualized_volatility=volatility,
        max_drawdown=max_dd,
        sharpe_ratio=sharpe,
        sortino_ratio=sortino,
        calmar_ratio=calmar,
        drawdown_peak_day=peak_day,
        drawdown_trough_day=trough_day,
        rules_version=rules.rules_version,
        sampling_strategy=rules.sampling_strategy,
        annualization_factor=rules.annualization_factor,
        risk_free_annual_rate=rules.risk_free_annual_rate,
        decimal_precision=rules.decimal_precision,
        rounding=rules.rounding,
        diagnostics=diagnostics,
    )


def _risk_metrics(
    returns: tuple[DailyReturn, ...],
    rules: PerformanceConfig,
) -> tuple[MetricValue, MetricValue, MetricValue]:
    """Calculate sample-volatility, Sharpe, and Sortino metrics."""

    insufficient = MetricStatus.INSUFFICIENT_DATA
    if len(returns) < 2:
        message = "at least two daily return periods are required"
        return (
            _metric("annualized_volatility", insufficient, message),
            _metric("sharpe_ratio", insufficient, message),
            _metric("sortino_ratio", insufficient, message),
        )
    daily_rf = rules.daily_risk_free_rate
    excess = tuple(item.value - daily_rf for item in returns)
    mean = sum(excess, Decimal("0")) / Decimal(len(excess))
    variance = sum((item - mean) ** 2 for item in excess) / Decimal(len(excess) - 1)
    standard_deviation = variance.sqrt()
    if standard_deviation == Decimal("0"):
        volatility = _metric(
            "annualized_volatility", MetricStatus.UNDEFINED, "sample standard deviation is zero"
        )
        sharpe = _metric(
            "sharpe_ratio", MetricStatus.UNDEFINED, "sample standard deviation is zero"
        )
    else:
        annual_scale = _decimal_sqrt(Decimal(rules.annualization_factor))
        volatility = _valid_metric("annualized_volatility", standard_deviation * annual_scale)
        sharpe = _valid_metric("sharpe_ratio", mean / standard_deviation * annual_scale)

    downside_sum = sum(
        (item if item < Decimal("0") else Decimal("0")) ** 2 for item in excess
    )
    downside_deviation = (downside_sum / Decimal(len(excess))).sqrt()
    sortino = (
        _metric("sortino_ratio", MetricStatus.UNDEFINED, "downside deviation is zero")
        if downside_deviation == Decimal("0")
        else _valid_metric(
            "sortino_ratio",
            mean / downside_deviation * _decimal_sqrt(Decimal(rules.annualization_factor)),
        )
    )
    return volatility, sharpe, sortino


def _unavailable_metrics(
    rules: PerformanceConfig,
    status: MetricStatus,
    diagnostic: str,
) -> PerformanceMetrics:
    """Build a complete metric shape without inventing numeric values."""

    names = (
        "initial_equity",
        "final_equity",
        "total_pnl",
        "total_return",
        "annualized_return",
        "annualized_volatility",
        "max_drawdown",
        "sharpe_ratio",
        "sortino_ratio",
        "calmar_ratio",
    )
    metrics = {name: _metric(name, status, diagnostic) for name in names}
    return PerformanceMetrics(
        status=status,
        initial_equity=metrics["initial_equity"],
        final_equity=metrics["final_equity"],
        total_pnl=metrics["total_pnl"],
        total_return=metrics["total_return"],
        annualized_return=metrics["annualized_return"],
        daily_returns=(),
        annualized_volatility=metrics["annualized_volatility"],
        max_drawdown=metrics["max_drawdown"],
        sharpe_ratio=metrics["sharpe_ratio"],
        sortino_ratio=metrics["sortino_ratio"],
        calmar_ratio=metrics["calmar_ratio"],
        drawdown_peak_day=None,
        drawdown_trough_day=None,
        sampling_strategy=rules.sampling_strategy,
        annualization_factor=rules.annualization_factor,
        risk_free_annual_rate=rules.risk_free_annual_rate,
        rules_version=rules.rules_version,
        decimal_precision=rules.decimal_precision,
        rounding=rules.rounding,
        diagnostics=(diagnostic,),
    )


def _validate_daily_curve(curve: tuple[DailyEquityPoint, ...]) -> None:
    """Validate ordering without deriving trading days from timestamps."""

    previous_day: date | None = None
    previous_as_of: datetime | None = None
    for point in curve:
        if previous_day is not None and point.trading_day <= previous_day:
            raise ValueError("daily equity trading days must be strictly increasing")
        if previous_as_of is not None and point.as_of <= previous_as_of:
            raise ValueError("daily equity timestamps must be strictly increasing")
        previous_day = point.trading_day
        previous_as_of = point.as_of


def _annualized_growth(
    initial: Decimal,
    final: Decimal,
    periods: int,
    rules: PerformanceConfig,
) -> Decimal:
    """Annualize a positive equity ratio with Decimal logarithms."""

    if periods <= 0:
        raise ValueError("periods must be positive")
    ratio = final / initial
    return _power(
        ratio,
        Decimal(rules.annualization_factor) / Decimal(periods),
        rules.decimal_precision,
        rules.rounding,
    ) - Decimal("1")


def _power(base: Decimal, exponent: Decimal, precision: int, rounding: str) -> Decimal:
    """Compute a positive Decimal power under the recorded context."""

    if base <= Decimal("0"):
        raise ValueError("power base must be positive")
    with localcontext() as context:
        context.prec = precision
        context.rounding = rounding
        return (base.ln() * exponent).exp()


def _decimal_sqrt(value: Decimal) -> Decimal:
    """Return a non-negative Decimal square root."""

    if value < Decimal("0"):
        raise ValueError("square-root input must not be negative")
    return value.sqrt()


def _valid_metric(name: str, value: Decimal) -> MetricValue:
    """Create a valid finite metric."""

    return MetricValue(name=name, status=MetricStatus.VALID, value=value)


def _metric(name: str, status: MetricStatus, diagnostic: str = "") -> MetricValue:
    """Create a non-numeric metric with an explicit status."""

    return MetricValue(name=name, status=status, diagnostic=diagnostic)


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
