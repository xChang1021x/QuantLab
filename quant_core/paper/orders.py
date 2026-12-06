"""Immutable paper-order domain contracts without execution behavior."""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from enum import StrEnum

from quant_core.data.contracts import Instrument
from quant_core.paper.errors import ContractViolation, ValidationError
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


class PaperOrderSide(StrEnum):
    """Supported first-version market-order sides."""

    BUY = "buy"
    SELL = "sell"


class PaperOrderType(StrEnum):
    """Supported first-version order type."""

    MARKET = "market"


class PaperOrderStatus(StrEnum):
    """Paper order lifecycle states for the first full-fill version."""

    CREATED = "created"
    RISK_CHECK = "risk_check"
    ACCEPTED = "accepted"
    PENDING = "pending"
    FILLED = "filled"
    CANCELLED = "cancelled"
    REJECTED = "rejected"
    EXPIRED = "expired"
    RECONCILIATION_REQUIRED = "reconciliation_required"


class PaperOrderDiagnosticCode(StrEnum):
    """Stable diagnostic codes for order-contract failures."""

    INVALID_ORDER_IDENTITY = "invalid_order_identity"
    INVALID_ORDER_QUANTITY = "invalid_order_quantity"
    UNSUPPORTED_ORDER_SIDE = "unsupported_order_side"
    UNSUPPORTED_ORDER_TYPE = "unsupported_order_type"
    INVALID_ORDER_STATE = "invalid_order_state"
    DUPLICATE_ORDER = "duplicate_order"
    ORDER_IDENTITY_CONFLICT = "order_identity_conflict"
    INVALID_ACCEPTED_SEQUENCE = "invalid_accepted_sequence"
    RECONCILIATION_REQUIRED = "reconciliation_required"


@dataclass(frozen=True, slots=True)
class PaperOrderIntent:
    """Immutable application intent passed across the paper order boundary."""

    order_id: OrderId
    client_order_id: ClientOrderId
    command_id: CommandId
    account_id: AccountId
    strategy_run_id: StrategyRunId
    instrument: Instrument
    side: PaperOrderSide
    quantity: Decimal
    created_at: datetime
    order_type: PaperOrderType = PaperOrderType.MARKET

    def __post_init__(self) -> None:
        """Normalize identities and validate the market-order intent."""

        object.__setattr__(
            self,
            "order_id",
            OrderId(validate_identifier(self.order_id, "order_id")),
        )
        object.__setattr__(
            self,
            "client_order_id",
            ClientOrderId(validate_identifier(self.client_order_id, "client_order_id")),
        )
        object.__setattr__(
            self,
            "command_id",
            CommandId(validate_identifier(self.command_id, "command_id")),
        )
        object.__setattr__(
            self,
            "account_id",
            AccountId(validate_identifier(self.account_id, "account_id")),
        )
        object.__setattr__(
            self,
            "strategy_run_id",
            StrategyRunId(validate_identifier(self.strategy_run_id, "strategy_run_id")),
        )
        _validate_side(self.side)
        _validate_order_type(self.order_type)
        validate_decimal(self.quantity, "quantity")
        validate_utc_datetime(self.created_at, "created_at")


