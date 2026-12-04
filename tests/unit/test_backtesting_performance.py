"""Tests for P4-05 performance, benchmark, trade, and result contracts."""

from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest

from quant_core.backtesting import (
    BacktestResult,
    BacktestResultId,
    BacktestRunIdentity,
    BenchmarkConfig,
    BenchmarkPriceType,
    BenchmarkSample,
    DailyEquityPoint,
    EventEquityPoint,
    FutureBenchmarkPriceError,
    LedgerPolicy,
    MetricStatus,
    OrderSide,
    PerformanceConfig,
    PortfolioLedger,
    calculate_benchmark,
    calculate_performance,
)
from quant_core.strategies import StrategyRunIdentity
from tests.unit.test_backtesting_contracts import _config
from tests.unit.test_portfolio_ledger import _fill


def _daily(values: tuple[str, ...]) -> tuple[DailyEquityPoint, ...]:
    """Build explicit consecutive samples without deriving dates from UTC."""

    start = date(2024, 1, 2)
    as_of = datetime(2024, 1, 2, 21, tzinfo=UTC)
    return tuple(
        DailyEquityPoint(
            trading_day=start + timedelta(days=index),
            as_of=as_of + timedelta(days=index),
            equity=Decimal(value),
        )
        for index, value in enumerate(values)
    )


def test_independent_daily_curve_matches_hand_calculated_return_and_drawdown() -> None:
    """The independent curve produces 5.6% total return and 20% drawdown."""

    metrics = calculate_performance(_daily(("10000", "11000", "8800", "10560")))

    assert metrics.status is MetricStatus.VALID
    assert metrics.total_return.value == Decimal("0.056")
    assert metrics.max_drawdown.value == Decimal("0.2")
    assert tuple(item.value for item in metrics.daily_returns) == (
        Decimal("0.1"),
        Decimal("-0.2"),
        Decimal("0.2"),
    )
    assert metrics.drawdown_peak_day == date(2024, 1, 3)
    assert metrics.drawdown_trough_day == date(2024, 1, 4)


def test_zero_volatility_and_single_period_metrics_are_explicit() -> None:
    """Zero denominators and short curves are never represented by fake zeros."""

    constant = calculate_performance(_daily(("100", "100", "100")))
    single = calculate_performance(_daily(("100",)))

    assert constant.annualized_volatility.status is MetricStatus.UNDEFINED
    assert constant.sharpe_ratio.status is MetricStatus.UNDEFINED
    assert constant.sortino_ratio.status is MetricStatus.UNDEFINED
    assert single.total_return.value == Decimal("0")
    assert single.annualized_return.status is MetricStatus.INSUFFICIENT_DATA
    assert single.max_drawdown.value == Decimal("0")


def test_incomplete_and_invalid_daily_samples_are_not_filled() -> None:
    """Incomplete data is explicit and duplicate samples are rejected."""

    incomplete = _daily(("100", "110"))
    incomplete = (incomplete[0], replace(incomplete[1], complete=False))
    metrics = calculate_performance(incomplete)
    assert metrics.status is MetricStatus.INCOMPLETE
    assert metrics.total_return.value is None

    duplicate = (
        incomplete[0],
        replace(incomplete[0], as_of=incomplete[0].as_of + timedelta(days=1)),
    )
    with pytest.raises(ValueError, match="strictly increasing"):
        calculate_performance(duplicate)


def test_benchmark_requires_exact_alignment_and_rejects_future_values() -> None:
    """Benchmarks cannot be forward-filled or consume future prices."""

    curve = _daily(("10000", "11000", "10500"))
    config = BenchmarkConfig(
        instrument=_config().instruments[0],
        data_version="benchmark-v1",
        start=curve[0].trading_day,
        end=curve[-1].trading_day,
        initial_capital=Decimal("10000"),
        price_type=BenchmarkPriceType.PRICE_ONLY,
    )
    samples = tuple(
        BenchmarkSample(
            trading_day=point.trading_day,
            price=Decimal(str(value)),
            price_time=point.as_of - timedelta(minutes=1),
            available_at=point.as_of,
        )
        for point, value in zip(curve, ("100", "105", "110"), strict=True)
    )
    benchmark = calculate_benchmark(
        curve,
        samples,
        config=config,
        strategy_total_return=calculate_performance(curve).total_return,
    )
    assert benchmark.status is MetricStatus.VALID
    assert benchmark.total_return.value == Decimal("0.1")

    missing = calculate_benchmark(curve, samples[:-1], config=config)
    assert missing.status is MetricStatus.INCOMPLETE
    future = replace(samples[1], available_at=curve[1].as_of + timedelta(seconds=1))
    with pytest.raises(FutureBenchmarkPriceError):
        calculate_benchmark(curve, (samples[0], future, samples[2]), config=config)


def test_run_identity_includes_performance_and_benchmark_rules() -> None:
    """Sampling, risk-free, and benchmark assumptions change the run fingerprint."""

    base = _config()
    baseline = BacktestRunIdentity(base).run_fingerprint
    changed_rules = replace(
        base,
        performance_config=PerformanceConfig(
            annualization_factor=365,
            risk_free_annual_rate=Decimal("0.01"),
        ),
    )
    benchmark = BenchmarkConfig(
        instrument=base.instruments[0],
        data_version="benchmark-v1",
        start=date(2024, 1, 2),
        end=date(2024, 1, 3),
        initial_capital=Decimal("10000"),
    )
    changed_benchmark = replace(base, benchmark_config=benchmark)
    assert BacktestRunIdentity(changed_rules).run_fingerprint != baseline
    assert BacktestRunIdentity(changed_benchmark).run_fingerprint != baseline


