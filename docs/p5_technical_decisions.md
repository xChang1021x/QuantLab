# P5 Technical Decisions

## Status vocabulary

- `APPROVED`: explicitly approved by the project decision review.
- `PROPOSED`: recommended for review; not an implementation authorization.
- `DEFERRED`: intentionally postponed to the named work package.

TD-001 through TD-064 remain unchanged in `docs/technical_decisions.md`.

## Core P5 decisions

| ID | Decision | Status | Recommendation / next gate |
| --- | --- | --- | --- |
| TD-P5-001 | Modular monolith | APPROVED | Keep one local process boundary with ports/adapters; no unnecessary microservices. |
| TD-P5-002 | Provider Adapter | APPROVED | Provider-neutral protocol; no vendor SDK in `quant_core`; vendor choice in P5-02. |
| TD-P5-003 | Real-time event clock | APPROVED | UTC-aware causal clock; account writer assigns increasing account sequence and fails closed on uncertainty. |
| TD-P5-004 | Market event idempotency/ordering | APPROVED | Provider/event/sequence identity, immutable payload identity, explicit gaps and no stale overwrite. |
| TD-P5-005 | Disconnect and gap recovery | APPROVED | Stop affected execution, establish a new watermark, recover context only and remain paused until verified. |
| TD-P5-006 | Independent paper execution engine | APPROVED | New quote-driven simulator; BacktestRunner remains historical-only. |
| TD-P5-007 | Bid/Ask-driven execution | APPROVED | BUY at Ask, SELL at Bid; no Last Trade substitution or invalid quote fill. |
| TD-P5-008 | Single shared USD paper account | APPROVED | Multiple strategies share one account and must compete for one reservation pool. |
| TD-P5-009 | Append-only ledger | APPROVED | Durable immutable ledger entries are the financial audit trail. |
| TD-P5-010 | Minimum pre-trade risk | APPROVED | Cash/position, quote, session, state, identity and kill-switch checks are mandatory. |
| TD-P5-011 | PostgreSQL persistence | APPROVED | PostgreSQL stores durable audit facts; SQLAlchemy/Alembic implementation is P5-05. |
| TD-P5-012 | Recovery and event replay | APPROVED | Recovery uses State-only Replay and never re-triggers historical side effects. |
| TD-P5-013 | REST and WebSocket | PROPOSED | Application services own commands; WebSocket is observation/sync, not a bypass. |
| TD-P5-014 | Live-trading isolation | APPROVED | Paper components have no live fallback, real credentials or real order path. |

## Detail decisions requiring approval

| ID | Topic | Status | Candidate options | Recommended option and reason |
| --- | --- | --- | --- | --- |
| TD-P5-015 | Market order rule | APPROVED | newest valid quote / provider last quote / synthetic midpoint | Use the newest valid Bid/Ask; 0 ms simulated delay; no Last Trade or midpoint substitution. |
| TD-P5-016 | Limit order rule | DEFERRED to P5-03 | implement now / market-only first | Market-only first; limit triggers need queue, liquidity and price-improvement semantics. |
| TD-P5-017 | Partial fills | DEFERRED to P5-03/P5-04 | full-fill only / quote-size partials | Full-fill only first; avoids inventing liquidity before reservations and multi-fill audit are stable. |
| TD-P5-018 | Quote freshness | APPROVED | fixed seconds / configured per instrument / provider flag only | Versioned default maximum age is 3 seconds, measured from `available_at` to processing time. |
| TD-P5-019 | Quote liquidity | APPROVED | ignore size / cap by displayed size / simulated depth | Unlimited Simulated Liquidity: ignore displayed size, do not consume depth or queue position; this is not a real-liquidity claim. |
| TD-P5-020 | Paper slippage | APPROVED | zero / fixed bps / configurable model | Configurable adverse model with a default of 10 bps, applied once and recorded. |
| TD-P5-021 | Paper commission | APPROVED | zero / P4 model / broker-like schedule | Pluggable `CommissionModel` with `ZeroCommissionModel` default and 0 USD per fill. |
| TD-P5-022 | Order priority | APPROVED | FIFO created time / strategy priority / manual priority | FIFO by account-assigned `accepted_sequence`, then `order_id`. |
| TD-P5-023 | Cash reservation | APPROVED | reserve at risk approval / reserve at fill / per-strategy bucket | Reserve at acceptance: quantity × Ask × (1 + 10 bps) + maximum commission. |
| TD-P5-024 | Position reservation | APPROVED | reserve at acceptance / reserve at fill | Reserve sell quantity at acceptance; available position excludes active reservations. |
| TD-P5-025 | Strategy attribution | APPROVED | account net only / virtual ownership / explicit allocation ledger | Strategy-level virtual positions with account ledger as financial authority. |
| TD-P5-026 | Target conflict | APPROVED | net all strategies / reject cross-owner action / manual transfer | Reject cross-owner control; only separately audited manual transfer may change attribution. |
| TD-P5-027 | Settlement model | APPROVED | immediate internal / T+1/T+2 simulation | Immediate internal accounting; not a real securities settlement or broker buying-power model. |
| TD-P5-028 | Session policy | APPROVED | regular only / extended sessions / provider-defined | 09:30–16:00 `America/New_York`, explicit calendar, no automatic next-session queue. |
| TD-P5-029 | Kill switch | APPROVED | pause new orders / cancel pending / force flat | Stop new orders, pause strategies, cancel pending orders, release reservations, never force flat or auto-resume. |
| TD-P5-030 | Transaction boundary | APPROVED | single writer / row locks / optimistic only | Single Account Writer with PostgreSQL row lock/version protection; no balance-check and reserve split. |
| TD-P5-031 | Recovery policy | APPROVED | replay all / state-only replay / manual reset | State-only Replay with fail-closed verification; no historical order, fill, fee or ledger replay. |
| TD-P5-032 | Persistence source of truth | APPROVED | memory / database projections / append-only ledger | Append-only Durable Ledger plus Verified Projections; snapshots never replace history. |
| TD-P5-033 | Runtime checkpoint | APPROVED | event cursor only / cursor plus context hash / full state | Store account/strategy versions, event identity/sequence, watermarks, session, context hash and checkpoint version. |

## Human decision checklist

P5-01-02 Final Technical Decision Freeze has approved all P5 transaction,
execution, account, recovery and checkpoint parameters except the REST and
WebSocket API contract. TD-P5-013 remains `PROPOSED` and must be reviewed
before API implementation. Limit orders and partial fills remain explicitly
deferred by TD-P5-016 and TD-P5-017.
