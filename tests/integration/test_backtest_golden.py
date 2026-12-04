"""Independent hand-calculated Golden Tests for P4-06-06 acceptance."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from quant_core.backtesting import (
    BacktestRunner,
    BacktestRunnerError,
    MetricStatus,
    OrderSide,
    PortfolioLedger,
    ValuationCompleteness,
    ValuationPrice,
)
from quant_core.data import Instrument
from tests.integration.test_backtest_runner import _inputs
from tests.unit.test_data_providers import make_request
from tests.unit.test_portfolio_ledger import _fill

SPY = Instrument("SPY", "NYSE")


def test_golden_a_runner_matches_independent_buy_and_flat_calculation() -> None:
    """Compare every important buy/flat output with manually fixed Decimal values."""

    inputs, _ = _inputs()
    run = BacktestRunner(inputs).run()
    buy, sell = (outcome.fill for outcome in run.execution_outcomes)
    assert buy is not None
    assert sell is not None

    assert buy.execution_price == Decimal("100.100")
    assert buy.gross_notional == Decimal("1001.000")
    assert buy.commission == Decimal("1.000")
    assert buy.slippage_notional == Decimal("1.000")
    assert sell.execution_price == Decimal("109.890")
    assert sell.gross_notional == Decimal("1098.900")
    assert sell.commission == Decimal("1.000")
    assert sell.slippage_notional == Decimal("1.100")

    after_buy = run.curve_recording.event_audits[0]
    buy_position = after_buy.snapshot.position_for(SPY)
    assert buy_position is not None
    assert after_buy.cash == Decimal("8998.000")
    assert buy_position.quantity == Decimal("10")
    assert buy_position.cost_basis == Decimal("1002.000")
    assert buy_position.average_cost == Decimal("100.200")
    assert after_buy.equity == Decimal("9998.000")

    after_sell = run.curve_recording.event_audits[1]
    assert after_sell.cash == Decimal("10095.900")
    assert after_sell.snapshot.positions == ()
    assert after_sell.realized_pnl == Decimal("95.900")
    assert after_sell.unrealized_pnl == Decimal("0")
    assert after_sell.equity == Decimal("10095.900")
    assert after_sell.total_pnl == Decimal("95.900")

    assert run.result.performance.initial_equity.value == Decimal("10000")
    assert run.result.performance.final_equity.value == Decimal("10095.900")
    assert run.result.performance.total_pnl.value == Decimal("95.900")
    assert run.result.performance.total_return.value == Decimal("0.0095900")
    assert run.result.performance.max_drawdown.value == Decimal("0")
    assert run.result.performance.sharpe_ratio.status is MetricStatus.INSUFFICIENT_DATA
    assert run.result.performance.sortino_ratio.status is MetricStatus.INSUFFICIENT_DATA
    assert run.result.performance.calmar_ratio.status is MetricStatus.UNDEFINED

    assert run.result.trade_statistics.total_fills == 2
    assert run.result.trade_statistics.buy_fills == 1
    assert run.result.trade_statistics.sell_fills == 1
    assert run.result.trade_statistics.sell_event_win_rate.value == Decimal("1")
    assert run.result.trade_statistics.gross_profit.value == Decimal("95.900")
    assert run.result.trade_statistics.profit_factor.status is MetricStatus.UNDEFINED
    assert run.result.cost_statistics.total_commission.value == Decimal("2.000")
    assert run.result.cost_statistics.total_slippage_cost.value == Decimal("2.100")
    assert run.result.cost_statistics.total_transaction_costs.value == Decimal("4.100")

    assert tuple(point.equity for point in run.curve_recording.event_points) == (
        Decimal("9998.000"),
        Decimal("10095.900"),
    )
    assert tuple(point.equity for point in run.curve_recording.daily_points) == (
        Decimal("10000.000"),
        Decimal("10095.900"),
    )
    assert all(
        point.valuation_status is MetricStatus.VALID
        for point in run.curve_recording.event_points
    )
    assert all(
        point.valuation_status is MetricStatus.VALID
        for point in run.curve_recording.daily_points
    )


def test_golden_b_ledger_partial_sell_matches_p4_04_calculation() -> None:
    """Keep the approved quantity-aware partial-sell proof at ledger level."""

    ledger = PortfolioLedger(Decimal("50000"))
    ledger.apply_fill(
        _fill(fill_id="golden-buy-1", side=OrderSide.BUY, quantity="100", price="100", minute=5)
    )
    ledger.apply_fill(
        _fill(fill_id="golden-buy-2", side=OrderSide.BUY, quantity="100", price="110", minute=10)
    )
    partial = ledger.apply_fill(
        _fill(fill_id="golden-sell-1", side=OrderSide.SELL, quantity="80", price="120", minute=15)
    )
    position = partial.position_for(make_request().instrument)
    assert position is not None
    assert position.quantity == Decimal("120")
    assert position.cost_basis == Decimal("12601.20")
    assert position.average_cost == Decimal("105.01")
    assert partial.cash == Decimal("38597")
    assert partial.realized_pnl == Decimal("1198.20")

    valuation_time = make_request().start + timedelta(minutes=16)
    valuation = ledger.valuate(
        {
            make_request().instrument: ValuationPrice(
                make_request().instrument,
                Decimal("120"),
                valuation_time - timedelta(seconds=1),
                valuation_time,
            )
        },
        as_of=valuation_time,
    )
    assert valuation.completeness is ValuationCompleteness.COMPLETE
    assert valuation.market_value == Decimal("14400")
    assert valuation.equity == Decimal("52997")
    assert valuation.unrealized_pnl == Decimal("1798.80")
    assert valuation.total_pnl == Decimal("2997.00")


def test_golden_determinism_compares_canonical_outputs_not_result_ids() -> None:
    """Equivalent runs share all deterministic outputs but get separate IDs."""

    first_inputs, _ = _inputs()
    second_inputs, _ = _inputs()
    first = BacktestRunner(first_inputs).run()
    second = BacktestRunner(second_inputs).run()
    assert first.result.run_fingerprint == second.result.run_fingerprint
    assert first.result.result_digest == second.result.result_digest
    assert first.result.result_id != second.result.result_id
    assert first.result.event_equity_curve == second.result.event_equity_curve
    assert first.result.daily_equity_curve == second.result.daily_equity_curve
    assert first.result.performance == second.result.performance
    assert tuple(
        (outcome.order_id, outcome.fill_id, outcome.fill.execution_price if outcome.fill else None)
        for outcome in first.execution_outcomes
    ) == tuple(
        (outcome.order_id, outcome.fill_id, outcome.fill.execution_price if outcome.fill else None)
        for outcome in second.execution_outcomes
    )

    changed_config = replace(first_inputs.config, engine_version="0.1.1")
    assert changed_config.canonical_json != first_inputs.config.canonical_json


def test_golden_failure_rejects_out_of_scope_valuation_before_run() -> None:
    """A failed input validation raises instead of producing a pseudo-result."""

    inputs, _ = _inputs()
    foreign = Instrument("QQQ", "NASDAQ")
    invalid_inputs = replace(
        inputs,
        valuation_prices=(
            ValuationPrice(
                foreign,
                Decimal("400"),
                datetime(2026, 1, 5, 21, tzinfo=UTC),
                datetime(2026, 1, 5, 21, tzinfo=UTC),
            ),
        ),
    )
    with pytest.raises(BacktestRunnerError, match="outside the backtest scope"):
        BacktestRunner(invalid_inputs)
