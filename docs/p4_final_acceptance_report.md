# P4 Backtesting Engine Final Acceptance Report

## 1. Decision

P4 is **CLOSED** for the approved pure-Python backtesting scope.

The closure is based on the implemented Runner, independent ledger and
valuation evidence, Golden Tests, cross-process reproducibility verification,
and the validation commands recorded in this document. PostgreSQL integration
is explicitly `NOT_VERIFIED` in this environment, and the deferred capabilities
listed in the matrix are not silently treated as complete.

This phase does not include database persistence, Alembic business migrations,
Paper Trading, broker connectivity, Live Trading, or real-money execution.

## 2. Review scope and method

The review covered the P4 implementation and its dependent P2/P3 contracts:

```text
MarketBar / ResearchDataset
    -> availability event clock
    -> point-in-time StrategyContext
    -> StrategySignal / fixed target resolver
    -> MarketOrder / PendingOrderQueue
    -> OpeningEventScheduler / ExecutionBridge
    -> Fill / Commission / Slippage
    -> PortfolioLedger / LedgerEntry / PortfolioSnapshot
    -> PointInTimeValuator / ValuationAudit
    -> EventEquityCurve / DailyEquityCurve
    -> Performance / Trade / Cost Analytics
    -> immutable BacktestResult
    -> Fingerprint / Digest / Result ID
```

The review checked implementation files, focused unit tests, integration
tests, Golden Tests, the reproducibility script, and TD-001 through TD-064.
No business code was changed for this final review.

## 3. Module inventory

### Data and research

- `quant_core/data/contracts.py`: instruments, timeframes, UTC market bars,
  source/version and raw/adjusted price identity.
- `quant_core/data/providers.py`, `quality.py`, `provenance.py`: provider
  boundary, validation, quality diagnostics and provenance records.
- `quant_core/data/alignment.py`: availability-time multi-timeframe alignment.
- `quant_core/research/datasets.py`: immutable point-in-time dataset access.
- `quant_core/research/indicators.py`: point-in-time indicator contracts.
- `quant_core/strategies/interfaces.py`, `metadata.py`: strategy context,
  intent signals, versioned parameters and strategy-run identity.

### Backtesting

- `clock.py`, `loop.py`: availability-driven event clock and strategy
  evaluation.
- `contracts.py`, `signals.py`, `order_models.py`, `position_sizing.py`: order,
  signal, fixed-quantity sizing and long-only target resolution.
- `execution_events.py`, `calendar.py`, `scheduler.py`, `order_queue.py`:
  explicit opening events, exchange sessions, FIFO pending orders and
  lifecycle transitions.
- `costs.py`, `fills.py`, `execution_bridge.py`: pluggable commission,
  adverse bps slippage, fill construction and atomic execution.
- `ledger.py`: long-only USD cash account, moving weighted-average cost basis,
  realized/unrealized P&L, idempotency and immutable snapshots.
- `valuation.py`, `equity_curve.py`: point-in-time marks, incomplete/stale
  handling, event and session-close daily curves.
- `analytics.py`, `trade_stats.py`, `benchmark.py`: performance, risk,
  benchmark, trade and cost statistics.
- `identity.py`, `results.py`, `reproducibility.py`: configuration identity,
  result envelope, digest and cross-process audit projection.
- `runner.py`: pure-Python orchestration of the above components.

## 4. Technical decision review

