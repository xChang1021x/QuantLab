"""Pure-Python paper execution coordination boundaries.

This module connects accepted orders, quality-qualified quote snapshots and
the existing execution/fill contracts.  It deliberately does not mutate an
order, account, reservation or ledger.  The injected account-execution port
is the boundary for later P5-04/P5-05 financial submission.
"""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from threading import RLock
from typing import Protocol, runtime_checkable

from quant_core.backtesting.calendar import ExchangeCalendar
from quant_core.data.contracts import Instrument
from quant_core.paper.account_writer import InMemoryAccountWriter
from quant_core.paper.errors import (
    ContractViolation,
    IdentityConflictError,
    PaperError,
)
from quant_core.paper.execution import (
    ExecutionDecision,
    ExecutionDecisionStatus,
    ExecutionDiagnosticCode,
    QuoteExecutionPolicy,
)
from quant_core.paper.fills import (
    FillRegistryStatus,
    InMemoryFillRegistry,
    PaperFill,
    PaperFillCandidate,
    paper_fill_candidate_from_execution,
)
from quant_core.paper.market_events import PaperQuote
from quant_core.paper.orders import (
    PaperOrder,
    PaperOrderIntent,
    PaperOrderStatus,
)
from quant_core.paper.quality import (
    MarketDataConnectionState,
    MarketEventAssessment,
)
from quant_core.paper.session import assess_session
from quant_core.paper.types import (
    AccountId,
    Diagnostic,
    DiagnosticSeverity,
    FillId,
    OrderId,
    validate_identifier,
    validate_utc_datetime,
)


class AccountExecutionStatus(StrEnum):
    """Classification returned by the injected account-execution port."""

    COMMITTED = "committed"
    DUPLICATE = "duplicate"
    NOT_COMMITTED = "not_committed"
    UNKNOWN = "unknown"
    IDENTITY_CONFLICT = "identity_conflict"


@dataclass(frozen=True, slots=True)
class AccountExecutionResult:
    """Pure result envelope from a test or future account-execution port.

    ``COMMITTED`` means only that the injected port accepted the candidate for
    this boundary.  It is not a claim that a PostgreSQL transaction or
    financial settlement occurred.
    """

    status: AccountExecutionStatus
    order_id: OrderId
    fill_id: FillId
    diagnostic: Diagnostic | None = None

    def __post_init__(self) -> None:
        """Normalize the returned identities and validate the status."""

        if not isinstance(self.status, AccountExecutionStatus):
            raise ContractViolation("account execution status is invalid")
        object.__setattr__(
            self,
            "order_id",
            OrderId(validate_identifier(self.order_id, "order_id")),
        )
        object.__setattr__(
            self,
            "fill_id",
            FillId(validate_identifier(self.fill_id, "fill_id")),
        )
        if self.diagnostic is not None and not isinstance(self.diagnostic, Diagnostic):
            raise ContractViolation("account execution diagnostic is invalid")


@runtime_checkable
class AccountExecutionPort(Protocol):
    """Port for later account reservation/ledger submission."""

    async def submit_fill(
        self,
        candidate: PaperFillCandidate,
    ) -> AccountExecutionResult:
        """Submit one candidate with its original immutable identities."""

        ...


@runtime_checkable
class PendingOrderSource(Protocol):
    """Read-only source of account-assigned FIFO order snapshots."""

    def accepted_orders_fifo(self) -> tuple[PaperOrder, ...]:
        """Return accepted orders ordered by account FIFO identity."""

        ...


