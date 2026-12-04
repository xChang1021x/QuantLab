"""Pure in-memory end-to-end tests for the P4-06-05 backtest runner."""

from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from quant_core.backtesting import (
    NEW_YORK,
    BacktestConfig,
    BacktestRunner,
    BacktestRunnerInput,
    BasisPointSlippage,
    ExchangeSession,
    FixedQuantitySizing,
    MetricStatus,
    OpeningEvent,
    PerShareCommission,
    ValuationConfig,
    ValuationPrice,
)
from quant_core.backtesting.ledger import ValuationCompleteness
from quant_core.data import DataSourceMetadata, Instrument, MarketBar, PriceAdjustment, Timeframe
from quant_core.research.datasets import InMemoryResearchDataset
from quant_core.strategies import (
    SignalAction,
    StrategyContext,
    StrategyDefinition,
    StrategyParameters,
    StrategySignal,
)

SPY = Instrument("SPY", "NYSE")
SOURCE = DataSourceMetadata("fixture", "runner-v1", PriceAdjustment.RAW)
DAY_ONE = date(2026, 1, 2)
DAY_TWO = date(2026, 1, 5)
BASELINE = datetime(2026, 1, 2, 21, tzinfo=UTC)
RUN_END = datetime(2026, 1, 5, 21, tzinfo=UTC)


class FixtureCalendar:
    """Explicit two-session calendar used by all runner integration cases."""

    timezone = NEW_YORK

    def __init__(self, sessions: tuple[ExchangeSession, ...]) -> None:
        self._sessions = {session.trading_day: session for session in sessions}

    def session_for(self, trading_day: date) -> ExchangeSession | None:
        return self._sessions.get(trading_day)

    def is_trading_day(self, trading_day: date) -> bool:
        return trading_day in self._sessions

    def session_open(self, trading_day: date) -> datetime | None:
        session = self.session_for(trading_day)
        return None if session is None else session.open_at

    def session_close(self, trading_day: date) -> datetime | None:
        session = self.session_for(trading_day)
        return None if session is None else session.close_at

    def next_open(self, after: datetime) -> datetime | None:
        return next(
            (
                session.open_at
                for session in sorted(self._sessions.values(), key=lambda item: item.open_at)
                if session.open_at > after
            ),
            None,
        )


class ScriptedStrategy:
    """Small deterministic strategy that records every point-in-time context."""

    name = "runner_fixture"
    version = "1.0.0"

    def __init__(self, actions: tuple[SignalAction, ...]) -> None:
        self._actions = actions
        self.contexts: list[StrategyContext] = []
        self.finalized = False

    def evaluate(self, context: StrategyContext) -> StrategySignal:
        self.contexts.append(context)
        index = len(self.contexts) - 1
        action = self._actions[min(index, len(self._actions) - 1)]
        return StrategySignal(SPY, action, context.as_of)

    def finalize(self) -> None:
        self.finalized = True


def _session(day: date) -> ExchangeSession:
    """Create a regular New York session from UTC boundaries."""

    opening = datetime(day.year, day.month, day.day, 14, 30, tzinfo=UTC)
    closing = datetime(day.year, day.month, day.day, 21, tzinfo=UTC)
    return ExchangeSession(
        session_id=day.isoformat(),
        trading_day=day,
        open_at=opening.astimezone(FixtureCalendar.timezone),
        close_at=closing.astimezone(FixtureCalendar.timezone),
    )


def _bar(timestamp: datetime, value: str) -> MarketBar:
    """Build a raw bar whose completed value is available immediately."""

    price = Decimal(value)
    return MarketBar(
        instrument=SPY,
        timeframe=Timeframe.MINUTE_5,
        timestamp=timestamp,
        available_at=timestamp,
        open=price,
        high=price,
        low=price,
        close=price,
        volume=1000,
        metadata=SOURCE,
    )


def _opening(at: datetime, price: str, source_id: str) -> OpeningEvent:
    """Build one explicit next-bar raw opening event."""

    return OpeningEvent(
        instrument=SPY,
        open_event_at=at,
        open_price=Decimal(price),
        bar_start_at=at,
        bar_end_at=at + timedelta(minutes=5),
        available_at=at,
        session_id=at.date().isoformat(),
        source_bar_id=source_id,
        source=SOURCE,
        timeframe=Timeframe.MINUTE_5,
    )


def _price(at: datetime, value: str) -> ValuationPrice:
    """Build a raw valuation mark available at its own price timestamp."""

    return ValuationPrice(
        instrument=SPY,
        price=Decimal(value),
        price_time=at,
        available_at=at,
        data_identity="runner-v1",
    )


