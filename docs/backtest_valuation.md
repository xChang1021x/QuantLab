# P4-06-04 Point-in-Time Valuation and Equity Curves

## Scope

P4-06-04 converts accepted immutable `PortfolioSnapshot` values into audited
point-in-time valuations and records two separate curves:

- event equity after a ledger change;
- explicit exchange-session-close daily equity.

The implementation is pure Python and in memory. It does not run a strategy,
execute orders, persist data, expose an API, or assemble a complete
`BacktestResult`.

## Valuation inputs and identity

`PointInTimeValuator` accepts a snapshot, a mapping of `Instrument` to
`ValuationPrice`, and an explicit UTC valuation timestamp. It never creates a
fill, changes cash, changes positions, or rewrites ledger history. The audit
retains the source snapshot and its deterministic `snapshot_id`.

Each price contains instrument, raw positive Decimal price, `price_time`,
`available_at`, raw/adjustment state, explicit `price_type`, and explicit
`data_identity`. The first supported price type is `raw_market`; adjusted
prices are rejected.

Both `price_time <= valuation_timestamp` and `available_at <=
valuation_timestamp` are required. A future price raises the existing
`FutureValuationPriceError`.

## Freshness policy

`ValuationConfig` makes freshness an explicit identity dimension. The default
`StalenessPolicy.REJECT` and `max_price_age=0` do not silently carry a price
forward. A caller may explicitly configure a non-zero freshness window; a
price older than that window is recorded as `STALE_PRICE` and the valuation is
`INCOMPLETE`.

The same configuration records valuation policy version, raw price-type
policy, daily sampling policy, and session-boundary policy in
`BacktestConfig.canonical_json`, so changing valuation semantics changes the
run fingerprint.

## Completeness and audit

For a complete valuation:

```text
equity = cash + total position market value
unrealized_pnl = total position market value - remaining cost basis
total_pnl = realized_pnl + unrealized_pnl
```

Cash, quantities, cost basis, and realized P&L come directly from the
snapshot. The valuator does not reapply commission or slippage. Complete
audits expose market value, equity, and P&L. Incomplete audits expose no
complete equity or market value; they retain `partial_equity` and
`partial_market_value` only as explicitly incomplete information, together
with per-instrument diagnostics.

Missing prices, stale prices, invalid price types, and missing data identity
are never converted to zero or silently omitted. The ledger's existing
`valuate` behavior remains available for P4-04 callers; P4-06-04 adds the
policy-aware audit layer around immutable snapshots.

## Equity curves

`EquityCurveRecorder.record_event` records the valuation timestamp, snapshot
identity, completeness status, and diagnostics in an `EventEquityPoint` plus
its `ValuationAudit`. Event timestamps must be strictly increasing. Repeating
the same snapshot/time/content is idempotent; repeating the identity with
different content raises `EquityCurveConflictError`.

`record_daily` requires an explicit `ExchangeCalendar` session. It uses the
session's local `America/New_York` close converted to UTC, including DST and
early-close sessions. It never derives a trading day from a UTC date,
forward-fills a missing day, or synthesizes a weekend/holiday session. Missing
end-of-day prices produce an incomplete point and do not produce a valid full
net value.

Event and daily points use the same valuation formula and retain the valuation
status, snapshot ID, and diagnostics. The existing analytics layer can consume
complete points; incomplete points are preserved explicitly and cause
performance analysis to remain incomplete.

## Independent acceptance calculation

With 10 shares, cash `8998.00`, and no realized P&L:

| Time | Raw mark | Market value | Equity | Status |
| --- | ---: | ---: | ---: | --- |
| T1 | 100.00 | 1000.00 | 9998.00 | VALID |
| T2 | 105.00 | 1050.00 | 10048.00 | VALID |
| T3 | missing | unavailable | unavailable | INCOMPLETE |
| T4 | 110.00 | 1100.00 | 10098.00 | VALID |

The executable unit test derives these values through the valuator and checks
that T3 retains only explicitly incomplete partial information.

## Known limitations and next integration point

The recorder currently receives snapshots and price mappings from its caller;
it does not subscribe to the event loop or queue. It does not yet create a
complete runner-owned event/daily sampling schedule or build `BacktestResult`.
P4-06-05 must connect strategy evaluations, order execution, snapshot capture,
valuation recording, and result assembly while preserving these identities,
session boundaries, and incomplete-data rules.