@dataclass(frozen=True, slots=True)
class QuoteSnapshot:
    """A quote plus the quality-gate result observed for that quote."""

    quote: PaperQuote
    assessment: MarketEventAssessment
    connection_state: MarketDataConnectionState

    def __post_init__(self) -> None:
        """Prevent a quality result from being attached to another event."""

        if self.assessment.event_id != str(self.quote.event.event_id):
            raise ContractViolation(
                "quote snapshot assessment must belong to the quote event"
            )
        if self.assessment.source != self.quote.event.source:
            raise ContractViolation(
                "quote snapshot assessment source does not match the quote"
            )
        if self.assessment.instrument != self.quote.event.instrument:
            raise ContractViolation(
                "quote snapshot assessment instrument does not match the quote"
            )
        if self.assessment.payload_identity != self.quote.event.payload_identity:
            raise ContractViolation(
                "quote snapshot assessment payload does not match the quote"
            )
        if self.assessment.quote_id != str(self.quote.quote_id):
            raise ContractViolation(
                "quote snapshot assessment Quote ID does not match the quote"
            )
        if self.quote.event.event_time > self.quote.event.available_at:
            raise ContractViolation("quote event_time must not follow available_at")
        if not isinstance(self.connection_state, MarketDataConnectionState):
            raise ContractViolation("quote snapshot connection state is invalid")


@runtime_checkable
class QuoteSnapshotSource(Protocol):
    """Read-only source of already-received quote snapshots."""

    def quotes_for(
        self,
        instrument: Instrument,
        processing_time: datetime,
    ) -> Sequence[QuoteSnapshot]:
        """Return snapshots available no later than the supplied as-of time."""

        ...


class ExecutionResultStatus(StrEnum):
    """Coordinator outcomes, deliberately distinct from order ``FILLED``."""

    ACCOUNT_PORT_ACCEPTED = "account_port_accepted"
    DUPLICATE = "duplicate"
    REJECTED = "rejected"
    ACCOUNT_PORT_NOT_COMMITTED = "account_port_not_committed"
    RECONCILIATION_REQUIRED = "reconciliation_required"
    IDENTITY_CONFLICT = "identity_conflict"
    FIFO_BLOCKED = "fifo_blocked"


@dataclass(frozen=True, slots=True)
class ExecutionResult:
    """Immutable coordinator outcome with no order-state side effect."""

    status: ExecutionResultStatus
    order_id: OrderId
    fill_id: FillId | None = None
    decision: ExecutionDecision | None = None
    candidate: PaperFillCandidate | None = None
    paper_fill: PaperFill | None = None
    account_result: AccountExecutionResult | None = None
    diagnostic: Diagnostic | None = None


@runtime_checkable
class ExecutionAttemptStore(Protocol):
    """Shared process-local record of formal execution attempts."""

    def get(self, order_id: OrderId) -> ExecutionResult | None:
        """Return the first or in-flight result for one order."""

        ...

    def begin(
        self,
        result: ExecutionResult,
    ) -> ExecutionResult | None:
        """Record an in-flight account attempt or return an existing result."""

        ...

    def record(self, result: ExecutionResult) -> ExecutionResult:
        """Record a final rejection or pre-account execution result."""

        ...

    def complete(self, result: ExecutionResult) -> ExecutionResult:
        """Replace an in-flight result with the verified port outcome."""

        ...


class InMemoryExecutionAttemptStore:
    """Shared process-local attempt evidence; not restart durable."""

    def __init__(self) -> None:
        self._lock = RLock()
        self._by_order: dict[OrderId, ExecutionResult] = {}
        self._by_fill: dict[FillId, ExecutionResult] = {}

    def get(self, order_id: OrderId) -> ExecutionResult | None:
        with self._lock:
            return self._by_order.get(order_id)

    def begin(self, result: ExecutionResult) -> ExecutionResult | None:
        with self._lock:
            existing = self._by_order.get(result.order_id)
            if existing is not None:
                if existing.fill_id != result.fill_id:
                    raise IdentityConflictError(
                        "order execution attempt reused a different Fill ID"
                    )
                return existing
            self._store(result)
            return None

    def record(self, result: ExecutionResult) -> ExecutionResult:
        with self._lock:
            existing = self._by_order.get(result.order_id)
            if existing is not None:
                if existing.fill_id != result.fill_id:
                    raise IdentityConflictError(
                        "order execution attempt reused a different Fill ID"
                    )
                return existing
            self._store(result)
            return result

    def complete(self, result: ExecutionResult) -> ExecutionResult:
        with self._lock:
            existing = self._by_order.get(result.order_id)
            if existing is None:
                self._store(result)
                return result
            if existing.fill_id != result.fill_id:
                raise IdentityConflictError(
                    "account execution completion reused a different Fill ID"
                )
            self._by_order[result.order_id] = result
            if result.fill_id is not None:
                self._by_fill[result.fill_id] = result
            return result

    def _store(self, result: ExecutionResult) -> None:
        self._by_order[result.order_id] = result
        if result.fill_id is not None:
            self._by_fill[result.fill_id] = result


