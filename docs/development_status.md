# QuantLab Development Status

## Current position

### P5-05-05-04-02 reference repositories

PARTIALLY_IMPLEMENTED / PARTIALLY_VERIFIED / PENDING_HUMAN_DECISION

793 passed and 90 skipped in default regression. Independent PostgreSQL 17 verified 34/34 and cleanup. Await owner review before 04-03. Live Trading remains disabled.
See [reference design](p5_reference_repositories_design.md) and
[verification evidence](p5_reference_repositories_verification_report.md).
Earlier status entries below retain their historical scope.

## Historical migration position

- Current phase: P5 — Paper Trading.
- Current task: P5-05-04-02-B Retry 3 PostgreSQL 17 actual verification
  completed for the approved migration Harness scope.
- Completed: P5-05-01 Persistence Design Review; P5-05-02 Technical Decision
  Review; P5-05-02 Final Decision Review Fixes; P5-05-02 Final Freeze;
  P5-05-03 static ORM scope.
- ORM Models: `STATIC_SCOPE_COMPLETE`.
- PostgreSQL Integration: `VERIFIED_FOR_RETRY_3_SCOPE`.
- Live Trading: `DISABLED`.
- Working branch: `codex/p5-01-paper-trading-architecture`.
- P4 design baseline: `docs/backtesting_contracts.md`, plus TD-021 through
  TD-064 in `docs/technical_decisions.md`.
- P4-01 through P4-05 implementation and validation: complete; see the
  records below.

## Completed work

- P1: Engineering and database infrastructure complete.
- P2: Market data providers, normalization, validation, provenance, and
  availability-time alignment complete.
- P3-01: Research dataset and strategy interface foundation complete.
- P3-02: Indicator contracts and look-ahead tests complete.
- P3-03: Strategy versioning and parameter records complete.

## P5-01-01 completed

- Reviewed the real repository structure and confirmed that `quant_core/risk`
  has no implementation, `frontend/src` is a placeholder, and backend/database
  code contains no paper-trading business models or migrations.
- Completed the P5 modular-monolith architecture, dependency directions,
  provider-neutral market-data design, real-time clock design, quote-driven
  execution boundary, shared-account/reservation design, minimum risk model,
  PostgreSQL logical schema and transaction plan, recovery plan, API/frontend
  plan, independent acceptance scenarios, and staged development plan.
- Added the independent P5 technical-decision registry. TD-P5-002,
  TD-P5-007 and TD-P5-008 are recorded as `APPROVED`; remaining details were
  resolved or explicitly retained as `PROPOSED`/`DEFERRED` by P5-01-02.
- No P4 business code, database table, Alembic migration, provider SDK,
  business API, frontend page, credential or live-trading path was added.

## P5-01-02 completed

- Preserved the approved TD-P5-002 Provider Adapter, TD-P5-007 Bid/Ask-driven
  Execution and TD-P5-008 Single USD Paper Account decisions.
- Approved TD-P5-019 Unlimited Simulated Liquidity: quote sizes are not
  consumed, one valid Quote ID may be reused by multiple independent fills,
  and the assumption does not bypass quote, account or risk checks.
- Frozen the first-version order scope to BUY/SELL Market, Full Fill or
  Reject, Pending Cancellation, Commission and Slippage. Limit, Partial Fill,
  Stop, Stop Limit, complex Time in Force and depth simulation remain deferred;
  `PARTIALLY_FILLED` is not reachable in the first executor.
- Approved TD-P5-030 Single Account Writer plus PostgreSQL row-lock/version
  protection, TD-P5-031 State-only Replay, and TD-P5-032 Append-only Durable
  Ledger plus Verified Projections.
- Added unlimited-liquidity acceptance scenarios for small quote sizes,
  repeated Quote IDs, insufficient cash, stale quotes, missing Bid/Ask and P4
  regression. The final parameter set is recorded in the final-freeze section
  below; only the API contract remains proposed.
- No Python code, P4 logic, database schema, Alembic migration, provider SDK,
  real broker, API, frontend or live-trading path was added.

## P5-01-02 validation record

- `git status --short`, branch, recent log and `git diff --check` were run
  before changes; the worktree was clean on `a155a9c`.
- Document consistency review confirmed unique TD-P5 identifiers, unchanged
  TD-001 through TD-064, and consistent Approved/Proposed/Deferred states.
- No Pytest, Ruff or Mypy run: this package changed documentation only.

## P5-01-02 final freeze completed

- Approved TD-P5-001 through TD-P5-012, TD-P5-014 through TD-P5-015, and
  TD-P5-018 through TD-P5-033. TD-P5-013 remains `PROPOSED`; TD-P5-016 and
  TD-P5-017 remain `DEFERRED`.
- Frozen 3-second quote freshness, 0 ms simulated delay, 10 bps adverse
  slippage, zero-USD commission, accepted-sequence FIFO, acceptance-time cash
  and position reservations, strategy virtual attribution, immediate internal
  accounting, regular-session execution, Kill Switch behavior,
  `RECONCILIATION_REQUIRED`, State-only Replay and Runtime Checkpoint fields.
- Added acceptance coverage for quote freshness, market execution, costs, FIFO,
  reservations, attribution, regular sessions, Kill Switch, recovery,
  checkpoints and P4 regression protection.
- No Python code, database schema, Alembic migration, provider SDK, API,
  frontend or live-trading path was added.

## P5-01-02 final freeze validation record

- Initial Git protection checks passed: branch
  `codex/p5-01-paper-trading-architecture`, clean worktree, HEAD `0a87fec`.
- `git diff --check` passed; changed paths were documentation only.
- TD-001 through TD-064 remain present; TD-P5-001 through TD-P5-033 are unique.
- Final decision counts: 30 `APPROVED`, 1 `PROPOSED`, 2 `DEFERRED`.
- No Pytest, Ruff or Mypy run: this package changed documentation only.

## P5-01-03 completed

- Added the pure-Python `quant_core.paper` package with immutable IDs,
  diagnostics, market-event/quote, order-intent, checkpoint and decision
  envelopes.
- Added structural Protocol ports for MarketDataProvider, PaperClock,
  AccountWriter, PaperExecutionPolicy, RiskCheck, StateRecovery and
  AuditLogger. No port performs provider, database, broker or web work.
- Added explicit paper error categories, UTC-aware timestamp validation,
  finite Decimal validation and recursive operational-log redaction.
- Added `tests/unit/test_paper_skeleton.py` for clean imports, dependency
  boundaries, protocol fakes, validation, error taxonomy and logging safety.
- Added `docs/p5_engineering_skeleton.md` and updated the P5 roadmap and
  acceptance records. P5-02 is the next package after human review.
- No Fake Provider, event stream, order queue, execution, reservation,
  account ledger, database model, migration, API, frontend or live path was
  added.

## P5-01-03 validation record

- Focused skeleton tests: 7 passed; the existing FastAPI/httpx deprecation
  warning remains non-fatal.
- Full Pytest: 133 passed, 2 PostgreSQL integration tests skipped because
  PostgreSQL was unavailable; the existing FastAPI/httpx deprecation warning
  remains non-fatal and unrelated.
- Full Ruff: passed (`All checks passed!`).
- Mypy: passed with no issues in 51 source files.
- `git diff --check`: passed. PostgreSQL integration is `NOT_VERIFIED`, not
  reported as a passing database result.

## P5-01-03 final review fixes

- Hardened `AuditLogRecord` construction and `log_audit_record` emission with
  recursive defensive redaction for passwords, authorization, API keys,
  `DATABASE_URL`, nested mappings and list values.
- Normalized and stored all five `PaperOrderIntent` identity fields in the
  frozen dataclass: order, client-order, command, account and strategy-run
  identities now trim whitespace and reject empty or non-string values.
- Added `MarketEvent.available_at >= received_at` while retaining the existing
  `available_at >= event_time` rule; no provider event-time/receipt-time order
  was assumed.
- Added focused tests for direct-record logging bypasses, identity
  normalization/rejection and all timestamp causality cases. No P4 code or
  trading behavior was changed.

## P5-01-03 final review validation

- Focused skeleton tests: 27 passed.
- Full Pytest: 153 passed, 2 PostgreSQL integration tests skipped because
  PostgreSQL was unavailable; PostgreSQL remains `NOT_VERIFIED`.
- Full Ruff: passed (`All checks passed!`).
- Mypy: passed with no issues in 51 source files.
- `git diff --check`: passed. The existing FastAPI/httpx deprecation warning
  remains non-fatal.

## P5-02 completed

- Reused the existing `MarketEvent` and `PaperQuote` contracts and added the
  immutable `PaperTrade` payload.
- Added `FakeMarketDataProvider` with deterministic fixed-input ordering,
  manual advancement, multi-instrument subscriptions, idempotent subscribe /
  unsubscribe, disconnect and reconnect behavior, and no network or sleep.
- Added `DeterministicPaperClock` and `MarketDataQualityGate` for explicit
  processing-time causality, freshness, identity idempotency/conflicts,
  sequence gaps, out-of-order rejection, crossed/missing quote diagnostics,
  provider disconnect blocking and recovery watermarks.
- Added `ExplicitExchangeCalendar` by implementing the existing P4 calendar
  Protocol; session qualification uses explicit sessions for holidays, DST,
  early closes and halts without weekday inference.
- Quality results distinguish event validity, strategy-context visibility and
  future execution qualification. No Order, Fill, reservation, account or API
  behavior was added.
- Added `tests/unit/test_paper_market_data.py` and updated the P5 market-data
  design, skeleton, acceptance, roadmap and development-plan records.

## P5-02 validation record

- Focused P5-02, P5-01-03 skeleton, P4 Golden, Runner, cross-process and
  canonical serialization tests: 57 passed, 1 warning.
