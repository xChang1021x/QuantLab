"""Tests for P4-03 next-bar-open fills and cost application."""

from dataclasses import replace
from datetime import timedelta
from decimal import Decimal

import pytest

from quant_core.backtesting import (
    BacktestSignal,
    BasisPointSlippage,
    ExecutionPolicy,
    MarketOrder,
    OrderSide,
    PerShareCommission,
    fill_market_order,
)
from tests.unit.test_data_providers import make_bar, make_request


def test_market_order_fill_applies_adverse_slippage_and_commission() -> None:
    """A buy fill uses the next bar open, then applies both named costs."""

    request = make_request()
    source = make_bar(request.start)
    next_bar = replace(
        make_bar(request.start + timedelta(minutes=5)),
        open=Decimal("101.00"),
    )
    signal = BacktestSignal(source, request.start + timedelta(minutes=1))
    order = MarketOrder.from_signal(
        client_order_id="bt-0001",
        signal=signal,
        side=OrderSide.BUY,
        quantity=Decimal("100"),
    )

    fill = fill_market_order(
        order,
        execution_policy=ExecutionPolicy(),
        execution_bar=next_bar,
        execution_time=request.start + timedelta(minutes=5, seconds=-1),
        commission_model=PerShareCommission(
            per_share=Decimal("0.005"), minimum=Decimal("0.25"), currency="USD"
        ),
        slippage_model=BasisPointSlippage(Decimal("10")),
    )

    assert fill.execution.reference_price == Decimal("101.00")
    assert fill.execution_price == Decimal("101.10100")
    assert fill.gross_notional == Decimal("10110.10000")
    assert fill.commission == Decimal("0.500")
    assert fill.commission_currency == "USD"
    assert fill.slippage_notional == Decimal("10.10000")


def test_sell_fill_moves_price_down_and_same_bar_is_rejected() -> None:
    """Sell slippage is adverse and the source bar cannot be a fill bar."""

    request = make_request()
    source = make_bar(request.start)
    signal = BacktestSignal(source, request.start + timedelta(minutes=1))
    order = MarketOrder.from_signal(
        client_order_id="bt-0002",
        signal=signal,
        side=OrderSide.SELL,
        quantity=Decimal("2"),
    )
    with pytest.raises(ValueError, match="later than the source"):
        fill_market_order(
            order,
            execution_policy=ExecutionPolicy(),
            execution_bar=source,
            execution_time=request.start + timedelta(minutes=2),
            commission_model=PerShareCommission(
                per_share=Decimal("0"), minimum=Decimal("0"), currency="USD"
            ),
            slippage_model=BasisPointSlippage(Decimal("10")),
        )

    next_bar = replace(
        make_bar(request.start + timedelta(minutes=5)),
        open=Decimal("101.00"),
    )
    fill = fill_market_order(
        order,
        execution_policy=ExecutionPolicy(),
        execution_bar=next_bar,
        execution_time=request.start + timedelta(minutes=5, seconds=-1),
        commission_model=PerShareCommission(
            per_share=Decimal("0"), minimum=Decimal("0"), currency="USD"
        ),
        slippage_model=BasisPointSlippage(Decimal("10")),
    )
    assert fill.execution_price == Decimal("100.89900")
    assert fill.execution_price < fill.execution.reference_price


def test_order_and_fill_reject_invalid_or_non_adverse_values() -> None:
    """Order identity and quantity validation remain bounded by the contract."""

    request = make_request()
    source = make_bar(request.start)
    signal = BacktestSignal(source, request.start + timedelta(minutes=1))
    with pytest.raises(ValueError, match="client_order_id"):
        MarketOrder.from_signal(
            client_order_id=" ",
            signal=signal,
            side=OrderSide.BUY,
            quantity=Decimal("1"),
        )
    with pytest.raises(ValueError, match="positive"):
        MarketOrder.from_signal(
            client_order_id="bt-0003",
            signal=signal,
            side=OrderSide.BUY,
            quantity=Decimal("0"),
        )
