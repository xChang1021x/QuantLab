"""Paper-order submission orchestration without execution or reservations."""

from datetime import datetime

from quant_core.paper.account import AccountCommandResult
from quant_core.paper.account_writer import CommitOutcome, ReconciliationPhase
from quant_core.paper.execution import ExecutionDecision
from quant_core.paper.orders import CancelPaperOrderCommand, PaperOrderIntent
from quant_core.paper.protocols import AccountWriter, RiskCheck
from quant_core.paper.risk import RiskDecision, RiskDecisionStatus, RiskEvaluationContext
from quant_core.paper.types import (
    AccountId,
    ConnectionState,
    Diagnostic,
    validate_identifier,
    validate_utc_datetime,
)


class PaperOrderManager:
    """Coordinate explicit risk evaluation and serialized writer submission."""

    def __init__(
        self,
        account_writer: AccountWriter,
        risk_check: RiskCheck | None,
        *,
        account_id: AccountId,
        session_id: str,
        connection_state: ConnectionState = ConnectionState.CONNECTED,
    ) -> None:
        """Create a manager with injectable risk and account-writer ports."""

        self._account_writer = account_writer
        self._risk_check = risk_check
        self.account_id = AccountId(validate_identifier(account_id, "account_id"))
        self.session_id = validate_identifier(session_id, "session_id")
        self.connection_state = connection_state

    async def submit_order(
        self,
        intent: PaperOrderIntent,
        *,
        processing_time: datetime,
        commit_outcome: CommitOutcome = CommitOutcome.DEFINITELY_COMMITTED,
        reconciliation_phase: ReconciliationPhase = ReconciliationPhase.BEFORE_ACCEPTANCE,
        execution_decision: ExecutionDecision | None = None,
    ) -> AccountCommandResult:
        """Evaluate risk and submit one intent through the account writer."""

        validate_utc_datetime(processing_time, "processing_time")
        if execution_decision is None:
            return await self._account_writer.submit_order(
                intent,
                risk_evaluator=lambda: self._evaluate_risk(intent, processing_time),
                accepted_at=processing_time,
                commit_outcome=commit_outcome,
                reconciliation_phase=reconciliation_phase,
            )
        return await self._account_writer.submit_order(
            intent,
            risk_evaluator=lambda: self._evaluate_risk(intent, processing_time),
            accepted_at=processing_time,
            commit_outcome=commit_outcome,
            reconciliation_phase=reconciliation_phase,
            execution_decision=execution_decision,
        )

    async def cancel_order(
        self,
        command: CancelPaperOrderCommand,
    ) -> AccountCommandResult:
        """Forward a cancellation request without changing it locally."""

        return await self._account_writer.cancel_order(command)

    def _evaluate_risk(
        self,
        intent: PaperOrderIntent,
        processing_time: datetime,
    ) -> RiskDecision:
        if self._risk_check is None:
            return RiskDecision(
                status=RiskDecisionStatus.UNKNOWN,
                diagnostic=Diagnostic(
                    code="risk_unknown",
                    message="no risk-check implementation was supplied",
                ),
            )
        context = RiskEvaluationContext(
            processing_time=processing_time,
            connection_state=self.connection_state,
            session_id=self.session_id,
        )
        try:
            decision = self._risk_check.evaluate(intent, context)
        except Exception:
            return RiskDecision(
                status=RiskDecisionStatus.UNKNOWN,
                diagnostic=Diagnostic(
                    code="risk_check_failed",
                    message="risk-check evaluation failed closed",
                ),
            )
        if not isinstance(decision, RiskDecision):
            return RiskDecision(
                status=RiskDecisionStatus.UNKNOWN,
                diagnostic=Diagnostic(
                    code="risk_unknown",
                    message="risk-check returned no valid decision",
                ),
            )
        return decision