def _inputs(
    *,
    actions: tuple[SignalAction, ...] = (SignalAction.TARGET_LONG, SignalAction.TARGET_FLAT),
    target: str = "10",
    opening_events: tuple[OpeningEvent, ...] | None = None,
    valuation_prices: tuple[ValuationPrice, ...] | None = None,
) -> tuple[BacktestRunnerInput, dict[str, ScriptedStrategy]]:
    """Create a reproducible two-bar, two-session runner input."""

    bars = (
        _bar(datetime(2026, 1, 5, 14, 34, tzinfo=UTC), "99"),
        _bar(datetime(2026, 1, 5, 14, 39, tzinfo=UTC), "105"),
    )
    dataset = InMemoryResearchDataset("runner-fixture", "runner-v1", bars)
    commission = PerShareCommission(Decimal("0"), Decimal("1"), "USD")
    slippage = BasisPointSlippage(Decimal("10"))
    strategy_definition = StrategyDefinition(
        "runner_fixture", "1.0.0", StrategyParameters.from_mapping({"case": "e2e"})
    )
    config = BacktestConfig(
        strategy=strategy_definition,
        dataset_id=dataset.dataset_id,
        data_version=dataset.data_version,
        instruments=(SPY,),
        timeframes=(Timeframe.MINUTE_5,),
        start=BASELINE,
        end=RUN_END,
        initial_capital=Decimal("10000"),
        base_currency="USD",
        commission_model=commission.identity,
        slippage_model=slippage.identity,
        position_sizing=FixedQuantitySizing.from_mapping({SPY: Decimal(target)}),
        valuation_config=ValuationConfig(max_price_age=timedelta(hours=1)),
    )
    factories: dict[str, ScriptedStrategy] = {}

    def factory() -> ScriptedStrategy:
        strategy = ScriptedStrategy(actions)
        factories["last"] = strategy
        return strategy

    events = (
        opening_events
        if opening_events is not None
        else (
            _opening(datetime(2026, 1, 5, 14, 35, tzinfo=UTC), "100", "bar-1"),
            _opening(datetime(2026, 1, 5, 14, 40, tzinfo=UTC), "110", "bar-2"),
        )
    )
    prices = (
        valuation_prices
        if valuation_prices is not None
        else (
            _price(datetime(2026, 1, 5, 14, 35, tzinfo=UTC), "100"),
            _price(datetime(2026, 1, 5, 14, 40, tzinfo=UTC), "110"),
            _price(datetime(2026, 1, 5, 21, tzinfo=UTC), "110"),
        )
    )
    return (
        BacktestRunnerInput(
            config=config,
            dataset=dataset,
            strategy_factory=factory,
            bars=bars,
            opening_events=events,
            valuation_prices=prices,
            calendar=FixtureCalendar((_session(DAY_ONE), _session(DAY_TWO))),
            commission_model=commission,
            slippage_model=slippage,
        ),
        factories,
    )


def test_runner_executes_buy_flat_and_builds_result() -> None:
    """The runner applies costs once and produces both curves and metrics."""

    inputs, factories = _inputs()
    run = BacktestRunner(inputs).run()
    final = run.curve_recording.daily_points[-1]
    assert factories["last"].finalized is True
    assert len(run.execution_outcomes) == 2
    assert run.result.trade_statistics.total_fills == 2
    assert final.equity == Decimal("10095.900")
    assert run.result.performance.status is MetricStatus.VALID
    assert run.result.performance.total_return.value == Decimal("0.0095900")
    assert run.result.cost_statistics.total_commission.value == Decimal("2")
    assert run.result.cost_statistics.total_slippage_cost.value == Decimal("2.100")
    assert len(run.curve_recording.event_points) == 2
    assert len(run.curve_recording.daily_points) == 2
    assert run.result.result_digest


def test_runner_supports_a_pure_cash_account() -> None:
    """A HOLD-only run records valid unchanged cash equity."""

    inputs, _ = _inputs(actions=(SignalAction.HOLD,))
    run = BacktestRunner(inputs).run()
    assert run.execution_outcomes == ()
    assert run.result.performance.final_equity.value == Decimal("10000")
    assert run.result.trade_statistics.total_fills == 0


def test_runner_keeps_open_positions_at_backtest_end() -> None:
    """End-of-run handling cancels orders but does not force liquidation."""

    inputs, _ = _inputs(actions=(SignalAction.TARGET_LONG,))
    run = BacktestRunner(inputs).run()
    final = run.curve_recording.daily_points[-1]
    assert len(run.execution_outcomes) == 1
    assert run.cancelled_orders == ()
    assert final.equity == Decimal("10098")
    assert run.result.trade_statistics.sell_fills == 0


def test_runner_respects_delayed_bar_availability_before_opening_execution() -> None:
    """A bar available after an opening cannot submit an order before that open."""

    inputs, _ = _inputs(
        actions=(SignalAction.TARGET_LONG,),
        opening_events=(_opening(datetime(2026, 1, 5, 14, 35, tzinfo=UTC), "100", "bar-1"),),
    )
    delayed = replace(
        inputs.bars[0],
        available_at=datetime(2026, 1, 5, 14, 36, tzinfo=UTC),
    )
    delayed_dataset = InMemoryResearchDataset(
        inputs.dataset.dataset_id,
        inputs.dataset.data_version,
        (delayed, inputs.bars[1]),
    )
    delayed_inputs = replace(
        inputs,
        dataset=delayed_dataset,
        bars=(delayed, inputs.bars[1]),
    )
    run = BacktestRunner(delayed_inputs).run()
    assert run.execution_outcomes == ()
    assert len(run.cancelled_orders) == 1