class PaperExecutionCoordinator:
    """Coordinate quote-driven candidate submission without financial mutation."""

    def __init__(
        self,
        *,
        account_id: AccountId,
        order_source: PendingOrderSource | InMemoryAccountWriter,
        quote_source: QuoteSnapshotSource,
        account_execution_port: AccountExecutionPort,
        session_calendar: ExchangeCalendar | None,
        execution_policy: QuoteExecutionPolicy | None = None,
        fill_registry: InMemoryFillRegistry | None = None,
        attempt_store: ExecutionAttemptStore | None = None,
    ) -> None:
        """Create a coordinator with explicit order, quote and account ports."""

        self.account_id = AccountId(validate_identifier(account_id, "account_id"))
        self._order_source = order_source
        self._quote_source = quote_source
        self._account_execution_port = account_execution_port
        if session_calendar is None:
            raise ContractViolation("an explicit session calendar is required")
        self._session_calendar = session_calendar
        self._execution_policy = execution_policy or QuoteExecutionPolicy()
        self._fill_registry = fill_registry or InMemoryFillRegistry()
        self._attempt_store = attempt_store or InMemoryExecutionAttemptStore()
        self._lock = asyncio.Lock()

    async def execute_order(
        self,
        order_id: OrderId,
        *,
        processing_time: datetime,
    ) -> ExecutionResult:
        """Execute one accepted pending order through the injected port."""

        order_id = OrderId(validate_identifier(order_id, "order_id"))
        validate_utc_datetime(processing_time, "processing_time")
        async with self._lock:
            return await self._execute_locked(order_id, processing_time)

    async def execute_pending(
        self,
        *,
        processing_time: datetime,
    ) -> tuple[ExecutionResult, ...]:
        """Process the source's accepted orders in account FIFO order."""

        validate_utc_datetime(processing_time, "processing_time")
        orders = self._ordered_orders()
        return tuple(
            [
                await self.execute_order(
                    order.order_id,
                    processing_time=processing_time,
                )
                for order in orders
                if order.status is PaperOrderStatus.PENDING
            ]
        )

    async def _execute_locked(
        self,
        order_id: OrderId,
        processing_time: datetime,
    ) -> ExecutionResult:
        order = self._find_order(order_id)
        if order is None:
            return self._rejected(order_id, "unknown_order", "order does not exist")
        if order.account_id != self.account_id:
            return self._rejected(
                order_id,
                "account_mismatch",
                "order account does not belong to the coordinator",
            )
        if order.status is PaperOrderStatus.RECONCILIATION_REQUIRED:
            return ExecutionResult(
                status=ExecutionResultStatus.RECONCILIATION_REQUIRED,
                order_id=order_id,
                diagnostic=_diagnostic(
                    "reconciliation_required",
                    "order cannot execute before explicit reconciliation",
                ),
            )
        if order.status is not PaperOrderStatus.PENDING:
            return self._rejected(
                order_id,
                "invalid_order_state",
                "only a pending order can be executed",
            )
        if order.accepted_at is None:
            return self._rejected(
                order_id,
                "missing_acceptance_time",
                "pending order must retain accepted_at",
            )
        if processing_time < order.accepted_at:
            return self._rejected(
                order_id,
                "processing_before_acceptance",
                "processing time cannot precede order acceptance",
            )

        previous = self._attempt_store.get(order_id)
        if previous is not None:
            return _repeat_result(previous)
        fifo_block = self._fifo_blocker(order)
        if fifo_block is not None:
            return fifo_block

        try:
            snapshots = tuple(
                self._quote_source.quotes_for(order.instrument, order.accepted_at)
            )
        except Exception:
            return self._record_attempt(
                self._rejected(
                    order_id,
                    "quote_source_error",
                    "quote snapshot source failed closed",
                )
            )
        if not snapshots:
            return self._record_attempt(
                self._rejected(
                    order_id,
                    ExecutionDiagnosticCode.QUALITY_GATE_BLOCKED.value,
                    "no quote snapshot was supplied",
                )
            )

        active_snapshots = tuple(
            snapshot
            for snapshot in snapshots
            if snapshot.connection_state is MarketDataConnectionState.ACTIVE
        )
        if not active_snapshots:
            return self._record_attempt(
                self._rejected(
                    order_id,
                    ExecutionDiagnosticCode.PROVIDER_NOT_ACTIVE.value,
                    "no supplied quote belongs to an ACTIVE provider stream",
                )
            )
        intent = _intent_from_order(order)

        acceptance_candidates: list[QuoteSnapshot] = []
        acceptance_failures: list[tuple[QuoteSnapshot, Diagnostic]] = []
        for snapshot in active_snapshots:
            session_diagnostic = self._session_diagnostic(
                snapshot.quote,
                order.accepted_at,
            )
            validation = session_diagnostic or self._execution_policy.validate_quote(
                intent,
                snapshot.quote,
                order.accepted_at,
                connection_state=MarketDataConnectionState.ACTIVE,
                quality_assessment=snapshot.assessment,
            )
            if validation is None:
                acceptance_candidates.append(snapshot)
            else:
                acceptance_failures.append((snapshot, validation))
        if not acceptance_candidates:
            diagnostic = _latest_diagnostic(acceptance_failures)
            if diagnostic is None:
                diagnostic = _diagnostic(
                    ExecutionDiagnosticCode.QUALITY_GATE_BLOCKED.value,
                    "no quote was eligible at order acceptance",
                )
            return self._record_attempt(
                self._rejected(
                    order_id,
                    diagnostic.code,
                    diagnostic.message,
                )
            )
        quality_assessments = {
            snapshot.quote.quote_id: snapshot.assessment
            for snapshot in acceptance_candidates
        }
        try:
            decision = self._execution_policy.select_quote(
                intent,
                tuple(snapshot.quote for snapshot in acceptance_candidates),
                order.accepted_at,
                connection_state=MarketDataConnectionState.ACTIVE,
                quality_assessments=quality_assessments,
            )
        except (PaperError, ValueError) as error:
            return self._record_attempt(
                self._rejected(
                    order_id,
                    "execution_policy_rejected",
                    str(error),
                )
            )
        if decision.status is not ExecutionDecisionStatus.ELIGIBLE:
            return self._record_attempt(
                ExecutionResult(
                    status=ExecutionResultStatus.REJECTED,
                    order_id=order_id,
                    decision=decision,
                    diagnostic=decision.diagnostic,
                )
            )

        if decision.commission_currency != "USD":
            return self._record_attempt(
                self._rejected(
                    order_id,
                    "non_usd_commission_currency",
                    "paper account settlement requires USD commission currency",
                    decision=decision,
                )
            )

        selected_snapshot = next(
            snapshot
            for snapshot in acceptance_candidates
            if snapshot.quote.quote_id == decision.quote_id
        )
        execution_diagnostic = self._session_diagnostic(
            selected_snapshot.quote,
            processing_time,
        ) or self._execution_policy.validate_quote(
            intent,
            selected_snapshot.quote,
            processing_time,
            connection_state=MarketDataConnectionState.ACTIVE,
            quality_assessment=selected_snapshot.assessment,
        )
        if execution_diagnostic is not None:
            return self._record_attempt(
                self._rejected(
                    order_id,
                    execution_diagnostic.code,
                    execution_diagnostic.message,
                    decision=decision,
                )
            )

        try:
            candidate = paper_fill_candidate_from_execution(
                intent,
                decision,
                accepted_at=order.accepted_at,
                executed_at=processing_time,
            )
            paper_fill = candidate.materialize()
            registry_result = self._fill_registry.register(paper_fill)
        except IdentityConflictError:
            return self._record_attempt(
                ExecutionResult(
                    status=ExecutionResultStatus.IDENTITY_CONFLICT,
                    order_id=order_id,
                    diagnostic=_diagnostic(
                        "fill_identity_conflict",
                        "order or Fill identity conflicts with an existing fill",
                    ),
                )
            )
        except (PaperError, ValueError) as error:
            return self._record_attempt(
                self._rejected(
                    order_id,
                    "fill_contract_rejected",
                    str(error),
                    decision=decision,
                )
            )

        if registry_result.status is FillRegistryStatus.DUPLICATE:
            previous = self._attempt_store.get(order_id)
            if previous is not None:
                return _repeat_result(previous)
            return self._record_attempt(
                ExecutionResult(
                    status=ExecutionResultStatus.RECONCILIATION_REQUIRED,
                    order_id=order_id,
                    fill_id=candidate.fill_id,
                    decision=decision,
                    candidate=candidate,
                    paper_fill=paper_fill,
                    diagnostic=_diagnostic(
                        "fill_without_submission_evidence",
                        "Fill Registry has the Fill but no account submission evidence exists",
                    ),
                )
            )

        in_flight = ExecutionResult(
            status=ExecutionResultStatus.RECONCILIATION_REQUIRED,
            order_id=order_id,
            fill_id=candidate.fill_id,
            decision=decision,
            candidate=candidate,
            paper_fill=paper_fill,
            diagnostic=_diagnostic(
                "account_execution_in_flight",
                "account execution was started and its result is not yet verified",
                severity=DiagnosticSeverity.WARNING,
            ),
        )
        try:
            existing_attempt = self._attempt_store.begin(in_flight)
        except IdentityConflictError:
            original_attempt = self._attempt_store.get(order_id)
            return _attempt_identity_conflict(
                order_id,
                decision,
                candidate,
                paper_fill,
                original_attempt,
            )
        if existing_attempt is not None:
            return _repeat_result(existing_attempt)

        try:
            account_result = await self._account_execution_port.submit_fill(candidate)
        except asyncio.CancelledError:
            cancellation_result = ExecutionResult(
                status=ExecutionResultStatus.RECONCILIATION_REQUIRED,
                order_id=order_id,
                fill_id=candidate.fill_id,
                decision=decision,
                candidate=candidate,
                paper_fill=paper_fill,
                diagnostic=_diagnostic(
                    "account_execution_cancelled",
                    "account submission was cancelled and its commit result is unknown",
                ),
            )
            self._attempt_store.complete(cancellation_result)
            raise
        except Exception:
            result = ExecutionResult(
                status=ExecutionResultStatus.RECONCILIATION_REQUIRED,
                order_id=order_id,
                fill_id=candidate.fill_id,
                decision=decision,
                candidate=candidate,
                paper_fill=paper_fill,
                diagnostic=_diagnostic(
                    "account_execution_unknown",
                    "account execution raised an unknown-result failure",
                ),
            )
            return self._attempt_store.complete(result)

        if not isinstance(account_result, AccountExecutionResult):
            result = ExecutionResult(
                status=ExecutionResultStatus.RECONCILIATION_REQUIRED,
                order_id=order_id,
                fill_id=candidate.fill_id,
                decision=decision,
                candidate=candidate,
                paper_fill=paper_fill,
                diagnostic=_diagnostic(
                    "account_execution_invalid_result",
                    "account port returned an invalid result object",
                ),
            )
            return self._attempt_store.complete(result)

        if (
            account_result.order_id != candidate.order_id
            or account_result.fill_id != candidate.fill_id
        ):
            result = ExecutionResult(
                status=ExecutionResultStatus.IDENTITY_CONFLICT,
                order_id=order_id,
                fill_id=candidate.fill_id,
                decision=decision,
                candidate=candidate,
                paper_fill=paper_fill,
                account_result=account_result,
                diagnostic=_diagnostic(
                    "account_result_identity_conflict",
                    "account port returned a different order or Fill identity",
                ),
            )
            return self._attempt_store.complete(result)

        result = _result_from_account_port(
            order_id,
            candidate,
            paper_fill,
            decision,
            account_result,
        )
        return self._attempt_store.complete(result)

    def _find_order(self, order_id: OrderId) -> PaperOrder | None:
        for order in self._ordered_orders():
            if order.order_id == order_id:
                return order
        return None

    def _ordered_orders(self) -> tuple[PaperOrder, ...]:
        return tuple(
            sorted(
                self._order_source.accepted_orders_fifo(),
                key=lambda order: (
                    order.accepted_sequence or 0,
                    str(order.order_id),
                ),
            )
        )

    def _fifo_blocker(self, target: PaperOrder) -> ExecutionResult | None:
        for order in self._ordered_orders():
            if order.order_id == target.order_id:
                return None
            if order.account_id != self.account_id:
                continue
            if order.status is not PaperOrderStatus.PENDING:
                continue
            previous = self._attempt_store.get(order.order_id)
            if previous is None:
                return ExecutionResult(
                    status=ExecutionResultStatus.FIFO_BLOCKED,
                    order_id=target.order_id,
                    diagnostic=_diagnostic(
                        "fifo_blocked",
                        "an earlier pending order has not had an execution attempt",
                    ),
                )
            if previous.status in {
                ExecutionResultStatus.RECONCILIATION_REQUIRED,
                ExecutionResultStatus.IDENTITY_CONFLICT,
            }:
                diagnostic_code = (
                    "fifo_blocked_identity_conflict"
                    if previous.status is ExecutionResultStatus.IDENTITY_CONFLICT
                    else "fifo_blocked_reconciliation"
                )
                reason = (
                    "an earlier order has an unresolved Fill or account identity conflict"
                    if previous.status is ExecutionResultStatus.IDENTITY_CONFLICT
                    else "an earlier order has an unresolved account execution result"
                )
                details: tuple[tuple[str, str], ...] = ()
                if previous.diagnostic is not None:
                    details = (("prior_diagnostic", previous.diagnostic.code),)
                return ExecutionResult(
                    status=ExecutionResultStatus.FIFO_BLOCKED,
                    order_id=target.order_id,
                    diagnostic=_diagnostic(
                        diagnostic_code,
                        reason,
                        details=details,
                    ),
                )
        return None

    def _record_attempt(self, result: ExecutionResult) -> ExecutionResult:
        return self._attempt_store.record(result)

    def _session_diagnostic(
        self,
        quote: PaperQuote,
        at: datetime,
    ) -> Diagnostic | None:
        try:
            assessment = assess_session(
                at,
                self._session_calendar,
                trading_status=quote.event.trading_status,
            )
        except Exception:
            return _diagnostic(
                "session_unavailable",
                "trusted exchange session information is unavailable",
            )
        if assessment.execution_eligible:
            return None
        return assessment.diagnostic or _diagnostic(
            "session_unavailable",
            "quote is not eligible in the regular trading session",
        )

    @staticmethod
    def _rejected(
        order_id: OrderId,
        code: str,
        message: str,
        *,
        decision: ExecutionDecision | None = None,
    ) -> ExecutionResult:
        return ExecutionResult(
            status=ExecutionResultStatus.REJECTED,
            order_id=order_id,
            decision=decision,
            diagnostic=_diagnostic(code, message),
        )