| Decision set | Status | Review result |
| --- | --- | --- |
| TD-001–009 | PASS | Monorepo, domain boundary, PostgreSQL/Alembic ownership, safety and validation rules remain documented and consistent. |
| TD-010 | PASS | Market bars carry UTC timestamp/availability, provenance and price state; contract tests cover the rules. |
| TD-011 | PASS | The provider-neutral ingestion boundary is implemented; concrete vendor adapters remain outside P4 scope. |
| TD-012–016 | PASS | Data quality, alignment, research, indicator and strategy identity contracts are implemented and tested. |
| TD-017–020 | PASS | Event clock, next eligible open, cost models, intrabar policy and complete run identity are implemented and tested. |
| TD-021–036 | PASS | Ledger, valuation, curves, analytics, benchmark, result envelope and digest rules are implemented and independently tested. |
| TD-037–043 | PASS | Fixed sizing, target resolution, long-only restrictions, repeated signals, opening-event semantics and calendar contracts are implemented and tested. |
| TD-044–051 | PASS | Pending lifecycle, GTC/session boundaries, causal scheduling, FIFO, full-fill-or-reject and atomic bridge rules are implemented and tested. |
| TD-052–058 | PASS | Snapshot valuation, availability/freshness, raw prices, dual curves and audit idempotency are implemented and tested. |
| TD-059–064 | PASS | Cross-process comparison, canonical serialization, identity separation, variation matrix, completeness projection and JSON evidence are implemented and tested. |

No historical decision was silently overwritten. The deferred capabilities are
recorded as scope or verification limitations below rather than being promoted
to new trading semantics.

The earlier planning document `docs/p4_end_to_end_validation_plan.md` retains
its original historical review-gate wording. The current closure decision is
recorded here and in the current roadmap/status documents; the planning record
is not rewritten as if it had originally described the completed Runner.

## 5. Acceptance matrix

### Machine-readable matrix

The following JSON is the authoritative status vocabulary for this report:
`PASS`, `FAIL`, `NOT_IMPLEMENTED`, and `NOT_VERIFIED`.

```json
[
  {"id":"architecture","status":"PASS","evidence":"quant_core/backtesting/runner.py; no FastAPI/frontend dependency"},
  {"id":"data_model","status":"PASS","evidence":"quant_core/data/contracts.py; tests/unit/test_market_data_contracts.py"},
  {"id":"strategy_interface","status":"PASS","evidence":"quant_core/strategies/interfaces.py; tests/unit/test_strategy_interfaces.py"},
  {"id":"fixed_quantity_sizing","status":"PASS","evidence":"quant_core/backtesting/position_sizing.py; tests/unit/test_backtest_order_contracts.py"},
  {"id":"order_lifecycle","status":"PASS","evidence":"quant_core/backtesting/order_queue.py; tests/unit/test_order_queue_scheduler.py"},
  {"id":"fifo_scheduling","status":"PASS","evidence":"quant_core/backtesting/order_queue.py and scheduler.py; queue tests"},
  {"id":"next_bar_open_execution","status":"PASS","evidence":"execution_events.py, scheduler.py, runner.py; runner integration tests"},
  {"id":"event_time_causality","status":"PASS","evidence":"clock.py, contracts.py, scheduler.py; causality tests"},
  {"id":"commission_slippage","status":"PASS","evidence":"costs.py, fills.py, execution_bridge.py; Golden A and cost tests"},
  {"id":"portfolio_ledger","status":"PASS","evidence":"ledger.py; tests/unit/test_portfolio_ledger.py"},
  {"id":"partial_sell_ledger","status":"PASS","evidence":"PortfolioLedger partial-close tests and Golden B"},
  {"id":"point_in_time_valuation","status":"PASS","evidence":"valuation.py; tests/unit/test_backtest_valuation.py"},
  {"id":"event_equity_curve","status":"PASS","evidence":"equity_curve.py; valuation/equity tests and Golden A"},
  {"id":"daily_equity_curve","status":"PASS","evidence":"equity_curve.py with explicit ExchangeSession close; DST/early-close tests"},
  {"id":"performance_analytics","status":"PASS","evidence":"analytics.py, benchmark.py, trade_stats.py; tests/unit/test_backtesting_performance.py"},
  {"id":"backtest_result","status":"PASS","evidence":"results.py; immutable result and digest tests"},
  {"id":"golden_test","status":"PASS","evidence":"tests/integration/test_backtest_golden.py; docs/p4_golden_test_report.md"},
  {"id":"same_process_determinism","status":"PASS","evidence":"runner repeat-run and Golden determinism tests"},
  {"id":"cross_process_determinism","status":"PASS","evidence":"scripts/verify_backtest_reproducibility.py and subprocess integration test"},
  {"id":"run_fingerprint","status":"PASS","evidence":"identity.py and seven configuration variation checks"},
  {"id":"result_digest","status":"PASS","evidence":"results.py; digest excludes Result ID and compares complete result content"},
  {"id":"failure_handling","status":"PASS","evidence":"atomic ledger/bridge rejection, incomplete valuation and invalid-input tests"},
  {"id":"database_integration","status":"NOT_VERIFIED","evidence":"two PostgreSQL tests skipped because PostgreSQL was unavailable"},
  {"id":"multi_instrument_cash_competition","status":"NOT_VERIFIED","evidence":"ledger supports multiple positions, but no complete Runner contention scenario is established"},
  {"id":"composite_multitimeframe_context","status":"NOT_IMPLEMENTED","evidence":"runner evaluates isolated instrument/timeframe contexts; no composite strategy context"},
  {"id":"partial_sell_runner_support","status":"NOT_IMPLEMENTED","evidence":"action-only strategy contract supports TARGET_FLAT, not quantity-aware partial targets"}
]
```