def test_trade_and_cost_statistics_use_ledger_entries() -> None:
    """Sell-event statistics and costs are derived from accepted atomic entries."""

    ledger = PortfolioLedger(Decimal("50000"))
    ledger.apply_fill(
        _fill(
            fill_id="buy", side=OrderSide.BUY, quantity="100", price="100", minute=5, commission="0"
        )
    )
    ledger.apply_fill(
        _fill(
            fill_id="win",
            side=OrderSide.SELL,
            quantity="20",
            price="120",
            minute=10,
            commission="0",
        )
    )
    ledger.apply_fill(
        _fill(
            fill_id="loss",
            side=OrderSide.SELL,
            quantity="20",
            price="80",
            minute=15,
            commission="0",
        )
    )
    ledger.apply_fill(
        _fill(
            fill_id="flat",
            side=OrderSide.SELL,
            quantity="20",
            price="100",
            minute=20,
            commission="0",
        )
    )

    from quant_core.backtesting import calculate_cost_statistics, calculate_trade_statistics

    trades = calculate_trade_statistics(ledger.entries)
    costs = calculate_cost_statistics(ledger.entries, initial_capital=Decimal("50000"))
    assert trades.winning_sell_events == 1
    assert trades.losing_sell_events == 1
    assert trades.breakeven_sell_events == 1
    assert trades.sell_event_win_rate.value == Decimal("1") / Decimal("3")
    assert trades.gross_profit.value == Decimal("400")
    assert trades.gross_loss.value == Decimal("400")
    assert trades.profit_factor.value == Decimal("1")
    assert costs.total_commission.value == Decimal("0")
    assert costs.total_transaction_costs.value == Decimal("0")


def test_result_acceptance_example_preserves_equity_and_excludes_result_id_from_digest() -> None:
    """The ledger acceptance example is reflected without double deducting costs."""

    config = _config(initial_capital=Decimal("50000"))
    identity = BacktestRunIdentity(config)
    strategy_identity = StrategyRunIdentity(config.strategy, config.dataset_id, config.data_version)
    ledger = PortfolioLedger(Decimal("50000"), policy=LedgerPolicy())
    ledger.apply_fill(
        _fill(fill_id="buy-1", side=OrderSide.BUY, quantity="100", price="100", minute=5)
    )
    ledger.apply_fill(
        _fill(fill_id="buy-2", side=OrderSide.BUY, quantity="100", price="110", minute=10)
    )
    ledger.apply_fill(
        _fill(fill_id="sell-1", side=OrderSide.SELL, quantity="80", price="120", minute=15)
    )
    start = _daily(("50000", "52997"))
    event_curve = tuple(EventEquityPoint(point.as_of, point.equity) for point in start)
    first = BacktestResult.build(
        run_identity=identity,
        strategy_run_identity=strategy_identity,
        event_equity_curve=event_curve,
        daily_equity_curve=start,
        ledger_entries=ledger.entries,
    )
    second = BacktestResult.build(
        run_identity=identity,
        strategy_run_identity=strategy_identity,
        event_equity_curve=event_curve,
        daily_equity_curve=start,
        ledger_entries=ledger.entries,
        result_id=BacktestResultId.create(identity.run_fingerprint),
    )
    assert first.performance.total_pnl.value == Decimal("2997")
    assert first.performance.total_return.value == Decimal("0.05994")
    assert first.cost_statistics.total_commission.value == Decimal("3")
    assert first.result_id.value != second.result_id.value
    assert first.result_digest == second.result_digest


def test_slippage_cost_is_recorded_once_and_changes_digest() -> None:
    """A changed recorded fill cost changes output identity without re-deduction."""

    config = _config(initial_capital=Decimal("1000"))
    identity = BacktestRunIdentity(config)
    strategy_identity = StrategyRunIdentity(config.strategy, config.dataset_id, config.data_version)
    fill = _fill(
        fill_id="buy", side=OrderSide.BUY, quantity="1", price="100", minute=5, commission="0"
    )
    ledger = PortfolioLedger(Decimal("1000"))
    ledger.apply_fill(fill)
    curve = _daily(("1000", "1000"))
    baseline = BacktestResult.build(
        run_identity=identity,
        strategy_run_identity=strategy_identity,
        event_equity_curve=(EventEquityPoint(curve[0].as_of, curve[0].equity),),
        daily_equity_curve=curve,
        ledger_entries=ledger.entries,
    )
    changed_fill = replace(
        fill,
        execution_price=Decimal("101"),
        gross_notional=Decimal("101"),
        slippage_notional=Decimal("1"),
    )
    changed_ledger = PortfolioLedger(Decimal("1000"))
    changed_ledger.apply_fill(changed_fill)
    changed = BacktestResult.build(
        run_identity=identity,
        strategy_run_identity=strategy_identity,
        event_equity_curve=(EventEquityPoint(curve[0].as_of, curve[0].equity),),
        daily_equity_curve=curve,
        ledger_entries=changed_ledger.entries,
    )
    assert baseline.cost_statistics.total_slippage_cost.value == Decimal("0")
    assert changed.cost_statistics.total_slippage_cost.value == Decimal("1")
    assert baseline.result_digest != changed.result_digest
