# P4-06-01: End-to-end backtest integration and validation plan

Status: audit complete; implementation is intentionally not started.

This document records the integration review of P4-01 through P4-05. It is a
planning baseline for the remaining P4 work. It does not approve a new
execution policy, create an engine, change database state, or enable trading.

## 1. Current architecture

The current repository contains framework-independent contracts and small
in-memory components rather than one end-to-end simulator:

```text
HistoricalDataProvider
        |
        v
normalized MarketBar + provenance/quality checks
        |
        v
ResearchDataset.get_bars(as_of)
        |
        +--> AvailabilityEventClock --> BacktestEventLoop
        |                                  |
        |                                  v
        |                         StrategyContext --> StrategySignal
        |                                                    |
        |                                  [integration gap: sizing/order bridge]
        |                                                    v
        |                    BacktestSignal --> MarketOrder --> ExecutionPolicy
        |                                                    |
        |                                  [integration gap: execution scheduler]
        |                                                    v
        |                           MarketOrderFill + costs
        |                                                    |
        |                                                    v
        |                                             PortfolioLedger
        |                                                    |
        |                                  [integration gap: valuation recorder]
        |                                                    v
        |                         event/daily equity curves --> analytics
        |                                                    |
        |                                                    v
        |                                             BacktestResult
```

`BacktestRunIdentity` covers the configured run. `BacktestResult` assembles
caller-supplied curves and ledger entries into metrics and a deterministic
digest. Neither object currently owns a complete simulation loop.

## 2. Interface relationships confirmed in code

| Boundary | Current interface | Confirmed behavior | Current limitation |
| --- | --- | --- | --- |
| Data provider → data contract | `HistoricalDataProvider`, `ingest_historical_bars` | Provider output is normalized to `MarketBar`; interval, ordering, source, version, and price state are checked. | No concrete provider or persistent historical dataset is part of P4. |
| Data contract → research | `InMemoryResearchDataset.get_bars` | Returns only bars with `available_at <= as_of`, in dataset order, with explicit dataset/data version. | No session calendar or multi-series query orchestration. |
| Research → strategy | `StrategyContext.from_dataset`, `Strategy.evaluate` | A strategy receives same-instrument/timeframe bars available at a UTC decision time. | No portfolio-aware context, sizing, target-position resolver, or order intent quantity. |
| Data availability → clock | `AvailabilityEventClock` | Events are ordered by availability, bar timestamp, exchange, symbol, and timeframe. | The clock emits data events only; it does not schedule execution opportunities or valuation events. |
| Clock → strategy | `BacktestEventLoop.run` | Evaluates once per availability event and verifies the current bar is visible. | It returns `StrategyEvaluation` only; no order, fill, ledger, or result integration. |
| Strategy signal → order | `StrategySignal`, `BacktestSignal`, `MarketOrder.from_signal` | These are separate immutable types. | No approved conversion from `HOLD/TARGET_FLAT/TARGET_LONG/TARGET_SHORT` to side, quantity, client order ID, or duplicate policy. |
| Order → fill | `ExecutionPolicy`, `fill_market_order` | Explicit caller-supplied execution bar/time is checked; slippage is applied before commission. | No queue that finds the next eligible bar/open; current completed-bar availability semantics need an explicit open-event resolution. |
| Fill → ledger | `PortfolioLedger.apply_fill` | Immediate atomic cash/position accounting, moving average cost, idempotent fill IDs, monotonic event key. | No engine-owned call site; no ledger-to-curve recorder. |
| Ledger → valuation | `PortfolioLedger.valuate` | Raw point-in-time prices are required; missing prices are incomplete and future prices are rejected. | No valuation schedule, continuous trading-day sampler, or event snapshot stream. |
| Valuation → analytics | `calculate_performance` | Explicit daily curve produces Decimal metrics and statuses. | Caller must supply the curve; no automatic conversion from ledger valuations. |
| Analytics → result | `BacktestResult.build` | Combines curves, entries, metrics, costs, optional benchmark, diagnostics, and digest. | It trusts caller-supplied curves/entries and does not prove they came from one ledger execution. |
| Run identity → result identity | `BacktestRunIdentity`, `BacktestResultId`, `result_digest` | Same canonical configuration has the same fingerprint; result IDs are independent; digest excludes result ID. | Full engine determinism and complete output serialization remain unproven. |