- Full project Pytest: 166 passed, 2 skipped, 1 warning. The two skipped tests
  are the existing PostgreSQL integration tests because PostgreSQL was
  unavailable locally; no database test pass is claimed by this package.
- Ruff: passed (`All checks passed!`).
- Mypy: passed (`quant_core`, 54 source files).
- `git diff --check`: passed with only Git line-ending normalization warnings.
- Cross-process reproducibility script: passed; no failures, matching run
  fingerprints and result digests, and distinct result IDs.

## P5-02 final review fixes

- Duplicate event identities now retain the first `event_valid`,
  `context_eligible` and `execution_eligible` result. Repeated invalid, crossed,
  missing-side, quality-invalid and gap events cannot be promoted or clear a
  gap, and duplicate processing cannot update the latest quote.
- Provider state is stream-local: `DISCONNECTED` transitions through
  `RECOVERY_REQUIRED` and `RECOVERING`; only an explicitly validated recovery
  watermark can establish `ACTIVE`. A disconnect during recovery requires a
  new recovery cycle, and one source/instrument cannot release another.
- The first valid event establishes its actual source-sequence baseline. An
  explicit initial watermark is supported; high starting sequence values are
  accepted, sequence rollback is rejected, and invalid recovery operations are
  atomic.
- Added focused tests for duplicate quality preservation, stream-local
  recovery, repeated recovery commands, recovery interruption, high sequence
  baselines and gap invariants.

### P5-02 final review validation

- Full project Pytest: 178 passed, 2 skipped, 1 warning. The skipped tests are
  the existing PostgreSQL integration tests because PostgreSQL was unavailable
  locally.
- Focused P5/P4 regression set (skeleton, market data, Golden, Runner,
  cross-process reproducibility and canonical serialization): 69 passed, 1
  warning.
- Ruff: passed. Mypy: passed for 54 `quant_core` source files.
- `git diff --check`: passed; Git emitted only expected LF/CRLF normalization
  warnings.
- No P4 files or P4 behavior were modified.

## P5-01-01 validation record

- Initial protection checks: clean P4 worktree, HEAD `939bbf9`, correct P4
  branch and no local changes before creating the P5 architecture branch.
- Document-only validation: acceptance matrix and document references reviewed;
  Mermaid architecture/ER/sequence diagrams are included.
- `git diff --check`, final status and diff review are required after document
  updates. Pytest, Ruff and Mypy were not rerun because this package changes
  documentation only and no Python code.

## P3-03 validation record

- 48 Pytest tests passed.
- Ruff passed.
- Mypy passed for 31 source files.
- Pytest emitted one existing FastAPI/httpx deprecation warning.

## P4 approved design decisions

- TD-017: Event-driven clock; consume only available bars; signal-generated
  OHLC market orders use the next eligible bar open, never the signal bar.
- TD-018: Pluggable commission and basis-point slippage models; Decimal money
  arithmetic; adverse buy/sell slippage.
- TD-019: Do not infer intrabar price paths from OHLC; ambiguous execution must
  be conservatively handled, explicitly diagnosed, or rejected.
- TD-020: Deterministic run fingerprint covers strategy, data, cost models,
  execution policies, run configuration, and engine version; distinguish it
  from a unique execution result ID.

The full normative specification and Codex work instructions are in
`docs/backtesting_contracts.md`.

## P4-01 completed

- Added immutable event/decision/execution contracts with UTC validation and
  next-eligible-bar-open enforcement that rejects same-bar fills.
- Added pluggable `CommissionModel` and `SlippageModel` protocols plus
  explicit per-share commission and basis-point slippage reference models.
- Added named/versioned intrabar ambiguity policy and diagnostic types without
  inventing an OHLC price path.
- Added complete `BacktestConfig` and `BacktestRunIdentity` canonical JSON and
  SHA-256 fingerprint coverage for all TD-020 inputs.
- Added independent UUID-backed `BacktestResultId` values for repeated runs.
- Added focused unit tests; no engine, ledger, metrics, persistence, broker,
  API, frontend, or live-order path was added.
- Validation: 58 Pytest tests passed, Ruff passed, Mypy passed for 35 source
  files, and `git diff --check` passed. Pytest emitted one existing
  FastAPI/httpx deprecation warning.

## P4-02 completed

- Added `AvailabilityEventClock`, ordered by bar availability with deterministic
  timestamp/exchange/symbol/timeframe tie-breakers.
- Added half-open UTC event filtering and duplicate availability-event checks.
- Added `BacktestEventLoop` and immutable `StrategyEvaluation` records; each
  strategy evaluation receives a point-in-time context at the event time.
- The loop emits strategy intent only; it does not submit orders, fill trades,
  apply costs, maintain a ledger, or calculate metrics.
- Added `docs/event_driven_clock.md` and future-data visibility tests.
- Validation: 61 Pytest tests passed, Ruff passed, Mypy passed for 37 source
  files, and `git diff --check` passed. Pytest emitted one existing
  FastAPI/httpx deprecation warning.

## P4-03 completed

- Added immutable `MarketOrder` records with client-order identity, signal
  scope, instrument/timeframe matching, and positive Decimal quantities.
- Added `fill_market_order` for the approved later-bar-open market fill path.
- Applied pluggable adverse slippage before calculating named commission costs.
- Added immutable `MarketOrderFill` records with execution price, gross
  notional, commission currency, slippage notional, and model identities.
- No account balance, position, broker, persistence, or live-order behavior was
  added.
- Validation: 64 Pytest tests passed, Ruff passed, Mypy passed for 38 source
  files, and `git diff --check` passed. Pytest emitted one existing
  FastAPI/httpx deprecation warning.

## P4-04 completed

- Added the immutable `LedgerPolicy` and included account, cost-basis, cash,
  and valuation semantics in `BacktestConfig` identity serialization.
- Added `PortfolioLedger` for immediate, atomic Long-only USD cash accounting.
- Added moving weighted-average positions, buy/sell constraints, cumulative
  realized P&L, and explicit full-close residual reset.
- Added fill-ID idempotency/conflict detection and monotonic deterministic
  event ordering with audit snapshots and applied fills.
- Added point-in-time raw-price valuation with complete/incomplete status;
  missing prices are never converted to zero and future prices are rejected.
- Added `docs/portfolio_accounting.md` and the independent 50,000 USD
  acceptance calculation.
- Validation: 73 Pytest tests passed, 2 PostgreSQL integration tests skipped
  because PostgreSQL was unavailable, Ruff passed, Mypy passed for 39 source
  files, and `git diff --check` passed. Pytest emitted one existing
  FastAPI/httpx deprecation warning.

## P4-05 completed

- Added explicit immutable event and trading-day equity point contracts with
  Decimal performance configuration and metric statuses.
- Added total return, annualized return, sample volatility, maximum drawdown,
  Sharpe, Sortino, Calmar, and daily-return calculations without filling
  missing samples or fabricating undefined denominators.
- Added optional aligned benchmark contracts with data version, price type,
  effective interval, dividend/cost assumptions, and future-value rejection.
- Added auditable ledger entries plus fill-based trade statistics and
  commission/slippage cost statistics; costs are not deducted twice.
- Extended the backtest fingerprint with P4-05 sampling and benchmark rules;
  added an immutable `BacktestResult` and result-ID-independent SHA-256
  output digest.
- Added `docs/backtest_performance.md`, TD-028 through TD-036, acceptance
  criteria, and focused P4-05 tests.
- Validation: 81 Pytest tests passed, 2 PostgreSQL integration tests skipped
  because PostgreSQL was unavailable, Ruff passed, Mypy passed for 43 source
  files, and `git diff --check` passed. Pytest emitted one existing
  FastAPI/httpx deprecation warning.

## P4-06-02 completed

- Added fixed per-instrument Decimal sizing and deterministic target-position
  resolution with signed pending quantities.
- Added unified signal mapping statuses and rejection diagnostics; short
  targets are rejected without producing orders.
- Extended the existing P4-03 `MarketOrder` with compatible order ID,
  source-signal, lifecycle-time, and status fields while retaining the legacy
  bar-bound fill path.
- Added `OpeningEvent` to separate open-time raw price availability from the
  completed OHLCV `MarketBar`.
- Added the `ExchangeCalendar` Protocol and validated
  `America/New_York`-aware session type; no real calendar provider was added.
- Included fixed sizing in `BacktestConfig` run fingerprint.
- Added 9 focused tests; full validation is recorded below.
- No queue, scheduler, full runner, database, API, broker, paper-trading, or
  live-trading path was added.

## P4-06-02 validation record

- Focused tests: 9 passed.
- Full Pytest: 90 passed, 2 PostgreSQL integration tests skipped because
  PostgreSQL was unavailable.
- Ruff passed.
- Mypy passed for 48 source files.
- Pytest emitted one existing FastAPI/httpx deprecation warning.

## P4-06-03 completed

- Added the immutable-state `PendingOrderQueue` with explicit CREATED,
  PENDING, FILLED, REJECTED, and CANCELLED lifecycle history, duplicate
  idempotency, ID conflict detection, FIFO ordering, conflict cancellation,
  and exclusive end-of-backtest cancellation.
- Added `OpeningEventScheduler` with deterministic event identity/order,
  explicit calendar/session validation, strict availability and creation-time
  causality, timeframe/instrument matching, source-bar identity protection,
  and diagnostic reasons for skipped or invalid execution opportunities.
- Added `OpeningEventExecutionBridge` that creates deterministic opening-event
  fills, applies existing slippage and commission models once, applies the
  fill to `PortfolioLedger`, and marks the order filled only after ledger
  success. Fill and ledger failures reject without partial state changes.
- Added `docs/backtest_order_scheduler.md`, TD-044 through TD-051, and focused
  unit coverage for lifecycle, FIFO, causality, sessions, costs, ledger
  rejection, duplicate replay, and end cancellation.
- No complete runner, database change, broker, API, frontend, paper-trading,
  or live-trading path was added.