### Human-readable matrix

| Area | Status | Evidence and boundary |
| --- | --- | --- |
| Project architecture | PASS | Pure-Python `quant_core`; Runner has no API, frontend, database or broker dependency. |
| Data model | PASS | UTC timestamps, `available_at`, source/version and price adjustment state are validated. |
| Strategy interface | PASS | Point-in-time contexts return intent signals, not orders. |
| Fixed quantity sizing | PASS | Positive finite Decimal target quantity and explicit missing-config rejection. |
| Order lifecycle | PASS | CREATED → PENDING → FILLED/REJECTED/CANCELLED with idempotency and conflicts. |
| FIFO scheduling | PASS | Deterministic `created_at + order_id` ordering. |
| Next-bar open execution | PASS | Explicit opening events and strict eligibility prevent same-bar fills. |
| Event-time causality | PASS | Availability and creation-time constraints are tested. |
| Commission and slippage | PASS | Adverse Decimal bps slippage and commission applied once. |
| Portfolio ledger | PASS | Long-only USD cash account, atomic fills and moving weighted-average basis. |
| Partial sell ledger | PASS | Independent P4-04 calculation and residual-cost reset are verified. |
| Point-in-time valuation | PASS | Future, adjusted, missing and stale prices are explicit. |
| Event equity curve | PASS | Recorded after accepted ledger changes with snapshot identity. |
| Daily equity curve | PASS | Explicit exchange-session close, including DST and early-close fixtures. |
| Performance analytics | PASS | Return, annualization, volatility, drawdown, Sharpe, Sortino, Calmar and benchmark contracts. |
| BacktestResult | PASS | Immutable result envelope with metrics, curves, statistics and digest. |
| Golden Test | PASS | Independent Decimal calculations match Runner and ledger output. |
| Same-process determinism | PASS | Repeated identical Runner inputs match canonical output and digest. |
| Cross-process determinism | PASS | Two fresh child processes match all compared fields. |
| Run Fingerprint | PASS | Identity dimensions and seven variations verified. |
| Result Digest | PASS | Stable output digest excludes random Result ID. |
| Failure handling | PASS | Rejections, incomplete valuation, conflicts and invalid inputs remain explicit. |
| Database integration | NOT_VERIFIED | PostgreSQL was unavailable; tests were skipped, not reported as passed. |
| Multi-instrument cash competition | NOT_VERIFIED | No complete multi-instrument Runner contention acceptance scenario exists. |
| Composite multi-timeframe context | NOT_IMPLEMENTED | Current Runner isolates context by instrument/timeframe. |
| Partial-sell Runner support | NOT_IMPLEMENTED | Ledger supports partial sells; action-only strategy contract does not. |

