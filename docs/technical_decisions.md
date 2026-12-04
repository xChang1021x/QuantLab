# QuantLab Technical Decisions

## TD-001: Local Monorepo

QuantLab remains a local Monorepo with `backend`, `quant_core`, `frontend`,
`tests`, `docs`, and local `storage`. Microservices are out of scope unless
explicitly approved.

## TD-002: Domain boundary

`quant_core` must remain independent of FastAPI, React, and concrete brokers.
API handlers coordinate application services; business logic does not live in
route functions.

## TD-003: PostgreSQL runtime

Development PostgreSQL runs as PostgreSQL 17 through Docker Compose. The host
binding is localhost-only and data is persisted in a Named Volume. The project
root `.env` is the local source for Compose and Pydantic Settings; it is never
committed.

## TD-004: SQLAlchemy connection layer

The first database layer uses SQLAlchemy 2 synchronous APIs with Psycopg 3:
`create_engine`, `DeclarativeBase`, and `sessionmaker`. The engine is created
from Settings, uses `pool_pre_ping`, bounded local pool settings, and a
five-second driver connection timeout. It must not perform a connection at
module import. Sessions are request-scoped and closed by a generator
dependency.

## TD-005: Schema ownership

Alembic is the only schema-change mechanism. No business model or migration is
created in P1-03-02.

## TD-006: Time and trading safety

Persisted timestamps are UTC; US market-session logic uses
`America/New_York`. Live trading remains disabled by default, and no task may
place real orders without explicit approval and independent risk validation.

## TD-007: Validation standard

Every implementation step must run the relevant Pytest, Ruff, and Mypy checks.
Database integration tests must be explicitly marked or skipped when
PostgreSQL is unavailable rather than reporting a false pass.

## TD-008: Alembic application gate

Alembic configuration and an empty baseline revision may be created and
validated offline autonomously. Applying the baseline to PostgreSQL is a
separate gated action because it writes the `alembic_version` table; it was
applied only after explicit continuation authorization. No business table was
added as part of the baseline.

## TD-009: Integration test isolation

Database integration tests use the configured SQLAlchemy session factory only
for read-only connectivity checks at this stage. Each fixture rolls back and
closes its Session, and unavailable PostgreSQL causes a clear skip rather than
a false pass. Business test data and schema changes remain out of scope.

## TD-010: Market data contract semantics

Provider-neutral market data contracts live in `quant_core.data` and use only
standard-library types. A bar timestamp represents the completed bar's end or
close instant. `available_at` represents the earliest instant the bar may be
consumed and must be greater than or equal to the bar timestamp. Both are aware
UTC datetimes. OHLC values use `Decimal`, and each bar records source, data
version, and raw/adjusted price state. Concrete providers must normalize into
these contracts at the adapter boundary.

## TD-011: Historical provider ingestion boundary

Historical requests use half-open UTC intervals `[start, end)`. Provider
adapters return normalized `MarketBar` values through a small Protocol. The
ingestion boundary rejects identity, range, provenance, price-state, data
version, ordering, and duplicate violations. It does not sort, deduplicate, or
repair provider output implicitly, and it does not persist data; later tasks
own quality reports and storage.

## TD-012: Market data quality and provenance

Quality validation is deterministic and non-mutating. Empty batches are
warnings; duplicates, ordering, identity, range, provenance, version, and price
state violations are blocking errors. Provenance is represented by an
immutable core record and a Protocol so database persistence can be added at a
separate adapter boundary without coupling `quant_core` to SQLAlchemy.

## TD-013: Multi-timeframe availability alignment

Multi-timeframe utilities align reference bars to an anchor bar using
`reference.available_at <= anchor.available_at`. They require chronological bar
timestamps, non-decreasing availability times, and one instrument per sequence.
They never sort, forward-fill unavailable data, or invent missing reference
bars; missing data remains explicit for the caller to handle.

## TD-014: Research and strategy boundary

Research datasets expose read-only point-in-time views keyed by instrument and
timeframe. Strategy contexts carry only bars available at the UTC decision time
plus dataset and data-version identity. Strategies return target intent signals,
not broker orders; sizing, risk, routing, and execution remain separate so the
same strategy interface can be reused by research, backtesting, and paper
trading.

## TD-015: Indicator calculation boundary

Indicators consume a validated point-in-time context and return immutable
results containing implementation version, serialized parameters, input end
time, dataset ID, and data version. An indicator never reads a provider or
broker directly and never emits an order. Look-ahead tests must prove that a
bar remains invisible until its `available_at` time.