## P4-06-03 validation record

- Focused queue/scheduler tests: 10 passed.
- Full Pytest: 100 passed, 2 PostgreSQL integration tests skipped because
  PostgreSQL was unavailable.
- Ruff passed.
- Mypy passed for 51 source files.
- `git diff --check` passed.
- Pytest retains the existing FastAPI/httpx deprecation warning; this is not a
  QuantLab test failure.

## P4-06-04 completed

- Added `ValuationConfig` with explicit valuation policy version, raw price
  type, conservative staleness window, daily sampling policy, and session
  boundary policy; included it in `BacktestConfig` run identity.
- Added deterministic `PortfolioSnapshot.snapshot_id` and enriched
  `ValuationPrice` with price type and data identity while preserving the
  existing positional constructor compatibility.
- Added `PointInTimeValuator` and immutable `ValuationAudit`/`ValuationMark`
  records. Future prices are rejected; missing, stale, or disallowed marks
  produce `INCOMPLETE` diagnostics without zero substitution or ledger writes.
- Added `EquityCurveRecorder` for event-time and explicit
  `America/New_York` session-close daily points, including DST and early-close
  boundaries, idempotent duplicate recording, and identity conflict checks.
- Added `docs/backtest_valuation.md`, TD-052 through TD-058, and focused
  valuation/equity-curve tests. No runner, persistence, API, broker, or live
  trading path was added.

## P4-06-04 validation record

- Focused valuation tests: 9 passed.
- Full Pytest: 109 passed, 2 PostgreSQL integration tests skipped because
  PostgreSQL was unavailable.
- Ruff passed.
- Mypy passed for 53 source files.
- `git diff --check` passed.
- Existing FastAPI/httpx deprecation warning remains non-fatal.

## P4-06-05 completed

- Added `BacktestRunnerInput` and `BacktestRunner` as a pure-Python
  coordinator over the existing clock, strategy loop, target resolver, order
  queue, opening scheduler, execution bridge, ledger, valuation recorder,
  analytics, and result assembly.
- Enforced explicit opening-before-data-before-session-close ordering, fresh
  strategy instances, point-in-time strategy contexts, exclusive end-of-run
  cancellation, and no forced liquidation.
- Added `tests/integration/test_backtest_runner.py` with fixed in-memory
  scenarios for buy/flat, same-timestamp causality, short and cash rejection,
  incomplete valuation, GTC overnight execution, result creation, and repeat
  digest behavior.
- Added `docs/backtest_runner.md`. No database, API, frontend, broker, paper,
  or live-trading path was added.

## P4-06-05 validation record

- Focused runner tests: 10 passed after correcting assertions to the existing
  fill-based trade and cost-statistics contracts.
- Full Pytest: 119 passed, 2 PostgreSQL integration tests skipped because
  PostgreSQL was unavailable.
- Ruff passed.
- Mypy passed for 54 source files.
- `git diff --check` passed.
- Pytest retains the existing FastAPI/httpx deprecation warning; it is
  non-fatal and unrelated to the runner.

## P4-06-06 completed

- Added `tests/integration/test_backtest_golden.py` with independent hand
  calculations for the full Runner buy/flat case, the approved P4-04 partial
  ledger case, deterministic repeat runs, and a failed out-of-scope input.
- Added `docs/p4_golden_test_report.md` with actual expected-vs-observed
  values, time-causality evidence, ledger/cost equations, equity curves,
  analytics statuses, failure distinctions, and deferred scope.
- No production trading semantics, database schema, API, broker, paper, or
  live-trading behavior was added.
- Full Pytest: 123 passed, 2 PostgreSQL integration tests skipped because
  PostgreSQL was unavailable.
- Ruff passed.
- Mypy passed for 54 source files.
- `git diff --check` passed.
- Existing FastAPI/httpx deprecation warning remains non-fatal.

## P4-06-07 completed

- Added `quant_core/backtesting/reproducibility.py` with canonical value/JSON
  normalization and a complete result-summary adapter. It compares orders,
  lifecycle history, fills, ledger entries, portfolio snapshots, valuation
  audits, curves, metrics, costs, diagnostics, and limitations without using
  Result ID as deterministic content.
- Extended immutable `BacktestRun` with accepted `ledger_entries` so audit
  comparison does not require widening `BacktestResult`.
- Added `scripts/verify_backtest_reproducibility.py`, which starts two fresh
  Python child processes and executes the strategy/configuration variation
  matrix without PostgreSQL or external data.
- Added canonical serialization unit tests and a non-skippable subprocess
  integration test. No database, API, broker, paper, or live-trading path was
  added.
- TD-059 through TD-064 and `docs/reproducibility.md` document the approved
  identity roles, serialization boundary, variation matrix, completeness
  projection, and machine-readable report.

## P4-06-07 validation record

- Direct reproducibility script: passed; both child processes matched all
  compared fields and produced distinct Result IDs.
- Focused canonical/subprocess tests: 3 passed.
- Full Pytest: 126 passed, 2 PostgreSQL integration tests skipped because
  PostgreSQL was unavailable.
- Ruff passed.
- Mypy passed for 55 source files.
- `git diff --check` passed.
- Existing FastAPI/httpx deprecation warning remains non-fatal.

## P4-06-08 completed

- Reviewed the complete P4 data, research, strategy, execution, accounting,
  valuation, analytics, result-identity and reproducibility chain against the
  implementation and tests.
- Added `docs/p4_final_acceptance_report.md` with a machine-readable and
  human-readable acceptance matrix, TD-001 through TD-064 review, Golden Test
  evidence, reproducibility evidence, limitations, and P5 prerequisites.
- P4 is closed for the approved pure-Python scope. PostgreSQL integration,
  complete multi-instrument cash contention in the Runner, composite
  multi-timeframe strategy context, and quantity-aware partial-sell Runner
  signals remain explicitly outside the verified scope.
- No database schema, API, frontend, broker, paper-trading, or live-trading
  behavior was added.

## P4-06-08 validation record

- Full Pytest: 126 passed, 2 PostgreSQL integration tests skipped because
  PostgreSQL was unavailable; one existing FastAPI/httpx deprecation warning
  remained non-fatal.
- Ruff passed.
- Mypy passed with no issues in 55 source files.
- Cross-process reproducibility script passed; all compared result fields
  matched, Result IDs were distinct, and all seven configured identity
  variations changed the Run Fingerprint.
- `git diff --check` passed before final documentation changes.
- Final acceptance report: `docs/p4_final_acceptance_report.md`.

## P5-03-01 completed

- Extended `quant_core.paper.orders` with immutable `PaperOrderIntent`,
  `PaperOrder`, `PaperOrderStatus`, `PaperOrderStatusEvent` and
  `CancelPaperOrderCommand` contracts.
- Added Market-only BUY/SELL validation, positive finite Decimal quantities,
  UTC timestamp and acceptance-sequence invariants, immutable status history,
  explicit reconciliation-required semantics and status transition validation.
- Added order/client/command/status-event identity comparison helpers. They
  detect duplicate content and identity conflicts without implementing storage,
  locking or account-level idempotency.
- `PARTIALLY_FILLED` is not present; no Order Manager, queue, execution, Fill,
  reservation, ledger, database, API or live-trading path was added.
- Added `tests/unit/test_paper_order_contracts.py` with 47 passing contract
  cases, including parameterized Decimal and identity validation.

## P5-03-01 validation record

- P5-03-01 focused tests: 47 passed, 1 warning.
- P5 skeleton tests: 27 passed, 1 warning.
- P5-02 market-data tests: 25 passed, 1 warning.
- Full project Pytest: 225 passed, 2 skipped, 1 warning. The skipped tests are
  the existing PostgreSQL integration tests because PostgreSQL was unavailable
  locally.
- Focused P5/P4 regression set, including Golden, Runner, cross-process and
  canonical serialization tests: 116 passed, 1 warning.
- Ruff: passed. Mypy: passed with no issues in 70 source files.
- `git diff --check`: passed with only expected LF/CRLF normalization warnings.
- Cross-process reproducibility script: passed with no failures.

## P5-03-01 final review fix

- Corrected `RECONCILIATION_REQUIRED` metadata semantics. An uncertainty before
  acceptance may have no `accepted_at` or `accepted_sequence`; an uncertainty
  after acceptance must retain both real values.
- Preserved the non-success/non-rejection meaning and prohibited automatic
  transitions from reconciliation back to `PENDING` or `FILLED`.
- Added tests for both reconciliation boundaries, paired metadata validation,
  and status-event transition constraints.
- Final review validation: full Pytest 225 passed, 2 PostgreSQL tests skipped
  as `NOT_VERIFIED`; focused P5/P4 regression 116 passed; Ruff, Mypy and
  `git diff --check` passed.

## Next task after P5-03-01

`P5-03-02 — Order Manager and account-writer submission boundary` was the next
task after human review of the P5-03-01 contracts. The task is now recorded as
complete below. Do not implement the REST or WebSocket API until TD-P5-013 is
separately approved.

## Recovery instructions

From the repository root:

```powershell
git status
git switch codex/p5-01-paper-trading-architecture
docker compose ps
git log -5 --oneline
```

Preserve local changes. Do not delete the PostgreSQL Volume, reset the branch,
or alter database state. Read `AGENTS.md`, `docs/backtesting_contracts.md`,
and `docs/backtest_performance.md` before implementation.
The P4-06-01 audit and recovery plan is in
`docs/p4_end_to_end_validation_plan.md`.
The P4-06-02 contract specification is in
`docs/backtest_execution_contracts.md`.
The P4-06-03 scheduler specification is in
`docs/backtest_order_scheduler.md`, and the P4-06-04 valuation specification
is in `docs/backtest_valuation.md`.

## Known limitations

