# P5 Paper Trading Architecture

## Status and scope

This document is the P5-01-01 architecture baseline. It is a design artifact;
it does not implement paper trading, add business tables, connect a provider,
or expose a new API. The P5 decision registry is now frozen by P5-01-02:
TD-P5-001 through TD-P5-012, TD-P5-014 through TD-P5-015, and TD-P5-018
through TD-P5-033 are `APPROVED`; TD-P5-013 remains `PROPOSED`, while
TD-P5-016 and TD-P5-017 are `DEFERRED`.

Paper Trading must remain a simulated execution environment. It must never
connect to a real broker, use real credentials, or submit an order to a live
account.

## Current repository facts

- `quant_core/data`, `research`, `strategies`, and `backtesting` are implemented
  with standard-library domain contracts.
- `quant_core/risk` contains only package initialization; no P5 risk service
  exists yet.
- `backend/app` contains the FastAPI health foundation and SQLAlchemy session
  layer only. There are no trading repositories or business models.
- `migrations/versions/0001_baseline.py` is an empty Alembic baseline.
- `frontend/src` contains only `.gitkeep`.
- P4 is closed for its approved pure-Python scope. Its unverified and deferred
  items are recorded in `docs/p4_final_acceptance_report.md`.

## Product boundary

P5 introduces a long-running paper runtime around reusable strategy and
market-data contracts. It does not turn `BacktestRunner` into a real-time
engine. Historical backtesting and paper execution share intent, accounting,
and audit concepts, but they use different clocks and execution policies.

```mermaid
flowchart LR
    Provider[Provider SDK / feed] --> Adapter[Provider Adapter]
    Adapter --> Normalizer[Market Event Normalizer]
    Normalizer --> Quality[Quality + sequence gate]
    Quality --> EventBus[In-process event dispatcher]
    EventBus --> Runtime[Strategy Runtime]
    Runtime --> Context[Point-in-time strategy context]
    Context --> Strategy[Reusable Strategy Protocol]
    Strategy --> Intent[StrategySignal / target intent]
    Intent --> OrderSvc[Paper Order Manager]
    OrderSvc --> Risk[Pre-trade Risk Manager]
    Risk --> Reserve[Cash / position reservation]
    Reserve --> Sim[Quote-driven Execution Simulator]
    Sim --> PaperLedger[Paper Account Ledger]
    PaperLedger --> Audit[Audit + snapshots]
    Audit --> DB[(PostgreSQL)]
    Audit --> API[FastAPI application services]
    API --> REST[REST]
    API --> WS[WebSocket]
    REST --> UI[React workbench]
    WS --> UI
    Recovery[Recovery Manager] --> DB
    Recovery --> EventBus
    Recovery --> Runtime
```

## Dependency direction

```text
quant_core.data / research / strategies
        ↓
quant_core.paper (future pure-Python paper contracts and runtime)
        ↓
backend application services
        ↓
SQLAlchemy repositories, FastAPI REST/WebSocket, React frontend
```

The following dependency rules are mandatory:

- `quant_core` must not import FastAPI, SQLAlchemy, React, or provider/broker
  SDKs.
- Provider adapters translate external objects into standard-library market
  events before strategies see them.
- Application services coordinate transactions; route handlers contain no
  trading logic.
- The paper engine must depend on a quote-driven execution policy, not on the
  P4 next-bar-open policy.
- Persistence is an adapter and source of durable audit evidence, not the
  owner of strategy semantics.

## Runtime components

| Component | Responsibility | Persistence boundary |
| --- | --- | --- |
| Provider adapter | Connect, subscribe, normalize, disconnect and report errors | Connection and event audit only |
| Event normalizer | Validate identity, timestamps, sequence and quality | Append normalized events if enabled |
| Paper clock | Order events by explicit causal time and process time | Checkpoint cursor and watermarks |
| Strategy runtime | Build point-in-time contexts, evaluate isolated strategy runs and emit intent | Runtime state/checkpoint |
| Order manager | Validate order identity, lifecycle and cancel requests | Order and status history |
| Risk manager | Independent pre-trade checks and auditable decisions | Risk decision/event history |
| Reservation service | Atomically reserve/release cash and positions | Reservation records and account transaction |
| Execution simulator | Use valid Bid/Ask quotes and produce candidate fills | Fill record only after account commit |
| Paper account ledger | Apply accepted fills atomically and update projections | Append-only ledger and snapshots |
| Recovery manager | Restore verified state without replaying past opportunities | Recovery checkpoint and diagnostics |
| API/application layer | Query state and issue guarded control commands | Uses service transactions |

## P4 reuse principles

P4 modules remain stable. Shared concepts should be extracted only through a
compatibility-preserving migration proposal, not by moving files during P5-01.
The detailed reuse matrix is in this document and is also referenced by
`docs/p5_development_plan.md`.

## P4 reuse matrix

