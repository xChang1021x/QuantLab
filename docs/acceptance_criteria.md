# QuantLab Acceptance Criteria

## Global criteria

- [ ] A fresh Windows/Python 3.12 setup can install the declared project
  dependencies.
- [ ] FastAPI starts locally with documented commands.
- [ ] PostgreSQL runs through Docker Compose with a localhost-only binding,
  healthcheck, and persistent Named Volume.
- [ ] `.env` and credentials are never tracked or logged.
- [ ] Core tests, lint, and type checks run without lowering configured
  standards.
- [ ] Live trading is disabled by default and has no implicit order path.

## P1 criteria

- [x] Monorepo structure and Python package configuration exist.
- [x] FastAPI app, versioned router, CORS allowlist, and health endpoint exist.
- [x] PostgreSQL 17 Compose service is healthy and persistent.
- [x] SQLAlchemy engine uses Pydantic Settings and `pool_pre_ping`.
- [x] ORM base is defined with `DeclarativeBase` and no business models.
- [x] Session factory uses `autoflush=False` and `expire_on_commit=False`.
- [x] FastAPI database dependency yields and closes request-scoped sessions.
- [x] Connection testing uses `text("SELECT 1")` and has no import-time I/O.
- [x] Alembic configuration and an empty baseline revision are added after the
  SQLAlchemy connection layer was accepted.
- [x] Alembic baseline is applied to the development database after explicit
  confirmation.
- [x] Database integration tests provide a rollback/close fixture and skip
  clearly when PostgreSQL is unavailable.

## Quantitative-system criteria

- [x] Provider-neutral market data contracts record symbol, exchange,
  timeframe, timestamps, source, data version, and price adjustment state.
- [x] Market data contracts require UTC timestamps and reject availability
  times earlier than the completed bar timestamp.
- [ ] Provider adapters normalize vendor responses without leaking vendor types
  into `quant_core`.
- [x] Historical provider adapters emit normalized bars through a provider
  Protocol and preserve source/version metadata.
- [x] The ingestion boundary rejects out-of-range, unsorted, duplicated,
  mismatched, or mixed-version provider output.
- [x] Deterministic data quality reports distinguish blocking errors from empty
  result warnings without mutating provider output.
- [x] Provenance records and a persistence Protocol preserve source, version,
  request interval, price state, and ingestion time.
- [x] Multi-timeframe alignment uses availability time and never exposes a
  reference bar before it is available.
- [x] Alignment utilities reject unordered, availability-regressing, or
  mixed-instrument sequences without silently repairing them.
- [x] Research dataset queries are point-in-time and expose dataset/data
  version metadata.
- [x] Strategy interfaces consume point-in-time context and emit intent rather
  than broker orders or execution instructions.
- [x] Strategy definitions record stable names, implementation versions, and
  deterministic parameter values.
- [x] Strategy run identities include strategy, dataset, and data-version
  metadata with a deterministic fingerprint.
- [x] Indicator contexts expose only point-in-time bars and preserve
  dataset/data-version identity.
- [x] Indicator results record indicator name, implementation version,
  parameters, input end time, dataset ID, and data version.
- [x] Look-ahead tests prove that bars remain invisible before their
  availability time.
- [x] Market bars carry explicit availability timestamps.
- [x] Multi-timeframe alignment is based on availability time.

## P4 design baseline — implemented and finally accepted for pure-Python scope

- [x] TD-017 approved: event-driven clock and next-eligible-bar-open market
  execution semantics are specified.
- [x] TD-018 approved: pluggable commission and basis-point slippage semantics
  are specified.
- [x] TD-019 approved: OHLC intrabar uncertainty is never resolved by guessing;
  conservative/reject behavior is specified.
- [x] TD-020 approved: complete run fingerprint inputs and distinct result ID
  semantics are specified.
- [x] P4-01 implementation: immutable contracts/configuration and focused tests.
- [x] P4-02: event-driven backtest clock and event loop.
- [x] Availability events are ordered by UTC availability time with
  deterministic equal-time tie-breakers.
- [x] Strategy evaluations consume only bars available at the event time and
  return intent without creating orders or fills.
- [x] P4-03: order fills, commissions, and slippage.
- [x] Market fills use only a later eligible bar open and apply adverse
  Decimal slippage before explicit commission calculation.
- [x] Fill records preserve client-order identity, execution price, costs,
  currencies, and cost-model identities without maintaining an account ledger.
- [x] P4-04: account, positions, and portfolio ledger.
- [x] Long-only USD cash accounting rejects negative cash, short positions,
  oversells, and buys that exceed available cash.
- [x] Moving weighted-average cost basis includes buy commission and retains
  cumulative realized P&L after full close.
- [x] Fill processing is atomic, deterministic, auditable, and idempotent by
  fill ID with conflicts rejected.
- [x] Point-in-time valuation records price time and completeness; missing and
  future prices are handled explicitly without zero substitution.
- [x] P4-05: immutable backtest result envelope contains run identity,
  strategy identity, event/daily curves, metrics, trade/cost statistics,
  optional benchmark, diagnostics, limitations, and a result digest.
- [x] P4-05 daily performance uses explicit trading-day samples, Decimal
  formulas, explicit undefined/insufficient/incomplete statuses, drawdown
  peak/trough records, and no missing-value fill.
- [x] P4-05 trade and cost statistics derive from accepted ledger entries;
  commission and recorded slippage are not deducted twice.
- [x] P4-05 benchmark alignment rejects missing or future values and records
  benchmark assumptions and data version.
- [x] P4-05 extends run identity with sampling, annualization, risk-free,
  metric-rule, Decimal, and benchmark dimensions; result digest excludes the
  independent result ID.