- P4 final acceptance report is complete and awaits human review.
- PostgreSQL integration remains unverified in the current environment.
- The runner consumes caller-supplied opening events and valuation prices.
- No business schema has been added; future schema changes must use Alembic.
- The frontend is still a placeholder.
- Live trading is not implemented and must remain disabled.
- Pytest emits one existing FastAPI/httpx deprecation warning.

## P5 recovery position before P5-03-02

Resume at `P5-03-02 — Order Manager and account-writer submission boundary` on
`codex/p5-01-paper-trading-architecture`. Read
`docs/p5_market_data_design.md` and `docs/p5_technical_decisions.md`; preserve
the frozen P5 rules and keep API work blocked by TD-P5-013.

## P5-03-02 completed

- Added pure-Python `PaperOrderManager` and `InMemoryAccountWriter` without
  database, network, broker, fill, reservation or ledger behavior.
- Added account-local serialized submission, risk-decision injection,
  account-assigned accepted-sequence FIFO, immutable order snapshots and
  append-only status history.
- Added idempotency and conflict detection for command, order and client-order
  identities. Added pending cancellation with no execution-side effects.
- Added explicit before-acceptance and after-acceptance unknown commit
  outcomes. The latter retains acceptance metadata; neither path is treated as
  success or ordinary rejection, auto-resumed or blindly resubmitted.
- Added 13 focused async tests covering normal submission, rejection,
  reconciliation, idempotency, concurrency, cancellation and state
  consistency.
- Documentation updated in the P5 execution, accounting/risk, recovery,
  acceptance and development-plan records.

## P5-03-02 validation record

- Focused submission-boundary tests: 13 passed, 1 existing FastAPI/httpx
  deprecation warning.
- Full Pytest: 238 passed, 2 PostgreSQL integration tests skipped because
  PostgreSQL was unavailable locally; the existing FastAPI/httpx warning
  remained non-fatal.
- Focused P5/P4 regression set: 129 passed, 1 warning.
- Ruff passed. Mypy passed with no issues in 72 source files.
- Cross-process reproducibility script passed with no failures.
- `git diff --check` passed; only expected Windows LF/CRLF normalization
  warnings were emitted by Git.
- PostgreSQL integration status remains unchanged: the local environment does
  not provide PostgreSQL, so the existing integration tests remain
  `NOT_VERIFIED`/skipped rather than reported as passed.

## Next task

`P5-03 — Quote-driven Paper Trading Engine`, after human review of the
P5-03-02 boundary. This next package must add quote validation, Bid/Ask market
execution and cost models only after preserving the current order identity,
status and reconciliation contracts. P5-05 remains the first package allowed
to add durable business persistence, and TD-P5-013 still blocks API work.

## P5-03-02 final review fixes

- Hardened duplicate-result mapping so `CANCELLED`, `FILLED`, `EXPIRED` and
  `REJECTED` orders return explicit terminal non-success outcomes rather than
  being reported as active accepted orders.
- Preserved original command replay semantics while making new command IDs
  that repeat a terminal order identity fail closed without changing status
  history or allocating another accepted sequence.
- Moved injected risk evaluation behind the Account Writer's command and order
  identity checks inside the single-account lock. Identical concurrent
  commands now execute risk evaluation once; conflicting command content is
  detected before a second risk evaluation.
- Added focused tests for cancelled-order replay, terminal duplicate
  submission, risk-check idempotency, conflict ordering and concurrent replay.

## P5-03-02 final review validation

- Full Pytest: 240 passed, 2 PostgreSQL integration tests skipped because
  PostgreSQL was unavailable locally; the existing FastAPI/httpx warning
  remained non-fatal.
- P5/P4 regression set: 131 passed, 1 warning.
- Ruff passed. Mypy passed with no issues in 72 source files.
- Cross-process backtest reproducibility passed with no failures.
- `git diff --check` passed with only expected Windows LF/CRLF normalization
  warnings from Git.

## P5-03-03 completed

- Added deterministic `QuoteExecutionPolicy`/`QuoteEligibilityPolicy` with
  instrument, Bid/Ask, data-quality, point-in-time, freshness and ACTIVE-state
  validation.
- Added newest-valid-quote selection using event time, availability time and
  Quote ID without consuming displayed liquidity.
- Added immutable candidate decisions with versioned cost identities,
  `ZeroCommissionModel`, and Decimal 10 bps adverse slippage.
- Preserved quality-gate diagnostics for invalid duplicate events and rejected
  invalid commission/slippage model outputs.
- No Fill, reservation, ledger, database, API, provider or live-trading path
  was added.

## P5-03-03 validation position (before P5-03-04)

P5-03-03 was complete pending human review. P5-03-04 was then authorized.
The next implementation must be separately authorized and must integrate this
decision boundary without bypassing P5-03-02 identity/reconciliation rules.

Validation: P5 execution tests `16 passed`; full Pytest `256 passed, 2
PostgreSQL integration tests skipped as NOT_VERIFIED`; P5/P4 regression set
`147 passed`; Ruff passed; Mypy passed with no issues in 72 source files; and
the cross-process reproducibility script passed with no failures. The existing
FastAPI/httpx deprecation warning remains non-fatal.

## P5-05-05-02-A Final Review Fixes

R32–R38 are complete for the approved offline scope. The UoW now has terminal
begin-attempt semantics, BaseException-safe commit UNKNOWN handling,
queryable primary/cleanup diagnostics, explicit SQLSTATE error classification,
22-table Protocol coverage, exclusive TransactionBackend ownership and
non-mutating immutable identity rules.

- P5-05-05-02-A: COMPLETED_FOR_OFFLINE_REVIEW_SCOPE
- Repository Contracts: IMPLEMENTED_FOR_APPROVED_SCOPE
- UoW Lifecycle: VERIFIED_BY_OFFLINE_TESTS
- SQLAlchemy Repository: NOT_STARTED
- Decimal Validator: NOT_IMPLEMENTED
- Canonical Serializer: NOT_IMPLEMENTED
- PostgreSQL Repository Integration: NOT_VERIFIED
- Durable Ledger: NOT_IMPLEMENTED
- Durable Account Transaction: NOT_VERIFIED
- Live Trading: DISABLED

The final review document is docs/p5_repository_uow_final_review.md. No
database, Docker, ORM, migration, P4 or Paper Runtime path was modified.

Final review validation: 40 focused persistence tests passed; full Pytest
reported 488 passed and 54 PostgreSQL tests skipped as NOT_VERIFIED; Ruff and
Mypy passed; P4 cross-process reproducibility passed; Alembic Head remained
0011_numeric_finite_checks; migration hashes 0001–0011 remained unchanged.

## P5-03-04 completed

- Added immutable `PaperFillCandidate` and `PaperFill` contracts containing
  complete order/account/strategy, price, cost, quote, timestamp, model and
  policy identity data.
- Added explicit `ExecutionDecision` conversion with no repeated slippage or
  commission calculation, full-fill quantity matching, UTC causality and
  three-second freshness checks.
- Added deterministic complete-context SHA-256 Fill IDs and a process-local
  `InMemoryFillRegistry` for duplicate and conflict detection.
- Different orders may reuse one Quote ID; one order cannot register two
  different successful fills. No order status, account, reservation or ledger
  mutation was added.

## P5-03-04 validation position

P5-03-04 is complete pending human review. P5-03-05 has not been started.
The next implementation requires separate authorization and must preserve the
candidate/fact and registry boundaries documented above.

## P5-03-05-01 completed — execution integration design review

- Audited the actual P5-03-01 through P5-03-04 components, including the
  Paper Order Manager, in-memory Account Writer, Fake Provider, Quality Gate,
  Paper Clock, Quote Execution Policy, PaperFill contracts and Fill Registry.
- Added `docs/p5_execution_integration_design.md` with the dependency graph,
  execution sequence, responsibility matrix, state machine, candidate/fact
  boundary, atomic transaction target, idempotency/concurrency rules,
  failure/recovery behavior, acceptance scenarios and P5-03-05 split.
- Confirmed the current code has no safe durable path to `FILLED`: the current
  writer has no cash/position reservation or ledger authority, and the Fill
  Registry is process-local test infrastructure only.
- Kept P5-03 focused on quote-driven decisions and execution orchestration;
  P5-04 owns shared-account reservations, attribution, minimum risk and Kill
  Switch; P5-05 owns PostgreSQL, Alembic, durable atomic commit and recovery.
- No Python, P4, database, `.env`, Docker Volume, provider, API or live
  trading code was changed.

## P5-03-05-01 validation position (historical)

The documentation-only design gate is complete pending human review.
`P5-03-05-02 — Pure-Python execution coordinator boundary` is the next task,
but it must not start automatically. The next implementation must use an
explicit account-execution port, must never report a process-local candidate or
Fill Registry entry as durable settlement, and must preserve the approved
quote, FIFO, cost, session, reconciliation and no-partial-fill rules.

## P5-03-05-02 completed — pure execution coordinator

- Added `quant_core/paper/execution_coordinator.py` with
  `PaperExecutionCoordinator`, `QuoteSnapshot`, `QuoteSnapshotSource`,
  `PendingOrderSource`, `AccountExecutionPort`, explicit port result statuses
  and coordinator result statuses.
- Connected accepted FIFO `PENDING` orders to existing quality assessments,
  `QuoteExecutionPolicy`, `PaperFillCandidate`, immutable `PaperFill` and the
  process-local Fill Registry.
- Added fail-closed handling for terminal/reconciliation orders, invalid or
  unavailable quotes, provider recovery states, sequence gaps, account-port
  exceptions, unknown outcomes and returned identity mismatches.
- Repeated execution does not repeat quote selection, cost calculation or
  account-port submission. The coordinator never changes order status,
  appends status history, modifies cash/positions or claims durable settlement.
- Added 19 coordinator tests, including BUY/SELL pricing, quote failures,
  duplicate execution, Fill conflicts, concurrent calls, terminal state,
  recovery/unknown result handling and FIFO processing.
