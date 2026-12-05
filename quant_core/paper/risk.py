"""Risk-boundary value types without risk rules or account mutation."""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from quant_core.paper.types import (
    ConnectionState,
    Diagnostic,
    validate_identifier,
    validate_utc_datetime,
)


class RiskDecisionStatus(StrEnum):
    """Result categories for an independent pre-trade risk check."""

    APPROVED = "approved"
    REJECTED = "rejected"
    UNKNOWN = "unknown"


@dataclass(frozen=True, slots=True)
class RiskEvaluationContext:
    """Minimal immutable context supplied to a risk-check adapter."""

    processing_time: datetime
    connection_state: ConnectionState
    session_id: str

    def __post_init__(self) -> None:
        """Validate the context boundary."""

        validate_utc_datetime(self.processing_time, "processing_time")
        object.__setattr__(self, "session_id", validate_identifier(self.session_id, "session_id"))


@dataclass(frozen=True, slots=True)
class RiskDecision:
    """Immutable risk result; it does not reserve funds or positions."""

    status: RiskDecisionStatus
    diagnostic: Diagnostic | None = None
