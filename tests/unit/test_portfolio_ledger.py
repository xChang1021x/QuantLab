"""Tests for the P4-04 long-only cash-account portfolio ledger."""

from dataclasses import replace
from datetime import timedelta
from decimal import Decimal

import pytest

from quant_core.backtesting import (
    BacktestSignal,
    BasisPointSlippage,
    EventOrderError,
    ExecutionPolicy,
    FillConflictError,
    FutureValuationPriceError,
    InsufficientCashError,
    InsufficientPositionError,
    MarketOrder,
    MarketOrderFill,
    OrderSide,
    PerShareCommission,
    PortfolioLedger,
    ValuationCompleteness,
    ValuationPrice,
    fill_market_order,
)
from quant_core.data import Instrument
from tests.unit.test_data_providers import make_bar, make_request


def _fill(
    *,
    fill_id: str,
    side: OrderSide,
    quantity: str,
    price: str,
    minute: int,
    commission: str = "1",
    instrument: Instrument | None = None,
) -> MarketOrderFill:
    """Build a deterministic next-bar fill for ledger tests."""

    request = make_request()
    source = make_bar(request.start)
    if instrument is not None:
        source = replace(source, instrument=instrument)
    execution_timestamp = request.start + timedelta(minutes=minute)
    execution_price = Decimal(price)
    execution_bar = replace(
        source,
        timestamp=execution_timestamp,
        available_at=execution_timestamp + timedelta(seconds=1),
        open=execution_price,
        high=max(source.high, execution_price, source.close),
        low=min(source.low, execution_price, source.close),
    )
    signal = BacktestSignal(source, request.start + timedelta(seconds=2))
    order = MarketOrder.from_signal(
        client_order_id=f"order-{fill_id}",
        signal=signal,
        side=side,
        quantity=Decimal(quantity),
    )
    return fill_market_order(
        order,
        execution_policy=ExecutionPolicy(),
        execution_bar=execution_bar,
        execution_time=execution_timestamp - timedelta(seconds=1),
        commission_model=PerShareCommission(
            per_share=Decimal("0"),
            minimum=Decimal(commission),
            currency="USD",
        ),
        slippage_model=BasisPointSlippage(Decimal("0")),
        fill_id=fill_id,
    )


def test_initial_account_state_is_empty_usd_cash() -> None:
    """A new ledger starts with positive USD cash and no positions."""

    snapshot = PortfolioLedger(Decimal("50000")).snapshot()

    assert snapshot.cash == Decimal("50000")
    assert snapshot.base_currency == "USD"
    assert snapshot.positions == ()
    assert snapshot.realized_pnl == Decimal("0")
    assert snapshot.processed_fill_ids == ()


def test_independent_buys_use_moving_weighted_average_and_commission_cost() -> None:
    """Two buys produce the specified weighted cost basis."""

    ledger = PortfolioLedger(Decimal("50000"))
    ledger.apply_fill(
        _fill(fill_id="buy-1", side=OrderSide.BUY, quantity="100", price="100", minute=5)
    )
    snapshot = ledger.apply_fill(
        _fill(fill_id="buy-2", side=OrderSide.BUY, quantity="100", price="110", minute=10)
    )

    position = snapshot.position_for(make_request().instrument)
    assert position is not None
    assert position.quantity == Decimal("200")
    assert position.cost_basis == Decimal("21002")
    assert position.average_cost == Decimal("105.01")
    assert snapshot.cash == Decimal("28998")


def test_partial_and_full_close_preserve_realized_pnl_and_zero_residual() -> None:
    """Partial close realizes P&L; full close clears quantity and cost basis."""

    ledger = PortfolioLedger(Decimal("50000"))
    ledger.apply_fill(
        _fill(fill_id="buy-1", side=OrderSide.BUY, quantity="100", price="100", minute=5)
    )
    ledger.apply_fill(
        _fill(fill_id="buy-2", side=OrderSide.BUY, quantity="100", price="110", minute=10)
    )
    partial = ledger.apply_fill(
        _fill(fill_id="sell-1", side=OrderSide.SELL, quantity="80", price="120", minute=15)
    )

    position = partial.position_for(make_request().instrument)
    assert position is not None
    assert position.quantity == Decimal("120")
    assert position.cost_basis == Decimal("12601.20")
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
    assert valuation.market_value == Decimal("14400")
    assert valuation.equity == Decimal("52997")
    assert valuation.unrealized_pnl == Decimal("1798.80")
    assert valuation.total_pnl == Decimal("2997.00")

    closed = ledger.apply_fill(
        _fill(fill_id="sell-2", side=OrderSide.SELL, quantity="120", price="120", minute=20)
    )
    assert closed.position_for(make_request().instrument) is None
    assert closed.realized_pnl == Decimal("2996.00")
    assert closed.cash == Decimal("52996")


