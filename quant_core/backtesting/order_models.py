"""Framework-independent order lifecycle enums."""

from collections.abc import Sequence
from enum import StrEnum
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from quant_core.backtesting.fills import MarketOrder


class OrderStatus(StrEnum):
    """Immutable status values supported before a pending-order queue exists."""

    CREATED = "created"
    PENDING = "pending"
    FILLED = "filled"
    REJECTED = "rejected"
    CANCELLED = "cancelled"


class OrderIdConflictError(ValueError):
    """Raised when one order ID is reused with different order content."""


def validate_unique_order_ids(orders: Sequence["MarketOrder"]) -> None:
    """Reject conflicting or repeated order IDs before queue integration."""

    seen: dict[str, MarketOrder] = {}
    for order in orders:
        existing = seen.get(order.order_id)
        if existing is not None and existing != order:
            raise OrderIdConflictError(f"order ID conflict: {order.order_id}")
        seen[order.order_id] = order
