"""Tests for P4-06-03 order queue, scheduler, and execution bridge."""

from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest

from quant_core.backtesting import (
    NEW_YORK,
    BasisPointSlippage,
    ExchangeSession,
    ExecutionDiagnosticReason,
    ExecutionPolicy,
    InvalidOrderTransitionError,
    MarketOrder,
    OpeningEvent,
    OpeningEventExecutionBridge,
    OpeningEventScheduler,
    OrderLifecycleReason,
    OrderSide,
    OrderStatus,
    PendingOrderQueue,
    PerShareCommission,
    PortfolioLedger,
)
from quant_core.backtesting.scheduler import EventScheduleError
from quant_core.data import DataSourceMetadata, Instrument, PriceAdjustment, Timeframe
from quant_core.strategies import SignalAction, StrategySignal


class FixtureCalendar:
    """Explicit session fixture, not a claim of complete exchange coverage."""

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
        opens = sorted(session.open_at for session in self._sessions.values())
        return next((opening for opening in opens if opening > after), None)


def _calendar() -> FixtureCalendar:
    """Create explicit normal, early-close, and DST session fixtures."""

    return FixtureCalendar(
        (
            _session(date(2024, 1, 2), "14:30", "21:00"),
            _session(date(2024, 1, 3), "14:30", "21:00"),
            _session(date(2024, 1, 4), "14:30", "18:00", early_close=True),
            _session(date(2024, 3, 8), "14:30", "21:00"),
            _session(date(2024, 3, 11), "13:30", "20:00"),
        )
    )


def _session(
    day: date, opening: str, closing: str, *, early_close: bool = False
) -> ExchangeSession:
    """Build an explicit America/New_York session from UTC clock text."""

    open_hour, open_minute = (int(part) for part in opening.split(":"))
    close_hour, close_minute = (int(part) for part in closing.split(":"))
    return ExchangeSession(
        session_id=day.isoformat(),
        trading_day=day,
        open_at=datetime(
            day.year, day.month, day.day, open_hour, open_minute, tzinfo=UTC
        ).astimezone(NEW_YORK),
        close_at=datetime(
            day.year, day.month, day.day, close_hour, close_minute, tzinfo=UTC
        ).astimezone(NEW_YORK),
        early_close=early_close,
    )


def _event(
    start: datetime,
    *,
    price: str = "100",
    timeframe: Timeframe | None = Timeframe.MINUTE_5,
    available_at: datetime | None = None,
    session_id: str | None = None,
    source_bar_id: str | None = None,
) -> OpeningEvent:
    """Build one explicit raw opening event inside the fixture session."""

    return OpeningEvent(
        instrument=Instrument("SPY", "NYSE"),
        open_event_at=start,
        open_price=Decimal(price),
        bar_start_at=start,
        bar_end_at=start + timedelta(minutes=5),
        available_at=available_at or start,
        session_id=session_id or start.astimezone(NEW_YORK).date().isoformat(),
        source_bar_id=source_bar_id or f"bar-{start.isoformat()}",
        source=DataSourceMetadata("fixture", "v1", PriceAdjustment.RAW),
        timeframe=timeframe,
    )


def _order(
    *,
    order_id: str,
    created_at: datetime,
    side: OrderSide = OrderSide.BUY,
    quantity: str = "10",
    source_bar_end_at: datetime | None = None,
    source_bar_id: str = "source-bar",
) -> MarketOrder:
    """Build a strategy order with an explicit source-bar boundary."""

    signal = StrategySignal(Instrument("SPY", "NYSE"), SignalAction.TARGET_LONG, created_at)
    return MarketOrder.from_strategy_signal(
        client_order_id=order_id,
        signal=signal,
        timeframe=Timeframe.MINUTE_5,
        side=side,
        quantity=Decimal(quantity),
        source_bar_id=source_bar_id,
        source_bar_end_at=source_bar_end_at or created_at - timedelta(minutes=1),
    )


def _bridge(
    *,
    queue: PendingOrderQueue,
    ledger: PortfolioLedger,
    events: tuple[OpeningEvent, ...],
    end: datetime,
    calendar: FixtureCalendar | None = None,
) -> OpeningEventExecutionBridge:
    """Build the pure in-memory execution bridge with approved cost models."""

    scheduler = OpeningEventScheduler(
        events,
        calendar=calendar or _calendar(),
        end=end,
    )
    return OpeningEventExecutionBridge(
        queue=queue,
        ledger=ledger,
        scheduler=scheduler,
        execution_policy=ExecutionPolicy(),
        commission_model=PerShareCommission(
            per_share=Decimal("0.05"), minimum=Decimal("1"), currency="USD"
        ),
        slippage_model=BasisPointSlippage(Decimal("10")),
    )