- [x] P4-06-01: integration audit, gap register, implementation sequence,
  Golden Test design, end-to-end fixture design, and final P4 acceptance
  standard are documented.
- [x] P4-06-02: fixed-quantity signal mapping, long-only target resolver,
  deterministic order lifecycle fields, independent opening-event contract,
  and exchange-calendar Protocol are defined and tested.
- [x] P4-06-02 rejects unsupported short targets, missing/invalid quantities,
  conflicting pending directions, duplicate order IDs, invalid opening prices,
  adjusted opening prices, and open-time-unavailable events.
- [x] P4-06-03: deterministic pending-order queue, explicit opening-event
  scheduler, full-fill-or-reject execution bridge, lifecycle diagnostics,
  conflict cancellation, and exclusive end-of-backtest cancellation.
- [x] P4-06-03 verifies FIFO order identity, strict `eligible_after` and
  creation-time causality, source-bar/same-bar protection, session/DST/early
  close fixture behavior, single application of commission and slippage, and
  ledger-then-queue atomicity.
- [x] P4-06-04: snapshot-based point-in-time valuation, explicit raw price
  identity and availability checks, conservative staleness handling,
  incomplete valuation diagnostics, and event/session-close equity curves.
- [x] P4-06-04 records snapshot IDs, marks, cash, quantities, market values,
  P&L, completeness status, and curve idempotency/conflict behavior; valuation
  rules are included in the backtest fingerprint.
- [x] P4-06-05: pure-Python end-to-end runner connects availability events,
  strategy intent, target sizing, opening execution, ledger snapshots,
  point-in-time valuation, equity curves, and `BacktestResult` assembly using
  fixed in-memory integration data.
- [x] P4-06-06: Golden Test and end-to-end acceptance evidence with
  independent Decimal calculations, causality checks, ledger/cost equations,
  curve/analytics checks, failure distinctions, and deterministic repeat-run
  comparisons.
- [x] P4-06-07: cross-process repeat-run reproducibility, canonical result
  summary comparison, configuration variation matrix, Result ID isolation,
  and machine-readable verification evidence.
- [x] P4-06-08: final P4 module review, technical-decision consistency review,
  complete acceptance matrix, Golden Test and cross-process evidence archive,
  limitation classification, and phase-closure report.
- [x] Backtest runs record strategy, parameters, data versions, costs,
  execution policies, and engine version.

### P4 closure boundaries

- [x] Pure-Python Backtest Runner, ledger, valuation, curves, analytics and
  immutable result envelope are integrated and validated.
- [x] Golden Test, same-process determinism and cross-process reproducibility
  evidence are recorded in `docs/p4_final_acceptance_report.md`.
- [ ] PostgreSQL integration is not verified when the local PostgreSQL service
  is unavailable; skipped tests are not treated as passes.
- [ ] Complete multi-instrument cash competition, composite multi-timeframe
  strategy context, and quantity-aware partial-sell Runner signals remain
  deferred and are not part of the P4 closure claim.

## P5 planning baseline — P5-01-02 final technical decision freeze complete

- [x] P5 remains a simulated-only phase with no real broker, credentials,
  real-money path or implicit Live Trading fallback.
- [x] Provider Adapter, Bid/Ask-driven execution and one shared USD paper
  account are recorded as the three pre-approved P5 directions.
- [x] P5 architecture, dependency boundaries, market-data, execution,
  accounting/risk, persistence, recovery, API/frontend, development and
  acceptance designs are documented.
- [x] P5 independent decision registry uses TD-P5 identifiers and distinguishes
  `APPROVED`, `PROPOSED` and `DEFERRED`.
- [x] TD-P5-001 through TD-P5-012, TD-P5-014 through TD-P5-015, and TD-P5-018
  through TD-P5-033 are approved and frozen; TD-P5-013 remains `PROPOSED`.
- [x] TD-P5-019 freezes Unlimited Simulated Liquidity without consuming quote
  size, simulating depth or bypassing account/risk checks.
- [x] The first order scope is BUY/SELL Market, Full Fill or Reject, Pending
  Cancellation, Commission and Slippage; Limit, Partial Fill, Stop, Stop
  Limit, complex Time in Force and depth simulation are deferred.
- [x] TD-P5-030 freezes Single Account Writer plus PostgreSQL row-lock/version
  protection; TD-P5-031 freezes State-only Replay; TD-P5-032 freezes the
  Append-only Durable Ledger plus Verified Projections.
- [x] Quote freshness is 3 seconds, execution delay is 0 ms, slippage is 10
  bps adverse, commission defaults to 0 USD, FIFO uses accepted sequence then
  order ID, reservations occur at acceptance, and regular session execution is
  09:30–16:00 `America/New_York`.
- [ ] REST and WebSocket API Contract remains proposed and blocks API
  implementation until separately approved.
- [ ] P5-01-03 engineering skeleton exists and passes its own validation.
- [ ] P5-02 Fake Provider and normalized real-time market-event contracts exist.
- [ ] P5-03 quote-driven simulated orders and fills are implemented and tested.
- [ ] P5-04 shared-account competition, attribution and minimum risk controls
  are implemented and tested.
- [ ] P5-05 business persistence, Alembic migrations and PostgreSQL integration
  are implemented only after approval.
- [ ] P5-06 strategy runtime and recovery are implemented and tested.
- [ ] P5-07 REST, WebSocket and React paper workbench are implemented and
  visibly paper-only.
- [ ] P5-08 long-running, failure, restart, recovery, backup and P4 regression
  acceptance is complete.
