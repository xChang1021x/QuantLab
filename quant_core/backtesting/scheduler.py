"""Deterministic opening-event scheduling for pending orders."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum

from quant_core.backtesting.calendar import ExchangeCalendar
from quant_core.backtesting.execution_events import OpeningEvent
from quant_core.backtesting.fills import MarketOrder
from quant_core.backtesting.order_queue import PendingOrderQueue


class EventScheduleError(ValueError):
    """Raised when opening events are reversed or identity-conflicting."""


class ExecutionDiagnosticReason(StrEnum):
    """Stable reasons for skipped or rejected scheduling opportunities."""

    DUPLICATE_EVENT = "duplicate_event"
    EVENT_OUT_OF_ORDER = "event_out_of_order"
    EVENT_ID_CONFLICT = "event_id_conflict"
    EVENT_OUT_OF_BACKTEST_RANGE = "event_out_of_backtest_range"
    INVALID_SESSION = "invalid_session"
    EVENT_PRICE_UNAVAILABLE = "event_price_unavailable"
    ORDER_INSTRUMENT_MISMATCH = "order_instrument_mismatch"
    ORDER_TIMEFRAME_MISMATCH = "order_timeframe_mismatch"
    ORDER_NOT_ELIGIBLE = "order_not_eligible"
    MISSING_SOURCE_BAR_BOUNDARY = "missing_source_bar_boundary"
    SAME_BAR_EXECUTION = "same_bar_execution"
    FILL_REJECTED = "fill_rejected"
    LEDGER_REJECTED = "ledger_rejected"


@dataclass(frozen=True, slots=True)
class ExecutionDiagnostic:
    """Immutable explanation attached to one event/order scheduling decision."""

    reason: ExecutionDiagnosticReason
    message: str
    event_id: str | None = None
    order_id: str | None = None


@dataclass(frozen=True, slots=True)
class SchedulerStep:
    """Orders eligible at one validated opening event plus diagnostics."""

    event: OpeningEvent
    eligible_orders: tuple[MarketOrder, ...]
    diagnostics: tuple[ExecutionDiagnostic, ...]


class OpeningEventScheduler:
    """Validate explicit sessions and expose deterministic FIFO execution steps."""

    def __init__(
        self,
        events: tuple[OpeningEvent, ...],
        *,
        calendar: ExchangeCalendar,
        end: datetime,
    ) -> None:
        """Create a scheduler for an exclusive UTC backtest end boundary."""

        _validate_utc(end, "end")
        self._events = tuple(events)
        self._calendar = calendar
        self._end = end
        self._processed: dict[str, OpeningEvent] = {}
        self._validate_event_sequence()

    @property
    def events(self) -> tuple[OpeningEvent, ...]:
        """Return the already validated event sequence."""

        return self._events

    @property
    def end(self) -> datetime:
        """Return the exclusive UTC backtest end boundary."""

        return self._end

    def process(self, event: OpeningEvent, queue: PendingOrderQueue) -> SchedulerStep:
        """Return eligible FIFO orders for one event and never replay an event."""

        event_id = _event_id(event)
        existing = self._processed.get(event_id)
        if existing is not None:
            if existing != event:
                raise EventScheduleError(f"opening event identity conflict: {event_id}")
            return SchedulerStep(
                event,
                (),
                (
                    ExecutionDiagnostic(
                        ExecutionDiagnosticReason.DUPLICATE_EVENT,
                        "opening event was already processed",
                        event_id=event_id,
                    ),
                ),
            )
        self._processed[event_id] = event
        diagnostics = list(self._validate_event(event, event_id))
        if diagnostics:
            return SchedulerStep(event, (), tuple(diagnostics))

        eligible: list[MarketOrder] = []
        for order in queue.pending_orders:
            diagnostic = self._order_diagnostic(order, event, event_id)
            if diagnostic is None:
                eligible.append(order)
            else:
                diagnostics.append(diagnostic)
        return SchedulerStep(event, tuple(eligible), tuple(diagnostics))

    def run(self, queue: PendingOrderQueue) -> tuple[SchedulerStep, ...]:
        """Process the configured events once in their validated order."""

        return tuple(self.process(event, queue) for event in self._events)

    def _validate_event_sequence(self) -> None:
        """Reject reverse order and conflicting event identities before running."""

        previous_key: tuple[object, ...] | None = None
        seen: dict[str, OpeningEvent] = {}
        for event in self._events:
            event_id = _event_id(event)
            existing = seen.get(event_id)
            if existing is not None and existing != event:
                raise EventScheduleError(f"opening event identity conflict: {event_id}")
            if existing is not None:
                raise EventScheduleError(f"duplicate opening event: {event_id}")
            seen[event_id] = event
            key = _event_key(event)
            if previous_key is not None and key < previous_key:
                raise EventScheduleError("opening events must be in deterministic order")
            previous_key = key

    def _validate_event(
        self,
        event: OpeningEvent,
        event_id: str,
    ) -> tuple[ExecutionDiagnostic, ...]:
        """Validate exclusive range, price availability, and explicit session."""

        diagnostics: list[ExecutionDiagnostic] = []
        if event.open_event_at >= self._end:
            diagnostics.append(
                ExecutionDiagnostic(
                    ExecutionDiagnosticReason.EVENT_OUT_OF_BACKTEST_RANGE,
                    "event is at or after the exclusive backtest end",
                    event_id=event_id,
                )
            )
        if event.available_at > event.open_event_at:
            diagnostics.append(
                ExecutionDiagnostic(
                    ExecutionDiagnosticReason.EVENT_PRICE_UNAVAILABLE,
                    "opening price is not available at the open event",
                    event_id=event_id,
                )
            )
        session_day = event.open_event_at.astimezone(self._calendar.timezone).date()
        session = self._calendar.session_for(session_day)
        if session is None:
            diagnostics.append(
                ExecutionDiagnostic(
                    ExecutionDiagnosticReason.INVALID_SESSION,
                    "opening event has no explicit validated exchange session",
                    event_id=event_id,
                )
            )
        else:
            session_open = session.open_at.astimezone(UTC)
            session_close = session.close_at.astimezone(UTC)
            if (
                session.session_id != event.session_id
                or event.open_event_at < session_open
                or event.open_event_at >= session_close
            ):
                diagnostics.append(
                    ExecutionDiagnostic(
                        ExecutionDiagnosticReason.INVALID_SESSION,
                        "opening event does not match the supplied exchange session",
                        event_id=event_id,
                    )
                )
        return tuple(diagnostics)

    def _order_diagnostic(
        self,
        order: MarketOrder,
        event: OpeningEvent,
        event_id: str,
    ) -> ExecutionDiagnostic | None:
        """Return a non-fatal mismatch diagnostic or ``None`` when eligible."""

        if order.instrument != event.instrument:
            return ExecutionDiagnostic(
                ExecutionDiagnosticReason.ORDER_INSTRUMENT_MISMATCH,
                "order instrument does not match opening event",
                event_id,
                order.order_id,
            )
        if event.timeframe is None or order.timeframe is not event.timeframe:
            return ExecutionDiagnostic(
                ExecutionDiagnosticReason.ORDER_TIMEFRAME_MISMATCH,
                "order timeframe does not match opening event",
                event_id,
                order.order_id,
            )
        eligible_after = order.eligible_after
        created_at = order.created_at
        if eligible_after is None or created_at is None or event.open_event_at <= eligible_after:
            return ExecutionDiagnostic(
                ExecutionDiagnosticReason.ORDER_NOT_ELIGIBLE,
                "opening event is not strictly after order eligibility",
                event_id,
                order.order_id,
            )
        if event.open_event_at < created_at:
            return ExecutionDiagnostic(
                ExecutionDiagnosticReason.ORDER_NOT_ELIGIBLE,
                "opening event precedes order creation",
                event_id,
                order.order_id,
            )
        if order.source_bar_end_at is None:
            return ExecutionDiagnostic(
                ExecutionDiagnosticReason.MISSING_SOURCE_BAR_BOUNDARY,
                "order lacks a source-bar boundary for same-bar protection",
                event_id,
                order.order_id,
            )
        if order.source_bar_id == event.source_bar_id:
            return ExecutionDiagnostic(
                ExecutionDiagnosticReason.SAME_BAR_EXECUTION,
                "opening event has the same source-bar identity as the order",
                event_id,
                order.order_id,
            )
        if event.bar_end_at <= order.source_bar_end_at:
            return ExecutionDiagnostic(
                ExecutionDiagnosticReason.SAME_BAR_EXECUTION,
                "opening event is not from a later bar",
                event_id,
                order.order_id,
            )
        return None


def _event_key(event: OpeningEvent) -> tuple[object, ...]:
    """Return stable ordering fields independent of collection order."""

    return (
        event.open_event_at,
        event.instrument.exchange,
        event.instrument.symbol,
        "" if event.timeframe is None else event.timeframe.value,
        event.session_id,
        event.source_bar_id,
    )


def _event_id(event: OpeningEvent) -> str:
    """Return a stable human-readable event identity."""

    return "|".join(
        (
            event.instrument.exchange,
            event.instrument.symbol,
            "" if event.timeframe is None else event.timeframe.value,
            event.open_event_at.isoformat(),
            event.session_id,
            event.source_bar_id,
        )
    )


def _validate_utc(value: datetime, field_name: str) -> None:
    """Require an aware UTC datetime."""

    if value.tzinfo is None or value.utcoffset() != timedelta(0):
        raise ValueError(f"{field_name} must be an aware UTC datetime")
