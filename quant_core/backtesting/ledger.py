"""Pure in-memory long-only cash-account and portfolio ledger contracts."""

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from enum import StrEnum

from quant_core.backtesting.contracts import OrderSide
from quant_core.backtesting.fills import MarketOrderFill
from quant_core.data.contracts import Instrument, PriceAdjustment


class LedgerError(ValueError):
    """Base error for rejected ledger operations."""


class InsufficientCashError(LedgerError):
    """Raised when a buy's notional and commission exceed available cash."""


class InsufficientPositionError(LedgerError):
    """Raised when a sell exceeds the current long position."""


class FillConflictError(LedgerError):
    """Raised when one fill ID is reused with different content."""


class EventOrderError(LedgerError):
    """Raised when a new fill would move the ledger back in event order."""


class FutureValuationPriceError(LedgerError):
    """Raised when an estimate uses a price unavailable at the valuation time."""


class LedgerAccountModel(StrEnum):
    """Account model supported by the initial portfolio ledger."""

    LONG_ONLY_CASH = "long_only_cash"


class CostBasisMethod(StrEnum):
    """Position cost-basis method supported by the initial ledger."""

    MOVING_WEIGHTED_AVERAGE = "moving_weighted_average"


class CashAccountingPolicy(StrEnum):
    """Cash timing policy for backtest fills."""

    IMMEDIATE = "immediate"


class ValuationPolicy(StrEnum):
    """Point-in-time valuation policy for portfolio snapshots."""

    AVAILABLE_PRICE_ONLY = "available_price_only"


class ValuationPriceType(StrEnum):
    """Price type accepted by the initial point-in-time valuation policy."""

    RAW_MARKET = "raw_market"


@dataclass(frozen=True, slots=True)
class LedgerPolicy:
    """Named ledger semantics included in the backtest identity."""

    account_model: LedgerAccountModel = LedgerAccountModel.LONG_ONLY_CASH
    base_currency: str = "USD"
    cost_basis_method: CostBasisMethod = CostBasisMethod.MOVING_WEIGHTED_AVERAGE
    cash_policy: CashAccountingPolicy = CashAccountingPolicy.IMMEDIATE
    valuation_policy: ValuationPolicy = ValuationPolicy.AVAILABLE_PRICE_ONLY
    version: str = "1.0.0"

    def __post_init__(self) -> None:
        """Reject unsupported account, currency, or timing semantics."""

        if LedgerAccountModel(self.account_model) is not LedgerAccountModel.LONG_ONLY_CASH:
            raise ValueError("only long_only_cash account model is supported")
        if CostBasisMethod(self.cost_basis_method) is not CostBasisMethod.MOVING_WEIGHTED_AVERAGE:
            raise ValueError("only moving_weighted_average cost basis is supported")
        if CashAccountingPolicy(self.cash_policy) is not CashAccountingPolicy.IMMEDIATE:
            raise ValueError("only immediate cash accounting is supported")
        if ValuationPolicy(self.valuation_policy) is not ValuationPolicy.AVAILABLE_PRICE_ONLY:
            raise ValueError("only available_price_only valuation is supported")
        currency = self.base_currency.strip().upper()
        if currency != "USD":
            raise ValueError("only USD base currency is supported")
        version = self.version.strip()
        if not version:
            raise ValueError("ledger policy version must not be empty")
        object.__setattr__(self, "account_model", LedgerAccountModel(self.account_model))
        object.__setattr__(self, "base_currency", currency)
        object.__setattr__(self, "cost_basis_method", CostBasisMethod(self.cost_basis_method))
        object.__setattr__(self, "cash_policy", CashAccountingPolicy(self.cash_policy))
        object.__setattr__(self, "valuation_policy", ValuationPolicy(self.valuation_policy))
        object.__setattr__(self, "version", version)

    @property
    def canonical_mapping(self) -> dict[str, str]:
        """Return stable identity fields for the backtest fingerprint."""

        return {
            "account_model": self.account_model.value,
            "base_currency": self.base_currency,
            "cash_policy": self.cash_policy.value,
            "cost_basis_method": self.cost_basis_method.value,
            "valuation_policy": self.valuation_policy.value,
            "version": self.version,
        }