@dataclass(frozen=True, slots=True)
class PaperOrder:
    """Immutable accepted-order record with no queue or execution behavior."""

    order_id: OrderId
    client_order_id: ClientOrderId
    command_id: CommandId
    account_id: AccountId
    strategy_run_id: StrategyRunId
    instrument: Instrument
    side: PaperOrderSide
    quantity: Decimal
    created_at: datetime
    order_type: PaperOrderType = PaperOrderType.MARKET
    status: PaperOrderStatus = PaperOrderStatus.CREATED
    accepted_at: datetime | None = None
    accepted_sequence: int | None = None
    updated_at: datetime | None = None

    def __post_init__(self) -> None:
        """Normalize identities and enforce accepted-order invariants."""

        object.__setattr__(
            self,
            "order_id",
            OrderId(validate_identifier(self.order_id, "order_id")),
        )
        object.__setattr__(
            self,
            "client_order_id",
            ClientOrderId(validate_identifier(self.client_order_id, "client_order_id")),
        )
        object.__setattr__(
            self,
            "command_id",
            CommandId(validate_identifier(self.command_id, "command_id")),
        )
        object.__setattr__(
            self,
            "account_id",
            AccountId(validate_identifier(self.account_id, "account_id")),
        )
        object.__setattr__(
            self,
            "strategy_run_id",
            StrategyRunId(validate_identifier(self.strategy_run_id, "strategy_run_id")),
        )
        _validate_side(self.side)
        _validate_order_type(self.order_type)
        if not isinstance(self.status, PaperOrderStatus):
            raise ValidationError("status must be a PaperOrderStatus")
        validate_decimal(self.quantity, "quantity")
        validate_utc_datetime(self.created_at, "created_at")

        accepted_fields_present = (
            self.accepted_at is not None or self.accepted_sequence is not None
        )
        requires_acceptance = self.status in _REQUIRED_ACCEPTANCE_STATUSES
        if requires_acceptance and not accepted_fields_present:
            raise ContractViolation(
                "accepted order states require accepted_at and accepted_sequence"
            )
        if self.status in _PRE_ACCEPTANCE_STATUSES and accepted_fields_present:
            raise ContractViolation(
                "unaccepted order states cannot carry acceptance metadata"
            )
        if (self.accepted_at is None) != (self.accepted_sequence is None):
            raise ContractViolation(
                "accepted_at and accepted_sequence must be supplied together"
            )
        if self.accepted_at is not None:
            validate_utc_datetime(self.accepted_at, "accepted_at")
            if self.accepted_at < self.created_at:
                raise ContractViolation("accepted_at must not precede created_at")
        _validate_accepted_sequence(self.accepted_sequence)

        updated_at = self.updated_at
        if updated_at is None:
            updated_at = self.accepted_at or self.created_at
            object.__setattr__(self, "updated_at", updated_at)
        validate_utc_datetime(updated_at, "updated_at")
        if updated_at < self.created_at:
            raise ContractViolation("updated_at must not precede created_at")
        if self.accepted_at is not None and updated_at < self.accepted_at:
            raise ContractViolation("updated_at must not precede accepted_at")

    @classmethod
    def from_intent(cls, intent: PaperOrderIntent) -> "PaperOrder":
        """Create the initial immutable order record from an intent."""

        if not isinstance(intent, PaperOrderIntent):
            raise ValidationError("intent must be a PaperOrderIntent")
        return cls(
            order_id=intent.order_id,
            client_order_id=intent.client_order_id,
            command_id=intent.command_id,
            account_id=intent.account_id,
            strategy_run_id=intent.strategy_run_id,
            instrument=intent.instrument,
            side=intent.side,
            quantity=intent.quantity,
            created_at=intent.created_at,
            order_type=intent.order_type,
        )

    @property
    def is_terminal(self) -> bool:
        """Return whether the status has no normal outgoing transition."""

        return self.status in _TERMINAL_STATUSES


@dataclass(frozen=True, slots=True)
class PaperOrderStatusEvent:
    """Append-only immutable record of one order status transition."""

    event_id: StatusEventId
    order_id: OrderId
    previous_status: PaperOrderStatus | None
    new_status: PaperOrderStatus
    occurred_at: datetime
    command_id: CommandId
    reason_code: str
    diagnostic: Diagnostic | None = None

    def __post_init__(self) -> None:
        """Validate event identity, transition, time and reason metadata."""

        object.__setattr__(
            self,
            "event_id",
            StatusEventId(validate_identifier(self.event_id, "event_id")),
        )
        object.__setattr__(
            self,
            "order_id",
            OrderId(validate_identifier(self.order_id, "order_id")),
        )
        object.__setattr__(
            self,
            "command_id",
            CommandId(validate_identifier(self.command_id, "command_id")),
        )
        object.__setattr__(
            self,
            "reason_code",
            validate_identifier(self.reason_code, "reason_code"),
        )
        if not isinstance(self.new_status, PaperOrderStatus):
            raise ValidationError("new_status must be a PaperOrderStatus")
        if self.previous_status is not None and not isinstance(
            self.previous_status, PaperOrderStatus
        ):
            raise ValidationError("previous_status must be a PaperOrderStatus or None")
        if not is_valid_order_status_transition(self.previous_status, self.new_status):
            raise ContractViolation("invalid paper order status transition")
        validate_utc_datetime(self.occurred_at, "occurred_at")
        if self.diagnostic is not None and not isinstance(self.diagnostic, Diagnostic):
            raise ValidationError("diagnostic must be a Diagnostic or None")