def test_queue_records_created_pending_and_terminal_lifecycle() -> None:
    """Queue transitions are explicit and terminal orders cannot re-enter."""

    created = datetime(2024, 1, 2, 14, 31, tzinfo=UTC)
    order = _order(order_id="order-1", created_at=created)
    queue = PendingOrderQueue()
    submitted = queue.submit(order)
    assert tuple(event.status for event in submitted.events) == (
        OrderStatus.CREATED,
        OrderStatus.PENDING,
    )
    assert queue.submit(order) == submitted
    cancelled = queue.cancel(order.order_id, at=created + timedelta(seconds=1))
    assert cancelled.status is OrderStatus.CANCELLED
    assert cancelled.events[-1].reason is OrderLifecycleReason.CANCELLED
    assert queue.cancel(order.order_id, at=created + timedelta(seconds=2)) == cancelled
    with pytest.raises(InvalidOrderTransitionError):
        queue.submit(order)
    with pytest.raises(InvalidOrderTransitionError):
        queue.mark_filled(order.order_id, at=created + timedelta(seconds=3), fill_id="fill")


def test_queue_rejects_conflicting_order_identity() -> None:
    """One client order ID cannot silently change its immutable content."""

    created = datetime(2024, 1, 2, 14, 31, tzinfo=UTC)
    queue = PendingOrderQueue()
    queue.submit(_order(order_id="same-id", created_at=created, quantity="10"))
    with pytest.raises(ValueError, match="order ID conflict"):
        queue.submit(_order(order_id="same-id", created_at=created, quantity="11"))


def test_queue_cancels_conflicting_orders_and_end_of_backtest() -> None:
    """Conflict cancellation and exclusive end cancellation preserve history."""

    created = datetime(2024, 1, 2, 14, 31, tzinfo=UTC)
    queue = PendingOrderQueue()
    buy = _order(order_id="buy", created_at=created, side=OrderSide.BUY)
    sell = _order(order_id="sell", created_at=created, side=OrderSide.SELL)
    queue.submit(buy)
    queue.submit(sell)
    cancelled = queue.cancel_conflicting(
        instrument=buy.instrument,
        keep_side="buy",
        at=created + timedelta(seconds=1),
    )
    assert tuple(item.order.order_id for item in cancelled) == ("sell",)
    leftovers = queue.cancel_all(at=created + timedelta(seconds=2))
    assert tuple(item.order.order_id for item in leftovers) == ("buy",)
    assert all(item.status is OrderStatus.CANCELLED for item in queue.records)


def test_scheduler_executes_next_open_and_never_same_timestamp_or_same_bar() -> None:
    """Strict eligibility and later-bar boundaries prevent look-ahead fills."""

    source_end = datetime(2024, 1, 2, 14, 30, tzinfo=UTC)
    open_time = datetime(2024, 1, 2, 14, 35, tzinfo=UTC)
    event = _event(open_time)
    queue = PendingOrderQueue()
    queue.submit(_order(order_id="valid", created_at=source_end + timedelta(minutes=1)))
    same_timestamp = _order(
        order_id="same-time",
        created_at=open_time,
        source_bar_end_at=source_end,
    )
    queue.submit(same_timestamp)
    scheduler = OpeningEventScheduler(
        (event,), calendar=_calendar(), end=datetime(2024, 1, 2, 15, 0, tzinfo=UTC)
    )
    step = scheduler.process(event, queue)
    assert tuple(order.order_id for order in step.eligible_orders) == ("valid",)
    assert any(
        diagnostic.reason is ExecutionDiagnosticReason.ORDER_NOT_ELIGIBLE
        and diagnostic.order_id == "same-time"
        for diagnostic in step.diagnostics
    )

    same_bar_queue = PendingOrderQueue()
    same_bar = _order(
        order_id="same-bar",
        created_at=source_end + timedelta(minutes=1),
        source_bar_end_at=source_end,
        source_bar_id=event.source_bar_id,
    )
    same_bar_queue.submit(same_bar)
    same_bar_scheduler = OpeningEventScheduler(
        (event,), calendar=_calendar(), end=datetime(2024, 1, 2, 15, 0, tzinfo=UTC)
    )
    same_bar_step = same_bar_scheduler.process(event, same_bar_queue)
    assert any(
        diagnostic.reason is ExecutionDiagnosticReason.SAME_BAR_EXECUTION
        and diagnostic.order_id == "same-bar"
        for diagnostic in same_bar_step.diagnostics
    )


