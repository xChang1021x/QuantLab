"""Deterministic in-memory pending-order lifecycle management."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum

from quant_core.backtesting.fills import MarketOrder
from quant_core.backtesting.order_models import OrderStatus
from quant_core.data.contracts import Instrument


class OrderQueueError(ValueError):
    """Base error for invalid queue operations."""


class InvalidOrderTransitionError(OrderQueueError):
    """Raised when a terminal order is asked to change state."""


class UnknownOrderError(OrderQueueError):
    """Raised when an order ID is not present in the queue."""


class OrderLifecycleReason(StrEnum):
    """Stable reasons recorded in lifecycle history."""

    CREATED = "created"
    SUBMITTED = "submitted"
    FILLED = "filled"
    REJECTED = "rejected"
    CANCELLED = "cancelled"
    END_OF_BACKTEST = "end_of_backtest"
    CONFLICTING_TARGET = "conflicting_target"


@dataclass(frozen=True, slots=True)
class OrderLifecycleEvent:
    """One immutable order status transition record."""

    order_id: str
    status: OrderStatus
    at: datetime
    reason: OrderLifecycleReason
    message: str = ""
    fill_id: str | None = None

    def __post_init__(self) -> None:
        """Require an aware UTC lifecycle timestamp and non-empty identity."""

        if not self.order_id.strip():
            raise ValueError("order_id must not be empty")
        _validate_utc(self.at, "at")
        object.__setattr__(self, "status", OrderStatus(self.status))
        object.__setattr__(self, "reason", OrderLifecycleReason(self.reason))


@dataclass(frozen=True, slots=True)
class QueuedOrder:
    """Immutable queue snapshot for one order and its lifecycle history."""

    order: MarketOrder
    status: OrderStatus
    events: tuple[OrderLifecycleEvent, ...]

    def __post_init__(self) -> None:
        """Normalize the status enum and require a non-empty history."""

        if not self.events:
            raise ValueError("queued order must retain lifecycle events")
        object.__setattr__(self, "status", OrderStatus(self.status))


class PendingOrderQueue:
    """Mutable in-memory order lifecycle store with deterministic FIFO views."""

    def __init__(self) -> None:
        """Create an empty queue without broker or database state."""

        self._orders: dict[str, QueuedOrder] = {}

    def submit(self, order: MarketOrder) -> QueuedOrder:
        """Submit one pending order or return the identical existing record."""

        if order.status is not OrderStatus.PENDING:
            raise InvalidOrderTransitionError("only pending orders may enter the queue")
        existing = self._orders.get(order.order_id)
        if existing is not None:
            if existing.order != order:
                raise ValueError(f"order ID conflict: {order.order_id}")
            if existing.status is not OrderStatus.PENDING:
                raise InvalidOrderTransitionError("terminal order cannot re-enter pending queue")
            return existing
        created_at = _required_time(order.created_at, "created_at")
        created = OrderLifecycleEvent(
            order.order_id,
            OrderStatus.CREATED,
            created_at,
            OrderLifecycleReason.CREATED,
        )
        pending = OrderLifecycleEvent(
            order.order_id,
            OrderStatus.PENDING,
            created_at,
            OrderLifecycleReason.SUBMITTED,
        )
        record = QueuedOrder(order, OrderStatus.PENDING, (created, pending))
        self._orders[order.order_id] = record
        return record

    def get(self, order_id: str) -> QueuedOrder:
        """Return one queue snapshot or raise for an unknown ID."""

        try:
            return self._orders[order_id]
        except KeyError as exc:
            raise UnknownOrderError(f"unknown order ID: {order_id}") from exc

    @property
    def pending_orders(self) -> tuple[MarketOrder, ...]:
        """Return active orders in created-time/order-ID FIFO order."""

        records = sorted(
            (record for record in self._orders.values() if record.status is OrderStatus.PENDING),
            key=lambda record: (
                _required_time(record.order.created_at, "created_at"),
                record.order.order_id,
            ),
        )
        return tuple(record.order for record in records)

    @property
    def records(self) -> tuple[QueuedOrder, ...]:
        """Return all order records in deterministic creation order."""

        records = sorted(
            self._orders.values(),
            key=lambda record: (
                _required_time(record.order.created_at, "created_at"),
                record.order.order_id,
            ),
        )
        return tuple(records)

    def cancel(
        self,
        order_id: str,
        *,
        at: datetime,
        reason: OrderLifecycleReason = OrderLifecycleReason.CANCELLED,
        message: str = "",
    ) -> QueuedOrder:
        """Cancel one pending order and retain the cancellation record."""

        record = self.get(order_id)
        if record.status is OrderStatus.CANCELLED:
            return record
        if record.status is not OrderStatus.PENDING:
            raise InvalidOrderTransitionError("terminal order cannot be cancelled")
        return self._transition(record, OrderStatus.CANCELLED, at, reason, message)

    def cancel_conflicting(
        self,
        *,
        instrument: Instrument,
        keep_side: str,
        at: datetime,
        message: str = "conflicting target replaced pending order",
    ) -> tuple[QueuedOrder, ...]:
        """Cancel active opposite-side orders for a new target intent."""

        cancelled: list[QueuedOrder] = []
        opposite = "sell" if keep_side == "buy" else "buy"
        for order in self.pending_orders:
            if order.instrument == instrument and order.side.value == opposite:
                cancelled.append(
                    self.cancel(
                        order.order_id,
                        at=at,
                        reason=OrderLifecycleReason.CONFLICTING_TARGET,
                        message=message,
                    )
                )
        return tuple(cancelled)

    def mark_filled(self, order_id: str, *, at: datetime, fill_id: str) -> QueuedOrder:
        """Mark an order filled after the ledger has accepted its fill."""

        record = self.get(order_id)
        if record.status is OrderStatus.FILLED:
            if record.events[-1].fill_id == fill_id:
                return record
            raise InvalidOrderTransitionError("filled order cannot receive another fill")
        if record.status is not OrderStatus.PENDING:
            raise InvalidOrderTransitionError("only pending orders may become filled")
        return self._transition(
            record, OrderStatus.FILLED, at, OrderLifecycleReason.FILLED, fill_id=fill_id
        )

    def mark_rejected(
        self,
        order_id: str,
        *,
        at: datetime,
        reason: str,
    ) -> QueuedOrder:
        """Mark a full order rejected without changing ledger state."""

        record = self.get(order_id)
        if record.status is OrderStatus.REJECTED:
            return record
        if record.status is not OrderStatus.PENDING:
            raise InvalidOrderTransitionError("terminal order cannot be rejected")
        return self._transition(
            record,
            OrderStatus.REJECTED,
            at,
            OrderLifecycleReason.REJECTED,
            message=reason,
        )

    def cancel_all(self, *, at: datetime) -> tuple[QueuedOrder, ...]:
        """Cancel every remaining order at the exclusive backtest boundary."""

        return tuple(
            self.cancel(
                order.order_id,
                at=at,
                reason=OrderLifecycleReason.END_OF_BACKTEST,
                message="backtest end is an exclusive boundary",
            )
            for order in self.pending_orders
        )

    def _transition(
        self,
        record: QueuedOrder,
        status: OrderStatus,
        at: datetime,
        reason: OrderLifecycleReason,
        message: str = "",
        fill_id: str | None = None,
    ) -> QueuedOrder:
        """Append one monotonic lifecycle event and replace the snapshot."""

        _validate_utc(at, "at")
        previous_at = record.events[-1].at
        if at < previous_at:
            raise OrderQueueError("order lifecycle time cannot move backwards")
        event = OrderLifecycleEvent(record.order.order_id, status, at, reason, message, fill_id)
        updated = QueuedOrder(record.order, status, record.events + (event,))
        self._orders[record.order.order_id] = updated
        return updated


def _required_time(value: datetime | None, field_name: str) -> datetime:
    """Narrow validated order timestamps for queue sorting."""

    if value is None:
        raise OrderQueueError(f"order {field_name} is missing")
    return value


def _validate_utc(value: datetime, field_name: str) -> None:
    """Require an aware UTC lifecycle timestamp."""

    if value.tzinfo is None or value.utcoffset() != timedelta(0):
        raise ValueError(f"{field_name} must be an aware UTC datetime")
