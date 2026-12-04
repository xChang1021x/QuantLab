# P4-04 Portfolio Accounting

P4-04 adds a pure in-memory portfolio ledger for the approved Long-only Cash
Account model. The base currency is USD, initial cash is positive and finite,
and initial positions are empty. Short selling, margin, leverage, financing,
and real settlement cycles are out of scope.

## Atomic fill application

`PortfolioLedger.apply_fill` validates the complete `MarketOrderFill` before
mutating state. A buy requires:

```text
gross_notional + commission <= cash
```

A sell requires an existing position with sufficient quantity. The ledger
never silently reduces a quantity or creates a partial fill. Rejected
operations leave the previous snapshot unchanged.

Fill IDs are idempotent when the same complete fill is submitted again. Reusing
an ID with different content raises a conflict. New fills must advance the
deterministic `(execution_time, fill_id)` event key. Applied fills and IDs are
retained in memory for auditability.

## Cost basis and P&L

The ledger uses moving weighted-average cost. Buy commission increases cost
basis; sell commission reduces proceeds and is included in realized P&L.
Slippage is already represented by `MarketOrderFill.execution_price` and is
not applied again.

When a position reaches zero, the ledger explicitly resets its quantity and
cost basis to zero while retaining cumulative realized P&L.

## Point-in-time valuation

`PortfolioLedger.valuate` accepts raw `ValuationPrice` values with explicit
price and availability timestamps. Future prices are rejected. Missing prices
produce an `INCOMPLETE` valuation with `None` market value/equity rather than
silently treating the asset as worth zero. Complete valuation uses:

```text
equity = cash + market_value
unrealized_pnl = market_value - remaining_cost_basis
total_pnl = realized_pnl + unrealized_pnl
```

Adjusted prices are rejected unless an explicit conversion has occurred before
the valuation boundary.

The ledger contains no database, FastAPI, broker, or live-trading behavior.