## 3. Implemented capabilities

P4-01 through P4-05 currently provide:

- UTC-aware market bars with explicit `available_at`, raw/adjusted price state,
  provider/data-version metadata, ingestion checks, quality reports, and
  availability-time alignment utilities.
- Immutable research dataset and strategy interfaces with point-in-time
  contexts and strategy version/parameter identity.
- Deterministic availability ordering and strategy evaluation records.
- Next-eligible-bar-open contract validation, pluggable Decimal commission and
  adverse bps slippage, and immutable fill records.
- Long-only USD cash accounting with moving weighted-average cost, immediate
  atomic booking, fill-ID idempotency/conflict handling, raw-price valuation,
  and audit entries.
- Explicit event and trading-day equity point types; Decimal return, risk,
  drawdown, benchmark, trade, and cost analytics with explicit statuses.
- Configuration fingerprint extension for ledger/performance/benchmark rules,
  independent result IDs, and result-ID-independent SHA-256 result digests.

## 4. Modules not yet connected

The following are not present as an engine-owned path and must not be inferred:

1. A signal policy that converts strategy intent into a validated quantity and
   `MarketOrder`. `TARGET_SHORT` is currently representable by the strategy
   interface but unsupported by the long-only ledger; P4-06 must reject it
   explicitly or define a separately approved translation.
2. A pending-order queue that waits for the first eligible execution event,
   prevents same-bar execution, handles missing bars, and produces stable
   client/fill IDs.
3. A precise next-bar-open event representation. `MarketBar.timestamp` is the
   completed-bar end and `available_at` is the earliest time the completed bar
   may be consumed. Existing fill tests pass an execution time before the
   execution bar timestamp, but no current contract represents the open's own
   availability. The engine must not treat a completed future bar as fully
   available merely to obtain its open.
4. A session/holiday/calendar boundary using `America/New_York` semantics and
   explicit exchange-calendar inputs. The current clock is UTC deterministic,
   but it is not a market-session scheduler.
5. A ledger valuation/event recorder that produces complete event snapshots and
   explicit continuous trading-day samples without guessing a close or filling
   missing prices.
6. An engine-level consistency check that initial equity, ledger snapshots,
   valuation prices, event curve, daily curve, fills, and final result all
   refer to one run and one deterministic event sequence.
7. End-to-end integration fixtures and reproducibility tests. Current tests
   validate components independently; none runs data → strategy → order →
   fill → ledger → curve → result as one scenario.

## 5. Design gaps found during review

These are recorded gaps, not silently resolved decisions.

### G-01: Strategy intent has no sizing/order contract (high)

`StrategySignal` carries action and reason but no quantity, target notional,
client order ID, or order type. `MarketOrder` requires a `BacktestSignal` and
positive quantity. A P4-06 sizing/order policy must be introduced and included
in run identity. It must explicitly reject short targets under TD-021 or define
an approved non-short translation.

### G-02: Next-bar-open availability boundary is underspecified (high)

`ExecutionPolicy.validate_eligibility` checks that execution occurs after the
signal and before the candidate bar's completed timestamp, but it receives no
separate open-event availability. With the current bar contract, the engine
cannot prove that the candidate open is usable without exposing the future
completed bar. P4-06 must add an explicit execution-opportunity contract or
otherwise obtain human approval for the precise open-data boundary. No
implementation should weaken `available_at` to make the existing helper fit.

### G-03: No engine orchestration or pending-order semantics (high)

The event loop ends after `StrategySignal`. There is no deterministic decision
about whether an order created at an event is eligible for the next event,
whether multiple orders can coexist, or how an order is canceled/rejected.
These rules must be explicit before integration tests are written.

### G-04: Equity curves are caller-trusted (high)

`BacktestResult.build` accepts `event_equity_curve`, `daily_equity_curve`, and
`ledger_entries` independently. It does not verify that the curves were
generated from the supplied ledger, that the first equity equals configured
initial capital, or that an incomplete valuation was not silently omitted.
P4-06 needs an engine-owned recorder and cross-checks before treating a result
as end-to-end valid.

