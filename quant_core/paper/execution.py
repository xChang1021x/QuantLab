"""Execution-policy result types without fill creation."""

from dataclasses import dataclass
from enum import StrEnum

from quant_core.paper.types import Diagnostic, QuoteId


class ExecutionDecisionStatus(StrEnum):
    """Decision categories for a future quote-driven policy adapter."""

    ELIGIBLE = "eligible"
    REJECTED = "rejected"


@dataclass(frozen=True, slots=True)
class ExecutionDecision:
    """Immutable policy decision; it never creates a Fill."""

    status: ExecutionDecisionStatus
    quote_id: QuoteId | None = None
    diagnostic: Diagnostic | None = None