def test_reopen_after_full_close_starts_new_cost_basis() -> None:
    """A new position after a full close does not inherit stale basis."""

    ledger = PortfolioLedger(Decimal("1000"))
    ledger.apply_fill(
        _fill(
            fill_id="buy-1",
            side=OrderSide.BUY,
            quantity="2",
            price="100",
            minute=5,
            commission="1",
        )
    )
    ledger.apply_fill(
        _fill(
            fill_id="sell-1",
            side=OrderSide.SELL,
            quantity="2",
            price="110",
            minute=10,
            commission="1",
        )
    )
    reopened = ledger.apply_fill(
        _fill(
            fill_id="buy-2",
            side=OrderSide.BUY,
            quantity="1",
            price="90",
            minute=15,
            commission="1",
        )
    )

    position = reopened.position_for(make_request().instrument)
    assert position is not None
    assert position.quantity == Decimal("1")
    assert position.cost_basis == Decimal("91")
    assert reopened.realized_pnl == Decimal("18")


def test_rejects_cash_shortfall_oversell_and_no_position_without_mutation() -> None:
    """All constraint failures are atomic and leave the prior snapshot unchanged."""

    ledger = PortfolioLedger(Decimal("100"))
    before = ledger.snapshot()
    with pytest.raises(InsufficientCashError):
        ledger.apply_fill(
            _fill(fill_id="too-expensive", side=OrderSide.BUY, quantity="2", price="100", minute=5)
        )
    assert ledger.snapshot() == before

    with pytest.raises(InsufficientPositionError):
        ledger.apply_fill(
            _fill(fill_id="no-position", side=OrderSide.SELL, quantity="1", price="100", minute=10)
        )
    assert ledger.snapshot() == before

    ledger.apply_fill(
        _fill(fill_id="buy", side=OrderSide.BUY, quantity="1", price="50", minute=15)
    )
    before_oversell = ledger.snapshot()
    with pytest.raises(InsufficientPositionError):
        ledger.apply_fill(
            _fill(fill_id="oversell", side=OrderSide.SELL, quantity="2", price="60", minute=20)
        )
    assert ledger.snapshot() == before_oversell


def test_duplicate_fill_is_idempotent_and_conflicting_id_is_rejected() -> None:
    """The same fill ID is not applied twice and cannot change meaning."""

    ledger = PortfolioLedger(Decimal("1000"))
    fill = _fill(fill_id="same", side=OrderSide.BUY, quantity="1", price="100", minute=5)
    first = ledger.apply_fill(fill)
    duplicate = ledger.apply_fill(fill)
    assert duplicate == first
    assert len(ledger.fills) == 1

    conflict = replace(fill, execution_price=Decimal("101"))
    with pytest.raises(FillConflictError):
        ledger.apply_fill(conflict)
    assert ledger.snapshot() == first


def test_event_order_is_monotonic_and_same_inputs_are_deterministic() -> None:
    """New events cannot roll back time; equal input sequences reproduce state."""

    first = _fill(fill_id="a", side=OrderSide.BUY, quantity="1", price="100", minute=5)
    earlier = _fill(fill_id="b", side=OrderSide.BUY, quantity="1", price="100", minute=4)
    left = PortfolioLedger(Decimal("1000"))
    right = PortfolioLedger(Decimal("1000"))
    left.apply_fill(first)
    right.apply_fill(first)
    with pytest.raises(EventOrderError):
        left.apply_fill(earlier)
    assert left.snapshot() == right.snapshot()