- No P5-04 reservations/accounting or P5-05 database/Alembic behavior was
  added. P4 code and semantics remain unchanged.

## P5-03-05-02 validation position

P5-03-05-02 is complete pending human review. The next task is
`P5-03-05-03 — Shared-account execution boundary`; it must not start
automatically. The current `ACCOUNT_PORT_ACCEPTED` result is only an injected
port classification and is never an order `FILLED` state.

## P5-03-05-02 validation record

- Coordinator-focused tests: 19 passed.
- Full Pytest: 288 passed; 2 PostgreSQL integration tests skipped because
  PostgreSQL was unavailable locally and remain `NOT_VERIFIED`.
- Ruff: passed.
- Mypy: passed with no issues in 74 source files.
- Cross-process P4 reproducibility script: passed with no failures; compared
  result fields matched and configured identity variations changed identity.
- The existing FastAPI/httpx deprecation warning remains non-fatal.

## P5-03-05-02 final review fixes completed

Fixed the six review areas without changing P4 or adding account/database
behavior:

- quote snapshots are selected as of `accepted_at` and revalidated at actual
  execution time for freshness and explicit-session eligibility;
- the first formal rejection is retained and repeated without quote reads,
  policy recalculation or account submission;
- account attempts are recorded before awaiting the port, including unknown
  and cancellation outcomes; cancellation is re-raised and no retry is made;
- shared process-local attempt evidence is distinct from Fill Registry state;
  Registry-only presence is reconciliation-required, not success;
- accepted-sequence FIFO is enforced internally and later orders are blocked
  without consuming an attempt when an earlier order is unattempted or
  unresolved;
- QuoteSnapshot assessment identity is checked and USD commission currency is
  required for the USD paper account.

Added 10 coordinator regression tests covering acceptance-time causality,
execution-time staleness, first rejection idempotency, invalid-call
non-consumption, cancellation, shared attempt evidence, Registry-only
reconciliation, FIFO blocking, explicit calendar requirement and non-USD
commission rejection. P4 code and semantics, database models, `.env`, Docker
Volume and live-trading paths were not changed.

Validation for this review fix: coordinator tests `29 passed`; full Pytest
result and static checks are recorded after the final verification run. The
two PostgreSQL integration tests remain environment-dependent and must be
reported as `NOT_VERIFIED` when PostgreSQL is unavailable.

## P5-03-05-02 final review fixes 2 completed

- R7: shared `ExecutionAttemptStore.begin()` Fill ID conflicts now return an
  explicit `IDENTITY_CONFLICT` result, preserve the original attempt and Fill
  identity, and never call `record()` or resubmit the account port.
- R8: `_fifo_blocker()` now treats unresolved `IDENTITY_CONFLICT` results like
  reconciliation blockers, retaining the prior diagnostic and preventing
  later pending orders from reaching execution.
- Added three regression tests for cross-coordinator Fill collision, account
  identity conflict FIFO blocking and returned-result identity mismatch FIFO
  blocking.
- No automatic conflict-release or reconciliation API was introduced; the
  conflict remains fail-closed until a future approved operation revalidates
  current state.
- Validation: coordinator tests `32 passed`; full Pytest `301 passed, 2
  PostgreSQL integration tests skipped as NOT_VERIFIED`; Ruff passed; Mypy
  passed with no issues in 74 source files; cross-process reproducibility
  passed; `git diff --check` passed.

## P5-03-05-03 shared account and minimum risk

Implemented the pure-Python shared USD paper-account boundary:

- added immutable account, position, reservation and strategy-attribution
  projections with Decimal validation;
- added serialized cash and position reservations, FIFO accepted-order
  integration, duplicate identity handling and cross-strategy SELL protection;
- added explicit minimum-risk checks with complete deterministic audit
  metadata and fail-closed behavior;
- added account-level Kill Switch activation, pending-order cancellation,
  reservation release and manual state recheck recovery;
- added prepare-then-commit in-memory Fill projection updates and duplicate
  Fill protection without marking an order `FILLED`;
- retained the existing PaperExecutionCoordinator and AccountExecutionPort
  boundary; no P4 code, database model, migration, `.env`, provider, broker or
  live-trading path was changed.

This package is process-local. PostgreSQL row locks/version checks, the
append-only durable ledger, restart recovery, unknown database commit handling
and the durable `PENDING -> FILLED` transition remain P5-05 gates.

Validation for this package: full Pytest `321 passed, 2 PostgreSQL integration
tests skipped as NOT_VERIFIED because PostgreSQL was unavailable`; Ruff passed;
Mypy passed with no issues in 77 source files; the cross-process P4
reproducibility script passed with no failures; `git diff --check` passed. The
existing FastAPI/httpx deprecation warning remains non-fatal.

## P5-03-05-03 final review fixes R1/R2

Fixed acceptance-unknown reservation loss: accepted-but-uncertain BUY orders
retain cash reservations, and SELL orders retain both account position and
strategy attribution reservations. These reservations continue to reduce
availability, prevent competing orders from consuming the resources, and are
not released automatically. The original immutable command/order acceptance
metadata is returned for duplicate submissions, while the order remains
`RECONCILIATION_REQUIRED` and non-executable.

Hardened risk identity validation: `SharedPaperAccountWriter` now requires an
approved RiskDecision to match the current account, strategy run and order;
`MinimumRiskChecker` rejects mismatched EvaluationContext identities and emits
an intent-bound decision. No order acceptance, Reservation or Fill is created
on identity conflict.

R1/R2 validation: shared-account tests `30 passed`; full Pytest `330 passed, 2
PostgreSQL integration tests skipped as NOT_VERIFIED`; Ruff passed; Mypy passed
with no issues in 77 source files; cross-process P4 reproducibility passed with
no failures; `git diff --check` passed.

## P5-05-01 PostgreSQL persistence design review

Reviewed the actual in-memory Paper implementations and aligned the P5 status
records with the dependency boundary:

- P5-03-05-03 and P5-04 pure-Python account/risk capabilities are complete;
  the shared writer remains process-local and non-durable.
- P5-03 quote/order/coordinator behavior is implemented at the pure-Python
  boundary, but durable Fill settlement and `FILLED` remain P5-05 work.
- Added `docs/p5_persistence_implementation_plan.md` and the companion schema /
  transaction plans covering all 22 candidate entities, constraints, indexes,
  retention, precision proposal, ledger,
  locking, transaction sequences, unknown-commit recovery and Alembic order.
- Recorded P5-03/P5-04 implementation gaps: pending-order mutation after an
  in-memory Fill, missing SELL cash/commission update, missing Fill-time account
  gates, externally supplied minimum-risk approval, and the limits of
  process-local atomicity.
- Updated database, recovery, acceptance, development-plan and roadmap records.
- Preserved approved TD-P5 decisions; no new TD-P5 decision was added.

P5-05-02 is not authorized yet. Human approval is still required for
NUMERIC precision/scale and quantization, identifier/table naming, retention,
one-row-per-Fill ledger versus any future journal, isolation/retry policy,
migration ordering and downgrade behavior. No SQLAlchemy business model,
Alembic migration, database write, Docker Volume change or credential change
was made.

## P5-05-02 decision-freeze preparation

Prepared the final persistence decision-review draft in
`docs/p5_persistence_decision_review.md` and added proposed TD-P5-034 through
TD-P5-041. The draft resolves the candidate identity scopes, Decimal and
quantization alternatives, single-account ledger semantics, retention boundary,
PostgreSQL lock/retry policy, Alembic dependency order, verified projection
rebuild and durable execution-attempt reconciliation gate.

All eight new decisions remain `PROPOSED`; P5-05-02 is awaiting explicit human
approval. The actual P5-03/P5-04 blockers are recorded and assigned to later
repair packages. No SQLAlchemy business model, Alembic migration, database
write, `.env`, Docker Volume or live-trading path was changed. PostgreSQL
integration remains `NOT_VERIFIED` as recorded by prior validation evidence.

## P5-05-02 final decision-review fixes — historical pre-freeze record

Completed the documentation-only final freeze preparation for TD-P5-034 through
TD-P5-041:

- TD-P5-034 now specifies residual-preserving partial-sell Cost Basis
  allocation, versioned ten-place `ROUND_HALF_EVEN`, and exact zeroing on full
  close.
- TD-P5-041 now permits emergency Kill Switch activation during UNKNOWN while
  preserving the account reconciliation gate and unknown Reservations.
- TD-P5-041 now separates Attempt Preparation Transaction A from atomic
  Financial Commit Transaction B.
- TD-P5-038 now records candidate `lock_timeout=2000ms`,
  `statement_timeout=10000ms` and a maximum of two additional concurrency
  retries, all still `PROPOSED`.
- Schema, transaction, recovery, accounting and acceptance documents include
  the same rules and fault-injection scenarios.

At that historical point TD-P5-034 through TD-P5-041 remained `PROPOSED`.
They were subsequently approved by the Final Freeze. No Python source, P4
code, SQLAlchemy model, Alembic migration, database object, `.env`, Docker
Volume or live-trading path was changed. P5-05-03 has not started.

## P5-05-02 Final Freeze completed

Human approval was recorded on 2026-12-08 against commit `55a4706`. TD-P5-034
through TD-P5-041 are now `APPROVED`; the registry contains 41 decisions:
38 `APPROVED`, 1 `PROPOSED` (TD-P5-013) and 2 `DEFERRED` (TD-P5-016/017).
The concentrated freeze record is
`docs/p5_persistence_final_freeze.md`.

The approval froze Decimal precision and residual cost allocation, the
single-account append-only ledger, identity scope, retention, PostgreSQL
timeouts/locking/retry, Alembic dependency order, verified projections,
two-transaction Attempt/Financial Commit semantics and UNKNOWN/Kill Switch
permissions. At that historical point P5-05-03 was `NOT_STARTED`; it is now
complete for static ORM metadata only. Implementation blockers remain open and
PostgreSQL integration is `NOT_VERIFIED`; Live Trading remains `DISABLED`.
## P5-05-03 SQLAlchemy Domain Models static scope

