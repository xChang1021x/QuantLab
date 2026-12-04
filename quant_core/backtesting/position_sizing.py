"""Fixed-quantity target resolution for the initial long-only backtest."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from enum import StrEnum

from quant_core.backtesting.contracts import OrderSide
from quant_core.backtesting.fills import MarketOrder
from quant_core.backtesting.signals import (
    SignalDiagnostic,
    SignalMapping,
    SignalMappingStatus,
    SignalRejectionReason,
    map_strategy_signal,
)
from quant_core.data.contracts import Instrument, Timeframe
from quant_core.strategies.interfaces import SignalAction, StrategySignal


@dataclass(frozen=True, slots=True)
class FixedQuantitySizing:
    """Immutable per-instrument target share configuration."""

    targets: tuple[tuple[Instrument, Decimal], ...] = ()

    def __post_init__(self) -> None:
        """Require unique instruments and finite positive target quantities."""

        raw_targets = tuple(self.targets)
        for instrument, _ in raw_targets:
            if not isinstance(instrument, Instrument):
                raise TypeError("fixed quantity targets must use Instrument")
        normalized = tuple(sorted(raw_targets, key=lambda item: (item[0].exchange, item[0].symbol)))
        if len({instrument for instrument, _ in normalized}) != len(normalized):
            raise ValueError("fixed quantity targets must use unique instruments")
        for instrument, quantity in normalized:
            _validate_positive(quantity, f"target quantity for {instrument.symbol}")
        object.__setattr__(self, "targets", normalized)

    @classmethod
    def from_mapping(cls, targets: Mapping[Instrument, Decimal]) -> FixedQuantitySizing:
        """Create immutable sizing from an instrument-to-quantity mapping."""

        return cls(tuple(targets.items()))

    def target_for(self, instrument: Instrument) -> Decimal | None:
        """Return the configured target or ``None`` when it is absent."""

        return next(
            (quantity for candidate, quantity in self.targets if candidate == instrument),
            None,
        )

    @property
    def canonical_mapping(self) -> tuple[dict[str, str], ...]:
        """Return deterministic identity fields for run fingerprinting."""

        return tuple(
            {
                "exchange": instrument.exchange,
                "quantity": format(quantity, "f"),
                "symbol": instrument.symbol,
            }
            for instrument, quantity in self.targets
        )


class OrderResolutionStatus(StrEnum):
    """Outcome of resolving one signal against current and pending quantity."""

    ORDER_REQUIRED = "order_required"
    NO_ACTION = "no_action"
    REJECTED = "rejected"


@dataclass(frozen=True, slots=True)
class OrderResolution:
    """Immutable target resolution result before any queue or fill exists."""

    status: OrderResolutionStatus
    mapping: SignalMapping
    required_quantity: Decimal
    order: MarketOrder | None = None
    diagnostic: SignalDiagnostic | None = None


class TargetPositionResolver:
    """Resolve fixed target positions without mutating account or order state."""

    def __init__(self, sizing: FixedQuantitySizing) -> None:
        """Store the immutable sizing policy."""

        self._sizing = sizing

    @property
    def sizing(self) -> FixedQuantitySizing:
        """Return the configured fixed-quantity policy."""

        return self._sizing

    def resolve(
        self,
        signal: StrategySignal,
        *,
        timeframe: Timeframe,
        current_quantity: Decimal,
        pending_orders: Sequence[MarketOrder] = (),
        source_bar_id: str | None = None,
        source_bar_end_at: datetime | None = None,
    ) -> OrderResolution:
        """Resolve one target using current quantity and signed pending quantity."""

        mapping = map_strategy_signal(
            signal,
            target_quantity=self._sizing.target_for(signal.instrument),
        )
        if mapping.status is SignalMappingStatus.NO_ACTION:
            return OrderResolution(OrderResolutionStatus.NO_ACTION, mapping, Decimal("0"))
        if mapping.status is SignalMappingStatus.REJECTED:
            return OrderResolution(
                OrderResolutionStatus.REJECTED,
                mapping,
                Decimal("0"),
                diagnostic=mapping.diagnostic,
            )
        if mapping.target_quantity is None:
            raise AssertionError("target mapping must contain a quantity")
        if not _is_valid_non_negative(current_quantity):
            return self._rejected(
                mapping,
                SignalRejectionReason.INVALID_CURRENT_POSITION,
                "current position quantity must be a finite non-negative Decimal",
            )

        pending_diagnostic = _validate_pending_orders(signal.instrument, pending_orders)
        if pending_diagnostic is not None:
            return OrderResolution(
                OrderResolutionStatus.REJECTED,
                mapping,
                Decimal("0"),
                diagnostic=pending_diagnostic,
            )
        signed_pending = sum(
            (
                order.quantity if order.side.value == "buy" else -order.quantity
                for order in pending_orders
                if order.status.value == "pending"
            ),
            Decimal("0"),
        )
        required = mapping.target_quantity - current_quantity - signed_pending
        if required == Decimal("0"):
            return OrderResolution(OrderResolutionStatus.NO_ACTION, mapping, required)
        side = OrderSide.BUY if required > Decimal("0") else OrderSide.SELL
        quantity = abs(required)
        order_id = _order_id(mapping.signal_id, timeframe, side, quantity, current_quantity)
        order = MarketOrder.from_strategy_signal(
            client_order_id=order_id,
            signal=signal,
            timeframe=timeframe,
            side=side,
            quantity=quantity,
            source_bar_id=source_bar_id,
            source_bar_end_at=source_bar_end_at,
        )
        return OrderResolution(OrderResolutionStatus.ORDER_REQUIRED, mapping, required, order=order)

    def _rejected(
        self,
        mapping: SignalMapping,
        reason: SignalRejectionReason,
        message: str,
    ) -> OrderResolution:
        """Return a resolver rejection with the shared diagnostic shape."""

        diagnostic = SignalDiagnostic(
            mapping.signal_id,
            mapping.instrument,
            mapping.action,
            reason,
            message,
        )
        return OrderResolution(
            OrderResolutionStatus.REJECTED,
            mapping,
            Decimal("0"),
            diagnostic=diagnostic,
        )


def _validate_pending_orders(
    instrument: Instrument,
    pending_orders: Sequence[MarketOrder],
) -> SignalDiagnostic | None:
    """Reject duplicate, out-of-scope, or opposite pending order state."""

    identifiers = [order.order_id for order in pending_orders]
    if len(set(identifiers)) != len(identifiers):
        return SignalDiagnostic(
            "pending",
            instrument,
            # HOLD is not used for a pending diagnostic's decision semantics.
            SignalAction.HOLD,
            SignalRejectionReason.DUPLICATE_PENDING_ORDER_ID,
            "pending orders contain duplicate order IDs",
        )
    scoped = [order for order in pending_orders if order.status.value == "pending"]
    if any(order.instrument != instrument for order in scoped):
        return SignalDiagnostic(
            "pending",
            instrument,
            SignalAction.HOLD,
            SignalRejectionReason.PENDING_ORDER_SCOPE_MISMATCH,
            "pending orders contain a different instrument",
        )
    directions = {order.side.value for order in scoped}
    if len(directions) > 1:
        return SignalDiagnostic(
            "pending",
            instrument,
            SignalAction.HOLD,
            SignalRejectionReason.PENDING_ORDER_CONFLICT,
            "pending orders contain both buy and sell directions",
        )
    return None


def _order_id(
    signal_id: str,
    timeframe: Timeframe,
    side: OrderSide,
    quantity: Decimal,
    current_quantity: Decimal,
) -> str:
    """Create a deterministic order ID for one resolution state."""

    payload = {
        "current_quantity": format(current_quantity, "f"),
        "quantity": format(quantity, "f"),
        "side": side.value,
        "signal_id": signal_id,
        "timeframe": timeframe.value,
    }
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return f"ord-{hashlib.sha256(canonical.encode('utf-8')).hexdigest()[:32]}"


def _is_valid_non_negative(value: Decimal) -> bool:
    """Require a finite non-negative Decimal quantity."""

    return isinstance(value, Decimal) and value.is_finite() and value >= Decimal("0")


def _validate_positive(value: Decimal, field_name: str) -> None:
    """Require a finite positive Decimal quantity."""

    if not isinstance(value, Decimal):
        raise TypeError(f"{field_name} must use Decimal")
    if not value.is_finite():
        raise ValueError(f"{field_name} must be finite")
    if value <= Decimal("0"):
        raise ValueError(f"{field_name} must be positive")