## TD-016: Strategy run identity

Strategy parameters are stored as sorted, JSON-serialized name/value pairs.
The strategy name, implementation version, parameters, dataset ID, and data
version form an immutable run identity with a deterministic SHA-256
fingerprint. This record stays in `quant_core`; persistence and backtest
result tables remain later concerns.


## TD-017: Event-driven backtest clock and next-bar execution

Backtest event processing is driven by market-data availability. Strategies
may consume only bars with `available_at <= decision_time`. A signal generated
from a bar cannot fill using that same bar's OHLC values. The default OHLC
market-order execution opportunity is the open of the next eligible bar after
the signal is available. Event instants are aware UTC; US session semantics
use `America/New_York`. Equal-time event ordering must be deterministic and
documented before the event loop is implemented.

## TD-018: Pluggable commission and basis-point slippage

Commission and slippage are independent configurable models, not hardcoded
broker fee schedules. Money, prices, fees, and applicable quantities use
`Decimal`. Slippage is expressed in basis points and is adverse to the trader:
buy prices increase and sell prices decrease relative to the eligible
next-bar-open reference price. Additional regulatory, exchange, borrow,
financing, or tax charges require separately identified models. Cost model
identity, versions, and parameters form part of the run fingerprint.

## TD-019: Conservative OHLC intrabar uncertainty

OHLC data does not reveal intrabar price order. The engine must not invent a
price path or choose a favorable trigger sequence. Initial OHLC execution
supports the defined next-bar-open market execution model; intrabar stop/limit
fills are out of scope until a deterministic, explicitly conservative policy
is specified. Ambiguous cases must be diagnosed, conservatively handled, or
rejected, never silently resolved in the strategy's favor.

## TD-020: Complete backtest run identity

The deterministic SHA-256 fingerprint covers canonical strategy identity and
parameters, dataset ID and data version, instruments/timeframes and interval,
initial capital and base currency, commission and slippage model identities
and parameters, event-clock/fill/ambiguity policies, and backtest engine
version. Canonical UTF-8 JSON must be stable across mapping insertion order and
reject non-finite numbers. `run_fingerprint` identifies the complete
configuration; `backtest_result_id` uniquely identifies one actual execution,
including repeated executions with the same fingerprint. A fingerprint alone
does not prove deterministic outputs; that requires engine-level tests.

## TD-021: Long-only USD cash account

The initial portfolio ledger uses a long-only cash account with USD as its
base currency, positive finite Decimal initial cash, and no initial positions.
Short selling, margin, leverage, financing, and negative cash or positions are
unsupported.

## TD-022: Ledger trade constraints and idempotency

Buy notional plus commission must fit available cash. A sell must not exceed
the current position and cannot create a position from zero. Quantities are
never silently reduced and partial fills are never invented. A rejected
operation leaves the ledger unchanged. Fill IDs are idempotent when the full
fill content matches and raise a conflict when the same ID has different
content. Validation completes before any state mutation.

## TD-023: Moving weighted-average cost basis

Buy notional plus buy commission increases cost basis. The average cost is
cost basis divided by quantity. A sell reduces cost basis at the current
average cost; a full close explicitly resets both quantity and cost basis to
zero, avoiding Decimal residuals.

## TD-024: Realized and unrealized P&L

Realized P&L on a sell is quantity times execution price minus current average
cost, less sell commission. Buy commission is included in cost basis. The
ledger retains cumulative realized P&L after a full close. Unrealized P&L is
market value less remaining cost basis. Slippage is already present in the
fill execution price and is never charged again by the ledger.

## TD-025: Immediate internal accounting

Backtest fills update cash and positions immediately and atomically. The
ledger does not model real settlement cycles, settled cash, margin buying
power, or securities-lending constraints.

## TD-026: Point-in-time asset valuation

Equity is cash plus market value. Valuation prices must be raw, positive,
Decimal prices whose price time and availability time are not later than the
valuation time. Missing prices produce an explicit incomplete valuation with
no zero substitution. Adjusted prices require an explicit conversion and are
not accepted implicitly.

## TD-027: Deterministic auditable ledger state

All ledger values use finite Decimal arithmetic without arbitrary intermediate
rounding. New fills must advance a deterministic `(execution_time, fill_id)`
event key. Applied fills, fill IDs, snapshots, cost-basis transitions, and
valuation completeness remain auditable in memory. No database schema is
introduced by this decision.