### G-05: Digest coverage is not a full event audit (medium)

The result digest includes ledger transition mappings and key fill fields, but
the current canonical entry does not include every source/execution bar field
or `client_order_id`. Run identity also relies on data version rather than a
content digest. P4-06 must define whether the data version is authoritative or
whether full normalized event serialization belongs in the result digest.

### G-06: Direct fill construction has a validation boundary (medium)

`fill_market_order` computes gross notional and slippage consistently, while
the ledger later checks gross notional against execution price and quantity.
Direct `MarketOrderFill` construction can carry a mismatched gross notional
until ledger application. The integration boundary must use the factory or
strengthen fill validation in a separately reviewed change.

### G-07: Session and multi-timeframe orchestration is incomplete (medium)

The clock has deterministic equal-time tie-breakers and the alignment utility
uses availability time. However, `BacktestEventLoop` evaluates each event with
only that event's instrument/timeframe context; it does not define a combined
multi-timeframe decision policy, session calendar, or cross-series atomicity.

### G-08: Market-bar finite-value validation should be revisited (medium)

`MarketBar` checks positive Decimal OHLC values but does not explicitly reject
all non-finite Decimal values at the contract boundary. P4-06 validation must
decide whether to add that hardening before relying on provider data for a
golden run. This audit does not modify it.

## 6. P4-06 implementation sequence

The following sequence is proposed; each stage must pass its own acceptance
conditions before the next stage starts.

### P4-06-02: Freeze integration policies

Define and test the strategy-intent-to-order/sizing policy, supported order
types, client/fill ID derivation, rejection behavior, session/calendar input,
execution-opportunity representation, and multi-timeframe decision policy.
Extend the run fingerprint for any new semantics.

Acceptance:

- every `StrategySignal` action has a documented supported/unsupported path;
- short targets cannot reach the long-only ledger;
- same-bar and unavailable-open cases are rejected by tests;
- equal-time and multi-timeframe ordering is deterministic;
- all new policy versions are in the canonical run identity.

### P4-06-03: Build the execution bridge

Add an in-memory pending-order scheduler that consumes strategy evaluations,
creates validated orders, finds the next eligible execution opportunity, calls
the existing fill factory, and records deterministic rejection diagnostics.
Keep it independent of FastAPI, SQLAlchemy, and brokers.

Acceptance:

- no signal uses its source bar for execution;
- no order uses a bar/open before its explicit availability boundary;
- missing next bars do not create synthetic prices;
- commission and slippage are applied exactly once;
- repeated order/fill events are deterministic and idempotent.

### P4-06-04: Connect ledger and valuation recording

Apply fills to one `PortfolioLedger`, record accepted `LedgerEntry` values and
immutable snapshots, and mark positions with only valid raw prices. Add an
engine-owned event curve recorder and an explicit caller/calendar-provided
daily sampler.

Acceptance:

- every accepted fill has exactly one ledger transition;
- cash, quantity, cost basis, realized P&L, and equity satisfy the ledger
  invariants after every event;
- missing prices yield explicit incomplete state, never zero;
- future or adjusted valuation prices are rejected;
- event and daily curves retain timestamps/completeness and cannot be mixed.

### P4-06-05: Assemble the integrated engine result

Create the smallest pure-Python `BacktestEngine` orchestration boundary that
connects dataset, clock, strategy, execution bridge, ledger, valuation
recorder, analytics, and `BacktestResult`.

Acceptance:

- one documented call runs the full golden scenario;
- the result's curves, ledger entries, costs, metrics, diagnostics, and
  limitations come from the same run object;
- initial/final equity and configured identity are cross-checked;
- no API, database, broker, or live-trading dependency is introduced.

### P4-06-06: Golden and end-to-end validation

Add unit, integration-style in-memory, and regression tests for the full path.
Use explicit expected Decimal values and inspect both successful and rejected
paths.

Acceptance:

- the golden test below passes without hardcoded production outputs;
- all anti-lookahead, cost, ledger, valuation, and result identity cases are
  exercised in one integrated run;
- the complete configured test suite passes without lowering Ruff/Mypy/Pytest
  standards;
- unavailable PostgreSQL remains a clear skip for unrelated database tests.

