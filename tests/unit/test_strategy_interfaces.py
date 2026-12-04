"""Tests for the reusable strategy interface foundation."""

from dataclasses import replace
from datetime import timedelta

import pytest

from quant_core.data import Timeframe
from quant_core.research import InMemoryResearchDataset
from quant_core.strategies import SignalAction, Strategy, StrategyContext, StrategySignal
from tests.unit.test_data_providers import make_bar, make_request


class HoldStrategy:
    """Minimal strategy double that emits intent but no broker order."""

    name = "hold"
    version = "1.0.0"

    def evaluate(self, context: StrategyContext) -> StrategySignal:
        return StrategySignal(
            instrument=context.instrument,
            action=SignalAction.HOLD,
            as_of=context.as_of,
            reason="test strategy",
        )


def test_strategy_context_is_point_in_time_and_reproducible() -> None:
    """Strategy context carries only available bars and dataset identity."""

    request = make_request()
    first = make_bar(request.start)
    second = make_bar(request.start + timedelta(minutes=5))
    dataset = InMemoryResearchDataset("snapshot", "test-v1", (first, second))

    context = StrategyContext.from_dataset(
        dataset,
        request.instrument,
        Timeframe.MINUTE_5,
        as_of=request.start + timedelta(minutes=5),
    )

    assert context.bars == (first,)
    assert context.dataset_id == "snapshot"
    assert context.data_version == "test-v1"


def test_strategy_protocol_returns_intent_not_order() -> None:
    """A strategy can be reused without depending on broker execution."""

    request = make_request()
    dataset = InMemoryResearchDataset(
        "snapshot",
        "test-v1",
        (make_bar(request.start),),
    )
    context = StrategyContext.from_dataset(
        dataset,
        request.instrument,
        request.timeframe,
        as_of=request.start + timedelta(seconds=1),
    )
    strategy: Strategy = HoldStrategy()

    signal = strategy.evaluate(context)

    assert strategy.name == "hold"
    assert strategy.version == "1.0.0"
    assert signal.action is SignalAction.HOLD
    assert signal.instrument == request.instrument
    assert signal.reason == "test strategy"


def test_strategy_context_rejects_unavailable_bars() -> None:
    """Directly constructed contexts cannot smuggle future data to a strategy."""

    request = make_request()
    future_bar = replace(
        make_bar(request.start),
        available_at=request.start + timedelta(minutes=10),
    )

    with pytest.raises(ValueError, match="not available at context as_of"):
        StrategyContext(
            instrument=request.instrument,
            timeframe=request.timeframe,
            as_of=request.start + timedelta(minutes=1),
            bars=(future_bar,),
            dataset_id="snapshot",
            data_version="test-v1",
        )


def test_strategy_signal_requires_utc_decision_time() -> None:
    """Strategy decisions must be timestamped in UTC."""

    request = make_request()

    with pytest.raises(ValueError, match="as_of must be an aware UTC datetime"):
        StrategySignal(
            instrument=request.instrument,
            action=SignalAction.HOLD,
            as_of=request.start.replace(tzinfo=None),
        )