| P4 module/contract | Classification | Current location | P5 use and compatibility note |
| --- | --- | --- | --- |
| Strategy | DIRECT_REUSE | `quant_core/strategies/interfaces.py` | Same evaluation protocol; paper runtime supplies a different clock/context source. |
| StrategyContext | DIRECT_REUSE | `quant_core/strategies/interfaces.py` | Reuse point-in-time invariants; live context needs an adapter over current events. |
| StrategySignal | DIRECT_REUSE | `quant_core/strategies/interfaces.py` | Intent remains separate from paper orders. |
| Indicator | DIRECT_REUSE | `quant_core/research/indicators.py` | Reuse deterministic indicator boundary; no provider access. |
| ResearchDataset | ADAPTER_REQUIRED | `quant_core/research/datasets.py` | Paper runtime needs a rolling point-in-time view, not a static historical snapshot. |
| FixedQuantitySizing | DIRECT_REUSE | `quant_core/backtesting/position_sizing.py` | Safe initial sizing; strategy/account attribution is an additional P5 concern. |
| TargetPositionResolver | EXTENSION_REQUIRED | `quant_core/backtesting/position_sizing.py` | P5 must account for reservations and strategy ownership without changing P4 behavior. |
| MarketOrder | ADAPTER_REQUIRED | `quant_core/backtesting/fills.py` | Preserve identity fields but add a paper-specific command/lifecycle boundary. |
| OrderStatus | ADAPTER_REQUIRED | `quant_core/backtesting/order_models.py` | P4 statuses are retained where compatible; P5 extra states need a separate approved contract. |
| OpeningEvent | BACKTEST_ONLY | `quant_core/backtesting/execution_events.py` | Completed-bar/opening semantics must not drive quote execution. |
| OrderQueue | BACKTEST_ONLY | `quant_core/backtesting/order_queue.py` | Paper order manager needs persistence, reservations and quote-driven transitions. |
| Scheduler | BACKTEST_ONLY | `quant_core/backtesting/scheduler.py` | Realtime clock and provider watermarks have different causal inputs. |
| ExecutionBridge | BACKTEST_ONLY | `quant_core/backtesting/execution_bridge.py` | Do not reuse next-bar-open bridge as a paper simulator. |
| Fill | ADAPTER_REQUIRED | `quant_core/backtesting/fills.py` | Reuse Decimal/cost/audit concepts; add quote identity and paper execution metadata. |
| Commission | DIRECT_REUSE | `quant_core/backtesting/costs.py` | Reuse model Protocol; paper configuration and per-fill policy require approval. |
| Slippage | ADAPTER_REQUIRED | `quant_core/backtesting/costs.py` | P4 reference-open model is not automatically valid for Bid/Ask execution. |
| PortfolioLedger | ADAPTER_REQUIRED | `quant_core/backtesting/ledger.py` | Reuse accounting equations; add durable reservations and shared-account attribution. |
| LedgerEntry | DIRECT_REUSE | `quant_core/backtesting/ledger.py` | Semantic basis is reusable; PostgreSQL append-only persistence is new. |
| PortfolioSnapshot | DIRECT_REUSE | `quant_core/backtesting/ledger.py` | Reuse immutable state shape as a projection; include account version in P5 persistence. |
| PointInTimeValuator | ADAPTER_REQUIRED | `quant_core/backtesting/valuation.py` | Quote marks need freshness/trading-state policy and live data identity. |
| EquityCurveRecorder | BACKTEST_ONLY | `quant_core/backtesting/equity_curve.py` | Paper uses account snapshots/monitoring; it is not a realtime execution clock. |
| Analytics | ADAPTER_REQUIRED | `quant_core/backtesting/analytics.py` | Reuse formulas for snapshots where valid; live monitoring needs incomplete-stream semantics. |
| BacktestResult | BACKTEST_ONLY | `quant_core/backtesting/results.py` | Paper runs need a separate runtime/account report, not a historical result envelope. |
| Run Fingerprint | EXTENSION_REQUIRED | `quant_core/backtesting/identity.py` | Preserve canonical identity ideas and add paper runtime/provider/session identity. |
| Canonical Serialization | DIRECT_REUSE | `quant_core/backtesting/reproducibility.py` | Reuse audit serialization rules; version any P5 event schema extension. |

No row authorizes moving or modifying the P4 implementation. An
`EXTENSION_REQUIRED` or `ADAPTER_REQUIRED` row must receive a compatibility
plan and P4 regression evidence before code changes are made.

## Safety gates

Every paper order must pass, in order: strategy-run state, session state,
quote/data quality, order identity/idempotency, risk checks, reservation, and
execution-policy validation. A failure must produce a durable diagnostic and
must not mutate the account ledger.

The P5 runtime has no live-mode fallback. `LIVE_TRADING_ENABLED` remains false;
any live configuration or broker integration is a separate, explicitly gated
future phase.

## Design review gates

P5-01-02 froze the complete v1 transaction, execution, account, recovery,
reservation, session, kill-switch and checkpoint rules. P5-01-03 may create
only engineering scaffolding; that skeleton is recorded in
`docs/p5_engineering_skeleton.md`. API implementation remains blocked by the
proposed TD-P5-013 contract; limit orders and partial fills remain deferred.