## 6. Golden Test evidence

The approved fixed in-memory Golden Tests provide independent calculations:

- Golden A: initial USD 10,000; buy 10 at 100; sell 10 at 110; 10 bps
  adverse slippage and 1 USD commission per fill. Expected final cash/equity
  is `10,095.900`, total commission is `2.000`, and total slippage notional is
  `2.100`.
- Golden B: initial USD 50,000; buys of 100 at 100 and 100 at 110, then sell
  80 at 120 with 1 USD commissions. Expected average cost is `105.01`,
  remaining cost basis `12,601.20`, cash `38,597`, realized P&L `1,198.20`,
  unrealized P&L `1,798.80`, and equity `52,997`.

The executable tests calculate the expected values independently and compare
production output. Expected values are not injected into production code.

## 7. Reproducibility and result-integrity evidence

The command:

```powershell
.\.venv\Scripts\python.exe scripts/verify_backtest_reproducibility.py
```

returned `verification_status: "passed"`.

- Both child processes produced the same Run Fingerprint and Result Digest.
- Result IDs were distinct.
- All compared fields matched: orders, lifecycle history, fills, ledger
  entries, portfolio snapshots, valuation audits, event/daily curves,
  performance, trade/cost statistics, commission, slippage, diagnostics and
  limitations.
- Strategy parameters, data version, commission, slippage, valuation config,
  engine version and ledger policy variations all changed the Fingerprint.

## 8. Verification results

These are results from this P4-06-08 execution, not inherited claims:

| Check | Result |
| --- | --- |
| `.venv\Scripts\python.exe -m pytest -v` | `126 passed, 2 skipped, 1 warning` in 25.53s |
| PostgreSQL integration | 2 tests skipped: PostgreSQL unavailable |
| `.venv\Scripts\python.exe -m ruff check .` | Passed: `All checks passed!` |
| `.venv\Scripts\python.exe -m mypy quant_core backend` | Passed: no issues in 55 source files |
| Reproducibility script | Passed; no failures and all comparison fields matched |
| `git diff --check` | Passed before review; final commit remains clean |

The only warning is the existing FastAPI/httpx deprecation warning from the
installed test client. It is non-fatal and unrelated to P4 simulation logic.

## 9. Limitations and non-goals

- PostgreSQL integration requires a running local PostgreSQL service and remains
  `NOT_VERIFIED` in this run.
- A complete Runner scenario for multiple instruments competing for the same
  cash pool is not established.
- Composite multi-timeframe strategy decisions are not implemented; existing
  alignment utilities and isolated contexts do not imply composite support.
- The strategy contract is action-only. Quantity-aware partial-sell signals are
  not implemented, while the underlying PortfolioLedger partial-sell behavior
  is verified.
- Runner inputs include caller-supplied opening events and valuation prices;
  no external market-data provider is connected.
- No database business schema, Alembic business migration, API route,
  frontend page, broker, Paper Trading, Live Trading, credential, or real
  money path was introduced.

None of these limitations is a hidden failure of the approved P4 pure-Python
scope. They are explicit prerequisites or scope boundaries for later phases.

## 10. P5 entry prerequisites

Before starting Paper Trading, the project should obtain human acceptance of
this P4 closure and then define, separately:

1. an independent risk-control boundary and order approval gate;
2. a broker-neutral Paper Trading adapter and reconciliation model;
3. persistence requirements and Alembic-owned business schema changes;
4. a clear separation between simulated fills and broker state;
5. tests for duplicate client order IDs, timeouts, retries and reconciliation;
6. an explicit rule that `LIVE_TRADING_ENABLED` remains disabled.

P5 must not infer that a passing P4 Runner is permission to connect to a real
broker or submit real orders.

## 11. Final status

P4 is formally closed for the implemented and verified pure-Python scope.
The two skipped PostgreSQL tests and the three deferred capabilities above are
visible in the acceptance matrix and must not be represented as completed
functionality. This report is ready for human review before P5 work begins.