## TD-028: Immutable backtest result envelope

P4-05 results are immutable validated `BacktestResult` values containing the
independent result ID, run fingerprint, strategy-run identity, engine version,
event and daily equity curves, performance metrics, fill/ledger trade
statistics, commission and slippage totals, optional benchmark, diagnostics,
limitations, and a deterministic result digest. Result construction remains
pure Python and does not add persistence or API behavior.

## TD-029: Explicit daily equity sampling

Event-time equity and formal daily equity are separate curves. Daily samples
are supplied with an explicit continuous trading-day label and UTC availability
timestamp by the caller. Analytics never infers a sample from UTC dates or a
fixed close, forward-fills missing data, or mixes frequencies. The initial
sample is the baseline; annualization defaults to 252 valid daily return
periods and the sampling/annualization rules are part of run identity.

## TD-030: Return and annualization formulas

Total P&L is final less initial equity, total return is final divided by
initial less one, and annualized return is `(final / initial) ** (factor /
valid_periods) - 1`. No external cash-flow adjustment is applied in this
phase. Short curves report insufficient data instead of fabricated annualized
values.

## TD-031: Risk and drawdown metrics

Annualized volatility uses sample standard deviation with `ddof=1` multiplied
by `sqrt(factor)`. Maximum drawdown is calculated from the running equity peak
and records peak/trough samples. Sharpe uses daily excess returns and sample
standard deviation; Sortino uses downside deviation over all valid periods;
Calmar uses geometric annualized return divided by maximum drawdown. Zero or
insufficient denominators are explicitly undefined or insufficient. The
annual risk-free rate defaults to Decimal zero. Rules version, Decimal
precision, and rounding are recorded.

## TD-032: Optional benchmark alignment

A benchmark is a caller-supplied Buy-and-Hold price or NAV sequence with
instrument, data version, price type, effective interval, initial funds,
dividend treatment, and cost assumptions. It must match every strategy daily
valuation date and be available at that sample's `as_of` time. Missing or
future values are not filled. Price-only output is labeled as not being a
complete total-return series. Benchmark configuration and data version affect
run identity.

## TD-033: Fill and ledger trade statistics

Trade statistics are derived from accepted immutable ledger entries: total,
buy, and sell fills; winning, losing, and breakeven sell events; sell-event
win rate; gross profit/loss; profit factor; average win/loss; and traded
notional. Breakeven sell events remain in the denominator. The result does not
claim full round-trip matching and duplicate idempotent fills are not counted.

## TD-034: Commission and slippage reporting

Commission and recorded slippage notional are aggregated from fills, along
with total transaction cost and cost as a fraction of initial capital. A
recorded execution/reference/side/quantity-derived slippage amount is used;
the result layer does not assume an absent amount is zero. Costs already in
ledger equity are never deducted again.

## TD-035: Explicit metric status and invalid-data handling

Metrics use `VALID`, `NOT_APPLICABLE`, `INSUFFICIENT_DATA`, `INCOMPLETE`, or
`UNDEFINED`. Non-finite values, reverse or duplicate samples, future prices,
and incomplete valuation inputs are rejected or explicitly marked; missing
data is never converted to zero. A complete curve with zero trades may still
produce valid performance metrics.

## TD-036: Result digest and extended run identity

The existing run fingerprint is extended with sampling strategy,
annualization factor, risk-free rate, metric rules version, Decimal
precision/rounding, and benchmark configuration/data version. `result_digest`
is SHA-256 over deterministic curves, accepted ledger records, metrics, costs,
benchmark content, diagnostics, and limitations. It excludes the random
result ID, execution time, and duration. Digest equality is output evidence,
not a substitute for P4-06 engine-level reproducibility validation.

## TD-037: Fixed-quantity sizing

The first order-sizing policy uses one positive finite Decimal target quantity
per instrument. It does not infer percentage-of-equity, volatility, or dynamic
risk sizing. Missing instrument configuration is an explicit rejection, not a
default quantity. Sizing configuration is part of the backtest run identity.

## TD-038: Target-position resolver

`TARGET_LONG` resolves to the configured fixed target, `TARGET_FLAT` resolves
to zero, and `TARGET_SHORT` is rejected as unsupported. Required order
quantity is target minus current position minus signed pending quantity, where
pending buys are positive and pending sells are negative. Opposite or unknown
pending state is rejected rather than guessed. A resolver creates no order when
the required quantity is zero.

## TD-039: Long-only order constraint