P5-05-03 registers 22 MUST entities on the existing single Declarative Base
using SQLAlchemy 2 typed mappings. The implementation is metadata-only:
imports do not create an Engine, open a connection, execute DDL or write to
PostgreSQL. Attempt Event identity, account gate ownership fields, composite
account foreign keys, Cost Basis authority and the corrected migration order
are documented in `docs/p5_sqlalchemy_models.md`.

P5-05-04 Alembic Migration is not started. PostgreSQL Integration remains
`NOT_VERIFIED`, and P5-03/P5-04 durable settlement, UNKNOWN reconciliation,
and concurrency blockers remain open.

## P5-05-03 final review fixes R5–R12

The static ORM integrity review is complete. The corrected migration ownership
matrix has no current deferred foreign keys; Attempt Events retain full
candidate payload and phase-specific commit evidence; runtime checkpoints map
the complete source/database cursor and watermark contract; account scope,
ledger/projection, risk-input, order/Fill-causality and reservation-terminal
constraints are represented and tested. The original 10 model tests remain,
with the R5–R12 static tests added.

This is metadata-only evidence. Alembic is not started, PostgreSQL integration
is `NOT_VERIFIED`, durable repositories/transactions and recovery are not
implemented, and Live Trading remains `DISABLED`.

## P5-05-04-01 Alembic Migration Implementation and Offline Validation

Completed explicit revisions `0002` through `0010` while preserving the empty
`0001_baseline`. The chain has one head, all 22 MUST tables are represented,
and offline upgrade/downgrade SQL plus migration/schema tests pass. The
RiskDecision session-nullability and RuntimeCheckpoint history-order fixes are
included. No online migration or PostgreSQL connection was used for this
package; PostgreSQL Integration remains `NOT_VERIFIED`.

## P5-05-04-02 PostgreSQL Migration Integration

Implemented the opt-in integration Harness and explicit Alembic Connection
injection. The Harness verifies test scope, loopback host, dedicated database
namespace, Docker ownership label, PostgreSQL 17 identity and empty-state
preconditions before any migration writes. It covers online revision upgrades,
schema/constraint inspection, numeric and rollback checks, downgrade and
re-upgrade cleanup when an owned temporary database is available.

This run is `NOT_VERIFIED`: Docker Desktop's Linux Engine could not be reached,
so no temporary container, PostgreSQL connection, migration, DDL, DML,
downgrade or cleanup operation was executed. The new integration tests skip
clearly when the process-local test URL is absent. No existing container,
database, Volume, `.env` or business PostgreSQL configuration was modified.

P5-05-05 Persistence Repository is not started. Durable Account Transaction
Integration is `NOT_VERIFIED`. Live Trading remains `DISABLED`.

## P5-05-04-02-A Harness Review Fixes

R13–R18 were completed for the offline scope. The Harness now verifies the
actual owned Docker identity and loopback port mapping, rejects target-
redirection URL options, separates upgrade from downgrade, owns online
transactions explicitly, prepares independent migration/head/constraint/direct
fixtures, compares normalized schema fingerprints, and includes the requested
constraint and Decimal boundary paths. The temporary-resource automation
script is implemented but was not executed because Docker Engine is
unavailable. PostgreSQL Integration remains `NOT_VERIFIED`.

P5-05-04-02-B Actual PostgreSQL Verification is not started. P5-05-05
Persistence Repository is not started. Durable Account Transaction Integration
is `NOT_VERIFIED`. Live Trading remains `DISABLED`.

## P5-05-04-02-A Final Harness Review Fixes

R19–R22 are complete for the offline scope. Migration-time Docker identity is
revalidated before upgrade, downgrade and reset; Schema fixtures fail closed on
head mismatch; ORM/PostgreSQL schema parity has semantic normalization for
types, defaults, constraints and explicit indexes; and the verification script
performs ownership-checked, exit-code-checked, post-removal cleanup. Added
offline tests cover migration blocking, fixture head failure, schema drift
normalization and cleanup failure modes.

No Docker container, PostgreSQL database, migration, Volume, `.env`, historical
Migration or P4 code was changed. P5-05-04-02-A is
`COMPLETED_FOR_OFFLINE_SCOPE`; P5-05-04-02-B is `NOT_STARTED`;
PostgreSQL Integration is `NOT_VERIFIED`; P5-05-04 is `NOT_CLOSED`;
P5-05-05 is `NOT_STARTED`; Live Trading remains `DISABLED`.

## P5-05-04-02-B Actual PostgreSQL Verification attempt

The actual integration Harness ran after Docker Engine became available. The
temporary PostgreSQL 17 resource was verified and cleaned successfully, but the
online migration failed at `0005 → 0006`: PostgreSQL returned SQLSTATE `22001`
(`StringDataRightTruncation`) because the existing `alembic_version.version_num
VARCHAR(32)` cannot store `0006_commands_history_reservations`. This is a real
historical Migration/baseline defect. No historical Migration was modified;
later schema, numeric, transaction and parity evidence is not claimed. Full
evidence is in `docs/p5_postgresql_actual_verification_report.md`.

P5-05-04-02-B is `FAILED`; P5-05-04 is `NOT_CLOSED`; P5-05-05 is
`NOT_STARTED`; Live Trading remains `DISABLED`.

## P5-05-04-02-B retry result

The 2026-12-09 retry found Docker Engine available, created only the isolated
Harness resource, and verified its cleanup. The PostgreSQL suite reached Schema
and constraint checks but reported `15 passed, 4 failed, 402 deselected`:
normalized ORM parity reported 65 differences; PostgreSQL accepted NUMERIC
NaN despite the finite-Decimal expectation; and two unique-index checks could
not obtain the expected index name through `diag.constraint_name` despite
SQLSTATE `23505`. These are retained as failures. The prior version-width
failure evidence is also preserved. No historical Migration was modified.

P5-05-04-02-B remains `FAILED`; P5-05-04 remains `NOT_CLOSED`; P5-05-05 is
`NOT_STARTED`; Live Trading remains `DISABLED`.

## P5-05-04-02-D Failure Evidence Analysis

Completed the R23–R26 evidence classification against current HEAD
`d18d27f`. The complete 65-path Schema Parity report is in
`docs/p5_postgresql_failure_analysis.md`: all 65 are classified as
`NORMALIZATION_DEFECT` candidates with semantic equivalence evidence, and no
actual Schema Drift was identified. The inventory contains 28 mapped
`NUMERIC(38,10)` fields and no mapped `NUMERIC(12,6)` column. A design-only
`0011_numeric_finite_checks` proposal contains 28 finite-value checks and
requires human approval.

R25 and R26 were isolated as fixture defects: the original rows violated an
existing ledger-sequence or checkpoint-primary-key identity before reaching the
intended unique rule. Corrected diagnostic fixtures reached the intended
Opening Cash partial index and RuntimeCheckpoint unique constraint with
SQLSTATE `23505` and the expected names. No code, ORM model or Migration was
changed. P5-05-04-02-D is `COMPLETED`; P5-05-04-02-B remains `FAILED`;
P5-05-04 remains `NOT_CLOSED`; P5-05-05 is `NOT_STARTED`; Live Trading remains
`DISABLED`.

## P5-05-04-02-E corrective migration and fixture fixes

Implemented for offline scope: `0011_numeric_finite_checks` is now the Alembic
head, with exactly 28 fixed finite-value checks mirrored by ORM metadata. The
parity normalizer now handles semantic PostgreSQL/SQLAlchemy differences and
compares all explicit indexes. R25 and R26 fixtures now isolate the intended
unique constraints. The 0001–0010 migration hash inventory was captured before
the change and no historical revision was modified.

Offline Alembic, ORM, harness, and fixture evidence is complete. Docker was not
started and no real PostgreSQL migration was run, so corrected PostgreSQL
schema parity and finite-value enforcement are `NOT_VERIFIED`.

P5-05-04-02-E: `COMPLETED_FOR_OFFLINE_SCOPE`; Alembic head:
`0011_numeric_finite_checks`; R23–R26: `COMPLETED_FOR_OFFLINE_SCOPE`;
P5-05-04-02-B Retry 3: `NOT_STARTED`; P5-05-04: `NOT_CLOSED`;
P5-05-05: `NOT_STARTED`; Durable Account Transaction Integration:
`NOT_VERIFIED`; Live Trading: `DISABLED`.

## P5-05-04-02-C Revision ID length correction

方案 A was implemented on the current branch after the PostgreSQL 17
verification failure. The `0006` revision identifier is now
`0006_p5_commands` (15 characters), and the `0007` `down_revision` plus
the online lifecycle test chain reference the shortened identifier. The
migration filename remains unchanged. The 0006/0007 `upgrade()` and
`downgrade()` bodies, all business DDL/DML, 0001 baseline, ORM models,
database configuration, Docker resources and P4 code are unchanged.

The offline migration guide and revision-length regression test were updated.
The earlier P5-05-04-02-B report remains a historical record of the original
failure. The corrected chain has not yet been rerun against PostgreSQL 17;
actual online verification remains `NOT_VERIFIED` pending that rerun.
P5-05-04-02-C: `IMPLEMENTED_PENDING_VALIDATION`; P5-05-04 remains
`NOT_CLOSED`; P5-05-05 remains `NOT_STARTED`; Live Trading remains
`DISABLED`.

## Current recovery position after P5-05-04-02-E

The later corrective package supersedes the historical C pending note for the
current branch: `0011_numeric_finite_checks` is the offline Alembic head and
R23–R26 are complete for offline scope. Corrected PostgreSQL verification is
still `NOT_VERIFIED`; P5-05-04 remains `NOT_CLOSED`, P5-05-05 remains
`NOT_STARTED`, and Live Trading remains `DISABLED`.