def _intent_from_order(order: PaperOrder) -> PaperOrderIntent:
    return PaperOrderIntent(
        order_id=order.order_id,
        client_order_id=order.client_order_id,
        command_id=order.command_id,
        account_id=order.account_id,
        strategy_run_id=order.strategy_run_id,
        instrument=order.instrument,
        side=order.side,
        quantity=order.quantity,
        created_at=order.created_at,
        order_type=order.order_type,
    )


def _result_from_account_port(
    order_id: OrderId,
    candidate: PaperFillCandidate,
    paper_fill: PaperFill,
    decision: ExecutionDecision,
    account_result: AccountExecutionResult,
) -> ExecutionResult:
    if account_result.status is AccountExecutionStatus.COMMITTED:
        status = ExecutionResultStatus.ACCOUNT_PORT_ACCEPTED
    elif account_result.status is AccountExecutionStatus.DUPLICATE:
        status = ExecutionResultStatus.DUPLICATE
    elif account_result.status is AccountExecutionStatus.NOT_COMMITTED:
        status = ExecutionResultStatus.ACCOUNT_PORT_NOT_COMMITTED
    elif account_result.status is AccountExecutionStatus.UNKNOWN:
        status = ExecutionResultStatus.RECONCILIATION_REQUIRED
    else:
        status = ExecutionResultStatus.IDENTITY_CONFLICT
    diagnostic = account_result.diagnostic
    if status is ExecutionResultStatus.IDENTITY_CONFLICT and diagnostic is None:
        diagnostic = _diagnostic(
            "account_execution_identity_conflict",
            "account port reported an unresolved identity conflict",
        )
    return ExecutionResult(
        status=status,
        order_id=order_id,
        fill_id=candidate.fill_id,
        decision=decision,
        candidate=candidate,
        paper_fill=paper_fill,
        account_result=account_result,
        diagnostic=diagnostic,
    )


