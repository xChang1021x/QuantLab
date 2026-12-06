"""Single-account in-memory writer for paper-order submission boundaries."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime
from enum import StrEnum

from quant_core.paper.account import AccountCommandResult, AccountCommandStatus
from quant_core.paper.errors import ContractViolation, IdentityConflictError, InvalidStateError
from quant_core.paper.orders import (
    CancelPaperOrderCommand,
    PaperOrder,
    PaperOrderIntent,
    PaperOrderStatus,
    PaperOrderStatusEvent,
    is_valid_order_status_transition,
)
from quant_core.paper.risk import RiskDecision, RiskDecisionStatus
from quant_core.paper.types import (
    AccountId,
    ClientOrderId,
    CommandId,
    Diagnostic,
    OrderId,
    StatusEventId,
    validate_identifier,
    validate_utc_datetime,
)


class CommitOutcome(StrEnum):
    """Deterministic commit-result categories for fault-injection tests."""

    DEFINITELY_COMMITTED = "definitely_committed"
    DEFINITELY_NOT_COMMITTED = "definitely_not_committed"
    UNKNOWN = "unknown"


class ReconciliationPhase(StrEnum):
    """Point at which an unknown commit result occurred."""

    BEFORE_ACCEPTANCE = "before_acceptance"
    AFTER_ACCEPTANCE = "after_acceptance"


RiskEvaluator = Callable[[], RiskDecision]


@dataclass(frozen=True, slots=True)
class _CommandRecord:
    """Immutable command identity and first result kept by the writer."""

    content: object
    result: AccountCommandResult


class InMemoryAccountWriter:
    """Serialized, single-account writer with append-only in-memory history.

    This adapter deliberately has no persistence or restart guarantees.  It is
    a replaceable pure-Python boundary for the future PostgreSQL writer.
    """

    def __init__(self, account_id: AccountId) -> None:
        """Create a writer for exactly one normalized account identity."""

        self.account_id = AccountId(validate_identifier(account_id, "account_id"))
        self._lock = asyncio.Lock()
        self._next_accepted_sequence = 1
        self._orders: dict[OrderId, PaperOrder] = {}
        self._order_intents: dict[OrderId, PaperOrderIntent] = {}
        self._client_orders: dict[ClientOrderId, OrderId] = {}
        self._histories: dict[OrderId, tuple[PaperOrderStatusEvent, ...]] = {}
        self._commands: dict[CommandId, _CommandRecord] = {}

    async def submit_order(
        self,
        intent: PaperOrderIntent,
        *,
        risk_decision: RiskDecision | None = None,
        risk_evaluator: RiskEvaluator | None = None,
        accepted_at: datetime | None = None,
        commit_outcome: CommitOutcome = CommitOutcome.DEFINITELY_COMMITTED,
        reconciliation_phase: ReconciliationPhase = ReconciliationPhase.BEFORE_ACCEPTANCE,
    ) -> AccountCommandResult:
        """Submit one intent through the serialized account boundary."""

        if not isinstance(intent, PaperOrderIntent):
            raise ContractViolation("submit_order requires PaperOrderIntent")
        if intent.account_id != self.account_id:
            return AccountCommandResult(
                status=AccountCommandStatus.REJECTED,
                order_id=intent.order_id,
                command_id=intent.command_id,
                diagnostic=_diagnostic(
                    "account_mismatch",
                    "order account does not belong to this account writer",
                ),
            )
        validate_utc_datetime(accepted_at or intent.created_at, "accepted_at")
        _validate_commit_inputs(commit_outcome, reconciliation_phase)
        if risk_decision is not None and risk_evaluator is not None:
            raise ContractViolation(
                "provide either risk_decision or risk_evaluator, not both"
            )
        async with self._lock:
            return self._submit_locked(
                intent,
                risk_decision=risk_decision,
                risk_evaluator=risk_evaluator,
                accepted_at=accepted_at or intent.created_at,
                commit_outcome=commit_outcome,
                reconciliation_phase=reconciliation_phase,
            )

    async def cancel_order(
        self,
        command: CancelPaperOrderCommand,
    ) -> AccountCommandResult:
        """Submit a cancellation request without fills or reservation changes."""

        if not isinstance(command, CancelPaperOrderCommand):
            raise ContractViolation("cancel_order requires CancelPaperOrderCommand")
        async with self._lock:
            previous = self._commands.get(command.command_id)
            if previous is not None:
                if previous.content != command:
                    raise IdentityConflictError(
                        "command_id was reused with different cancellation content"
                    )
                return previous.result

            if command.account_id != self.account_id:
                result = AccountCommandResult(
                    status=AccountCommandStatus.REJECTED,
                    order_id=command.order_id,
                    command_id=command.command_id,
                    diagnostic=_diagnostic(
                        "account_mismatch",
                        "cancel account does not belong to this account writer",
                    ),
                )
                self._commands[command.command_id] = _CommandRecord(command, result)
                return result

            order = self._orders.get(command.order_id)
            if order is None:
                result = AccountCommandResult(
                    status=AccountCommandStatus.REJECTED,
                    order_id=command.order_id,
                    command_id=command.command_id,
                    diagnostic=_diagnostic("unknown_order", "order does not exist"),
                )
                self._commands[command.command_id] = _CommandRecord(command, result)
                return result
            if order.client_order_id != command.client_order_id:
                raise IdentityConflictError(
                    "cancel client_order_id does not match the registered order"
                )
            if order.status is not PaperOrderStatus.PENDING:
                result = AccountCommandResult(
                    status=AccountCommandStatus.REJECTED,
                    order_id=order.order_id,
                    command_id=command.command_id,
                    order=order,
                    diagnostic=_diagnostic(
                        "invalid_order_state",
                        "only a pending order can be cancelled",
                    ),
                )
                self._commands[command.command_id] = _CommandRecord(command, result)
                return result

            next_order, event = self._transition(
                order,
                PaperOrderStatus.CANCELLED,
                command.requested_at,
                command.command_id,
                reason_code="cancel_requested",
            )
            self._store_order(next_order, command, event)
            result = AccountCommandResult(
                status=AccountCommandStatus.ACCEPTED,
                order_id=next_order.order_id,
                command_id=command.command_id,
                order=next_order,
                status_event=event,
            )
            self._commands[command.command_id] = _CommandRecord(command, result)
            return result

    def get_order(self, order_id: OrderId) -> PaperOrder | None:
        """Return an immutable current-order snapshot."""

        return self._orders.get(order_id)

    def orders(self) -> tuple[PaperOrder, ...]:
        """Return deterministic immutable order snapshots."""

        return tuple(self._orders[key] for key in sorted(self._orders, key=str))

    def status_history(self, order_id: OrderId) -> tuple[PaperOrderStatusEvent, ...]:
        """Return the append-only immutable status history for an order."""

        return self._histories.get(order_id, ())

    def accepted_orders_fifo(self) -> tuple[PaperOrder, ...]:
        """Return accepted orders by writer sequence, then order ID."""

        return tuple(
            sorted(
                (order for order in self._orders.values() if order.accepted_sequence is not None),
                key=lambda order: (order.accepted_sequence or 0, str(order.order_id)),
            )
        )

    def _submit_locked(
        self,
        intent: PaperOrderIntent,
        *,
        risk_decision: RiskDecision | None,
        risk_evaluator: RiskEvaluator | None,
        accepted_at: datetime,
        commit_outcome: CommitOutcome,
        reconciliation_phase: ReconciliationPhase,
    ) -> AccountCommandResult:
        previous = self._commands.get(intent.command_id)
        if previous is not None:
            if previous.content != intent:
                raise IdentityConflictError("command_id was reused with different order content")
            return previous.result

        registered_intent = self._order_intents.get(intent.order_id)
        if registered_intent is not None:
            if not _same_order_content(registered_intent, intent):
                raise IdentityConflictError("order_id was reused with different order content")
            result = self._duplicate_result(intent.command_id, intent.order_id)
            self._commands[intent.command_id] = _CommandRecord(intent, result)
            return result

        registered_order_id = self._client_orders.get(intent.client_order_id)
        if registered_order_id is not None:
            registered_intent = self._order_intents[registered_order_id]
            if not _same_order_content(registered_intent, intent):
                raise IdentityConflictError(
                    "client_order_id was reused with different order content"
                )
            result = self._duplicate_result(intent.command_id, registered_order_id)
            self._commands[intent.command_id] = _CommandRecord(intent, result)
            return result

        decision = risk_decision
        if decision is None and risk_evaluator is not None:
            decision = risk_evaluator()
        if decision is None:
            decision = RiskDecision(
                status=RiskDecisionStatus.UNKNOWN,
                diagnostic=_diagnostic(
                    "risk_unknown",
                    "no explicit risk decision was supplied",
                ),
            )
        if not isinstance(decision, RiskDecision):
            raise ContractViolation("risk evaluator must return RiskDecision")
        order = PaperOrder.from_intent(intent)
        history: list[PaperOrderStatusEvent] = []
        history.append(
            PaperOrderStatusEvent(
                event_id=StatusEventId(f"{order.order_id}:status:1:created"),
                order_id=order.order_id,
                previous_status=None,
                new_status=PaperOrderStatus.CREATED,
                occurred_at=order.created_at,
                command_id=order.command_id,
                reason_code="order_created",
            )
        )
        order, event = self._transition(
            order,
            PaperOrderStatus.RISK_CHECK,
            intent.created_at,
            intent.command_id,
            reason_code="risk_check_started",
            history=history,
        )

        if decision.status is RiskDecisionStatus.REJECTED:
            order, event = self._transition(
                order,
                PaperOrderStatus.REJECTED,
                intent.created_at,
                intent.command_id,
                reason_code="risk_rejected",
                diagnostic=decision.diagnostic,
                history=history,
            )
            return self._commit_result(
                intent,
                order,
                event,
                history,
                AccountCommandStatus.REJECTED,
                decision.diagnostic
                or _diagnostic("risk_rejected", "risk check rejected the order"),
            )

        if decision.status is RiskDecisionStatus.UNKNOWN:
            order, event = self._transition(
                order,
                PaperOrderStatus.RECONCILIATION_REQUIRED,
                intent.created_at,
                intent.command_id,
                reason_code="risk_unknown",
                diagnostic=decision.diagnostic,
                history=history,
            )
            return self._commit_result(
                intent,
                order,
                event,
                history,
                AccountCommandStatus.RECONCILIATION_REQUIRED,
                decision.diagnostic or _diagnostic("risk_unknown", "risk result is unknown"),
            )

        if decision.status is not RiskDecisionStatus.APPROVED:
            raise ContractViolation("unsupported risk decision status")

        if (
            commit_outcome is CommitOutcome.UNKNOWN
            and reconciliation_phase is ReconciliationPhase.BEFORE_ACCEPTANCE
        ):
            order, event = self._transition(
                order,
                PaperOrderStatus.RECONCILIATION_REQUIRED,
                intent.created_at,
                intent.command_id,
                reason_code="commit_unknown_before_acceptance",
                history=history,
            )
            return self._commit_result(
                intent,
                order,
                event,
                history,
                AccountCommandStatus.RECONCILIATION_REQUIRED,
                _diagnostic(
                    "reconciliation_required",
                    "commit result is unknown before acceptance",
                ),
            )

        if commit_outcome is CommitOutcome.DEFINITELY_NOT_COMMITTED:
            order, event = self._transition(
                order,
                PaperOrderStatus.REJECTED,
                intent.created_at,
                intent.command_id,
                reason_code="commit_not_committed",
                history=history,
            )
            return self._commit_result(
                intent,
                order,
                event,
                history,
                AccountCommandStatus.REJECTED,
                _diagnostic(
                    "not_committed",
                    "submission was definitely not committed",
                ),
            )

        sequence = self._next_accepted_sequence
        accepted_order, event = self._transition(
            order,
            PaperOrderStatus.ACCEPTED,
            accepted_at,
            intent.command_id,
            reason_code="order_accepted",
            history=history,
            accepted_at=accepted_at,
            accepted_sequence=sequence,
        )
        pending_order, event = self._transition(
            accepted_order,
            PaperOrderStatus.PENDING,
            accepted_at,
            intent.command_id,
            reason_code="order_pending",
            history=history,
        )
        if commit_outcome is CommitOutcome.UNKNOWN:
            pending_order, event = self._transition(
                pending_order,
                PaperOrderStatus.RECONCILIATION_REQUIRED,
                accepted_at,
                intent.command_id,
                reason_code="commit_unknown_after_acceptance",
                history=history,
            )
            result_status = AccountCommandStatus.RECONCILIATION_REQUIRED
            result_diagnostic = _diagnostic(
                "reconciliation_required",
                "commit result is unknown after acceptance",
            )
        else:
            result_status = AccountCommandStatus.ACCEPTED
            result_diagnostic = None
        return self._commit_result(
            intent,
            pending_order,
            event,
            history,
            result_status,
            result_diagnostic,
        )

    def _commit_result(
        self,
        intent: PaperOrderIntent,
        order: PaperOrder,
        event: PaperOrderStatusEvent,
        history: list[PaperOrderStatusEvent],
        status: AccountCommandStatus,
        diagnostic: Diagnostic | None,
    ) -> AccountCommandResult:
        self._store_order(order, intent, *history)
        result = AccountCommandResult(
            status=status,
            order_id=order.order_id,
            command_id=intent.command_id,
            order=order,
            diagnostic=diagnostic,
            status_event=event,
        )
        self._commands[intent.command_id] = _CommandRecord(intent, result)
        return result

    def _store_order(
        self,
        order: PaperOrder,
        source: PaperOrderIntent | CancelPaperOrderCommand,
        *events: PaperOrderStatusEvent,
    ) -> None:
        self._orders[order.order_id] = order
        if isinstance(source, PaperOrderIntent):
            self._order_intents[order.order_id] = source
            self._client_orders[order.client_order_id] = order.order_id
        previous_history = self._histories.get(order.order_id, ())
        self._histories[order.order_id] = previous_history + tuple(events)
        if order.accepted_sequence is not None:
            self._next_accepted_sequence = max(
                self._next_accepted_sequence,
                order.accepted_sequence + 1,
            )

    def _transition(
        self,
        order: PaperOrder,
        new_status: PaperOrderStatus,
        occurred_at: datetime,
        command_id: CommandId,
        *,
        reason_code: str,
        diagnostic: Diagnostic | None = None,
        history: list[PaperOrderStatusEvent] | None = None,
        accepted_at: datetime | None = None,
        accepted_sequence: int | None = None,
    ) -> tuple[PaperOrder, PaperOrderStatusEvent]:
        if not is_valid_order_status_transition(order.status, new_status):
            raise InvalidStateError(
                f"invalid order transition {order.status.value}->{new_status.value}"
            )
        has_acceptance_override = accepted_at is not None or accepted_sequence is not None
        if has_acceptance_override:
            next_order = replace(
                order,
                status=new_status,
                accepted_at=accepted_at,
                accepted_sequence=accepted_sequence,
                updated_at=occurred_at,
            )
        else:
            next_order = replace(order, status=new_status, updated_at=occurred_at)
        event_index = len(history or self._histories.get(order.order_id, ())) + 1
        event = PaperOrderStatusEvent(
            event_id=StatusEventId(f"{order.order_id}:status:{event_index}:{new_status.value}"),
            order_id=order.order_id,
            previous_status=order.status,
            new_status=new_status,
            occurred_at=occurred_at,
            command_id=command_id,
            reason_code=reason_code,
            diagnostic=diagnostic,
        )
        if history is not None:
            history.append(event)
        return next_order, event

    def _duplicate_result(
        self,
        command_id: CommandId,
        order_id: OrderId,
    ) -> AccountCommandResult:
        order = self._orders[order_id]
        history = self._histories[order_id]
        status, diagnostic = _duplicate_status(order.status)
        return AccountCommandResult(
            status=status,
            order_id=order_id,
            command_id=command_id,
            order=order,
            diagnostic=diagnostic,
            status_event=history[-1] if history else None,
        )


def _diagnostic(code: str, message: str) -> Diagnostic:
    return Diagnostic(code=code, message=message)


def _same_order_content(
    first: PaperOrderIntent,
    second: PaperOrderIntent,
) -> bool:
    """Compare order content while keeping command identity independent."""

    return (
        first.order_id == second.order_id
        and first.client_order_id == second.client_order_id
        and first.account_id == second.account_id
        and first.strategy_run_id == second.strategy_run_id
        and first.instrument == second.instrument
        and first.side == second.side
        and first.quantity == second.quantity
        and first.created_at == second.created_at
        and first.order_type == second.order_type
    )


def _validate_commit_inputs(
    outcome: CommitOutcome,
    phase: ReconciliationPhase,
) -> None:
    if not isinstance(outcome, CommitOutcome):
        raise ContractViolation("commit_outcome must be a CommitOutcome")
    if not isinstance(phase, ReconciliationPhase):
        raise ContractViolation("reconciliation_phase must be a ReconciliationPhase")
    if outcome is not CommitOutcome.UNKNOWN and phase is ReconciliationPhase.AFTER_ACCEPTANCE:
        raise ContractViolation("reconciliation phase is only meaningful for an unknown commit")


def _duplicate_status(
    order_status: PaperOrderStatus,
) -> tuple[AccountCommandStatus, Diagnostic | None]:
    """Map the current order state to a safe duplicate-command outcome."""

    if order_status in {
        PaperOrderStatus.CREATED,
        PaperOrderStatus.RISK_CHECK,
        PaperOrderStatus.ACCEPTED,
        PaperOrderStatus.PENDING,
    }:
        return AccountCommandStatus.ACCEPTED, None
    if order_status is PaperOrderStatus.RECONCILIATION_REQUIRED:
        return (
            AccountCommandStatus.RECONCILIATION_REQUIRED,
            _diagnostic(
                "reconciliation_required",
                "order remains in reconciliation-required state",
            ),
        )
    if order_status in {
        PaperOrderStatus.REJECTED,
        PaperOrderStatus.CANCELLED,
        PaperOrderStatus.EXPIRED,
        PaperOrderStatus.FILLED,
    }:
        return (
            AccountCommandStatus.REJECTED,
            _diagnostic(
                "order_terminal",
                f"order is already terminal: {order_status.value}",
            ),
        )
    raise InvalidStateError(f"unsupported duplicate order status: {order_status.value}")