## P5-05-04-02-E Final Review Fixes

R27–R31 offline fixes are complete. The harness now performs symmetric
timestamp/type normalization, bounded SQL canonicalization, explicit primary-
key handling, and complete catalog-state comparison. Integration coverage
collects exactly 28 financial NUMERIC cases, four independent nullable cases,
the isolated 0010↔0011 boundary, and atomic invalid-data migration behavior.

No Docker or PostgreSQL was started. Corrected PostgreSQL integration is
`NOT_VERIFIED`; collected integration cases are not counted as passed. Current
position: `P5-05-04-02-E COMPLETED_FOR_OFFLINE_SCOPE`, head
`0011_numeric_finite_checks`, P5-05-04 `NOT_CLOSED`, P5-05-05 `NOT_STARTED`,
and Live Trading `DISABLED`.

## P5-05-04-02-F Final Review Fixes

R31-A lifecycle isolation and R31-B complete Schema Snapshot coverage are
implemented for offline scope. The direct-upgrade Fixture is function-scoped,
explicitly resets and verifies an owned empty `0001_baseline`, and R31 repeats
that preparation before building its `0010` history. The Snapshot is a stable,
catalog-only normalized description covering columns/types, precision/scale,
nullability/defaults, PK/FK/unique/check/index semantics. Post-failure checks
use a fresh Connection.

F validation did not start Docker or PostgreSQL. Current position:
`P5-05-04-02-F COMPLETED_FOR_OFFLINE_SCOPE`; PostgreSQL Integration
`NOT_VERIFIED`; P5-05-04 `NOT_CLOSED`; P5-05-05 `NOT_STARTED`; Live Trading
`DISABLED`.

## P5-05-04-02-B Retry 3

Actual PostgreSQL 17 verification completed through the existing isolated
Harness. The migration/schema suite passed with `54 passed, 443 deselected, 2
warnings`; targeted Schema Parity passed independently. R31 lifecycle
preparation, complete catalog snapshot, numeric matrix, constraint behavior,
rollback evidence and cleanup were verified against PostgreSQL 17.

Current position: `P5-05-04-02-B Retry 3
COMPLETED_FOR_ACTUAL_POSTGRESQL_SCOPE`; `P5-05-04 CLOSED_FOR_APPROVED_MIGRATION
VERIFICATION_SCOPE`; `P5-05-05 NOT_STARTED`; durable account transaction
integration `NOT_VERIFIED`; Live Trading `DISABLED`. P5-05-05 requires a
separate human-approved implementation task.

## P5-05-05-01 Repository Architecture & Existing Code Review

The documentation-only Repository review is complete. The actual ORM metadata
contains 22 tables and 28 `NUMERIC(38,10)` fields. The review documented
ownership, mutability, Domain-to-ORM mapping, Repository contracts, Unit of
Work and Transaction A/B ownership, strict Decimal validation, canonical
serialization, durable identity/idempotency, append-only protection, schema
gaps and the implementation acceptance matrix.

Current position:

- P5-05-05-01: `COMPLETED_FOR_DESIGN_SCOPE`
- Repository Design: `READY_FOR_HUMAN_REVIEW`
- P5-05-05-02: `NOT_STARTED`
- P5-05-05: `IN_PROGRESS — DESIGN ONLY`
- Repository Implementation: `NOT_IMPLEMENTED`
- Durable Ledger Runtime: `NOT_IMPLEMENTED`
- Durable Account Transaction Integration: `NOT_VERIFIED`
- PostgreSQL Migration Integration: `VERIFIED_FOR_RETRY_3_SCOPE`
- Alembic Head: `0011_numeric_finite_checks`
- Live Trading: `DISABLED`

No Python code, ORM, migration, database, Docker resource, `.env`, P4 code or
Paper runtime behavior was changed. Historical status entries above remain
audit records; this section is the current recovery position.

## Current recovery position — P5-05-05-01-A

Repository Human Approval & Design Freeze is complete for documentation scope
against baseline 322b0b4. R-REPO-001 through R-REPO-009 are recorded with
scoped statuses; the Repository architecture and contracts are frozen only for
that approved scope. DR-01 through DR-04 are resolved for design scope, with
unsupported schema mutations and specialist evidence gates explicitly blocked.

- P5-05-05-01-A: COMPLETED_FOR_DESIGN_FREEZE_SCOPE
- Repository Architecture: FROZEN_FOR_APPROVED_SCOPE
- Repository Contracts: FROZEN_FOR_APPROVED_SCOPE
- P5-05-05-02: READY_FOR_HUMAN_IMPLEMENTATION_APPROVAL — NOT_STARTED
- Repository Implementation: NOT_IMPLEMENTED
- Command Evidence Sufficiency: PENDING_SPECIALIST_REVIEW
- Physical Append-only Enforcement: NOT_IMPLEMENTED
- Durable Commit Handoff: PENDING_SPECIALIST_FREEZE
- PostgreSQL Runtime Fixture: DESIGN_APPROVED_NOT_IMPLEMENTED
- Durable Ledger Runtime: NOT_IMPLEMENTED
- Durable Account Transaction Integration: NOT_VERIFIED
- PostgreSQL Migration Integration: VERIFIED_FOR_RETRY_3_SCOPE
- P5-05-04: CLOSED_FOR_APPROVED_MIGRATION_VERIFICATION_SCOPE
- Alembic Head: 0011_numeric_finite_checks
- Live Trading: DISABLED

No Python, ORM, migration, P4, Paper runtime, .env, Docker or database
operation was performed. The next action requires separate human
implementation approval for P5-05-05-02.

## P5-05-05-02 Contracts & Unit of Work lifecycle

Pure-Python Persistence Contracts, immutable DTOs, typed Persistence Error
Taxonomy and explicit Unit of Work lifecycle are implemented and tested with a
Fake Transaction Backend. The package has no SQLAlchemy Repository, PostgreSQL
connection, DDL/DML, migration, Decimal Validator or Canonical Serializer.

- P5-05-05-02: COMPLETED_FOR_OFFLINE_CONTRACT_SCOPE
- Repository Contracts: IMPLEMENTED
- UoW Lifecycle: IMPLEMENTED
- Persistence Error Taxonomy: IMPLEMENTED
- SQLAlchemy Repository: NOT_STARTED
- Durable Ledger: NOT_IMPLEMENTED
- Durable Account Transaction: NOT_VERIFIED
- UNKNOWN Recovery Runtime: NOT_IMPLEMENTED
- PostgreSQL Integration: NOT_VERIFIED
- Live Trading: DISABLED

Validation: focused UoW tests 17 passed; full Pytest 465 passed and 54
PostgreSQL tests skipped because the dedicated test URL was not configured;
Ruff and Mypy passed; P4 cross-process reproducibility passed. The existing
FastAPI/httpx deprecation warning remains non-fatal.

## P5-05-05-03-01 Decimal and canonicalization design review

The documentation-only review is complete for the approved design scope. The
authoritative design is `docs/p5_decimal_canonicalization_design.md`.

- `P5-05-05-03-01: COMPLETED_FOR_DESIGN_REVIEW_SCOPE`
- `Decimal Validation Implementation: NOT_STARTED`
- `Canonical Persistence Serializer: NOT_IMPLEMENTED`
- `P4/P5 Digest Compatibility: PRESERVED / NOT_VERIFIED`
- `P5-05-05-03-02: NOT_STARTED`
- `Durable Repository: NOT_IMPLEMENTED`
- `Live Trading: DISABLED`

The review confirmed that P4 fixed-point Decimal strings and SHA-256 inputs
must remain unchanged. P5 currently has the approved precision/schema
constraints and offline persistence contracts, but no Decimal Validator or
Canonical Persistence Serializer. No Python, ORM, Migration, SQL, PostgreSQL,
Docker, `.env` or trading-path change was performed. Pytest, Ruff and Mypy
were not run because this task is documentation-only.

## P5-05-05-03-02 Decimal validator and canonical serializer

The offline implementation is complete. Pure-Python persistence validation,
serialization and digest adapters were added without database or Repository
integration.

- `P5-05-05-03-02: COMPLETED_FOR_OFFLINE_IMPLEMENTATION_SCOPE`
- `Decimal Validation: IMPLEMENTED_AND_UNIT_VERIFIED`
- `Financial Field Policy Coverage: 28/28`
- `Canonical Persistence Serializer: IMPLEMENTED_AND_UNIT_VERIFIED`
- `Persistence Identity Digest: IMPLEMENTED`
- `Persistence Cross-process Reproducibility: VERIFIED`
- `P4/P5 Digest Compatibility: VERIFIED_FOR_EXISTING_REGRESSION_SCOPE`
- `PostgreSQL Decimal Round-trip: NOT_VERIFIED`
- `SQLAlchemy Repository: NOT_STARTED`
- `PostgreSQL Runtime Fixture: DESIGN_APPROVED_NOT_IMPLEMENTED`
- `Durable Ledger: NOT_IMPLEMENTED`
- `Durable Account Transaction: NOT_VERIFIED`
- `Alembic Head: 0011_numeric_finite_checks`
- `Live Trading: DISABLED`

Actual validation: Decimal/Canonical tests `49 passed`, persistence
cross-process test `1 passed`, full Pytest `538 passed, 54 skipped, 1
warning`, Ruff passed, Mypy passed for 102 source files, and both P4 and P5
cross-process checks passed. PostgreSQL skips are `SKIPPED / NOT_VERIFIED`
because no dedicated test URL was configured. The FastAPI/httpx warning is
non-fatal. No automatic next-stage transition was made.

## P5-05-05-03-02-A final review position