@dataclass(frozen=True, slots=True)
class Position:
    """Long position quantity and moving-average cost basis."""

    instrument: Instrument
    quantity: Decimal
    cost_basis: Decimal

    def __post_init__(self) -> None:
        """Require non-negative finite quantity and cost basis."""

        _validate_non_negative(self.quantity, "quantity")
        _validate_non_negative(self.cost_basis, "cost_basis")
        if self.quantity == Decimal("0") and self.cost_basis != Decimal("0"):
            raise ValueError("zero quantity must have zero cost basis")

    @property
    def average_cost(self) -> Decimal:
        """Return moving weighted-average cost per remaining share."""

        if self.quantity == Decimal("0"):
            return Decimal("0")
        return self.cost_basis / self.quantity


@dataclass(frozen=True, slots=True)
class PortfolioSnapshot:
    """Auditable immutable account and position state after a ledger event."""

    cash: Decimal
    base_currency: str
    positions: tuple[Position, ...]
    realized_pnl: Decimal
    processed_fill_ids: tuple[str, ...]
    last_event_time: datetime | None
    last_fill_id: str | None

    def position_for(self, instrument: Instrument) -> Position | None:
        """Return one position or ``None`` when it is not held."""

        return next(
            (position for position in self.positions if position.instrument == instrument),
            None,
        )

    @property
    def snapshot_id(self) -> str:
        """Return a deterministic identity for this accepted ledger state."""

        canonical = json.dumps(
            self.canonical_mapping(),
            ensure_ascii=True,
            separators=(",", ":"),
            sort_keys=True,
        )
        return f"snap-{hashlib.sha256(canonical.encode('utf-8')).hexdigest()[:32]}"

    def canonical_mapping(self) -> dict[str, object]:
        """Return stable snapshot content for valuation audit and identity."""

        return {
            "base_currency": self.base_currency,
            "cash": format(self.cash, "f"),
            "last_event_time": (
                None if self.last_event_time is None else self.last_event_time.isoformat()
            ),
            "last_fill_id": self.last_fill_id,
            "positions": tuple(
                _position_mapping(position) for position in self.positions
            ),
            "processed_fill_ids": self.processed_fill_ids,
            "realized_pnl": format(self.realized_pnl, "f"),
        }


@dataclass(frozen=True, slots=True)
class LedgerEntry:
    """Auditable atomic transition produced by one accepted fill."""

    fill: MarketOrderFill
    cash_before: Decimal
    cash_after: Decimal
    position_before: Position | None
    position_after: Position | None
    realized_pnl_delta: Decimal

    def canonical_mapping(self) -> dict[str, object]:
        """Return deterministic fill and transition data for result hashing."""

        fill = self.fill
        created_at = fill.order.created_at
        if created_at is None:
            raise AssertionError("validated orders must have created_at")
        return {
            "cash_after": format(self.cash_after, "f"),
            "cash_before": format(self.cash_before, "f"),
            "fill": {
                "commission": format(fill.commission, "f"),
                "commission_currency": fill.commission_currency,
                "commission_model": fill.commission_model.canonical_mapping,
                "execution_price": format(fill.execution_price, "f"),
                "execution_time": fill.execution.execution_time.isoformat(),
                "fill_id": fill.fill_id,
                "gross_notional": format(fill.gross_notional, "f"),
                "instrument": {
                    "exchange": fill.order.instrument.exchange,
                    "symbol": fill.order.instrument.symbol,
                },
                "quantity": format(fill.order.quantity, "f"),
                "reference_price": format(fill.execution.reference_price, "f"),
                "side": fill.order.side.value,
                "signal_time": created_at.isoformat(),
                "slippage_model": fill.slippage_model.canonical_mapping,
                "slippage_notional": format(fill.slippage_notional, "f"),
                "timeframe": fill.order.timeframe.value,
            },
            "position_after": _position_mapping(self.position_after),
            "position_before": _position_mapping(self.position_before),
            "realized_pnl_delta": format(self.realized_pnl_delta, "f"),
        }


@dataclass(frozen=True, slots=True)
class ValuationPrice:
    """A raw price with its own point-in-time availability metadata."""

    instrument: Instrument
    price: Decimal
    price_time: datetime
    available_at: datetime
    price_adjustment: PriceAdjustment = PriceAdjustment.RAW
    price_type: ValuationPriceType = ValuationPriceType.RAW_MARKET
    data_identity: str = "legacy"

    def __post_init__(self) -> None:
        """Reject invalid, future, or implicitly adjusted valuation prices."""

        _validate_positive(self.price, "price")
        _validate_utc(self.price_time, "price_time")
        _validate_utc(self.available_at, "available_at")
        if self.available_at < self.price_time:
            raise ValueError("available_at must not be before price_time")
        if self.price_adjustment is not PriceAdjustment.RAW:
            raise ValueError("adjusted valuation prices require explicit conversion")
        price_type = ValuationPriceType(self.price_type)
        if price_type is not ValuationPriceType.RAW_MARKET:
            raise ValueError("only raw market valuation prices are supported")
        data_identity = self.data_identity.strip()
        if not data_identity:
            raise ValueError("data_identity must not be empty")
        object.__setattr__(self, "price_type", price_type)
        object.__setattr__(self, "data_identity", data_identity)


