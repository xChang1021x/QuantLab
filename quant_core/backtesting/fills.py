"""Next-bar-open market-order fills with pluggable cost application."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal

from quant_core.backtesting.contracts import (
    BacktestSignal,
    ExecutionPolicy,
    ExecutionReference,
    OrderSide,
)
from quant_core.backtesting.costs import CommissionModel, CostModelIdentity, SlippageModel
from quant_core.backtesting.execution_events import OpeningEvent
from quant_core.backtesting.order_models import OrderStatus
from quant_core.backtesting.signals import strategy_signal_id
from quant_core.data.contracts import Instrument, MarketBar, Timeframe
from quant_core.strategies.interfaces import StrategySignal


@dataclass(frozen=True, slots=True)
class MarketOrder:
    """Immutable backtest market order created from one strategy signal."""

    client_order_id: str
    instrument: Instrument
    timeframe: Timeframe
    side: OrderSide
    quantity: Decimal
    signal: BacktestSignal | None = None
    source_signal_id: str = ""
    created_at: datetime | None = None
    eligible_after: datetime | None = None
    source_bar_id: str | None = None
    source_bar_end_at: datetime | None = None
    status: OrderStatus = OrderStatus.PENDING

    def __post_init__(self) -> None:
        """Validate identity, signal scope, and Decimal quantity."""

        client_order_id = self.client_order_id.strip()
        if not client_order_id:
            raise ValueError("client_order_id must not be empty")
        source_signal_id = self.source_signal_id.strip()
        source_bar_id: str | None
        source_bar_end_at: datetime | None
        if self.signal is not None:
            if self.instrument != self.signal.source_bar.instrument:
                raise ValueError("order instrument must match signal source bar")
            if self.timeframe is not self.signal.source_bar.timeframe:
                raise ValueError("order timeframe must match signal source bar")
            created_at = self.created_at or self.signal.decision_time
            eligible_after = self.eligible_after or self.signal.signal_available_at
            source_signal_id = source_signal_id or _backtest_signal_id(self.signal)
            source_bar_id = self.source_bar_id or _backtest_signal_id(self.signal)
            source_bar_end_at = self.source_bar_end_at or self.signal.source_bar.timestamp
        else:
            if not source_signal_id:
                raise ValueError("source_signal_id is required without a BacktestSignal")
            if self.created_at is None or self.eligible_after is None:
                raise ValueError("created_at and eligible_after are required without a signal")
            created_at = self.created_at
            eligible_after = self.eligible_after
            source_bar_id = self.source_bar_id
            source_bar_end_at = self.source_bar_end_at
        _validate_utc(created_at, "created_at")
        _validate_utc(eligible_after, "eligible_after")
        if source_bar_end_at is not None:
            _validate_utc(source_bar_end_at, "source_bar_end_at")
            if source_bar_end_at > created_at:
                raise ValueError("source_bar_end_at must not be after order creation")
        if created_at < eligible_after:
            raise ValueError("order cannot be created before signal availability")
        try:
            side = OrderSide(self.side)
        except ValueError as exc:
            raise ValueError("order side must be buy or sell") from exc
        _validate_positive(self.quantity, "quantity")
        object.__setattr__(self, "client_order_id", client_order_id)
        object.__setattr__(self, "side", side)
        object.__setattr__(self, "source_signal_id", source_signal_id)
        object.__setattr__(self, "created_at", created_at)
        object.__setattr__(self, "eligible_after", eligible_after)
        object.__setattr__(self, "source_bar_id", source_bar_id)
        object.__setattr__(self, "source_bar_end_at", source_bar_end_at)
        object.__setattr__(self, "status", OrderStatus(self.status))

    @property
    def order_id(self) -> str:
        """Return the stable public order identifier."""

        return self.client_order_id

    @classmethod
    def from_signal(
        cls,
        *,
        client_order_id: str,
        signal: BacktestSignal,
        side: OrderSide,
        quantity: Decimal,
        source_bar_id: str | None = None,
        source_bar_end_at: datetime | None = None,
    ) -> MarketOrder:
        """Create a market order without introducing broker behavior."""

        return cls(
            client_order_id=client_order_id,
            instrument=signal.source_bar.instrument,
            timeframe=signal.source_bar.timeframe,
            side=side,
            quantity=quantity,
            signal=signal,
            source_signal_id=_backtest_signal_id(signal),
            source_bar_id=source_bar_id,
            source_bar_end_at=source_bar_end_at,
        )

    @classmethod
    def from_strategy_signal(
        cls,
        *,
        client_order_id: str,
        signal: StrategySignal,
        timeframe: Timeframe,
        side: OrderSide,
        quantity: Decimal,
        source_bar_id: str | None = None,
        source_bar_end_at: datetime | None = None,
    ) -> MarketOrder:
        """Create a pending order from a strategy intent without filling it."""

        return cls(
            client_order_id=client_order_id,
            instrument=signal.instrument,
            timeframe=timeframe,
            side=side,
            quantity=quantity,
            source_signal_id=strategy_signal_id(signal),
            created_at=signal.as_of,
            eligible_after=signal.as_of,
            source_bar_id=source_bar_id,
            source_bar_end_at=source_bar_end_at,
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

    if order.signal is None:
        raise ValueError("fill_market_order requires an order created from BacktestSignal")
    if order.status is not OrderStatus.PENDING:
        raise ValueError("only pending orders may be filled")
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


def fill_order_at_opening_event(
    order: MarketOrder,
    *,
    execution_policy: ExecutionPolicy,
    opening_event: OpeningEvent,
    commission_model: CommissionModel,
    slippage_model: SlippageModel,
    fill_id: str | None = None,
) -> MarketOrderFill:
    """Create one fill from a validated opening event, without a future bar."""

    if order.status is not OrderStatus.PENDING:
        raise ValueError("only pending orders may be filled")
    created_at = order.created_at
    eligible_after = order.eligible_after
    if created_at is None or eligible_after is None:
        raise ValueError("validated orders must have lifecycle timestamps")
    reference = execution_policy.validate_opening_event(
        instrument=order.instrument,
        timeframe=order.timeframe,
        created_at=created_at,
        eligible_after=eligible_after,
        source_bar_id=order.source_bar_id,
        source_bar_end_at=order.source_bar_end_at,
        opening_event=opening_event,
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


def _backtest_signal_id(signal: BacktestSignal) -> str:
    """Create a stable identifier for a legacy bar-bound signal."""

    payload = {
        "available_at": signal.source_bar.available_at.isoformat(),
        "decision_time": signal.decision_time.isoformat(),
        "exchange": signal.source_bar.instrument.exchange,
        "symbol": signal.source_bar.instrument.symbol,
        "timeframe": signal.source_bar.timeframe.value,
        "timestamp": signal.source_bar.timestamp.isoformat(),
    }
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return f"sig-{hashlib.sha256(canonical.encode('utf-8')).hexdigest()[:32]}"


def _validate_utc(value: datetime, field_name: str) -> None:
    """Require an aware UTC datetime for order lifecycle fields."""

    if value.tzinfo is None or value.utcoffset() != timedelta(0):
        raise ValueError(f"{field_name} must be an aware UTC datetime")
