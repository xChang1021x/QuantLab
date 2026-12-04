# P5 Paper Trading Architecture

## Status and scope

This document is the P5-01-01 architecture baseline. It is a design artifact;
it does not implement paper trading, add business tables, connect a provider,
or expose a new API. The only P5 decisions already approved before this
document are TD-P5-002, TD-P5-007, and TD-P5-008. Other choices below are
`PROPOSED` or `DEFERRED` until P5-01-02.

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

## Safety gates

Every paper order must pass, in order: strategy-run state, session state,
quote/data quality, order identity/idempotency, risk checks, reservation, and
execution-policy validation. A failure must produce a durable diagnostic and
must not mutate the account ledger.

The P5 runtime has no live-mode fallback. `LIVE_TRADING_ENABLED` remains false;
any live configuration or broker integration is a separate, explicitly gated
future phase.

## Design review gates

P5-01-02 must freeze at least: event precedence, quote freshness, market-order
semantics, partial-fill behavior, strategy position attribution, target
conflict handling, reservation transaction boundary, recovery policy, and kill
switch behavior. P5-01-03 may create only engineering scaffolding after those
decisions are approved.
