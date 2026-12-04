"""Pure-Python orchestration of the existing backtest components."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from quant_core.backtesting.analytics import DailyEquityPoint, EventEquityPoint
from quant_core.backtesting.benchmark import BenchmarkSample
from quant_core.backtesting.calendar import ExchangeCalendar, ExchangeSession
from quant_core.backtesting.clock import AvailabilityEventClock, MarketDataAvailable
from quant_core.backtesting.costs import CommissionModel, SlippageModel
from quant_core.backtesting.equity_curve import EquityCurveRecorder, EquityCurveRecording
from quant_core.backtesting.execution_bridge import (
    ExecutionOutcome,
    OpeningEventExecutionBridge,
)
from quant_core.backtesting.execution_events import OpeningEvent
from quant_core.backtesting.identity import BacktestConfig, BacktestRunIdentity
from quant_core.backtesting.ledger import LedgerEntry, PortfolioLedger, ValuationPrice
from quant_core.backtesting.loop import BacktestEventLoop, StrategyEvaluation
from quant_core.backtesting.order_queue import PendingOrderQueue, QueuedOrder
from quant_core.backtesting.position_sizing import (
    OrderResolutionStatus,
    TargetPositionResolver,
)
from quant_core.backtesting.results import BacktestResult
from quant_core.backtesting.scheduler import (
    ExecutionDiagnostic,
    OpeningEventScheduler,
)
from quant_core.backtesting.valuation import PointInTimeValuator
from quant_core.data.contracts import Instrument, MarketBar
from quant_core.research.datasets import ResearchDataset
from quant_core.strategies.interfaces import Strategy
from quant_core.strategies.metadata import StrategyRunIdentity


class BacktestRunnerError(ValueError):
    """Base error for invalid runner inputs or orchestration state."""


@dataclass(frozen=True, slots=True)
class BacktestRunnerInput:
    """All explicit inputs required for one isolated in-memory backtest."""

    config: BacktestConfig
    dataset: ResearchDataset
    strategy_factory: Callable[[], Strategy]
    bars: tuple[MarketBar, ...]
    opening_events: tuple[OpeningEvent, ...]
    valuation_prices: tuple[ValuationPrice, ...]
    calendar: ExchangeCalendar
    commission_model: CommissionModel
    slippage_model: SlippageModel
    benchmark_samples: tuple[BenchmarkSample, ...] = ()

    def __post_init__(self) -> None:
        """Normalize finite input collections without hiding missing inputs."""

        if not callable(self.strategy_factory):
            raise TypeError("strategy_factory must be callable")
        if not self.bars:
            raise BacktestRunnerError("historical bars are required")
        if not self.valuation_prices and self.config.instruments:
            # Empty valuation input is legal for a cash-only run, but is made
            # explicit in the run diagnostics rather than treated as a global.
            object.__setattr__(self, "valuation_prices", ())
        object.__setattr__(self, "bars", tuple(self.bars))
        object.__setattr__(self, "opening_events", tuple(self.opening_events))
        object.__setattr__(self, "valuation_prices", tuple(self.valuation_prices))
        object.__setattr__(self, "benchmark_samples", tuple(self.benchmark_samples))


@dataclass(frozen=True, slots=True)
class BacktestRun:
    """Auditable output of one isolated runner invocation."""

    result: BacktestResult
    evaluations: tuple[StrategyEvaluation, ...]
    execution_outcomes: tuple[ExecutionOutcome, ...]
    cancelled_orders: tuple[QueuedOrder, ...]
    curve_recording: EquityCurveRecording
    ledger_entries: tuple[LedgerEntry, ...]
    diagnostics: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class _TimelineItem:
    """One deterministic item in the interleaved runner timeline."""

    at: datetime
    priority: int
    tie_key: tuple[str, ...]
    kind: str
    payload: object


class BacktestRunner:
    """Coordinate strategy, execution, ledger, valuation, and result layers."""

    def __init__(self, inputs: BacktestRunnerInput) -> None:
        """Validate static inputs and retain no mutable run state."""

        self._inputs = inputs
        self._validate_inputs()

    @property
    def inputs(self) -> BacktestRunnerInput:
        """Return the immutable runner input contract."""

        return self._inputs

    def run(self) -> BacktestRun:
        """Execute one isolated deterministic historical backtest."""

        config = self._inputs.config
        strategy = self._inputs.strategy_factory()
        self._validate_strategy(strategy)
        clock = AvailabilityEventClock.from_bars(self._inputs.bars)
        data_events = clock.events_between(start=config.start, end=config.end)
        strategy_loop = BacktestEventLoop(self._inputs.dataset, strategy, clock)
        opening_events = self._opening_events_in_range()
        scheduler = OpeningEventScheduler(
            opening_events,
            calendar=self._inputs.calendar,
            end=config.end,
        )
        ledger = PortfolioLedger(config.initial_capital, policy=config.ledger_policy)
        queue = PendingOrderQueue()
        bridge = OpeningEventExecutionBridge(
            queue=queue,
            ledger=ledger,
            scheduler=scheduler,
            execution_policy=config.execution_policy,
            commission_model=self._inputs.commission_model,
            slippage_model=self._inputs.slippage_model,
        )
        recorder = EquityCurveRecorder(PointInTimeValuator(config.valuation_config))
        resolver = TargetPositionResolver(config.position_sizing)
        timeline = self._timeline(data_events, opening_events)
        evaluations: list[StrategyEvaluation] = []
        outcomes: list[ExecutionOutcome] = []
        diagnostics: list[str] = []
        pending_event_time: datetime | None = None

        for item in timeline:
            if pending_event_time is not None and item.at > pending_event_time:
                self._record_event_curve(recorder, ledger, pending_event_time, diagnostics)
                pending_event_time = None
            if item.kind == "opening":
                if not isinstance(item.payload, OpeningEvent):
                    raise BacktestRunnerError("invalid opening timeline payload")
                execution = bridge.process_event(item.payload)
                outcomes.extend(execution.outcomes)
                diagnostics.extend(_execution_diagnostics(execution.diagnostics))
                if any(outcome.fill is not None for outcome in execution.outcomes):
                    pending_event_time = item.at
            elif item.kind == "data":
                if not isinstance(item.payload, MarketDataAvailable):
                    raise BacktestRunnerError("invalid data timeline payload")
                evaluation = strategy_loop.evaluate_event(item.payload)
                evaluations.append(evaluation)
                diagnostics.extend(
                    self._handle_signal(evaluation, resolver, queue, ledger)
                )
            else:
                if not isinstance(item.payload, ExchangeSession):
                    raise BacktestRunnerError("invalid daily session timeline item")
                point = recorder.record_daily(
                    self._inputs.calendar,
                    item.payload.trading_day,
                    ledger.snapshot(),
                    self._prices_at(item.at),
                )
                diagnostics.extend(_point_diagnostics(point))

        if pending_event_time is not None:
            self._record_event_curve(recorder, ledger, pending_event_time, diagnostics)
        _finalize_strategy(strategy)
        cancelled = bridge.finalize()
        strategy_identity = StrategyRunIdentity(
            config.strategy,
            config.dataset_id,
            config.data_version,
        )
        recording = recorder.recording
        limitations = (
            "runner consumes caller-supplied opening events and valuation prices",
            "multi-timeframe strategy context is isolated per instrument/timeframe",
        )
        result = BacktestResult.build(
            run_identity=self._run_identity(),
            strategy_run_identity=strategy_identity,
            event_equity_curve=recording.event_points,
            daily_equity_curve=recording.daily_points,
            ledger_entries=ledger.entries,
            benchmark_samples=self._inputs.benchmark_samples,
            diagnostics=tuple(diagnostics),
            limitations=limitations,
        )
        return BacktestRun(
            result=result,
            evaluations=tuple(evaluations),
            execution_outcomes=tuple(outcomes),
            cancelled_orders=tuple(cancelled),
            curve_recording=recording,
            ledger_entries=ledger.entries,
            diagnostics=tuple(diagnostics),
        )

    def _handle_signal(
        self,
        evaluation: StrategyEvaluation,
        resolver: TargetPositionResolver,
        queue: PendingOrderQueue,
        ledger: PortfolioLedger,
    ) -> tuple[str, ...]:
        """Map one strategy intent and submit at most one deterministic order."""

        signal = evaluation.signal
        snapshot = ledger.snapshot()
        position = snapshot.position_for(signal.instrument)
        current_quantity = Decimal("0") if position is None else position.quantity
        pending = tuple(
            order for order in queue.pending_orders if order.instrument == signal.instrument
        )
        resolution = resolver.resolve(
            signal,
            timeframe=evaluation.event.bar.timeframe,
            current_quantity=current_quantity,
            pending_orders=pending,
            source_bar_id=_bar_id(evaluation.event.bar),
            source_bar_end_at=evaluation.event.bar.timestamp,
        )
        if resolution.status is OrderResolutionStatus.ORDER_REQUIRED:
            if resolution.order is None:
                raise BacktestRunnerError("order-required resolution has no order")
            queue.submit(resolution.order)
            return ()
        if resolution.status is OrderResolutionStatus.REJECTED:
            diagnostic = resolution.diagnostic
            if diagnostic is None:
                return ("signal rejected without diagnostic",)
            return (
                f"signal:{diagnostic.signal_id}:{diagnostic.reason.value}:{diagnostic.message}",
            )
        return ()

    def _record_event_curve(
        self,
        recorder: EquityCurveRecorder,
        ledger: PortfolioLedger,
        event_time: datetime,
        diagnostics: list[str],
    ) -> None:
        """Record one point after all fills at the same opening timestamp."""

        point = recorder.record_event(
            ledger.snapshot(),
            self._prices_at(event_time),
            as_of=event_time,
        )
        diagnostics.extend(_point_diagnostics(point))

    def _timeline(
        self,
        data_events: tuple[MarketDataAvailable, ...],
        opening_events: tuple[OpeningEvent, ...],
    ) -> tuple[_TimelineItem, ...]:
        """Build a stable open-before-data-before-daily event sequence."""

        items: list[_TimelineItem] = []
        for opening_event in opening_events:
            items.append(
                _TimelineItem(
                    opening_event.open_event_at,
                    0,
                    _opening_tie_key(opening_event),
                    "opening",
                    opening_event,
                )
            )
        for data_event in data_events:
            items.append(
                _TimelineItem(
                    data_event.event_time,
                    1,
                    _data_tie_key(data_event),
                    "data",
                    data_event,
                )
            )
        for session in self._sessions_in_range():
            close = session.close_at.astimezone(UTC)
            items.append(
                _TimelineItem(
                    close,
                    2,
                    (session.trading_day.isoformat(), session.session_id),
                    "daily",
                    session,
                )
            )
        return tuple(sorted(items, key=lambda item: (item.at, item.priority, item.tie_key)))

    def _opening_events_in_range(self) -> tuple[OpeningEvent, ...]:
        """Return configured opening events in the half-open run interval."""

        config = self._inputs.config
        selected = tuple(
            event
            for event in self._inputs.opening_events
            if config.start <= event.open_event_at < config.end
        )
        return tuple(
            sorted(
                selected,
                key=lambda event: (event.open_event_at, *_opening_tie_key(event)),
            )
        )

    def _sessions_in_range(self) -> tuple[ExchangeSession, ...]:
        """Enumerate only explicit calendar sessions reaching the run boundary."""

        config = self._inputs.config
        timezone = self._inputs.calendar.timezone
        day = config.start.astimezone(timezone).date()
        last_day = config.end.astimezone(timezone).date()
        sessions: list[ExchangeSession] = []
        while day <= last_day:
            session = self._inputs.calendar.session_for(day)
            if session is not None:
                close = session.close_at.astimezone(UTC)
                if config.start <= close <= config.end:
                    sessions.append(session)
            day += timedelta(days=1)
        return tuple(sessions)

    def _prices_at(self, as_of: datetime) -> Mapping[Instrument, ValuationPrice]:
        """Select the latest explicitly available price per instrument."""

        selected: dict[Instrument, ValuationPrice] = {}
        for price in self._inputs.valuation_prices:
            if price.available_at > as_of or price.price_time > as_of:
                continue
            previous = selected.get(price.instrument)
            if previous is None or _price_key(price) > _price_key(previous):
                selected[price.instrument] = price
        return selected

    def _run_identity(self) -> BacktestRunIdentity:
        """Create the deterministic identity for this configured run."""

        return BacktestRunIdentity(self._inputs.config)

    def _validate_inputs(self) -> None:
        """Reject mismatched dataset, models, instruments, and price identity."""

        config = self._inputs.config
        if self._inputs.dataset.dataset_id != config.dataset_id:
            raise BacktestRunnerError("dataset ID does not match backtest configuration")
        if self._inputs.dataset.data_version != config.data_version:
            raise BacktestRunnerError("data version does not match backtest configuration")
        if self._inputs.commission_model.identity != config.commission_model:
            raise BacktestRunnerError("commission model identity does not match configuration")
        if self._inputs.slippage_model.identity != config.slippage_model:
            raise BacktestRunnerError("slippage model identity does not match configuration")
        instruments = set(config.instruments)
        timeframes = set(config.timeframes)
        for bar in self._inputs.bars:
            if bar.instrument not in instruments or bar.timeframe not in timeframes:
                raise BacktestRunnerError("historical bar is outside the backtest scope")
        for event in self._inputs.opening_events:
            if event.instrument not in instruments or event.timeframe not in timeframes:
                raise BacktestRunnerError("opening event is outside the backtest scope")
            if event.timeframe is None:
                raise BacktestRunnerError("opening event timeframe is required by the runner")
        seen: dict[tuple[Instrument, datetime, datetime], ValuationPrice] = {}
        for price in self._inputs.valuation_prices:
            if price.instrument not in instruments:
                raise BacktestRunnerError("valuation price is outside the backtest scope")
            key = (price.instrument, price.price_time, price.available_at)
            previous = seen.get(key)
            if previous is not None and previous != price:
                raise BacktestRunnerError("valuation price identity has conflicting content")
            seen[key] = price

    def _validate_strategy(self, strategy: Strategy) -> None:
        """Require a fresh strategy instance matching the configured identity."""

        if strategy.name != self._inputs.config.strategy.name:
            raise BacktestRunnerError("strategy name does not match configuration")
        if strategy.version != self._inputs.config.strategy.version:
            raise BacktestRunnerError("strategy version does not match configuration")


def _opening_tie_key(event: OpeningEvent) -> tuple[str, ...]:
    """Return stable opening-event tie fields."""

    return (
        event.instrument.exchange,
        event.instrument.symbol,
        "" if event.timeframe is None else event.timeframe.value,
        event.session_id,
        event.source_bar_id,
    )


def _data_tie_key(event: MarketDataAvailable) -> tuple[str, ...]:
    """Return stable availability-event tie fields."""

    return (
        event.bar.instrument.exchange,
        event.bar.instrument.symbol,
        event.bar.timeframe.value,
        event.bar.timestamp.isoformat(),
    )


def _bar_id(bar: MarketBar) -> str:
    """Return the deterministic source-bar identity used by order causality."""

    return "|".join(
        (
            bar.instrument.exchange,
            bar.instrument.symbol,
            bar.timeframe.value,
            bar.timestamp.isoformat(),
        )
    )


def _price_key(price: ValuationPrice) -> tuple[datetime, datetime, str, str]:
    """Return a deterministic latest-price selection key."""

    return (
        price.available_at,
        price.price_time,
        price.data_identity,
        format(price.price, "f"),
    )


def _execution_diagnostics(diagnostics: tuple[ExecutionDiagnostic, ...]) -> tuple[str, ...]:
    """Serialize execution diagnostics into result-level stable strings."""

    return tuple(
        ":".join(
            (
                "execution",
                diagnostic.reason.value,
                diagnostic.event_id or "",
                diagnostic.order_id or "",
                diagnostic.message,
            )
        )
        for diagnostic in diagnostics
    )


def _point_diagnostics(point: EventEquityPoint | DailyEquityPoint) -> tuple[str, ...]:
    """Return curve diagnostics without changing the existing result contract."""

    return tuple(
        f"valuation:{point.valuation_status.value}:{point.snapshot_id}:{message}"
        for message in point.diagnostics
    )


def _finalize_strategy(strategy: Strategy) -> None:
    """Invoke an optional strategy finalizer without expanding the Strategy Protocol."""

    finalizer = getattr(strategy, "finalize", None)
    if finalizer is not None:
        if not callable(finalizer):
            raise BacktestRunnerError("strategy finalize attribute must be callable")
        finalizer()
