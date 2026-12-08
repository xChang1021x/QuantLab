"""Pure-Python shared paper-account value types and command results."""

from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum

from quant_core.data.contracts import Instrument
from quant_core.paper.errors import ContractViolation, ValidationError
from quant_core.paper.orders import PaperOrder, PaperOrderStatusEvent
from quant_core.paper.types import (
    AccountId,
    CommandId,
    Diagnostic,
    OrderId,
    StrategyRunId,
    validate_decimal,
    validate_identifier,
)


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
    command_id: CommandId | None = None
    order: PaperOrder | None = None
    status_event: PaperOrderStatusEvent | None = None


@dataclass(frozen=True, slots=True)
class AccountPositionSnapshot:
    """Immutable account-level position and reservation snapshot."""

    instrument: Instrument
    quantity: Decimal
    reserved_quantity: Decimal = Decimal("0")

    def __post_init__(self) -> None:
        """Validate long-only position quantities."""

        validate_decimal(self.quantity, "position quantity", allow_zero=True)
        validate_decimal(
            self.reserved_quantity,
            "reserved position quantity",
            allow_zero=True,
        )
        if self.reserved_quantity > self.quantity:
            raise ContractViolation("reserved position cannot exceed position quantity")

    @property
    def available_quantity(self) -> Decimal:
        """Return quantity not committed to an active sell reservation."""

        return self.quantity - self.reserved_quantity


@dataclass(frozen=True, slots=True)
class StrategyPositionSnapshot:
    """Immutable strategy virtual-position attribution snapshot."""

    strategy_run_id: StrategyRunId
    instrument: Instrument
    quantity: Decimal
    reserved_quantity: Decimal = Decimal("0")

    def __post_init__(self) -> None:
        """Validate attributed long-only quantities."""

        object.__setattr__(
            self,
            "strategy_run_id",
            StrategyRunId(validate_identifier(self.strategy_run_id, "strategy_run_id")),
        )
        validate_decimal(self.quantity, "strategy position quantity", allow_zero=True)
        validate_decimal(
            self.reserved_quantity,
            "reserved strategy position quantity",
            allow_zero=True,
        )
        if self.reserved_quantity > self.quantity:
            raise ContractViolation("reserved strategy position cannot exceed attributed quantity")

    @property
    def available_quantity(self) -> Decimal:
        """Return strategy quantity not used by another pending sell."""

        return self.quantity - self.reserved_quantity


@dataclass(frozen=True, slots=True)
class PaperAccountSnapshot:
    """Immutable, auditable in-memory shared-account state."""

    account_id: AccountId
    currency: str
    enabled: bool
    halted: bool
    kill_switch_state: str
    cash_balance: Decimal
    reserved_cash: Decimal
    positions: tuple[AccountPositionSnapshot, ...] = ()
    strategy_positions: tuple[StrategyPositionSnapshot, ...] = ()

    def __post_init__(self) -> None:
        """Enforce USD cash-account and reservation invariants."""

        object.__setattr__(
            self,
            "account_id",
            AccountId(validate_identifier(self.account_id, "account_id")),
        )
        currency = self.currency.strip().upper()
        if currency != "USD":
            raise ContractViolation("paper account currency must be USD")
        object.__setattr__(self, "currency", currency)
        if not isinstance(self.enabled, bool) or not isinstance(self.halted, bool):
            raise ValidationError("account enabled and halted must be bool")
        object.__setattr__(
            self,
            "kill_switch_state",
            validate_identifier(self.kill_switch_state, "kill_switch_state"),
        )
        validate_decimal(self.cash_balance, "cash balance", allow_zero=True)
        validate_decimal(self.reserved_cash, "reserved cash", allow_zero=True)
        if self.reserved_cash > self.cash_balance:
            raise ContractViolation("reserved cash cannot exceed cash balance")
        if len({item.instrument for item in self.positions}) != len(self.positions):
            raise ContractViolation("account positions must have unique instruments")
        strategy_keys = {
            (item.strategy_run_id, item.instrument) for item in self.strategy_positions
        }
        if len(strategy_keys) != len(self.strategy_positions):
            raise ContractViolation("strategy positions must have unique identities")
        account_totals: dict[Instrument, Decimal] = {}
        for strategy_item in self.strategy_positions:
            account_totals[strategy_item.instrument] = (
                account_totals.get(strategy_item.instrument, Decimal("0")) + strategy_item.quantity
            )
        for account_item in self.positions:
            if account_totals.get(account_item.instrument, Decimal("0")) != account_item.quantity:
                raise ContractViolation("account position must equal strategy attribution total")
        if set(account_totals) != {item.instrument for item in self.positions}:
            raise ContractViolation(
                "strategy attribution cannot create an untracked account position"
            )

    @property
    def available_cash(self) -> Decimal:
        """Return cash not committed to active BUY reservations."""

        return self.cash_balance - self.reserved_cash

    def position_for(self, instrument: Instrument) -> AccountPositionSnapshot:
        """Return a position snapshot, including an explicit zero position."""

        for account_position in self.positions:
            if account_position.instrument == instrument:
                return account_position
        return AccountPositionSnapshot(instrument=instrument, quantity=Decimal("0"))

    def strategy_position_for(
        self,
        strategy_run_id: StrategyRunId,
        instrument: Instrument,
    ) -> StrategyPositionSnapshot:
        """Return one strategy attribution, including explicit zero quantity."""

        for strategy_position in self.strategy_positions:
            if (
                strategy_position.strategy_run_id == strategy_run_id
                and strategy_position.instrument == instrument
            ):
                return strategy_position
        return StrategyPositionSnapshot(
            strategy_run_id=strategy_run_id,
            instrument=instrument,
            quantity=Decimal("0"),
        )