### P4-06-07: Reproducibility review

Run the same engine input twice, compare canonical event outputs and
`result_digest`, and verify that only the random `BacktestResultId` differs.
Then mutate one input dimension at a time and confirm the appropriate run
fingerprint or digest changes.

Acceptance:

- same normalized data/configuration produces equal canonical outputs and
  equal result digests;
- result IDs are distinct but reference the same run fingerprint;
- changed strategy/data/cost/sampling/ledger/execution inputs cannot retain
  the same run fingerprint;
- execution-time and object-representation noise are absent from the digest.

## 7. Golden Test design

This is a planning fixture, not yet an executable test. It is intentionally
small enough to calculate by hand and uses the existing long-only ledger
semantics.

### Configuration

| Item | Value |
| --- | ---: |
| Initial cash/equity | USD 10,000.00 |
| Instrument | SPY (NASDAQ test identity) |
| Quantity | 10 shares bought, 4 shares sold |
| Commission | `max(USD 0.05 * quantity, USD 1.00)` per fill |
| Slippage | 10 bps, adverse to trader |
| Starting position | 0 shares |
| Valuation prices | raw, point-in-time, no dividends |

The strategy emits a long intent after a source bar becomes available. The
engine must schedule the buy on a distinct next-bar-open opportunity, not use
the source bar. It later emits a flat/reduce intent and schedules the sell on
another distinct next-bar-open opportunity. The exact open-event representation
must be resolved under G-02 before this fixture becomes executable.

### Execution and ledger steps

| Step | Calculation | Expected state |
| --- | --- | --- |
| Initial | No fills | Cash `10000.00`; position `0`; realized P&L `0.00`; equity `10000.00`. |
| Buy reference | 10 shares × `100.00` | Reference notional `1000.00`. |
| Buy slippage | `100.00 * (1 + 10/10000)` | Execution price `100.100`; slippage notional `(100.100-100.00)*10 = 1.000`. |
| Buy commission | `max(0.05*10, 1.00)` | Commission `1.00`; total cash cost `1001.00 + 1.00 = 1002.00`. |
| After buy | `10000.00 - 1002.00` | Cash `8998.00`; quantity `10`; cost basis `1002.00`; average cost `100.20`; realized P&L `0.00`. |
| Day-2 mark | 10 × raw price `102.00` | Market value `1020.00`; equity `8998.00 + 1020.00 = 10018.00`; unrealized P&L `18.00`. |
| Sell reference | 4 shares × `110.00` | Reference notional `440.00`. |
| Sell slippage | `110.00 * (1 - 10/10000)` | Execution price `109.890`; slippage notional `(110.00-109.890)*4 = 0.440`. |
| Sell commission | `max(0.05*4, 1.00)` | Commission `1.00`; cash proceeds `439.560 - 1.00 = 438.560`. |
| Sell P&L | `4*(109.890-100.20)-1.00` | Realized P&L `37.760`. |
| After sell | `8998.00 + 438.560` | Cash `9436.560`; quantity `6`; cost basis `1002.00 - 4*100.20 = 601.20`; average cost `100.20`. |
| Final mark | 6 × raw price `115.00` | Market value `690.00`; unrealized P&L `690.00-601.20 = 88.80`. |
| Final equity | `9436.560 + 690.00` | Equity `10126.560`; total P&L `126.560`; total return `0.012656` (1.2656%). |

### Expected result statistics

- Total fills: `2` (`1` buy, `1` sell).
- Winning sell events: `1`; losing: `0`; breakeven: `0`; sell-event win
  rate: `1`.
- Gross profit: `37.760`; gross loss: `0`; profit factor is explicitly
  `UNDEFINED` because the denominator is zero, not infinity.
- Total commission: `2.00`.
- Total slippage notional: `1.440`.
- Total transaction costs: `3.440`; cost/initial capital: `0.000344`.
- Suggested explicit daily curve: `10000.00` → `10018.00` → `10126.560`.
  It yields total return `0.012656`; annualized return is
  `(10126.560/10000.00) ** (252/2) - 1`. With two return periods,
  sample-volatility and Sharpe are calculable; Sortino is `UNDEFINED` if all
  excess returns are non-negative; maximum drawdown is `0` and Calmar is
  `UNDEFINED` because the denominator is zero.

