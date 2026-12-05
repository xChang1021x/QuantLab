"""Account-writer result types; no account state or reservation logic."""

from dataclasses import dataclass
from enum import StrEnum

from quant_core.paper.types import Diagnostic, OrderId


class AccountCommandStatus(StrEnum):
    """Outcome categories an account-writer adapter may report."""

    ACCEPTED = "accepted"
    REJECTED = "rejected"
    RECONCILIATION_REQUIRED = "reconciliation_required"


@dataclass(frozen=True, slots=True)
class AccountCommandResult:
    """Immutable result envelope for a future account-writer implementation."""

    status: AccountCommandStatus
    order_id: OrderId | None = None
    diagnostic: Diagnostic | None = None
