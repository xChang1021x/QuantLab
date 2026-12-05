"""Paper order intent types without lifecycle or execution behavior."""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from enum import StrEnum

from quant_core.data.contracts import Instrument
from quant_core.paper.types import (
    AccountId,
    ClientOrderId,
    OrderId,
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


@dataclass(frozen=True, slots=True)
class PaperOrderIntent:
    """Immutable application intent passed across the paper order boundary."""

    order_id: OrderId
    client_order_id: ClientOrderId
    command_id: str
    account_id: AccountId
    strategy_run_id: StrategyRunId
    instrument: Instrument
    side: PaperOrderSide
    quantity: Decimal
    created_at: datetime
    order_type: PaperOrderType = PaperOrderType.MARKET

    def __post_init__(self) -> None:
        """Validate identity, quantity, and timestamp fields only."""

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
        object.__setattr__(self, "command_id", validate_identifier(self.command_id, "command_id"))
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
        validate_decimal(self.quantity, "quantity")
        validate_utc_datetime(self.created_at, "created_at")