The executable golden test must derive these values by running the integrated
components. It must not place these expected values into production code or
replace ledger/analytics output with fixtures.

## 8. End-to-end test data design

Use deterministic in-memory data only for the first integrated test:

- one instrument and one timeframe for the minimal golden path;
- source bars whose `timestamp`, `available_at`, and session labels are
  explicit UTC values;
- a separate representation for next-bar-open execution opportunities once
  G-02 is approved;
- one intentionally unavailable later bar to prove no future visibility;
- raw valuation prices with explicit `price_time` and `available_at`;
- a second instrument fixture for multi-asset valuation;
- a multi-timeframe fixture with equal availability events and an expected
  deterministic tie order;
- missing, adjusted, and future valuation variants for negative tests;
- repeated identical input objects for digest/reproducibility tests.

No network provider, PostgreSQL database, Docker volume, broker, or frontend is
needed for these tests.

## 9. Risk register

| Risk | Severity | Evidence | Required control |
| --- | --- | --- | --- |
| Future data through next-bar open | High | No open-event availability field exists. | Resolve G-02 and add anti-lookahead tests before engine code. |
| Strategy intent creates unsupported short order | High | `TARGET_SHORT` exists; ledger is long-only. | Explicit reject/translation policy and identity version. |
| Curves do not match ledger | High | `BacktestResult.build` accepts them independently. | Engine-owned recorder and cross-checks. |
| Duplicate or reordered execution | High | Ledger protects accepted fill IDs/order, but no scheduler exists. | Pending-order state machine and deterministic IDs. |
| Cost double counting | High | Fill price includes slippage; cost stats also report it. | Golden cash equation and no second deduction assertion. |
| Session/holiday mismatch | Medium | No exchange calendar/session scheduler. | Explicit `America/New_York` calendar input and tests. |
| Multi-timeframe decision ambiguity | Medium | Clock orders events but loop evaluates each series independently. | Define atomic decision boundary and tie-break policy. |
| Invalid/non-finite market values | Medium | MarketBar does not explicitly reject every non-finite Decimal. | Harden contract or add validated ingestion gate before engine. |
| Digest omits event detail | Medium | Current ledger canonical mapping is intentionally selective. | Define authoritative data-version/content serialization. |
| Database/live scope creep | High | Future result persistence could tempt schema/API work. | Keep P4-06 pure Python; no Alembic, broker, or live path. |

## 10. Final P4 acceptance standard

P4 is complete only when all of the following are demonstrated by code and
tests:

1. A documented pure-Python engine runs normalized research data through the
   availability clock, strategy context, intent/order bridge, execution
   policy, fill/cost models, portfolio ledger, valuation recorder, analytics,
   and immutable result envelope.
2. No strategy can observe unavailable data or execute on its source bar; next
   open execution has a precise availability model and session boundary.
3. Multi-timeframe events, equal-time ordering, missing bars, and US session
   semantics are deterministic and tested.
4. Commission and slippage are applied exactly once; cash, position, cost
   basis, realized/unrealized P&L, and equity satisfy the approved ledger
   equations.
5. Duplicate fills, conflicting IDs, rejected orders, insufficient cash,
   oversells, missing valuations, future valuations, and adjusted-price misuse
   are explicit and atomic.
6. Event and daily curves are generated from the same ledger run; incomplete
   valuation is never silently converted to a complete result.
7. The golden test matches the independent calculations in this document.
8. Repeated identical runs have equal canonical outputs and result digests but
   distinct result IDs; any identity-affecting input changes the run
   fingerprint.
9. Full Pytest, Ruff, Mypy, and diff checks pass without lowering standards;
   unavailable external services are clearly marked as skipped.
10. No database business schema, Alembic migration, broker integration, API
    route, frontend page, real credential, live order, or real-money path is
    introduced by P4.

## 11. Review gate

P4-06-01 is complete as a planning and gap-review task. The next implementation
step is P4-06-02 only after the execution-opportunity/sizing policies in G-01
and G-02 are confirmed. Until then, do not infer an execution event from the
existing completed-bar contract and do not mark P4-06 implementation complete.