Only BUY and SELL orders are representable. Short, sell-short, and any order
that would create a negative position are unsupported. A short target produces
an explicit `UNSUPPORTED_SHORT` diagnostic and no order. Sell quantity remains
subject to the P4-04 ledger position check.

## TD-040: Repeated signal handling

Repeated target signals are resolved against current and pending quantity. A
signal whose target is already covered by pending orders produces no duplicate
order. Order IDs are deterministic for the resolution state, and conflicting
reuse of an order ID with different immutable content is rejected.

## TD-041: Independent bar and opening-event time semantics

The existing `MarketBar.timestamp` remains the completed-bar timestamp and
`MarketBar.available_at` remains the earliest time the complete OHLCV bar may
be consumed. P4-06-02 adds an independent `OpeningEvent` with explicit
`bar_start_at`, `bar_end_at`, `open_event_at`, and open-time `available_at`.
Opening events expose only a validated raw open and source identity, never the
future bar's High, Low, Close, or Volume. Existing fields are not renamed or
deleted.

## TD-042: Next eligible bar open

Orders must execute only after signal availability at the next matching
opening event. The signal bar cannot execute itself, its close cannot replace
the next open, future High/Low/Close cannot determine the open fill, and a
missing open cannot be replaced by the prior close. The pending-order scheduler
will enforce these comparisons in P4-06-03; this task defines the event
contract but does not implement that scheduler.

## TD-043: Explicit US exchange calendar

The core defines an `ExchangeCalendar` Protocol and validated
`ExchangeSession` values for normal days, weekends/holidays represented by
missing sessions, DST-aware `America/New_York` times, early closes, regular
session boundaries, and next-open lookup. P4-06-02 includes no concrete
calendar vendor or weekday approximation. Calendar data and scheduling remain
later implementation work.

## TD-044: Pending-order lifecycle

Pending orders use `CREATED -> PENDING -> FILLED`, `REJECTED`, or `CANCELLED`.
Terminal orders cannot be requeued. Every transition records UTC time, order
ID, reason, optional message, and fill identity. Re-submitting the same
immutable pending order is idempotent; reusing an order ID with different
content is a conflict.

## TD-045: GTC queue and explicit session boundaries

Orders remain pending across overnight, weekend, and holiday gaps. They are
eligible only against explicitly supplied opening events whose sessions come
from an `ExchangeCalendar`. The backtest end is exclusive; leftovers are
cancelled at the end and are not force-liquidated.

## TD-046: Causal opening-event execution

An opening event must be strictly after `eligible_after`, not precede order
creation, match instrument and timeframe, have an available raw open, and
belong to a later bar with a different source-bar identity. An event at the
same timestamp as order creation cannot execute that order. The scheduler does
not expose or use future OHLCV values.

## TD-047: Deterministic FIFO scheduling

Opening events are processed in deterministic UTC/stable-identity order.
Pending orders are processed by `(created_at, order_id)`. Each order is
revalidated against the current ledger immediately before application. No
unordered collection, random choice, or future profit information affects
execution.

## TD-048: Full-fill-or-reject execution

An order produces either one complete fill or an explicit rejection. Ledger
cash, position, and long-only constraints are checked before a fill is
accepted. Partial fills, negative balances, and silent quantity reduction are
not supported. Commission and slippage are applied once through the existing
fill and ledger contracts.

## TD-049: Conflicting target replacement

When target resolution produces a conflicting direction, existing opposite
pending orders are explicitly cancelled with a conflict reason before the new
target is submitted. A retained same-direction order remains pending. An
unsupported short target is rejected without changing queue or ledger state.

## TD-050: Exclusive backtest end

No event at or after the configured end can fill an order. Pending orders are
cancelled with `END_OF_BACKTEST`; the bridge does not force liquidation or
invent a closing price.

## TD-051: Atomic execution bridge

The bridge creates a deterministic fill candidate, applies it to the ledger,
and only then transitions the queue order to `FILLED`. Fill-construction or
ledger failures produce a rejected order and no ledger mutation. Fill IDs are
idempotent and conflicting reuse remains an error. The bridge returns explicit
outcomes and diagnostics for auditability.

## TD-052: Snapshot-based valuation

Point-in-time valuation reads accepted immutable `PortfolioSnapshot` values.
It never creates fills, changes ledger history, recalculates commissions or
slippage, or substitutes a different account state. Every valuation audit
retains the source snapshot and deterministic snapshot identity.

## TD-053: Point-in-time price availability