R39–R45 are complete for the approved offline review scope. The Decimal
validator, 28-field policy matrix, explicit read-back semantics, canonical
persistence serializer and persistence digest evidence were hardened without
changing ORM, migrations, PostgreSQL, P4 business code or existing P4/P5
identity paths.

- `P5-05-05-03-02-A: COMPLETED_FOR_OFFLINE_REVIEW_SCOPE`
- `Decimal Validation: VERIFIED_FOR_APPROVED_OFFLINE_SCOPE`
- `Financial Field Policy Coverage: 28/28`
- `Canonical Persistence Serializer: VERIFIED_FOR_APPROVED_OFFLINE_SCOPE`
- `Persistence Identity Digest: VERIFIED_FOR_APPROVED_OFFLINE_SCOPE`
- `Persistence Cross-process Reproducibility: VERIFIED`
- `P4/P5 Digest Compatibility: VERIFIED_FOR_EXISTING_REGRESSION_SCOPE`
- `PostgreSQL Decimal Round-trip: NOT_VERIFIED`
- `SQLAlchemy Repository: NOT_STARTED`
- `Durable Ledger: NOT_IMPLEMENTED`
- `Durable Account Transaction: NOT_VERIFIED`
- `Live Trading: DISABLED`

Final command outputs are recorded in `docs/p5_decimal_canonicalization_final_review.md`.

## P5-05-05-04-00 PostgreSQL Repository runtime fixture

The approved runtime fixture package is complete. It provides an opt-in,
identity-guarded PostgreSQL 17 temporary resource with random credentials,
loopback-only port mapping, tmpfs storage, normal Alembic initialization and
safe ownership-checked cleanup. The fixture is separate from the migration
harness and does not implement production repositories.

- `P5-05-05-04-00`: `COMPLETED_FOR_APPROVED_RUNTIME_FIXTURE_SCOPE`
- PostgreSQL 17 runtime verification: `VERIFIED_FOR_APPROVED_RUNTIME_FIXTURE_SCOPE`
- Alembic initialization through `0011_numeric_finite_checks`: `VERIFIED`
- Runtime tests: `8 passed, 713 deselected, 1 warning`
- Cleanup: `VERIFIED`
- SQLAlchemy Repository: `NOT_STARTED`
- Durable Ledger: `NOT_IMPLEMENTED`
- Durable Account Transaction: `NOT_VERIFIED`
- UNKNOWN Recovery Runtime: `NOT_IMPLEMENTED`
- Live Trading: `DISABLED`

The final full offline suite was `659 passed, 62 skipped, 1 warning`; Ruff,
Mypy, P4 cross-process reproducibility and `git diff --check` also passed. No
ORM, Migration, `.env`, Docker Compose, P4 business code or existing
application container was modified.

## P5-05-05-04-00-A PostgreSQL runtime fixture final review

R46-R53 completed for the approved runtime-fixture scope. The implementation
now has explicit Docker/connection identity guards, fail-closed empty-schema
initialization, structured JUnit enforcement, expanded transaction/Decimal/
SQLSTATE/cross-process coverage and verified cleanup without volume deletion.

- Stage A offline: `683 passed, 67 skipped, 1 warning`.
- Stage B PostgreSQL 17: `13 passed, 737 deselected, 1 warning`; migration
  initialization `VERIFIED`; cleanup `VERIFIED`.
- Stage C full regression: `683 passed, 67 skipped, 1 warning`.
- Ruff: passed.
- Mypy: passed, 102 source files.
- P4 cross-process reproducibility: passed; failures empty.
- `git diff --check`: passed.

Current status:

- `P5-05-05-04-00-A`: `COMPLETED_FOR_APPROVED_RUNTIME_REVIEW_SCOPE`.
- SQLAlchemy Repository: `NOT_STARTED`.
- Durable Ledger: `NOT_IMPLEMENTED`.
- Durable Account Transaction: `NOT_VERIFIED`.
- `P5-05-05-05`: `NOT_STARTED`.
- Live Trading: `DISABLED`.

The detailed R46-R53 evidence is in
`docs/p5_repository_runtime_fixture_final_review.md`. No P4, ORM, migration,
`.env`, Compose, existing application container or volume was modified.

## P5-05-05-04-01 SQLAlchemy adapter and mapper foundation

The injected SQLAlchemy transaction backend, UoW factory, repository lifecycle
guard, structured PostgreSQL error adapter and exact Decimal bind foundation
are implemented. Pure-Python lifecycle/error/mapper tests pass, and the
isolated PostgreSQL 17 runner verified 18/18 required runtime cases with safe
cleanup. No ORM, migration, application Session Factory, P4 business code,
`.env`, Compose, existing application container or volume was modified.

- `P5-05-05-04-01`: `COMPLETED_FOR_APPROVED_ADAPTER_SCOPE`
- SQLAlchemy UoW adapter: `IMPLEMENTED_AND_RUNTIME_VERIFIED`
- Mapper foundation and exact Decimal bind: `IMPLEMENTED; SCOPED_RUNTIME_VERIFIED`
- Required runtime cases: `18/18 VERIFIED`
- SQLAlchemy business Repositories: `NOT_STARTED`
- Durable Ledger: `NOT_IMPLEMENTED`
- Durable Account Transaction: `NOT_VERIFIED`
- UNKNOWN Recovery Runtime: `NOT_IMPLEMENTED`
- `P5-05-05-04-02`: `NOT_STARTED`
- Live Trading: `DISABLED`

See `docs/p5_sqlalchemy_uow_adapter_design.md` and
`docs/p5_sqlalchemy_uow_adapter_verification_report.md` for the complete
boundary and evidence record.

## P5-05-05-04-01-A SQLAlchemy adapter final review

R61–R68 are complete for the approved adapter review scope. The final offline
regression passed with `746 passed, 79 skipped, 1 warning`; Ruff, Mypy, P4 and
Persistence reproducibility, Alembic offline upgrade/downgrade and migration
content checks passed. Default PostgreSQL tests without the dedicated runtime
URL remain `SKIPPED / NOT_VERIFIED`.

The isolated PostgreSQL 17 runner retained the original 18 required runtime
cases and added 7 adapter cases: `25 passed, 800 deselected, 1 warning`.
Alembic initialization, required-node verification and cleanup were
`VERIFIED`. New adapter coverage is 28/28 financial fields and 4/4 nullable
fields with immediate read-back, plus final flush, transaction ownership,
connection invalidation and simulated commit response-loss classification.

- `P5-05-05-04-01-A`: `COMPLETED_FOR_APPROVED_ADAPTER_REVIEW_SCOPE`
- Production SQLAlchemy Transaction Backend: `IMPLEMENTED_AND_VERIFIED_FOR_TESTED_SCOPE`
- SQLAlchemy Unit of Work Factory: `IMPLEMENTED_AND_VERIFIED_FOR_TESTED_SCOPE`
- Transaction Ownership: `VERIFIED_FOR_TESTED_SCOPE`
- Repository Lifecycle Guard: `VERIFIED_FOR_APPROVED_SCOPE`
- PostgreSQL Error Adapter: `VERIFIED_FOR_TESTED_SCOPE`
- Exact Decimal Bind Adapter: `VERIFIED_FOR_TESTED_SCOPE`
- Simulated Commit Response-loss: `VERIFIED`
- Runtime Cleanup: `VERIFIED`
- SQLAlchemy Business Repositories: `NOT_STARTED`
- Reference Repositories: `NOT_IMPLEMENTED`
- Market Data Event Repository: `NOT_IMPLEMENTED`
- Durable Ledger: `NOT_IMPLEMENTED`
- Durable Account Transaction: `NOT_VERIFIED`
- Durable UNKNOWN Recovery: `NOT_IMPLEMENTED`
- Real Network Commit-loss Recovery: `NOT_VERIFIED`
- Automatic Business Retry: `NOT_IMPLEMENTED`
- `P5-05-05-04-02`: `NOT_STARTED`
- Live Trading: `DISABLED`

See `docs/p5_sqlalchemy_uow_adapter_final_review.md` for the R61–R68
root-cause, fix, evidence and limitation record.

## P5-05-05-04-01-B transaction outcome closure

R69–R72 are complete for the approved transaction-outcome scope. External
transaction commit, rollback, close and replacement are fail-closed as
UNKNOWN when the original outcome cannot be proven; correlation identity and
reconciliation-required evidence are retained. UoW cleanup no longer retries
an already attempted rollback, and Repository `run()` rejects mutable or
SQLAlchemy resource outputs.

- `P5-05-05-04-01-B`: `COMPLETED_FOR_TRANSACTION_OUTCOME_CLOSURE_SCOPE`
- SQLAlchemy Adapter Foundation: `READY_FOR_REFERENCE_REPOSITORY_REVIEW`
- Transaction Ownership Loss: `VERIFIED_FOR_TESTED_SCOPE`
- False Rollback Classification: `PREVENTED_FOR_TESTED_SCOPE`
- Exact Decimal Bind: `VERIFIED_FOR_TESTED_SCOPE`
- Runtime Cleanup: `VERIFIED`
- P4/P5 Digest Compatibility: `VERIFIED_FOR_EXISTING_REGRESSION_SCOPE`
- Runtime registry: `27/27 VERIFIED`
- SQLAlchemy Business Repositories: `NOT_STARTED`
- Durable Ledger: `NOT_IMPLEMENTED`
- Durable Account Transaction: `NOT_VERIFIED`
- Durable UNKNOWN Recovery: `NOT_IMPLEMENTED`
- Real Network Commit-loss Recovery: `NOT_VERIFIED`
- Automatic Business Retry: `NOT_IMPLEMENTED`
- `P5-05-05-04-02`: `NOT_STARTED`
- Alembic Head: `0011_numeric_finite_checks`
- Live Trading: `DISABLED`

See `docs/p5_sqlalchemy_transaction_outcome_closure.md` for the R69–R72
evidence and remaining limitations.
