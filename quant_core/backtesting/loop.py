"""Minimal strategy evaluation loop driven by availability events."""

from dataclasses import dataclass

from quant_core.backtesting.clock import AvailabilityEventClock, MarketDataAvailable
from quant_core.research.datasets import ResearchDataset
from quant_core.strategies.interfaces import Strategy, StrategyContext, StrategySignal


@dataclass(frozen=True, slots=True)
class StrategyEvaluation:
    """One point-in-time strategy evaluation, not an order or a fill."""

    event: MarketDataAvailable
    context: StrategyContext
    signal: StrategySignal

    def __post_init__(self) -> None:
        """Ensure the signal belongs to the event and its point-in-time context."""

        if self.signal.instrument != self.event.bar.instrument:
            raise ValueError("strategy signal instrument does not match event bar")
        if self.signal.as_of != self.event.event_time:
            raise ValueError("strategy signal time must equal event availability time")
        if self.context.as_of != self.event.event_time:
            raise ValueError("strategy context time must equal event availability time")


@dataclass(frozen=True, slots=True)
class BacktestEventLoop:
    """Evaluate a reusable strategy once for each available market-data event."""

    dataset: ResearchDataset
    strategy: Strategy
    clock: AvailabilityEventClock

    def run(self) -> tuple[StrategyEvaluation, ...]:
        """Return point-in-time evaluations without executing or accounting orders."""

        evaluations: list[StrategyEvaluation] = []
        for event in self.clock:
            context = StrategyContext.from_dataset(
                self.dataset,
                event.bar.instrument,
                event.bar.timeframe,
                as_of=event.event_time,
            )
            if event.bar not in context.bars:
                raise ValueError("event bar is missing from its point-in-time context")
            signal = self.strategy.evaluate(context)
            evaluations.append(StrategyEvaluation(event, context, signal))
        return tuple(evaluations)