def test_multi_asset_valuation_records_prices_and_pnl() -> None:
    """Multiple instruments are valued with their own available raw prices."""

    aapl = Instrument("AAPL", "NASDAQ")
    ledger = PortfolioLedger(Decimal("50000"))
    ledger.apply_fill(
        _fill(
            fill_id="spy-buy",
            side=OrderSide.BUY,
            quantity="10",
            price="100",
            minute=5,
        )
    )
    ledger.apply_fill(
        _fill(
            fill_id="aapl-buy",
            side=OrderSide.BUY,
            quantity="5",
            price="200",
            minute=10,
            instrument=aapl,
        )
    )
    valuation_time = make_request().start + timedelta(minutes=20)
    valuation = ledger.valuate(
        {
            make_request().instrument: ValuationPrice(
                make_request().instrument,
                Decimal("120"),
                valuation_time - timedelta(minutes=1),
                valuation_time,
            ),
            aapl: ValuationPrice(
                aapl,
                Decimal("190"),
                valuation_time - timedelta(minutes=1),
                valuation_time,
            ),
        },
        as_of=valuation_time,
    )

    assert valuation.completeness is ValuationCompleteness.COMPLETE
    assert valuation.market_value == Decimal("2150")
    assert valuation.equity == Decimal("50148")
    assert valuation.unrealized_pnl == Decimal("148")
    assert valuation.total_pnl == Decimal("148")


def test_missing_and_future_prices_are_explicitly_handled() -> None:
    """Missing prices never become zero and future prices are rejected."""

    aapl = Instrument("AAPL", "NASDAQ")
    ledger = PortfolioLedger(Decimal("1000"))
    ledger.apply_fill(
        _fill(
            fill_id="aapl-buy",
            side=OrderSide.BUY,
            quantity="1",
            price="100",
            minute=5,
            instrument=aapl,
        )
    )
    valuation_time = make_request().start + timedelta(minutes=10)
    missing = ledger.valuate({}, as_of=valuation_time)
    assert missing.completeness is ValuationCompleteness.INCOMPLETE
    assert missing.market_value is None
    assert missing.equity is None
    assert missing.missing_instruments == (aapl,)

    future_price = ValuationPrice(
        aapl,
        Decimal("110"),
        valuation_time + timedelta(seconds=1),
        valuation_time + timedelta(seconds=2),
    )
    with pytest.raises(FutureValuationPriceError):
        ledger.valuate({aapl: future_price}, as_of=valuation_time)


def test_slippage_is_not_reapplied_by_the_ledger() -> None:
    """The ledger books the fill price and never subtracts slippage again."""

    request = make_request()
    source = make_bar(request.start)
    execution_time = request.start + timedelta(minutes=5)
    execution_bar = replace(
        source,
        timestamp=execution_time,
        available_at=execution_time + timedelta(seconds=1),
        open=Decimal("100"),
        high=Decimal("101"),
    )
    signal = BacktestSignal(source, request.start + timedelta(seconds=2))
    fill = fill_market_order(
        MarketOrder.from_signal(
            client_order_id="order-slippage",
            signal=signal,
            side=OrderSide.BUY,
            quantity=Decimal("1"),
        ),
        execution_policy=ExecutionPolicy(),
        execution_bar=execution_bar,
        execution_time=execution_time - timedelta(seconds=1),
        commission_model=PerShareCommission(
            per_share=Decimal("0"), minimum=Decimal("0"), currency="USD"
        ),
        slippage_model=BasisPointSlippage(Decimal("100")),
        fill_id="slippage",
    )
    ledger = PortfolioLedger(Decimal("1000"))
    snapshot = ledger.apply_fill(fill)
    assert snapshot.cash == Decimal("899.00")


def test_decimal_close_has_no_cost_basis_residual() -> None:
    """Full close explicitly zeros quantity and cost basis after Decimal math."""

    ledger = PortfolioLedger(Decimal("1000"))
    ledger.apply_fill(
        _fill(
            fill_id="buy",
            side=OrderSide.BUY,
            quantity="3",
            price="100.01",
            minute=5,
            commission="0.01",
        )
    )
    closed = ledger.apply_fill(
        _fill(
            fill_id="sell",
            side=OrderSide.SELL,
            quantity="3",
            price="100.02",
            minute=10,
            commission="0.01",
        )
    )
    assert closed.positions == ()
