"""Single-account in-memory writer for paper-order submission boundaries."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import TYPE_CHECKING

from quant_core.data.contracts import Instrument
from quant_core.paper.account import (
    AccountCommandResult,
    AccountCommandStatus,
    AccountPositionSnapshot,
    PaperAccountSnapshot,
)
from quant_core.paper.attribution import StrategyAttributionBook
from quant_core.paper.errors import ContractViolation, IdentityConflictError, InvalidStateError
from quant_core.paper.execution import ExecutionDecision, ExecutionDecisionStatus
from quant_core.paper.fills import PaperFill, PaperFillCandidate
from quant_core.paper.kill_switch import KillSwitchController
from quant_core.paper.orders import (
    CancelPaperOrderCommand,
    PaperOrder,
    PaperOrderIntent,
    PaperOrderSide,
    PaperOrderStatus,
    PaperOrderStatusEvent,
    is_valid_order_status_transition,
)
from quant_core.paper.reservations import (
    Reservation,
    ReservationBook,
    ReservationKind,
    ReservationStatus,
)
from quant_core.paper.risk import RiskDecision, RiskDecisionStatus
from quant_core.paper.types import (
    AccountId,
    ClientOrderId,
    CommandId,
    Diagnostic,
    OrderId,
    StatusEventId,
    StrategyRunId,
    validate_decimal,
    validate_identifier,
    validate_utc_datetime,
)

if TYPE_CHECKING:
    from quant_core.paper.execution_coordinator import AccountExecutionResult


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
            raise ContractViolation("provide either risk_decision or risk_evaluator, not both")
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


class SharedPaperAccountWriter:
    """Single-process shared USD account with reservation and risk boundaries.

    This writer composes the existing order-lifecycle writer and serializes
    financial state with one account-level ``asyncio.Lock``. It is deliberately
    not a database transaction, not restart durable, and not a replacement for
    the P5-05 append-only ledger writer.
    """

    def __init__(
        self,
        account_id: AccountId,
        *,
        initial_cash: Decimal,
        initial_positions: Mapping[Instrument, Decimal] | None = None,
        initial_strategy_positions: Mapping[tuple[StrategyRunId, Instrument], Decimal]
        | None = None,
        maximum_commission: Decimal = Decimal("0"),
        failure_injector: Callable[[], None] | None = None,
    ) -> None:
        """Create one explicit USD account; no account is created per strategy."""

        self.account_id = AccountId(validate_identifier(account_id, "account_id"))
        validate_decimal(initial_cash, "initial_cash")
        validate_decimal(maximum_commission, "maximum_commission", allow_zero=True)
        self._cash_balance = initial_cash
        self._maximum_commission = maximum_commission
        self._failure_injector = failure_injector
        self._lock = asyncio.Lock()
        self._order_writer = InMemoryAccountWriter(self.account_id)
        self._reservations = ReservationBook(self.account_id)
        self._attribution = StrategyAttributionBook()
        self._positions: dict[Instrument, Decimal] = {}
        self._reserved_positions: dict[Instrument, Decimal] = {}
        self._fills_by_id: dict[str, PaperFill] = {}
        self._fill_by_order: dict[OrderId, str] = {}
        self._commands: dict[CommandId, _CommandRecord] = {}
        self._intents_by_order: dict[OrderId, PaperOrderIntent] = {}
        self._client_to_order: dict[ClientOrderId, OrderId] = {}
        self._kill_switch = KillSwitchController()
        self._enabled = True
        self._halted = False
        self._seed_positions(initial_positions or {}, initial_strategy_positions or {})

    async def submit_order(
        self,
        intent: PaperOrderIntent,
        *,
        risk_decision: RiskDecision | None = None,
        risk_evaluator: RiskEvaluator | None = None,
        accepted_at: datetime | None = None,
        commit_outcome: CommitOutcome = CommitOutcome.DEFINITELY_COMMITTED,
        reconciliation_phase: ReconciliationPhase = ReconciliationPhase.BEFORE_ACCEPTANCE,
        execution_decision: ExecutionDecision | None = None,
    ) -> AccountCommandResult:
        """Risk-check and reserve one complete order through the account lock."""

        if not isinstance(intent, PaperOrderIntent):
            raise ContractViolation("submit_order requires PaperOrderIntent")
        accepted_time = accepted_at or intent.created_at
        validate_utc_datetime(accepted_time, "accepted_at")
        _validate_commit_inputs(commit_outcome, reconciliation_phase)
        async with self._lock:
            previous = self._commands.get(intent.command_id)
            if previous is not None:
                if previous.content != intent:
                    raise IdentityConflictError(
                        "command_id was reused with different order content"
                    )
                return previous.result
            known_intent = self._intents_by_order.get(intent.order_id)
            if known_intent is not None:
                if not _same_order_content(known_intent, intent):
                    raise IdentityConflictError("order_id was reused with different order content")
                result = await self._order_writer.submit_order(intent)
                self._commands[intent.command_id] = _CommandRecord(intent, result)
                return result
            known_order_id = self._client_to_order.get(intent.client_order_id)
            if known_order_id is not None:
                known_intent = self._intents_by_order[known_order_id]
                if not _same_order_content(known_intent, intent):
                    raise IdentityConflictError(
                        "client_order_id was reused with different order content"
                    )
                result = await self._order_writer.submit_order(intent)
                self._commands[intent.command_id] = _CommandRecord(intent, result)
                return result
            if self._kill_switch.blocks_new_orders:
                return self._remember_rejected(
                    intent,
                    _diagnostic("kill_switch_active", "account Kill Switch blocks new orders"),
                )
            if not self._enabled:
                return self._remember_rejected(
                    intent,
                    _diagnostic("account_disabled", "account is not enabled"),
                )
            if self._halted:
                return self._remember_rejected(
                    intent,
                    _diagnostic("account_halted", "account is halted"),
                )
            if risk_decision is not None and risk_evaluator is not None:
                raise ContractViolation("provide either risk_decision or risk_evaluator, not both")
            decision = risk_decision
            if decision is None and risk_evaluator is not None:
                try:
                    decision = risk_evaluator()
                except Exception:
                    decision = RiskDecision(
                        status=RiskDecisionStatus.UNKNOWN,
                        diagnostic=_diagnostic("risk_check_failed", "risk-check failed closed"),
                    )
            if not isinstance(decision, RiskDecision):
                decision = RiskDecision(
                    status=RiskDecisionStatus.UNKNOWN,
                    diagnostic=_diagnostic(
                        "risk_unknown", "no explicit risk decision was supplied"
                    ),
                )
            if decision.status is not RiskDecisionStatus.APPROVED:
                status = (
                    AccountCommandStatus.RECONCILIATION_REQUIRED
                    if decision.status is RiskDecisionStatus.UNKNOWN
                    else AccountCommandStatus.REJECTED
                )
                return self._remember_result(
                    intent,
                    AccountCommandResult(
                        status=status,
                        order_id=intent.order_id,
                        command_id=intent.command_id,
                        diagnostic=decision.diagnostic
                        or _diagnostic("risk_rejected", "risk decision did not approve the order"),
                    ),
                )
            if not _has_complete_risk_audit(decision):
                return self._remember_rejected(
                    intent,
                    _diagnostic(
                        "risk_audit_missing",
                        "approved risk decision is missing immutable audit identity",
                    ),
                )
            if not _risk_decision_matches_intent(decision, intent):
                return self._remember_rejected(
                    intent,
                    _diagnostic(
                        "risk_identity_conflict",
                        "risk decision identity does not match the order intent",
                    ),
                )
            if execution_decision is None:
                return self._remember_rejected(
                    intent,
                    _diagnostic(
                        "execution_decision_missing",
                        "reservation requires a validated execution decision",
                    ),
                )
            reservation = self._build_reservation(intent, execution_decision)
            if isinstance(reservation, Diagnostic):
                return self._remember_rejected(intent, reservation)
            if commit_outcome is CommitOutcome.DEFINITELY_NOT_COMMITTED:
                return self._remember_rejected(
                    intent,
                    _diagnostic(
                        "not_committed",
                        "submission was definitely not committed",
                    ),
                )
            if (
                commit_outcome is CommitOutcome.UNKNOWN
                and reconciliation_phase is ReconciliationPhase.BEFORE_ACCEPTANCE
            ):
                return self._remember_result(
                    intent,
                    AccountCommandResult(
                        status=AccountCommandStatus.RECONCILIATION_REQUIRED,
                        order_id=intent.order_id,
                        command_id=intent.command_id,
                        diagnostic=_diagnostic(
                            "reconciliation_required",
                            "order acceptance commit result is not definite",
                        ),
                    ),
                )
            try:
                if self._failure_injector is not None:
                    self._failure_injector()
                result = await self._order_writer.submit_order(
                    intent,
                    risk_decision=decision,
                    accepted_at=accepted_time,
                    commit_outcome=commit_outcome,
                    reconciliation_phase=reconciliation_phase,
                )
                if result.status is not AccountCommandStatus.ACCEPTED or result.order is None:
                    if result.order is not None and result.order.accepted_sequence is not None:
                        self._reserve_accepted_order(reservation)
                        self._intents_by_order[intent.order_id] = intent
                        self._client_to_order[intent.client_order_id] = intent.order_id
                    return self._remember_result(intent, result)
                self._reserve_accepted_order(reservation)
                self._intents_by_order[intent.order_id] = intent
                self._client_to_order[intent.client_order_id] = intent.order_id
                return self._remember_result(intent, result)
            except Exception:
                return self._remember_result(
                    intent,
                    AccountCommandResult(
                        status=AccountCommandStatus.RECONCILIATION_REQUIRED,
                        order_id=intent.order_id,
                        command_id=intent.command_id,
                        diagnostic=_diagnostic(
                            "account_write_failed",
                            "shared account operation failed before a safe commit",
                        ),
                    ),
                )

    async def cancel_order(self, command: CancelPaperOrderCommand) -> AccountCommandResult:
        """Cancel a pending order and release its remaining reservation."""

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
            result = await self._order_writer.cancel_order(command)
            if result.status is AccountCommandStatus.ACCEPTED:
                self._release_order_reservation(command.order_id)
            self._commands[command.command_id] = _CommandRecord(command, result)
            return result

    async def set_account_state(
        self,
        *,
        enabled: bool | None = None,
        halted: bool | None = None,
    ) -> None:
        """Update local account gates through the serialized account writer."""

        if enabled is None and halted is None:
            raise ContractViolation("account state update requires a field")
        if enabled is not None and not isinstance(enabled, bool):
            raise ContractViolation("enabled must be bool")
        if halted is not None and not isinstance(halted, bool):
            raise ContractViolation("halted must be bool")
        async with self._lock:
            if enabled is not None:
                self._enabled = enabled
            if halted is not None:
                self._halted = halted

    async def submit_fill(self, candidate: PaperFillCandidate) -> AccountExecutionResult:
        """Apply one fully validated candidate atomically in memory.

        The order remains pending because lifecycle/ledger/database commit is
        still the P5-05 boundary. This method changes only the in-memory
        account projection and returns an explicit account-port result.
        """

        from quant_core.paper.execution_coordinator import (
            AccountExecutionResult,
            AccountExecutionStatus,
        )

        if not isinstance(candidate, PaperFillCandidate):
            raise ContractViolation("submit_fill requires PaperFillCandidate")
        async with self._lock:
            existing = self._fills_by_id.get(str(candidate.fill_id))
            if existing is not None:
                if existing != candidate.materialize():
                    return AccountExecutionResult(
                        status=AccountExecutionStatus.IDENTITY_CONFLICT,
                        order_id=candidate.order_id,
                        fill_id=candidate.fill_id,
                        diagnostic=_diagnostic(
                            "fill_identity_conflict", "Fill identity content conflicts"
                        ),
                    )
                return AccountExecutionResult(
                    status=AccountExecutionStatus.DUPLICATE,
                    order_id=candidate.order_id,
                    fill_id=candidate.fill_id,
                )
            existing_fill_id = self._fill_by_order.get(candidate.order_id)
            if existing_fill_id is not None and existing_fill_id != str(candidate.fill_id):
                return AccountExecutionResult(
                    status=AccountExecutionStatus.IDENTITY_CONFLICT,
                    order_id=candidate.order_id,
                    fill_id=candidate.fill_id,
                    diagnostic=_diagnostic(
                        "order_fill_identity_conflict", "order already has another Fill"
                    ),
                )
            order = self._order_writer.get_order(candidate.order_id)
            if order is None or order.status is not PaperOrderStatus.PENDING:
                return AccountExecutionResult(
                    status=AccountExecutionStatus.NOT_COMMITTED,
                    order_id=candidate.order_id,
                    fill_id=candidate.fill_id,
                    diagnostic=_diagnostic("order_not_pending", "current order is not pending"),
                )
            if (
                order.account_id != self.account_id
                or order.strategy_run_id != candidate.strategy_run_id
            ):
                return AccountExecutionResult(
                    status=AccountExecutionStatus.IDENTITY_CONFLICT,
                    order_id=candidate.order_id,
                    fill_id=candidate.fill_id,
                    diagnostic=_diagnostic(
                        "account_execution_identity_conflict", "order identity mismatch"
                    ),
                )
            if (
                order.instrument != candidate.instrument
                or order.side is not candidate.side
                or order.quantity != candidate.quantity
                or candidate.account_id != self.account_id
            ):
                return AccountExecutionResult(
                    status=AccountExecutionStatus.IDENTITY_CONFLICT,
                    order_id=candidate.order_id,
                    fill_id=candidate.fill_id,
                    diagnostic=_diagnostic(
                        "account_execution_identity_conflict",
                        "candidate does not match the current order",
                    ),
                )
            reservation_id = _reservation_id(candidate.order_id)
            reservation = self._reservations.get(reservation_id)
            if reservation is None or reservation.status is not ReservationStatus.ACTIVE:
                return AccountExecutionResult(
                    status=AccountExecutionStatus.NOT_COMMITTED,
                    order_id=candidate.order_id,
                    fill_id=candidate.fill_id,
                    diagnostic=_diagnostic("reservation_missing", "active reservation is required"),
                )
            if reservation.strategy_run_id != candidate.strategy_run_id:
                return AccountExecutionResult(
                    status=AccountExecutionStatus.IDENTITY_CONFLICT,
                    order_id=candidate.order_id,
                    fill_id=candidate.fill_id,
                    diagnostic=_diagnostic(
                        "reservation_identity_conflict",
                        "reservation strategy does not match the candidate",
                    ),
                )
            if candidate.commission_currency != "USD":
                return AccountExecutionResult(
                    status=AccountExecutionStatus.NOT_COMMITTED,
                    order_id=candidate.order_id,
                    fill_id=candidate.fill_id,
                    diagnostic=_diagnostic(
                        "non_usd_commission_currency", "paper account settles in USD"
                    ),
                )
            try:
                next_cash = self._cash_balance
                next_positions = dict(self._positions)
                next_reserved_positions = dict(self._reserved_positions)
                next_attribution = self._attribution.copy()
                if candidate.side is PaperOrderSide.BUY:
                    total_cost = (
                        candidate.quantity * candidate.execution_price + candidate.commission
                    )
                    if total_cost > reservation.amount:
                        return AccountExecutionResult(
                            status=AccountExecutionStatus.NOT_COMMITTED,
                            order_id=candidate.order_id,
                            fill_id=candidate.fill_id,
                            diagnostic=_diagnostic(
                                "reservation_insufficient",
                                "candidate cost exceeds the accepted cash reservation",
                            ),
                        )
                    if total_cost > self._cash_balance:
                        return AccountExecutionResult(
                            status=AccountExecutionStatus.NOT_COMMITTED,
                            order_id=candidate.order_id,
                            fill_id=candidate.fill_id,
                            diagnostic=_diagnostic(
                                "insufficient_cash", "cash is insufficient at execution"
                            ),
                        )
                    next_cash -= total_cost
                    next_positions[candidate.instrument] = (
                        next_positions.get(candidate.instrument, Decimal("0")) + candidate.quantity
                    )
                    next_attribution.add_buy(
                        candidate.strategy_run_id,
                        candidate.instrument,
                        candidate.quantity,
                    )
                else:
                    if (
                        reservation.kind is not ReservationKind.POSITION
                        or reservation.amount != candidate.quantity
                    ):
                        return AccountExecutionResult(
                            status=AccountExecutionStatus.IDENTITY_CONFLICT,
                            order_id=candidate.order_id,
                            fill_id=candidate.fill_id,
                            diagnostic=_diagnostic(
                                "reservation_identity_conflict",
                                "candidate quantity does not match the position reservation",
                            ),
                        )
                    if candidate.quantity > next_positions.get(candidate.instrument, Decimal("0")):
                        return AccountExecutionResult(
                            status=AccountExecutionStatus.NOT_COMMITTED,
                            order_id=candidate.order_id,
                            fill_id=candidate.fill_id,
                            diagnostic=_diagnostic(
                                "insufficient_position", "position is insufficient at execution"
                            ),
                        )
                    next_positions[candidate.instrument] -= candidate.quantity
                    next_reserved_positions[candidate.instrument] = (
                        next_reserved_positions.get(candidate.instrument, Decimal("0"))
                        - candidate.quantity
                    )
                    if next_reserved_positions[candidate.instrument] == Decimal("0"):
                        next_reserved_positions.pop(candidate.instrument)
                    next_attribution.consume_sell(
                        candidate.strategy_run_id,
                        candidate.instrument,
                        candidate.quantity,
                    )
                if self._failure_injector is not None:
                    self._failure_injector()
                self._cash_balance = next_cash
                self._positions = next_positions
                self._reserved_positions = next_reserved_positions
                self._attribution = next_attribution
                self._reservations.transition(reservation_id, ReservationStatus.CONSUMED)
                fill = candidate.materialize()
                self._fills_by_id[str(fill.fill_id)] = fill
                self._fill_by_order[fill.order_id] = str(fill.fill_id)
            except Exception:
                return AccountExecutionResult(
                    status=AccountExecutionStatus.UNKNOWN,
                    order_id=candidate.order_id,
                    fill_id=candidate.fill_id,
                    diagnostic=_diagnostic(
                        "account_execution_unknown", "account update was not safely committed"
                    ),
                )
            return AccountExecutionResult(
                status=AccountExecutionStatus.COMMITTED,
                order_id=candidate.order_id,
                fill_id=candidate.fill_id,
            )

    def snapshot(self) -> PaperAccountSnapshot:
        """Return an immutable account projection for tests and risk checks."""

        positions = tuple(
            AccountPositionSnapshot(
                instrument=instrument,
                quantity=quantity,
                reserved_quantity=self._reserved_positions.get(instrument, Decimal("0")),
            )
            for instrument, quantity in sorted(
                self._positions.items(), key=lambda item: (item[0].exchange, item[0].symbol)
            )
        )
        return PaperAccountSnapshot(
            account_id=self.account_id,
            currency="USD",
            enabled=self._enabled,
            halted=self._halted,
            kill_switch_state=self._kill_switch.state.value,
            cash_balance=self._cash_balance,
            reserved_cash=sum(
                (
                    item.amount
                    for item in self._reservations.active()
                    if item.kind is ReservationKind.CASH
                ),
                Decimal("0"),
            ),
            positions=positions,
            strategy_positions=self._attribution.snapshots(),
        )

    def reservations(self) -> tuple[Reservation, ...]:
        """Return active reservation records."""

        return self._reservations.active()

    def get_order(self, order_id: OrderId) -> PaperOrder | None:
        """Return the current lifecycle snapshot used by execution rechecks."""

        return self._order_writer.get_order(order_id)

    def accepted_orders_fifo(self) -> tuple[PaperOrder, ...]:
        """Expose account-assigned FIFO order snapshots to the coordinator."""

        return self._order_writer.accepted_orders_fifo()

    def fill(self, fill_id: str) -> PaperFill | None:
        """Return one in-memory Fill projection."""

        return self._fills_by_id.get(fill_id)

    async def activate_kill_switch(
        self, *, requested_at: datetime
    ) -> tuple[AccountCommandResult, ...]:
        """Stop new orders, cancel pending orders and release reservations."""

        validate_utc_datetime(requested_at, "requested_at")
        async with self._lock:
            self._kill_switch.activate()
            results: list[AccountCommandResult] = []
            for order in self._order_writer.accepted_orders_fifo():
                if order.status is not PaperOrderStatus.PENDING:
                    continue
                command = CancelPaperOrderCommand(
                    command_id=CommandId(f"killswitch:{order.order_id}:{requested_at.isoformat()}"),
                    account_id=self.account_id,
                    order_id=order.order_id,
                    client_order_id=order.client_order_id,
                    requested_at=requested_at,
                )
                result = await self._order_writer.cancel_order(command)
                results.append(result)
                if result.status is AccountCommandStatus.ACCEPTED:
                    self._release_order_reservation(order.order_id)
            return tuple(results)

    async def resume_kill_switch(
        self,
        *,
        manual_confirmation: bool,
        state_recheck: Callable[[], bool] | None,
    ) -> bool:
        """Resume only after explicit confirmation and a successful recheck."""

        async with self._lock:
            if not manual_confirmation or state_recheck is None or not state_recheck():
                return False
            self._kill_switch.resume(manual_confirmation=True)
            return True

    async def mark_kill_switch_unknown(self) -> None:
        """Fail closed when the Kill Switch state cannot be trusted."""

        async with self._lock:
            self._kill_switch.mark_unknown()

    def _build_reservation(
        self,
        intent: PaperOrderIntent,
        decision: ExecutionDecision,
    ) -> Reservation | Diagnostic:
        if decision.status is not ExecutionDecisionStatus.ELIGIBLE:
            return _diagnostic(
                "execution_decision_rejected", "only an eligible decision can reserve"
            )
        if (
            decision.instrument != intent.instrument
            or decision.side is not intent.side
            or decision.quantity != intent.quantity
            or decision.commission_currency != "USD"
        ):
            return _diagnostic(
                "execution_identity_conflict", "decision does not match order identity"
            )
        assert decision.execution_price is not None
        assert decision.commission is not None
        if decision.commission > self._maximum_commission:
            return _diagnostic(
                "commission_reserve_exceeded",
                "decision commission exceeds the configured reservation maximum",
            )
        if intent.side is PaperOrderSide.BUY:
            amount = intent.quantity * decision.execution_price + self._maximum_commission
            if amount > self.snapshot().available_cash:
                return _diagnostic(
                    "insufficient_cash", "available cash is insufficient for full reservation"
                )
            return Reservation(
                reservation_id=_reservation_id(intent.order_id),
                account_id=self.account_id,
                order_id=intent.order_id,
                strategy_run_id=intent.strategy_run_id,
                kind=ReservationKind.CASH,
                amount=amount,
            )
        position = self.snapshot().position_for(intent.instrument)
        strategy_available = self._attribution.available(intent.strategy_run_id, intent.instrument)
        if intent.quantity > position.available_quantity:
            return _diagnostic("insufficient_position", "available position is insufficient")
        if intent.quantity > strategy_available:
            return _diagnostic(
                "strategy_position_conflict",
                "strategy cannot sell another strategy's attributed position",
            )
        return Reservation(
            reservation_id=_reservation_id(intent.order_id),
            account_id=self.account_id,
            order_id=intent.order_id,
            strategy_run_id=intent.strategy_run_id,
            kind=ReservationKind.POSITION,
            amount=intent.quantity,
            instrument=intent.instrument,
        )

    def _reserve_accepted_order(self, reservation: Reservation) -> None:
        """Retain the full resource reservation for an accepted order result."""

        existing = self._reservations.get(reservation.reservation_id)
        if existing is not None:
            if existing != reservation:
                raise IdentityConflictError(
                    "accepted order reservation identity was reused with different content"
                )
            return
        self._reservations.reserve(reservation)
        if reservation.kind is ReservationKind.POSITION:
            assert reservation.instrument is not None
            self._attribution.reserve_sell(
                reservation.strategy_run_id,
                reservation.instrument,
                reservation.amount,
            )
            self._reserved_positions[reservation.instrument] = (
                self._reserved_positions.get(reservation.instrument, Decimal("0"))
                + reservation.amount
            )

    def _release_order_reservation(self, order_id: OrderId) -> None:
        reservation = self._reservations.get(_reservation_id(order_id))
        if reservation is None or reservation.status is not ReservationStatus.ACTIVE:
            return
        self._reservations.transition(reservation.reservation_id, ReservationStatus.RELEASED)
        if reservation.kind is ReservationKind.POSITION and reservation.instrument is not None:
            current = self._reserved_positions.get(reservation.instrument, Decimal("0"))
            remaining = current - reservation.amount
            if remaining <= Decimal("0"):
                self._reserved_positions.pop(reservation.instrument, None)
            else:
                self._reserved_positions[reservation.instrument] = remaining
            self._attribution.release_sell(
                reservation.strategy_run_id,
                reservation.instrument,
                reservation.amount,
            )

    def _remember_rejected(
        self, intent: PaperOrderIntent, diagnostic: Diagnostic
    ) -> AccountCommandResult:
        return self._remember_result(
            intent,
            AccountCommandResult(
                status=AccountCommandStatus.REJECTED,
                order_id=intent.order_id,
                command_id=intent.command_id,
                diagnostic=diagnostic,
            ),
        )

    def _remember_result(
        self,
        intent: PaperOrderIntent,
        result: AccountCommandResult,
    ) -> AccountCommandResult:
        self._commands[intent.command_id] = _CommandRecord(intent, result)
        return result

    def _seed_positions(
        self,
        positions: Mapping[Instrument, Decimal],
        strategy_positions: Mapping[tuple[StrategyRunId, Instrument], Decimal],
    ) -> None:
        for instrument, quantity in positions.items():
            validate_decimal(quantity, "initial position", allow_zero=True)
            self._positions[instrument] = quantity
        for (strategy_run_id, instrument), quantity in strategy_positions.items():
            validate_decimal(quantity, "initial strategy position", allow_zero=True)
            self._attribution.add_buy(strategy_run_id, instrument, quantity)
        totals: dict[Instrument, Decimal] = {}
        for (__, instrument), quantity in strategy_positions.items():
            totals[instrument] = totals.get(instrument, Decimal("0")) + quantity
        if totals != self._positions:
            raise ContractViolation("initial positions must equal strategy attribution")


def _reservation_id(order_id: OrderId) -> str:
    """Return the deterministic single-reservation identity for one order."""

    return f"reservation:{order_id}"


def _has_complete_risk_audit(decision: RiskDecision) -> bool:
    """Return whether an approved decision carries the required audit identity."""

    return all(
        value is not None
        for value in (
            decision.rule_id,
            decision.account_id,
            decision.strategy_run_id,
            decision.order_id,
            decision.input_snapshot_id,
            decision.event_time,
            decision.decision_id,
        )
    )


def _risk_decision_matches_intent(
    decision: RiskDecision,
    intent: PaperOrderIntent,
) -> bool:
    """Check the immutable risk identity against the submitted order."""

    return (
        decision.account_id == intent.account_id
        and decision.strategy_run_id == intent.strategy_run_id
        and decision.order_id == intent.order_id
    )
