"""Tests for the P4-02 availability clock and strategy evaluation loop."""

from dataclasses import replace
from datetime import timedelta

import pytest

from quant_core.backtesting import (
    AvailabilityEventClock,
    BacktestEventLoop,
)
from quant_core.data import Instrument
from quant_core.research import InMemoryResearchDataset
from quant_core.strategies import SignalAction, StrategyContext, StrategySignal
from tests.unit.test_data_providers import make_bar, make_request


class RecordingHoldStrategy:
    """Strategy double that records contexts without creating orders."""

    name = "recording_hold"
    version = "1.0.0"

    def __init__(self) -> None:
        self.contexts: list[StrategyContext] = []

    def evaluate(self, context: StrategyContext) -> StrategySignal:
        self.contexts.append(context)
        return StrategySignal(
            instrument=context.instrument,
            action=SignalAction.HOLD,
            as_of=context.as_of,
        )


def test_clock_is_driven_by_availability_and_has_stable_ties() -> None:
    """Availability time drives order and equal times use a documented key."""

    request = make_request()
    later_timestamp = request.start + timedelta(minutes=5)
    first = replace(
        make_bar(request.start),
        available_at=request.start + timedelta(minutes=10),
    )
    later = replace(
        make_bar(later_timestamp),
        available_at=request.start + timedelta(minutes=10),
    )
    other_instrument = replace(
        later,
        instrument=Instrument("AAPL", "NASDAQ"),
    )

    clock = AvailabilityEventClock.from_bars((first, later, other_instrument))

    assert [event.bar.instrument.symbol for event in clock] == ["SPY", "SPY", "AAPL"]
    assert [event.sequence for event in clock] == [0, 1, 2]
    assert all(event.event_time == request.start + timedelta(minutes=10) for event in clock)


def test_clock_interval_is_half_open_and_validates_utc() -> None:
    """Clock filtering uses the same half-open UTC convention as data requests."""

    request = make_request()
    bar = make_bar(request.start)
    clock = AvailabilityEventClock.from_bars((bar,))

    assert clock.events_between(
        start=request.start + timedelta(seconds=1),
        end=request.start + timedelta(seconds=2),
    )
    assert not clock.events_between(
        start=request.start + timedelta(seconds=2),
        end=request.start + timedelta(seconds=3),
    )

    with pytest.raises(ValueError, match="aware UTC"):
        clock.events_between(start=request.start.replace(tzinfo=None))


def test_event_loop_exposes_only_bars_available_at_each_event() -> None:
    """The strategy sees the current bar but not a later unavailable bar."""

    request = make_request()
    first = make_bar(request.start)
    second = replace(
        make_bar(request.start + timedelta(minutes=5)),
        available_at=request.start + timedelta(minutes=10),
    )
    dataset = InMemoryResearchDataset("snapshot", "test-v1", (first, second))
    strategy = RecordingHoldStrategy()
    evaluations = BacktestEventLoop(
        dataset=dataset,
        strategy=strategy,
        clock=AvailabilityEventClock.from_bars((first, second)),
    ).run()

    assert len(evaluations) == 2
    assert evaluations[0].context.bars == (first,)
    assert evaluations[1].context.bars == (first, second)
    assert evaluations[0].signal.as_of == first.available_at
    assert evaluations[1].signal.as_of == second.available_at
    assert len(strategy.contexts) == 2