def test_scheduler_rejects_reverse_events_and_explicit_non_trading_sessions() -> None:
    """Scheduler never substitutes weekdays for explicit session validation."""

    first = _event(datetime(2024, 1, 2, 14, 35, tzinfo=UTC))
    second = _event(datetime(2024, 1, 2, 14, 40, tzinfo=UTC), source_bar_id="bar-2")
    with pytest.raises(EventScheduleError):
        OpeningEventScheduler(
            (second, first), calendar=_calendar(), end=datetime(2024, 1, 2, 15, tzinfo=UTC)
        )

    holiday_event = _event(datetime(2024, 1, 5, 14, 35, tzinfo=UTC))
    queue = PendingOrderQueue()
    queue.submit(
        _order(order_id="holiday-order", created_at=datetime(2024, 1, 5, 14, 31, tzinfo=UTC))
    )
    scheduler = OpeningEventScheduler(
        (holiday_event,), calendar=_calendar(), end=datetime(2024, 1, 5, 15, tzinfo=UTC)
    )
    step = scheduler.process(holiday_event, queue)
    assert step.eligible_orders == ()
    assert step.diagnostics[0].reason is ExecutionDiagnosticReason.INVALID_SESSION


def test_scheduler_matches_instrument_and_timeframe_and_duplicate_event_is_noop() -> None:
    """Mismatches diagnose safely; an already processed event cannot re-fill."""

    event = _event(datetime(2024, 1, 2, 14, 35, tzinfo=UTC))
    queue = PendingOrderQueue()
    queue.submit(_order(order_id="order", created_at=datetime(2024, 1, 2, 14, 31, tzinfo=UTC)))
    scheduler = OpeningEventScheduler(
        (event,), calendar=_calendar(), end=datetime(2024, 1, 2, 15, tzinfo=UTC)
    )
    first = scheduler.process(event, queue)
    assert first.eligible_orders
    duplicate = scheduler.process(event, queue)
    assert duplicate.eligible_orders == ()
    assert duplicate.diagnostics[0].reason is ExecutionDiagnosticReason.DUPLICATE_EVENT

    wrong_timeframe = replace(event, timeframe=Timeframe.DAY_1, source_bar_id="bar-day")
    other_queue = PendingOrderQueue()
    other_queue.submit(
        _order(order_id="order-day", created_at=datetime(2024, 1, 2, 14, 31, tzinfo=UTC))
    )
    other_scheduler = OpeningEventScheduler(
        (wrong_timeframe,), calendar=_calendar(), end=datetime(2024, 1, 2, 15, tzinfo=UTC)
    )
    step = other_scheduler.process(wrong_timeframe, other_queue)
    assert step.eligible_orders == ()
    assert step.diagnostics[0].reason is ExecutionDiagnosticReason.ORDER_TIMEFRAME_MISMATCH


def test_execution_bridge_books_buy_once_with_slippage_and_commission() -> None:
    """A successful opening fill reaches the ledger before queue FILLED state."""

    created = datetime(2024, 1, 2, 14, 31, tzinfo=UTC)
    event = _event(datetime(2024, 1, 2, 14, 35, tzinfo=UTC), price="100")
    queue = PendingOrderQueue()
    order = _order(order_id="buy", created_at=created)
    queue.submit(order)
    ledger = PortfolioLedger(Decimal("10000"))
    result = _bridge(
        queue=queue,
        ledger=ledger,
        events=(event,),
        end=datetime(2024, 1, 2, 15, tzinfo=UTC),
    ).run()

    assert len(result.outcomes) == 1
    outcome = result.outcomes[0]
    assert outcome.fill is not None
    assert outcome.fill.execution_price == Decimal("100.100")
    assert outcome.fill.commission == Decimal("1.00")
    assert outcome.queued_order.status is OrderStatus.FILLED
    snapshot = ledger.snapshot()
    assert snapshot.cash == Decimal("8998.00")
    assert snapshot.position_for(order.instrument) is not None
    assert snapshot.position_for(order.instrument).quantity == Decimal("10")  # type: ignore[union-attr]
    assert snapshot.position_for(order.instrument).cost_basis == Decimal("1002.00")  # type: ignore[union-attr]
    assert len(ledger.fills) == 1

    replay = _bridge(
        queue=queue,
        ledger=ledger,
        events=(event,),
        end=datetime(2024, 1, 2, 15, tzinfo=UTC),
    ).run()
    assert replay.outcomes == ()
    assert len(ledger.fills) == 1


