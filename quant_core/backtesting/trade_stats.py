"""Trade and transaction-cost statistics derived from accepted ledger entries."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from quant_core.backtesting.analytics import MetricStatus, MetricValue, _metric, _valid_metric
from quant_core.backtesting.ledger import LedgerEntry


@dataclass(frozen=True, slots=True)
class CostStatistics:
    """Commission and slippage totals already reflected in ledger equity."""

    total_commission: MetricValue
    total_slippage_cost: MetricValue
    total_transaction_costs: MetricValue
    cost_to_initial_capital: MetricValue
    diagnostics: tuple[str, ...] = ()

    def canonical_mapping(self) -> dict[str, object]:
        """Return deterministic cost statistics for result hashing."""

        return {
            "cost_to_initial_capital": self.cost_to_initial_capital.canonical_mapping(),
            "diagnostics": self.diagnostics,
            "total_commission": self.total_commission.canonical_mapping(),
            "total_slippage_cost": self.total_slippage_cost.canonical_mapping(),
            "total_transaction_costs": self.total_transaction_costs.canonical_mapping(),
        }


@dataclass(frozen=True, slots=True)
class TradeStatistics:
    """Fill-based statistics without claiming full round-trip trade matching."""

    status: MetricStatus
    total_fills: int
    buy_fills: int
    sell_fills: int
    winning_sell_events: int
    losing_sell_events: int
    breakeven_sell_events: int
    sell_event_win_rate: MetricValue
    gross_profit: MetricValue
    gross_loss: MetricValue
    profit_factor: MetricValue
    average_win: MetricValue
    average_loss: MetricValue
    traded_notional: MetricValue
    diagnostics: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        """Normalize status and reject negative event counts."""

        object.__setattr__(self, "status", MetricStatus(self.status))
        counts = (
            self.total_fills,
            self.buy_fills,
            self.sell_fills,
            self.winning_sell_events,
            self.losing_sell_events,
            self.breakeven_sell_events,
        )
        if any(count < 0 for count in counts):
            raise ValueError("trade event counts must not be negative")

    def canonical_mapping(self) -> dict[str, object]:
        """Return deterministic trade statistics for result hashing."""

        return {
            "average_loss": self.average_loss.canonical_mapping(),
            "average_win": self.average_win.canonical_mapping(),
            "breakeven_sell_events": self.breakeven_sell_events,
            "buy_fills": self.buy_fills,
            "diagnostics": self.diagnostics,
            "gross_loss": self.gross_loss.canonical_mapping(),
            "gross_profit": self.gross_profit.canonical_mapping(),
            "losing_sell_events": self.losing_sell_events,
            "profit_factor": self.profit_factor.canonical_mapping(),
            "sell_event_win_rate": self.sell_event_win_rate.canonical_mapping(),
            "sell_fills": self.sell_fills,
            "status": self.status.value,
            "total_fills": self.total_fills,
            "traded_notional": self.traded_notional.canonical_mapping(),
            "winning_sell_events": self.winning_sell_events,
        }


def calculate_trade_statistics(entries: tuple[LedgerEntry, ...]) -> TradeStatistics:
    """Calculate fill and sell-event statistics from the auditable ledger."""

    _validate_entries(entries)
    buys = tuple(entry for entry in entries if entry.fill.order.side.value == "buy")
    sells = tuple(entry for entry in entries if entry.fill.order.side.value == "sell")
    wins = tuple(entry for entry in sells if entry.realized_pnl_delta > Decimal("0"))
    losses = tuple(entry for entry in sells if entry.realized_pnl_delta < Decimal("0"))
    breakeven = tuple(entry for entry in sells if entry.realized_pnl_delta == Decimal("0"))
    gross_profit = sum((entry.realized_pnl_delta for entry in wins), Decimal("0"))
    gross_loss = -sum((entry.realized_pnl_delta for entry in losses), Decimal("0"))
    sell_count = len(sells)
    win_rate = (
        _valid_metric("sell_event_win_rate", Decimal(len(wins)) / Decimal(sell_count))
        if sell_count
        else _metric("sell_event_win_rate", MetricStatus.NOT_APPLICABLE, "no sell events")
    )
    profit_factor = (
        _valid_metric("profit_factor", gross_profit / gross_loss)
        if gross_loss > Decimal("0")
        else (
            _metric("profit_factor", MetricStatus.NOT_APPLICABLE, "no losing sell events")
            if gross_profit == Decimal("0")
            else _metric("profit_factor", MetricStatus.UNDEFINED, "gross loss is zero")
        )
    )
    average_win = (
        _valid_metric("average_win", gross_profit / Decimal(len(wins)))
        if wins
        else _metric("average_win", MetricStatus.NOT_APPLICABLE, "no winning sell events")
    )
    average_loss = (
        _valid_metric("average_loss", gross_loss / Decimal(len(losses)))
        if losses
        else _metric("average_loss", MetricStatus.NOT_APPLICABLE, "no losing sell events")
    )
    diagnostics = (
        "statistics are based on sell events and do not claim full round-trip matching",
    )
    return TradeStatistics(
        status=MetricStatus.VALID,
        total_fills=len(entries),
        buy_fills=len(buys),
        sell_fills=len(sells),
        winning_sell_events=len(wins),
        losing_sell_events=len(losses),
        breakeven_sell_events=len(breakeven),
        sell_event_win_rate=win_rate,
        gross_profit=_valid_metric("gross_profit", gross_profit),
        gross_loss=_valid_metric("gross_loss", gross_loss),
        profit_factor=profit_factor,
        average_win=average_win,
        average_loss=average_loss,
        traded_notional=_valid_metric(
            "traded_notional",
            sum((entry.fill.gross_notional for entry in entries), Decimal("0")),
        ),
        diagnostics=diagnostics,
    )


def calculate_cost_statistics(
    entries: tuple[LedgerEntry, ...],
    *,
    initial_capital: Decimal,
) -> CostStatistics:
    """Aggregate recorded costs without deducting them a second time."""

    _validate_positive(initial_capital, "initial_capital")
    _validate_entries(entries)
    commission = sum((entry.fill.commission for entry in entries), Decimal("0"))
    slippage = sum((entry.fill.slippage_notional for entry in entries), Decimal("0"))
    transaction = commission + slippage
    return CostStatistics(
        total_commission=_valid_metric("total_commission", commission),
        total_slippage_cost=_valid_metric("total_slippage_cost", slippage),
        total_transaction_costs=_valid_metric("total_transaction_costs", transaction),
        cost_to_initial_capital=_valid_metric(
            "cost_to_initial_capital", transaction / initial_capital
        ),
        diagnostics=("costs are already reflected in the supplied ledger equity curve",),
    )


def _validate_entries(entries: tuple[LedgerEntry, ...]) -> None:
    """Reject duplicate fills and non-deterministic event ordering."""

    identifiers = [entry.fill.fill_id for entry in entries]
    if len(set(identifiers)) != len(identifiers):
        raise ValueError("ledger entries must not contain duplicate fill IDs")
    previous = None
    for entry in entries:
        current = (entry.fill.execution.execution_time, entry.fill.fill_id)
        if previous is not None and current <= previous:
            raise ValueError("ledger entries must be in strictly increasing event order")
        previous = current


def _validate_positive(value: Decimal, field_name: str) -> None:
    """Require a finite positive Decimal."""

    if not isinstance(value, Decimal):
        raise TypeError(f"{field_name} must use Decimal")
    if not value.is_finite():
        raise ValueError(f"{field_name} must be finite")
    if value <= Decimal("0"):
        raise ValueError(f"{field_name} must be positive")
