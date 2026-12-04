"""Atomic opening-event execution bridge to the in-memory portfolio ledger."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass

from quant_core.backtesting.contracts import ExecutionPolicy
from quant_core.backtesting.costs import CommissionModel, SlippageModel
from quant_core.backtesting.fills import MarketOrderFill, fill_order_at_opening_event
from quant_core.backtesting.ledger import LedgerError, PortfolioLedger
from quant_core.backtesting.order_queue import PendingOrderQueue, QueuedOrder
from quant_core.backtesting.scheduler import (
    ExecutionDiagnostic,
    ExecutionDiagnosticReason,
    OpeningEventScheduler,
    SchedulerStep,
)


@dataclass(frozen=True, slots=True)
class ExecutionOutcome:
    """One full-fill or full-rejection result for a queued order."""

    order_id: str
    fill_id: str | None
    fill: MarketOrderFill | None
    queued_order: QueuedOrder
    diagnostic: ExecutionDiagnostic | None = None


@dataclass(frozen=True, slots=True)
class ExecutionRun:
    """Immutable bridge output for one scheduler pass."""

    steps: tuple[SchedulerStep, ...]
    outcomes: tuple[ExecutionOutcome, ...]
    cancellations: tuple[QueuedOrder, ...]
    diagnostics: tuple[ExecutionDiagnostic, ...]


class OpeningEventExecutionBridge:
    """Execute eligible orders FIFO and commit queue state after ledger success."""

    def __init__(
        self,
        *,
        queue: PendingOrderQueue,
        ledger: PortfolioLedger,
        scheduler: OpeningEventScheduler,
        execution_policy: ExecutionPolicy,
        commission_model: CommissionModel,
        slippage_model: SlippageModel,
    ) -> None:
        """Bind pure in-memory queue, scheduler, costs, and ledger components."""

        self._queue = queue
        self._ledger = ledger
        self._scheduler = scheduler
        self._execution_policy = execution_policy
        self._commission_model = commission_model
        self._slippage_model = slippage_model

    def run(self) -> ExecutionRun:
        """Process each opening event once and cancel leftovers at end time."""

        steps: list[SchedulerStep] = []
        outcomes: list[ExecutionOutcome] = []
        diagnostics: list[ExecutionDiagnostic] = []
        for event in self._scheduler.events:
            result = self.process_event(event)
            steps.extend(result.steps)
            outcomes.extend(result.outcomes)
            diagnostics.extend(result.diagnostics)
        cancellations = self.finalize()
        return ExecutionRun(tuple(steps), tuple(outcomes), cancellations, tuple(diagnostics))

    def process_event(self, event: object) -> ExecutionRun:
        """Process one opening event for interleaving with strategy events."""

        from quant_core.backtesting.execution_events import OpeningEvent

        if not isinstance(event, OpeningEvent):
            raise TypeError("execution bridge received an invalid opening event")
        step = self._scheduler.process(event, self._queue)
        outcomes: list[ExecutionOutcome] = []
        diagnostics = list(step.diagnostics)
        for order in step.eligible_orders:
            outcome = self._execute(order, event=step.event)
            outcomes.append(outcome)
            if outcome.diagnostic is not None:
                diagnostics.append(outcome.diagnostic)
        return ExecutionRun((step,), tuple(outcomes), (), tuple(diagnostics))

    def finalize(self) -> tuple[QueuedOrder, ...]:
        """Cancel remaining orders at the exclusive backtest boundary."""

        return self._queue.cancel_all(at=self._scheduler.end)

    def _execute(self, order: object, *, event: object) -> ExecutionOutcome:
        """Attempt one full fill and commit queue status only after ledger success."""

        # The scheduler only passes these concrete types; keeping this method
        # narrow at runtime prevents accidental broker/order abstractions here.
        from quant_core.backtesting.execution_events import OpeningEvent
        from quant_core.backtesting.fills import MarketOrder

        if not isinstance(order, MarketOrder) or not isinstance(event, OpeningEvent):
            raise TypeError("execution bridge received an invalid scheduling object")
        fill_id = _fill_id(order.order_id, event)
        try:
            fill = fill_order_at_opening_event(
                order,
                execution_policy=self._execution_policy,
                opening_event=event,
                commission_model=self._commission_model,
                slippage_model=self._slippage_model,
                fill_id=fill_id,
            )
        except (ValueError, TypeError) as exc:
            queued = self._queue.mark_rejected(
                order.order_id,
                at=event.open_event_at,
                reason=str(exc),
            )
            return ExecutionOutcome(
                order.order_id,
                None,
                None,
                queued,
                ExecutionDiagnostic(
                    ExecutionDiagnosticReason.FILL_REJECTED,
                    f"fill candidate rejected: {exc}",
                    _event_identity(event),
                    order.order_id,
                ),
            )

        try:
            self._ledger.apply_fill(fill)
        except LedgerError as exc:
            queued = self._queue.mark_rejected(
                order.order_id,
                at=event.open_event_at,
                reason=str(exc),
            )
            return ExecutionOutcome(
                order.order_id,
                fill_id,
                None,
                queued,
                ExecutionDiagnostic(
                    ExecutionDiagnosticReason.LEDGER_REJECTED,
                    f"ledger rejected full fill: {exc}",
                    _event_identity(event),
                    order.order_id,
                ),
            )

        queued = self._queue.mark_filled(
            order.order_id,
            at=event.open_event_at,
            fill_id=fill_id,
        )
        return ExecutionOutcome(order.order_id, fill_id, fill, queued)


def _fill_id(order_id: str, event: object) -> str:
    """Derive one deterministic fill ID from order and opening identity."""

    identity = _event_identity(event)
    digest = hashlib.sha256(f"{order_id}|{identity}".encode()).hexdigest()
    return f"fill-{digest[:32]}"


def _event_identity(event: object) -> str:
    """Serialize the scheduler identity without object repr state."""

    from quant_core.backtesting.execution_events import OpeningEvent

    if not isinstance(event, OpeningEvent):
        raise TypeError("event must be OpeningEvent")
    timeframe = "" if event.timeframe is None else event.timeframe.value
    return "|".join(
        (
            event.instrument.exchange,
            event.instrument.symbol,
            timeframe,
            event.open_event_at.isoformat(),
            event.session_id,
            event.source_bar_id,
        )
    )
