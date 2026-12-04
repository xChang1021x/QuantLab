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