def test_runner_preserves_point_in_time_context_and_same_timestamp_causality() -> None:
    """A signal at an opening timestamp cannot fill that same opening event."""

    same_time = datetime(2026, 1, 5, 14, 34, tzinfo=UTC)
    inputs, factories = _inputs(
        actions=(SignalAction.TARGET_LONG,),
        opening_events=(_opening(same_time, "100", "same-time"),),
    )
    run = BacktestRunner(inputs).run()
    strategy = factories["last"]
    assert all(
        bar.available_at <= context.as_of for context in strategy.contexts for bar in context.bars
    )
    assert run.execution_outcomes == ()
    assert len(run.cancelled_orders) == 1


def test_runner_rejects_short_and_insufficient_cash_without_ledger_changes() -> None:
    """Unsupported short intent and an unaffordable target never create fills."""

    short_inputs, _ = _inputs(actions=(SignalAction.TARGET_SHORT,))
    short_run = BacktestRunner(short_inputs).run()
    assert short_run.execution_outcomes == ()
    assert any("short" in diagnostic for diagnostic in short_run.diagnostics)

    expensive_inputs, _ = _inputs(actions=(SignalAction.TARGET_LONG,), target="200")
    expensive_run = BacktestRunner(expensive_inputs).run()
    assert all(outcome.fill is None for outcome in expensive_run.execution_outcomes)
    assert any("ledger_rejected" in diagnostic for diagnostic in expensive_run.diagnostics)


def test_runner_marks_missing_final_price_incomplete_without_zero_filling() -> None:
    """A held position without a fresh final mark cannot yield valid metrics."""

    inputs, _ = _inputs(
        actions=(SignalAction.TARGET_LONG,),
        opening_events=(_opening(datetime(2026, 1, 5, 14, 35, tzinfo=UTC), "100", "bar-1"),),
        valuation_prices=(_price(datetime(2026, 1, 5, 14, 35, tzinfo=UTC), "100"),),
    )
    run = BacktestRunner(inputs).run()
    final = run.curve_recording.daily_points[-1]
    assert final.valuation_status is MetricStatus.INCOMPLETE
    assert run.result.performance.status is MetricStatus.INCOMPLETE
    assert final.equity == Decimal("8998")
    assert final.complete is False


def test_runner_repeated_configuration_is_deterministic_but_result_ids_are_distinct() -> None:
    """Run fingerprints and digests repeat while execution IDs remain independent."""

    first_inputs, _ = _inputs()
    second_inputs, _ = _inputs()
    first = BacktestRunner(first_inputs).run().result
    second = BacktestRunner(second_inputs).run().result
    assert first.run_fingerprint == second.run_fingerprint
    assert first.result_digest == second.result_digest
    assert first.result_id != second.result_id


def test_runner_uses_gtc_order_on_the_next_explicit_session() -> None:
    """An unfilled order remains queued across the overnight session boundary."""

    third_day = date(2026, 1, 6)
    next_open = datetime(2026, 1, 6, 14, 30, tzinfo=UTC)
    events = (_opening(next_open, "101", "overnight"),)
    inputs, _ = _inputs(
        actions=(SignalAction.TARGET_LONG,),
        opening_events=events,
        valuation_prices=(
            _price(next_open, "101"),
            _price(datetime(2026, 1, 6, 21, tzinfo=UTC), "101"),
        ),
    )
    extended = BacktestRunnerInput(
        config=replace(inputs.config, end=datetime(2026, 1, 6, 21, tzinfo=UTC)),
        dataset=inputs.dataset,
        strategy_factory=inputs.strategy_factory,
        bars=inputs.bars,
        opening_events=inputs.opening_events,
        valuation_prices=inputs.valuation_prices,
        calendar=FixtureCalendar((_session(DAY_ONE), _session(DAY_TWO), _session(third_day))),
        commission_model=inputs.commission_model,
        slippage_model=inputs.slippage_model,
    )
    run = BacktestRunner(extended).run()
    assert len(run.execution_outcomes) == 1
    assert run.execution_outcomes[0].fill is not None
    assert run.cancelled_orders == ()


def test_runner_exposes_incomplete_valuation_status_for_missing_position_price() -> None:
    """The event curve also preserves incomplete state after a fill."""

    inputs, _ = _inputs(
        actions=(SignalAction.TARGET_LONG,),
        opening_events=(_opening(datetime(2026, 1, 5, 14, 35, tzinfo=UTC), "100", "bar-1"),),
        valuation_prices=(),
    )
    run = BacktestRunner(inputs).run()
    assert run.curve_recording.event_points[0].valuation_status is MetricStatus.INCOMPLETE
    assert run.curve_recording.event_audits[0].status is ValuationCompleteness.INCOMPLETE