class ValuationCompleteness(StrEnum):
    """Whether every held position has a valid available valuation price."""

    COMPLETE = "complete"
    INCOMPLETE = "incomplete"


@dataclass(frozen=True, slots=True)
class PositionValuation:
    """Point-in-time valuation details for one position."""

    position: Position
    price: Decimal | None
    price_time: datetime | None
    market_value: Decimal | None
    unrealized_pnl: Decimal | None


@dataclass(frozen=True, slots=True)
class PortfolioValuation:
    """Immutable portfolio value with explicit completeness and price times."""

    as_of: datetime
    cash: Decimal
    base_currency: str
    positions: tuple[PositionValuation, ...]
    market_value: Decimal | None
    equity: Decimal | None
    realized_pnl: Decimal
    unrealized_pnl: Decimal | None
    total_pnl: Decimal | None
    completeness: ValuationCompleteness
    missing_instruments: tuple[Instrument, ...]


class PortfolioLedger:
    """Atomic in-memory long-only USD ledger for validated market-order fills."""

    def __init__(self, initial_cash: Decimal, *, policy: LedgerPolicy | None = None) -> None:
        """Create an empty account with positive finite USD cash."""

        self._policy = policy or LedgerPolicy()
        _validate_positive(initial_cash, "initial_cash")
        self._cash = initial_cash
        self._positions: dict[Instrument, Position] = {}
        self._realized_pnl = Decimal("0")
        self._fills: dict[str, MarketOrderFill] = {}
        self._fill_order: list[str] = []
        self._entries: list[LedgerEntry] = []
        self._last_event_key: tuple[datetime, str] | None = None

    @property
    def policy(self) -> LedgerPolicy:
        """Return the immutable ledger policy."""

        return self._policy

    @property
    def fills(self) -> tuple[MarketOrderFill, ...]:
        """Return applied fills in deterministic ledger order."""

        return tuple(self._fills[fill_id] for fill_id in self._fill_order)

    @property
    def entries(self) -> tuple[LedgerEntry, ...]:
        """Return immutable atomic transitions in deterministic event order."""

        return tuple(self._entries)

    def snapshot(self) -> PortfolioSnapshot:
        """Return an immutable audit snapshot without mutating the ledger."""

        last_fill_id = self._fill_order[-1] if self._fill_order else None
        last_event_time = (
            self._fills[last_fill_id].execution.execution_time
            if last_fill_id is not None
            else None
        )
        return PortfolioSnapshot(
            cash=self._cash,
            base_currency=self._policy.base_currency,
            positions=tuple(
                self._positions[instrument]
                for instrument in sorted(
                    self._positions,
                    key=lambda item: (item.exchange, item.symbol),
                )
            ),
            realized_pnl=self._realized_pnl,
            processed_fill_ids=tuple(self._fill_order),
            last_event_time=last_event_time,
            last_fill_id=last_fill_id,
        )

    def apply_fill(self, fill: MarketOrderFill) -> PortfolioSnapshot:
        """Atomically apply one fill or leave the ledger unchanged on rejection."""

        existing = self._fills.get(fill.fill_id)
        if existing is not None:
            if existing != fill:
                raise FillConflictError(f"fill ID conflict: {fill.fill_id}")
            return self.snapshot()

        event_key = (fill.execution.execution_time, fill.fill_id)
        if self._last_event_key is not None and event_key <= self._last_event_key:
            raise EventOrderError("fill event is not after the last processed event")
        self._validate_fill(fill)

        positions = dict(self._positions)
        cash = self._cash
        realized_pnl = self._realized_pnl
        instrument = fill.order.instrument
        current = positions.get(instrument)
        cash_before = cash
        position_before = current
        quantity = fill.order.quantity
        realized_pnl_delta = Decimal("0")
        if fill.order.side is OrderSide.BUY:
            total_cost = fill.gross_notional + fill.commission
            if total_cost > cash:
                raise InsufficientCashError("buy cost exceeds available cash")
            existing_quantity = current.quantity if current else Decimal("0")
            existing_cost = current.cost_basis if current else Decimal("0")
            positions[instrument] = Position(
                instrument,
                existing_quantity + quantity,
                existing_cost + total_cost,
            )
            cash -= total_cost
        else:
            if current is None or quantity > current.quantity:
                raise InsufficientPositionError("sell quantity exceeds current position")
            average_cost = current.average_cost
            sold_cost = average_cost * quantity
            remaining_quantity = current.quantity - quantity
            remaining_cost = (
                Decimal("0")
                if remaining_quantity == Decimal("0")
                else current.cost_basis - sold_cost
            )
            if remaining_quantity == 0:
                positions.pop(instrument)
            else:
                positions[instrument] = Position(
                    instrument,
                    remaining_quantity,
                    remaining_cost,
                )
            cash += fill.gross_notional - fill.commission
            realized_pnl_delta = quantity * (fill.execution_price - average_cost) - fill.commission
            realized_pnl += realized_pnl_delta

        self._cash = cash
        self._positions = positions
        self._realized_pnl = realized_pnl
        self._fills[fill.fill_id] = fill
        self._fill_order.append(fill.fill_id)
        self._entries.append(
            LedgerEntry(
                fill=fill,
                cash_before=cash_before,
                cash_after=cash,
                position_before=position_before,
                position_after=positions.get(instrument),
                realized_pnl_delta=realized_pnl_delta,
            )
        )
        self._last_event_key = event_key
        return self.snapshot()

    def valuate(
        self,
        prices: Mapping[Instrument, ValuationPrice],
        *,
        as_of: datetime,
    ) -> PortfolioValuation:
        """Mark positions using only prices available at ``as_of``."""

        _validate_utc(as_of, "as_of")
        position_values: list[PositionValuation] = []
        missing: list[Instrument] = []
        market_value = Decimal("0")
        unrealized_pnl = Decimal("0")
        for position in self.snapshot().positions:
            valuation_price = prices.get(position.instrument)
            if valuation_price is None:
                missing.append(position.instrument)
                position_values.append(PositionValuation(position, None, None, None, None))
                continue
            if (
                valuation_price.available_at > as_of
                or valuation_price.price_time > as_of
            ):
                raise FutureValuationPriceError(
                    f"valuation price is not available at {as_of.isoformat()}"
                )
            value = position.quantity * valuation_price.price
            pnl = value - position.cost_basis
            position_values.append(
                PositionValuation(
                    position,
                    valuation_price.price,
                    valuation_price.price_time,
                    value,
                    pnl,
                )
            )
            market_value += value
            unrealized_pnl += pnl

        completeness = (
            ValuationCompleteness.COMPLETE
            if not missing
            else ValuationCompleteness.INCOMPLETE
        )
        if completeness is ValuationCompleteness.INCOMPLETE:
            return PortfolioValuation(
                as_of,
                self._cash,
                self._policy.base_currency,
                tuple(position_values),
                None,
                None,
                self._realized_pnl,
                None,
                None,
                completeness,
                tuple(missing),
            )
        equity = self._cash + market_value
        return PortfolioValuation(
            as_of,
            self._cash,
            self._policy.base_currency,
            tuple(position_values),
            market_value,
            equity,
            self._realized_pnl,
            unrealized_pnl,
            self._realized_pnl + unrealized_pnl,
            completeness,
            (),
        )

    def _validate_fill(self, fill: MarketOrderFill) -> None:
        """Validate fill values before any state transition is committed."""

        if fill.commission_currency != self._policy.base_currency:
            raise LedgerError("fill currency must match the USD ledger")
        expected_notional = fill.execution_price * fill.order.quantity
        if fill.gross_notional != expected_notional:
            raise LedgerError("fill gross notional does not match price and quantity")
        if fill.execution_price <= Decimal("0"):
            raise LedgerError("fill execution price must be positive")


def _validate_utc(value: datetime, field_name: str) -> None:
    """Require an aware UTC timestamp."""

    if value.tzinfo is None or value.utcoffset() != timedelta(0):
        raise ValueError(f"{field_name} must be an aware UTC datetime")


def _position_mapping(position: Position | None) -> dict[str, str] | None:
    """Serialize one position without using binary or object repr state."""

    if position is None:
        return None
    return {
        "cost_basis": format(position.cost_basis, "f"),
        "exchange": position.instrument.exchange,
        "quantity": format(position.quantity, "f"),
        "symbol": position.instrument.symbol,
    }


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
