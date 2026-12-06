"""Pure-Python contracts for the QuantLab paper-trading phase.

This package intentionally contains ports and immutable boundary types only.
It does not connect to a provider, broker, database, or web framework.
"""

from quant_core.paper.account import AccountCommandResult, AccountCommandStatus
from quant_core.paper.clock import ClockObservation, DeterministicPaperClock, PaperClock
from quant_core.paper.errors import (
    ContractViolation,
    DuplicateIdentityError,
    IdentityConflictError,
    InvalidStateError,
    PaperError,
    ReconciliationRequiredError,
    StaleDataError,
    ValidationError,
)
from quant_core.paper.execution import ExecutionDecision, ExecutionDecisionStatus
from quant_core.paper.fake_provider import FakeMarketDataProvider
from quant_core.paper.logging import (
    AuditLogRecord,
    build_audit_record,
    get_logger,
    log_audit_record,
    redact_fields,
)
from quant_core.paper.market_events import MarketEvent, MarketEventType, PaperQuote, PaperTrade
from quant_core.paper.orders import PaperOrderIntent, PaperOrderSide, PaperOrderType
from quant_core.paper.protocols import (
    AccountWriter,
    AuditLogger,
    MarketDataProvider,
    PaperExecutionPolicy,
    RiskCheck,
    StateRecovery,
)
from quant_core.paper.quality import (
    GapRecoveryWatermark,
    MarketDataConnectionState,
    MarketDataQualityGate,
    MarketEventAssessment,
    MarketQualityCode,
    MarketQualityStatus,
)
from quant_core.paper.recovery import (
    RecoveryResult,
    RecoveryStatus,
    RuntimeCheckpoint,
)
from quant_core.paper.risk import RiskDecision, RiskDecisionStatus, RiskEvaluationContext
from quant_core.paper.session import (
    ExplicitExchangeCalendar,
    SessionEventAssessment,
    SessionEventStatus,
    assess_session,
)
from quant_core.paper.types import (
    AccountId,
    ClientOrderId,
    ConnectionState,
    Diagnostic,
    DiagnosticSeverity,
    EventId,
    OrderId,
    QuoteId,
    StrategyRunId,
    validate_decimal,
    validate_identifier,
    validate_utc_datetime,
)

__all__ = [
    "AccountCommandResult",
    "AccountCommandStatus",
    "AccountId",
    "AccountWriter",
    "AuditLogRecord",
    "AuditLogger",
    "ClientOrderId",
    "ClockObservation",
    "ConnectionState",
    "ContractViolation",
    "Diagnostic",
    "DiagnosticSeverity",
    "DeterministicPaperClock",
    "DuplicateIdentityError",
    "EventId",
    "ExecutionDecision",
    "ExecutionDecisionStatus",
    "ExplicitExchangeCalendar",
    "FakeMarketDataProvider",
    "GapRecoveryWatermark",
    "IdentityConflictError",
    "InvalidStateError",
    "MarketDataProvider",
    "MarketDataConnectionState",
    "MarketEvent",
    "MarketEventType",
    "MarketDataQualityGate",
    "MarketEventAssessment",
    "MarketQualityCode",
    "MarketQualityStatus",
    "OrderId",
    "PaperClock",
    "PaperError",
    "PaperExecutionPolicy",
    "PaperOrderIntent",
    "PaperOrderSide",
    "PaperOrderType",
    "PaperQuote",
    "PaperTrade",
    "QuoteId",
    "ReconciliationRequiredError",
    "RecoveryResult",
    "RecoveryStatus",
    "RiskCheck",
    "RiskDecision",
    "RiskDecisionStatus",
    "RiskEvaluationContext",
    "StaleDataError",
    "StateRecovery",
    "SessionEventAssessment",
    "SessionEventStatus",
    "StrategyRunId",
    "ValidationError",
    "build_audit_record",
    "assess_session",
    "get_logger",
    "log_audit_record",
    "redact_fields",
    "RuntimeCheckpoint",
    "validate_decimal",
    "validate_identifier",
    "validate_utc_datetime",
]
