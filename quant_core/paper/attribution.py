"""Strategy-level virtual position attribution for the shared paper account."""

from __future__ import annotations

from decimal import Decimal

from quant_core.data.contracts import Instrument
from quant_core.paper.account import StrategyPositionSnapshot
from quant_core.paper.errors import ContractViolation
from quant_core.paper.types import StrategyRunId, validate_decimal, validate_identifier


class StrategyAttributionBook:
    """Maintain virtual ownership without creating strategy cash accounts.

    The book is deliberately synchronous and must be called inside the shared
    account writer's lock. Account-level positions remain the financial state;
    this book is an ownership projection used to prevent cross-strategy sells.
    """

    def __init__(self) -> None:
        self._quantities: dict[tuple[StrategyRunId, Instrument], Decimal] = {}
        self._reserved: dict[tuple[StrategyRunId, Instrument], Decimal] = {}

    def quantity(self, strategy_run_id: StrategyRunId, instrument: Instrument) -> Decimal:
        """Return attributed quantity for one strategy and instrument."""

        strategy_run_id = StrategyRunId(validate_identifier(strategy_run_id, "strategy_run_id"))
        return self._quantities.get((strategy_run_id, instrument), Decimal("0"))

    def reserved(self, strategy_run_id: StrategyRunId, instrument: Instrument) -> Decimal:
        """Return active sell reservation for one strategy and instrument."""

        strategy_run_id = StrategyRunId(validate_identifier(strategy_run_id, "strategy_run_id"))
        return self._reserved.get((strategy_run_id, instrument), Decimal("0"))

    def available(self, strategy_run_id: StrategyRunId, instrument: Instrument) -> Decimal:
        """Return strategy-owned quantity available for a new sell."""

        return self.quantity(strategy_run_id, instrument) - self.reserved(
            strategy_run_id, instrument
        )

    def add_buy(
        self,
        strategy_run_id: StrategyRunId,
        instrument: Instrument,
        quantity: Decimal,
    ) -> None:
        """Increase strategy ownership after an accepted BUY fill."""

        strategy_run_id = StrategyRunId(validate_identifier(strategy_run_id, "strategy_run_id"))
        validate_decimal(quantity, "attributed BUY quantity")
        key = (strategy_run_id, instrument)
        self._quantities[key] = self.quantity(*key) + quantity

    def reserve_sell(
        self,
        strategy_run_id: StrategyRunId,
        instrument: Instrument,
        quantity: Decimal,
    ) -> None:
        """Reserve strategy-owned shares without permitting cross-owner use."""

        validate_decimal(quantity, "attributed SELL quantity")
        if quantity > self.available(strategy_run_id, instrument):
            raise ContractViolation("strategy position is insufficient")
        key = (strategy_run_id, instrument)
        self._reserved[key] = self.reserved(*key) + quantity

    def release_sell(
        self,
        strategy_run_id: StrategyRunId,
        instrument: Instrument,
        quantity: Decimal,
    ) -> None:
        """Release a previously reserved strategy sell quantity."""

        key = (strategy_run_id, instrument)
        current = self.reserved(*key)
        validate_decimal(quantity, "strategy sell release quantity")
        if quantity > current:
            raise ContractViolation("strategy sell release exceeds reservation")
        remaining = current - quantity
        if remaining == Decimal("0"):
            self._reserved.pop(key, None)
        else:
            self._reserved[key] = remaining

    def consume_sell(
        self,
        strategy_run_id: StrategyRunId,
        instrument: Instrument,
        quantity: Decimal,
    ) -> None:
        """Consume both ownership and its active sell reservation."""

        key = (strategy_run_id, instrument)
        validate_decimal(quantity, "strategy SELL quantity")
        if quantity > self.reserved(*key):
            raise ContractViolation("strategy SELL quantity lacks reservation")
        owned = self.quantity(*key)
        if quantity > owned:
            raise ContractViolation("strategy SELL quantity exceeds ownership")
        self.release_sell(strategy_run_id, instrument, quantity)
        remaining = owned - quantity
        if remaining == Decimal("0"):
            self._quantities.pop(key, None)
        else:
            self._quantities[key] = remaining

    def snapshots(self) -> tuple[StrategyPositionSnapshot, ...]:
        """Return deterministic attribution snapshots."""

        keys = set(self._quantities) | set(self._reserved)
        return tuple(
            StrategyPositionSnapshot(
                strategy_run_id=strategy_run_id,
                instrument=instrument,
                quantity=self.quantity(strategy_run_id, instrument),
                reserved_quantity=self.reserved(strategy_run_id, instrument),
            )
            for strategy_run_id, instrument in sorted(
                keys, key=lambda item: (str(item[0]), item[1].exchange, item[1].symbol)
            )
        )

    def copy(self) -> StrategyAttributionBook:
        """Return an isolated copy for prepare-then-commit account updates."""

        copied = StrategyAttributionBook()
        copied._quantities = dict(self._quantities)
        copied._reserved = dict(self._reserved)
        return copied
