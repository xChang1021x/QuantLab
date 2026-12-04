"""Next-bar-open market-order fills with pluggable cost application."""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from quant_core.backtesting.contracts import (
    BacktestSignal,
    ExecutionPolicy,
    ExecutionReference,
    OrderSide,
)
from quant_core.backtesting.costs import CommissionModel, CostModelIdentity, SlippageModel
from quant_core.data.contracts import Instrument, MarketBar, Timeframe


@dataclass(frozen=True, slots=True)
class MarketOrder:
    """Immutable backtest market order created from one strategy signal."""

    client_order_id: str
    instrument: Instrument
    timeframe: Timeframe
    side: OrderSide
    quantity: Decimal
    signal: BacktestSignal

    def __post_init__(self) -> None:
        """Validate identity, signal scope, and Decimal quantity."""

        client_order_id = self.client_order_id.strip()
        if not client_order_id:
            raise ValueError("client_order_id must not be empty")
        if self.instrument != self.signal.source_bar.instrument:
            raise ValueError("order instrument must match signal source bar")
        if self.timeframe is not self.signal.source_bar.timeframe:
            raise ValueError("order timeframe must match signal source bar")
        try:
            side = OrderSide(self.side)
        except ValueError as exc:
            raise ValueError("order side must be buy or sell") from exc
        _validate_positive(self.quantity, "quantity")
        object.__setattr__(self, "client_order_id", client_order_id)
        object.__setattr__(self, "side", side)

    @classmethod
    def from_signal(
        cls,
        *,
        client_order_id: str,
        signal: BacktestSignal,
        side: OrderSide,
        quantity: Decimal,
    ) -> "MarketOrder":
        """Create a market order without introducing broker behavior."""

        return cls(
            client_order_id=client_order_id,
            instrument=signal.source_bar.instrument,
            timeframe=signal.source_bar.timeframe,
            side=side,
            quantity=quantity,
            signal=signal,
        )


@dataclass(frozen=True, slots=True)
class MarketOrderFill:
    """Immutable fill record containing price and explicitly named costs."""

    order: MarketOrder
    execution: ExecutionReference
    execution_price: Decimal
    gross_notional: Decimal
    commission: Decimal
    commission_currency: str
    slippage_notional: Decimal
    commission_model: CostModelIdentity
    slippage_model: CostModelIdentity
    fill_id: str = ""

    def __post_init__(self) -> None:
        """Validate fill scope, adverse price direction, and Decimal costs."""

        if self.execution.bar.instrument != self.order.instrument:
            raise ValueError("fill bar instrument must match order instrument")
        if self.execution.bar.timeframe is not self.order.timeframe:
            raise ValueError("fill bar timeframe must match order timeframe")
        _validate_positive(self.execution_price, "execution_price")
        _validate_positive(self.gross_notional, "gross_notional")
        _validate_non_negative(self.commission, "commission")
        _validate_non_negative(self.slippage_notional, "slippage_notional")
        if (
            self.order.side is OrderSide.BUY
            and self.execution_price < self.execution.reference_price
        ):
            raise ValueError("buy fill price must not improve on the reference price")
        if (
            self.order.side is OrderSide.SELL
            and self.execution_price > self.execution.reference_price
        ):
            raise ValueError("sell fill price must not improve on the reference price")
        currency = self.commission_currency.strip().upper()
        if len(currency) != 3 or not currency.isalpha():
            raise ValueError("commission currency must be a three-letter code")
        if self.commission_model.currency != currency:
            raise ValueError("fill currency must match commission model currency")
        fill_id = self.fill_id.strip() or self.order.client_order_id
        if not fill_id:
            raise ValueError("fill_id must not be empty")
        object.__setattr__(self, "commission_currency", currency)
        object.__setattr__(self, "fill_id", fill_id)


def fill_market_order(
    order: MarketOrder,
    *,
    execution_policy: ExecutionPolicy,
    execution_bar: MarketBar,
    execution_time: datetime,
    commission_model: CommissionModel,
    slippage_model: SlippageModel,
    fill_id: str | None = None,
) -> MarketOrderFill:
    """Fill one market order at a later bar open and apply named cost models.

    The execution bar and time are deliberately accepted at this boundary and
    validated by ``ExecutionPolicy``. No event loop, portfolio, or broker is
    created by this function.
    """

    reference = execution_policy.validate_eligibility(
        order.signal,
        execution_bar,
        execution_time=execution_time,
    )
    identity = commission_model.identity
    if identity.currency is None:
        raise ValueError("commission model must define an output currency")
    execution_price = slippage_model.apply(
        side=order.side,
        reference_price=reference.reference_price,
    )
    commission = commission_model.calculate(
        side=order.side,
        quantity=order.quantity,
        execution_price=execution_price,
    )
    slippage_notional = abs(execution_price - reference.reference_price) * order.quantity
    return MarketOrderFill(
        order=order,
        execution=reference,
        execution_price=execution_price,
        gross_notional=execution_price * order.quantity,
        commission=commission,
        commission_currency=identity.currency,
        slippage_notional=slippage_notional,
        commission_model=identity,
        slippage_model=slippage_model.identity,
        fill_id=fill_id or order.client_order_id,
    )


def _validate_non_negative(value: Decimal, field_name: str) -> None:
    """Require a finite non-negative Decimal."""

    if not isinstance(value, Decimal):
        raise TypeError(f"{field_name} must use Decimal")
    if not value.is_finite():
        raise ValueError(f"{field_name} must be finite")
    if value < Decimal("0"):
        raise ValueError(f"{field_name} must not be negative")


def _validate_positive(value: Decimal, field_name: str) -> None:
    """Require a finite positive Decimal."""

    _validate_non_negative(value, field_name)
    if value <= Decimal("0"):
        raise ValueError(f"{field_name} must be positive")