def test_execution_bridge_rejects_cash_shortfall_and_oversell_atomically() -> None:
    """Rejected full fills leave both ledger and order accounting consistent."""

    event = _event(datetime(2024, 1, 2, 14, 35, tzinfo=UTC))
    created = datetime(2024, 1, 2, 14, 31, tzinfo=UTC)
    queue = PendingOrderQueue()
    buy = _order(order_id="too-large", created_at=created, quantity="10")
    queue.submit(buy)
    ledger = PortfolioLedger(Decimal("1000"))
    result = _bridge(
        queue=queue,
        ledger=ledger,
        events=(event,),
        end=datetime(2024, 1, 2, 15, tzinfo=UTC),
    ).run()
    assert result.outcomes[0].queued_order.status is OrderStatus.REJECTED
    assert ledger.snapshot().cash == Decimal("1000")
    assert ledger.fills == ()

    sell_queue = PendingOrderQueue()
    sell = _order(order_id="oversell", created_at=created, side=OrderSide.SELL)
    sell_queue.submit(sell)
    sell_ledger = PortfolioLedger(Decimal("10000"))
    sell_result = _bridge(
        queue=sell_queue,
        ledger=sell_ledger,
        events=(event,),
        end=datetime(2024, 1, 2, 15, tzinfo=UTC),
    ).run()
    assert sell_result.outcomes[0].queued_order.status is OrderStatus.REJECTED
    assert sell_ledger.snapshot().cash == Decimal("10000")
    assert sell_ledger.fills == ()


def test_multiple_orders_use_fifo_and_end_boundary_cancels_leftovers() -> None:
    """FIFO consumes limited cash and exclusive end cancels unfilled orders."""

    event = _event(datetime(2024, 1, 2, 14, 35, tzinfo=UTC))
    created = datetime(2024, 1, 2, 14, 31, tzinfo=UTC)
    queue = PendingOrderQueue()
    first = _order(order_id="first", created_at=created)
    second = _order(order_id="second", created_at=created + timedelta(seconds=1))
    queue.submit(first)
    queue.submit(second)
    ledger = PortfolioLedger(Decimal("1500"))
    result = _bridge(
        queue=queue,
        ledger=ledger,
        events=(event,),
        end=datetime(2024, 1, 2, 15, tzinfo=UTC),
    ).run()
    assert tuple(outcome.order_id for outcome in result.outcomes) == ("first", "second")
    assert result.outcomes[0].queued_order.status is OrderStatus.FILLED
    assert result.outcomes[1].queued_order.status is OrderStatus.REJECTED
    assert len(ledger.fills) == 1

    leftover_queue = PendingOrderQueue()
    leftover_queue.submit(_order(order_id="leftover", created_at=created))
    leftover_ledger = PortfolioLedger(Decimal("10000"))
    empty_run = _bridge(
        queue=leftover_queue,
        ledger=leftover_ledger,
        events=(),
        end=datetime(2024, 1, 2, 15, tzinfo=UTC),
    ).run()
    assert empty_run.cancellations[0].events[-1].reason is OrderLifecycleReason.END_OF_BACKTEST
    assert leftover_ledger.fills == ()


def test_calendar_fixture_covers_dst_early_close_and_next_open_without_claiming_real_calendar() -> (
    None
):
    """Explicit fixture sessions cover required temporal shapes only."""

    calendar = _calendar()
    before = calendar.session_for(date(2024, 3, 8))
    after = calendar.session_for(date(2024, 3, 11))
    early = calendar.session_for(date(2024, 1, 4))
    assert before is not None and after is not None and early is not None
    assert before.open_at.utcoffset() != after.open_at.utcoffset()
    assert early.early_close is True
    assert calendar.session_for(date(2024, 1, 5)) is None
    assert calendar.next_open(datetime(2024, 1, 4, 19, 0, tzinfo=UTC)) == calendar.session_open(
        date(2024, 3, 8)
    )
