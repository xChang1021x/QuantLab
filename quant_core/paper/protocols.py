"""Ports connecting paper contracts to future runtime adapters.

All ports are intentionally side-effect-free at definition time. Concrete
providers, writers, repositories, and execution services belong to later
work packages and remain outside this package.
"""

from collections.abc import AsyncIterator, Sequence
from datetime import datetime
from typing import Protocol, runtime_checkable

from quant_core.data.contracts import Instrument
from quant_core.paper.account import AccountCommandResult
from quant_core.paper.account_writer import (
    CommitOutcome,
    ReconciliationPhase,
    RiskEvaluator,
)
from quant_core.paper.execution import ExecutionDecision
from quant_core.paper.logging import AuditLogRecord
from quant_core.paper.market_events import MarketEvent, PaperQuote
from quant_core.paper.orders import CancelPaperOrderCommand, PaperOrderIntent
from quant_core.paper.recovery import RecoveryResult, RuntimeCheckpoint
from quant_core.paper.risk import RiskDecision, RiskEvaluationContext
from quant_core.paper.types import ConnectionState


@runtime_checkable
class MarketDataProvider(Protocol):
    """Provider-neutral asynchronous normalized-event port."""

    async def connect(self) -> None:
        """Connect an adapter without exposing provider SDK objects."""

    async def disconnect(self) -> None:
        """Disconnect an adapter and stop its event stream."""

    async def subscribe(self, instruments: Sequence[Instrument]) -> None:
        """Request normalized events for instruments."""

    async def unsubscribe(self, instruments: Sequence[Instrument]) -> None:
        """Remove normalized event subscriptions."""

    @property
    def connection_state(self) -> ConnectionState:
        """Return the adapter's observable connection state."""

    def event_stream(self) -> AsyncIterator[MarketEvent]:
        """Return an async iterator over normalized events."""


@runtime_checkable
class AccountWriter(Protocol):
    """Single-account writer port for future serialized commands."""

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
        """Submit an intent to a future account writer."""

    async def cancel_order(self, command: CancelPaperOrderCommand) -> AccountCommandResult:
        """Request cancellation through the account writer."""


@runtime_checkable
class PaperExecutionPolicy(Protocol):
    """Quote-driven execution decision port without fill creation."""

    def evaluate(
        self,
        intent: PaperOrderIntent,
        quote: PaperQuote,
        processing_time: datetime,
    ) -> ExecutionDecision:
        """Evaluate quote eligibility without mutating an account."""


@runtime_checkable
class RiskCheck(Protocol):
    """Independent pre-trade risk-check port."""

    def evaluate(
        self,
        intent: PaperOrderIntent,
        context: RiskEvaluationContext,
    ) -> RiskDecision:
        """Return an auditable decision without reserving or executing."""


@runtime_checkable
class StateRecovery(Protocol):
    """State-only recovery port for a future durable adapter."""

    async def recover(self, checkpoint: RuntimeCheckpoint) -> RecoveryResult:
        """Restore state without replaying historical trading side effects."""


@runtime_checkable
class AuditLogger(Protocol):
    """Operational audit-log port distinct from the financial ledger."""

    def record(self, record: AuditLogRecord) -> None:
        """Record a redacted operational event."""