@dataclass(frozen=True, slots=True)
class CancelPaperOrderCommand:
    """Immutable cancellation request; it does not mutate order state."""

    command_id: CommandId
    account_id: AccountId
    order_id: OrderId
    client_order_id: ClientOrderId
    requested_at: datetime

    def __post_init__(self) -> None:
        """Normalize command identities and validate request time."""

        object.__setattr__(
            self,
            "command_id",
            CommandId(validate_identifier(self.command_id, "command_id")),
        )
        object.__setattr__(
            self,
            "account_id",
            AccountId(validate_identifier(self.account_id, "account_id")),
        )
        object.__setattr__(
            self,
            "order_id",
            OrderId(validate_identifier(self.order_id, "order_id")),
        )
        object.__setattr__(
            self,
            "client_order_id",
            ClientOrderId(validate_identifier(self.client_order_id, "client_order_id")),
        )
        validate_utc_datetime(self.requested_at, "requested_at")


_REQUIRED_ACCEPTANCE_STATUSES = frozenset(
    {
        PaperOrderStatus.ACCEPTED,
        PaperOrderStatus.PENDING,
        PaperOrderStatus.FILLED,
        PaperOrderStatus.CANCELLED,
        PaperOrderStatus.EXPIRED,
        PaperOrderStatus.RECONCILIATION_REQUIRED,
    }
)
_PRE_ACCEPTANCE_STATUSES = frozenset(
    {PaperOrderStatus.CREATED, PaperOrderStatus.RISK_CHECK}
)
_TERMINAL_STATUSES = frozenset(
    {
        PaperOrderStatus.FILLED,
        PaperOrderStatus.CANCELLED,
        PaperOrderStatus.REJECTED,
        PaperOrderStatus.EXPIRED,
        PaperOrderStatus.RECONCILIATION_REQUIRED,
    }
)
_ALLOWED_TRANSITIONS: dict[PaperOrderStatus | None, frozenset[PaperOrderStatus]] = {
    None: frozenset({PaperOrderStatus.CREATED}),
    PaperOrderStatus.CREATED: frozenset({PaperOrderStatus.RISK_CHECK}),
    PaperOrderStatus.RISK_CHECK: frozenset(
        {
            PaperOrderStatus.ACCEPTED,
            PaperOrderStatus.REJECTED,
            PaperOrderStatus.RECONCILIATION_REQUIRED,
        }
    ),
    PaperOrderStatus.ACCEPTED: frozenset(
        {PaperOrderStatus.PENDING, PaperOrderStatus.RECONCILIATION_REQUIRED}
    ),
    PaperOrderStatus.PENDING: frozenset(
        {
            PaperOrderStatus.FILLED,
            PaperOrderStatus.CANCELLED,
            PaperOrderStatus.REJECTED,
            PaperOrderStatus.EXPIRED,
            PaperOrderStatus.RECONCILIATION_REQUIRED,
        }
    ),
}


def is_valid_order_status_transition(
    previous_status: PaperOrderStatus | None,
    new_status: PaperOrderStatus,
) -> bool:
    """Return whether a lifecycle status transition is contract-valid."""

    if not isinstance(new_status, PaperOrderStatus):
        return False
    if previous_status is not None and not isinstance(previous_status, PaperOrderStatus):
        return False
    return new_status in _ALLOWED_TRANSITIONS.get(previous_status, frozenset())


def order_identity_conflicts(
    first: PaperOrderIntent | PaperOrder,
    second: PaperOrderIntent | PaperOrder,
) -> bool:
    """Detect conflicting content for any reused order identity.

    The function intentionally performs no storage or mutation.  The later
    Order Manager will apply this predicate to account-scoped idempotency
    records.
    """

    if first.order_id == second.order_id and first != second:
        return True
    if first.client_order_id == second.client_order_id and first != second:
        return True
    if first.command_id == second.command_id and first != second:
        return True
    return False


def status_event_is_duplicate(
    first: PaperOrderStatusEvent,
    second: PaperOrderStatusEvent,
) -> bool:
    """Return whether two status events are the same immutable submission."""

    return first.event_id == second.event_id and first == second


def status_event_identity_conflicts(
    first: PaperOrderStatusEvent,
    second: PaperOrderStatusEvent,
) -> bool:
    """Return whether one status-event ID carries different content."""

    return first.event_id == second.event_id and first != second


def _validate_side(side: PaperOrderSide) -> None:
    if not isinstance(side, PaperOrderSide):
        raise ValidationError("side must be BUY or SELL")


def _validate_order_type(order_type: PaperOrderType) -> None:
    if not isinstance(order_type, PaperOrderType):
        raise ValidationError("only MARKET order type is supported")


def _validate_accepted_sequence(sequence: int | None) -> None:
    if sequence is None:
        return
    if isinstance(sequence, bool) or not isinstance(sequence, int) or sequence <= 0:
        raise ContractViolation("accepted_sequence must be a positive integer")