Every valuation price records instrument, price time, availability time, price
type, and data identity. Both price time and availability time must be at or
before the valuation timestamp. Future or not-yet-published prices are
rejected; a completed-bar timestamp is not treated as its availability time.

## TD-054: Missing-price incompleteness

Missing any held-position price produces `INCOMPLETE` status and an explicit
instrument diagnostic. Missing market value and complete equity are not
replaced with zero. Known cash and partial mark information may be retained,
but it is never labeled as a complete net value.

## TD-055: Explicit conservative freshness

Price freshness is a versioned valuation configuration dimension. The default
policy rejects stale prices with `STALE_PRICE` and uses a zero-age freshness
window; no unapproved minute threshold or automatic carry-forward exists. A
caller must explicitly configure a non-zero freshness window to permit older
prices.

## TD-056: Dual event and daily equity curves

Event equity is recorded after a ledger change with its UTC timestamp and
snapshot identity. Daily equity uses an explicit `ExchangeCalendar` session
close in `America/New_York`, including DST and early-close behavior. The
curves share the same valuation formula, do not infer UTC trading days, and do
not fill missing sessions or prices.

## TD-057: Raw valuation price type

The first valuation policy accepts only explicitly marked raw market prices.
Split-adjusted, dividend-adjusted, total-return, or otherwise unclear prices
are rejected unless a separately verified conversion model exists. Valuation
price data identity is retained in audit marks.

## TD-058: Valuation audit consistency and idempotency

Valuation audits retain snapshot ID, timestamp, cash, quantities, marks,
market values, equity, realized/unrealized P&L, status, and diagnostics. A
complete audit satisfies `equity = cash + total position market value` and
reuses ledger P&L semantics. Repeating the same curve identity and content is
idempotent; different content for that identity is a conflict.

## TD-059: Cross-process reproducibility

Reproducibility evidence must use independent Python subprocesses. Each child
constructs the fixed in-memory fixture, creates a fresh strategy instance,
runs `BacktestRunner`, emits a canonical summary, and exits. Shared Python
objects, in-process caches, and object identity are not evidence of
cross-process determinism.

## TD-060: Canonical serialization boundary

The P4-06-07 audit adapter uses one explicit canonicalization function for
Decimal, aware datetime, UTC normalization, date, Enum, None, ordered
sequence, mapping, Unicode, timedelta, and finite float values. Decimal values
remain strings; NaN, Infinity, naive datetimes, sets, non-string mapping keys,
and unsupported object representations are rejected. Existing identity and
digest contracts remain authoritative; this adapter provides a versioned audit
projection rather than silently changing historical hashes.

## TD-061: Fingerprint, digest, and result-ID separation

Run Fingerprint identifies configuration and execution rules. Result Digest
identifies the normalized result content under the existing result contract,
including its run-fingerprint linkage. Result ID identifies one execution and
may differ between otherwise identical runs. Result ID is never used as an
input to the fingerprint or digest comparison.

## TD-062: Configuration variation experiments

The reproducibility script varies strategy parameters, data version/content,
commission, slippage, valuation configuration, engine version, and ledger
policy version. Every identity-affecting variation must change the run
fingerprint. The report records actual result-field changes instead of
assuming every configuration change changes every output. A digest change is
required only when the current approved digest contract or result content
changes.

## TD-063: Result completeness projection

Reproducibility comparison is not limited to final equity. The audit summary
compares orders, lifecycle history, fills, accepted ledger entries, portfolio
snapshots, valuation audits, both equity curves, performance, trade and cost
statistics, diagnostics, and limitations. `BacktestRun.ledger_entries` exposes
the accepted transitions without expanding the public `BacktestResult` model.

## TD-064: Machine-readable verification evidence

`scripts/verify_backtest_reproducibility.py` emits a versioned JSON report with
two child-process identities, per-field comparison statuses, configuration
variation observations, environment metadata, and failure diagnostics. The
report returns a non-zero process code on any mismatch or child failure.
Environment metadata is explanatory and is excluded from simulation identity.

## P5 technical decisions

P5 uses the independent decision registry in
`docs/p5_technical_decisions.md`. It does not renumber or replace TD-001
through TD-064. As of P5-01-01, only TD-P5-002 (Provider Adapter), TD-P5-007
(Bid/Ask-driven execution), and TD-P5-008 (single shared USD paper account)
are `APPROVED`. Remaining P5 details are explicitly `PROPOSED` or `DEFERRED`
and require the P5-01-02 human approval gate.