def _attempt_identity_conflict(
    order_id: OrderId,
    decision: ExecutionDecision,
    candidate: PaperFillCandidate,
    paper_fill: PaperFill,
    original_attempt: ExecutionResult | None,
) -> ExecutionResult:
    """Report a Fill collision without changing the original attempt.

    ``begin`` is the atomic ownership check.  A collision is deliberately not
    sent through ``record`` because the original order-to-Fill identity must
    remain authoritative until an explicit reconciliation boundary exists.
    """

    original_fill_id = (
        candidate.fill_id if original_attempt is None else original_attempt.fill_id
    )
    original_details = (
        ()
        if original_attempt is None
        else (
            ("original_fill_id", str(original_attempt.fill_id)),
            ("requested_fill_id", str(candidate.fill_id)),
        )
    )
    return ExecutionResult(
        status=ExecutionResultStatus.IDENTITY_CONFLICT,
        order_id=order_id,
        fill_id=original_fill_id,
        decision=(decision if original_attempt is None else original_attempt.decision),
        candidate=(candidate if original_attempt is None else original_attempt.candidate),
        paper_fill=(paper_fill if original_attempt is None else original_attempt.paper_fill),
        account_result=(
            None if original_attempt is None else original_attempt.account_result
        ),
        diagnostic=_diagnostic(
            "execution_attempt_identity_conflict",
            "an existing execution attempt has a different Fill ID",
            details=original_details,
        ),
    )


def _repeat_result(
    previous: ExecutionResult,
) -> ExecutionResult:
    """Return the first formal outcome without policy or account I/O.

    A successful account submission is the only outcome that is relabelled as
    a duplicate on a later request.  Rejections, unknown commit outcomes and
    identity conflicts retain their original evidence and diagnostics so a
    repeat cannot manufacture success or silently retry the account boundary.
    """

    if previous.status is not ExecutionResultStatus.ACCOUNT_PORT_ACCEPTED:
        return previous
    return ExecutionResult(
        status=ExecutionResultStatus.DUPLICATE,
        order_id=previous.order_id,
        fill_id=previous.fill_id,
        decision=previous.decision,
        candidate=previous.candidate,
        paper_fill=previous.paper_fill,
        account_result=previous.account_result,
        diagnostic=_diagnostic(
            "duplicate_execution",
            "order execution was already submitted with this Fill identity",
            severity=DiagnosticSeverity.INFO,
        ),
    )


def _latest_diagnostic(
    failures: list[tuple[QuoteSnapshot, Diagnostic]],
) -> Diagnostic | None:
    """Return the diagnostic associated with the newest rejected snapshot."""

    if not failures:
        return None
    _, diagnostic = max(
        failures,
        key=lambda item: (
            item[0].quote.event.event_time,
            item[0].quote.event.available_at,
            str(item[0].quote.quote_id),
        ),
    )
    return diagnostic


def _diagnostic(
    code: str,
    message: str,
    *,
    severity: DiagnosticSeverity = DiagnosticSeverity.ERROR,
    details: tuple[tuple[str, str], ...] = (),
) -> Diagnostic:
    return Diagnostic(
        code=code,
        message=message,
        severity=severity,
        details=details,
    )
