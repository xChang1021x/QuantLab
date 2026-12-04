# P5 Technical Decisions

## Status vocabulary

- `APPROVED`: explicitly approved by the project decision review.
- `PROPOSED`: recommended for review; not an implementation authorization.
- `DEFERRED`: intentionally postponed to the named work package.

TD-001 through TD-064 remain unchanged in `docs/technical_decisions.md`.

## Core P5 decisions

| ID | Decision | Status | Recommendation / next gate |
| --- | --- | --- | --- |
| TD-P5-001 | Modular monolith | PROPOSED | Keep one local process boundary with ports/adapters; approve in P5-01-02. |
| TD-P5-002 | Provider Adapter | APPROVED | Provider-neutral protocol; no vendor SDK in `quant_core`; vendor choice in P5-02. |
| TD-P5-003 | Real-time event clock | PROPOSED | Single account-writer event loop with explicit UTC causal ordering; freeze precedence in P5-01-02. |
| TD-P5-004 | Market event idempotency/ordering | PROPOSED | Source/event and source/sequence identities, explicit gap diagnostics, no silent repair. |
| TD-P5-005 | Disconnect and gap recovery | PROPOSED | Fail closed, establish new watermark, recover context without retroactive fills. |
| TD-P5-006 | Independent paper execution engine | PROPOSED | New quote-driven simulator; do not reuse BacktestRunner as a real-time engine. |
| TD-P5-007 | Bid/Ask-driven execution | APPROVED | BUY at Ask, SELL at Bid; no Last Trade substitution or invalid quote fill. |
| TD-P5-008 | Single shared USD paper account | APPROVED | Multiple strategies share one account and must compete for one reservation pool. |
| TD-P5-009 | Append-only ledger | PROPOSED | General ledger implementation remains a design item; persistence authority is frozen specifically by TD-P5-032. |
| TD-P5-010 | Minimum pre-trade risk | PROPOSED | Cash/position, quote, session, state, identity and kill-switch checks are mandatory. |
| TD-P5-011 | PostgreSQL persistence | PROPOSED | PostgreSQL is durable audit source; SQLAlchemy/Alembic implementation in P5-05. |
| TD-P5-012 | Recovery and event replay | PROPOSED | Overall recovery architecture remains open; replay semantics are frozen specifically by TD-P5-031. |
| TD-P5-013 | REST and WebSocket | PROPOSED | Application services own commands; WebSocket is observation/sync, not a bypass. |
| TD-P5-014 | Live-trading isolation | PROPOSED | Inherited safety rule: no live path or real credentials; explicit future gate. |

## Detail decisions requiring approval

| ID | Topic | Status | Candidate options | Recommended option and reason |
| --- | --- | --- | --- | --- |
| TD-P5-015 | Market order rule | PROPOSED | newest valid quote / provider last quote / synthetic midpoint | Newest valid side quote; it preserves TD-P5-007 and is auditable. |
| TD-P5-016 | Limit order rule | DEFERRED to P5-03 | implement now / market-only first | Market-only first; limit triggers need queue, liquidity and price-improvement semantics. |
| TD-P5-017 | Partial fills | DEFERRED to P5-03/P5-04 | full-fill only / quote-size partials | Full-fill only first; avoids inventing liquidity before reservations and multi-fill audit are stable. |
| TD-P5-018 | Quote freshness | PROPOSED | fixed seconds / configured per instrument / provider flag only | Explicit versioned policy; exact threshold requires approval and identity inclusion. |
| TD-P5-019 | Quote liquidity | APPROVED | ignore size / cap by displayed size / simulated depth | Unlimited Simulated Liquidity: ignore displayed size, do not consume depth or queue position; this is not a real-liquidity claim. |
| TD-P5-020 | Paper slippage | PROPOSED | zero / fixed bps / configurable model | Configurable model, adverse and recorded once; exact default awaits approval. |
| TD-P5-021 | Paper commission | PROPOSED | zero / P4 model / broker-like schedule | Reuse P4 model interface with explicit paper configuration; no vendor schedule yet. |
| TD-P5-022 | Order priority | PROPOSED | FIFO created time / strategy priority / manual priority | FIFO `(accepted_at, order_id)` for determinism; strategy priority requires governance. |
| TD-P5-023 | Cash reservation | PROPOSED | reserve at risk approval / reserve at fill / per-strategy bucket | Reserve at acceptance in the account writer; prevents shared-cash overcommit. |
| TD-P5-024 | Position reservation | PROPOSED | reserve at acceptance / reserve at fill | Reserve sell quantity at acceptance; prevents oversell across strategies. |
| TD-P5-025 | Strategy attribution | PROPOSED | account net only / virtual ownership / explicit allocation ledger | Explicit virtual ownership with account ledger authority; safest conflict diagnosis. |
| TD-P5-026 | Target conflict | PROPOSED | net all strategies / reject cross-owner action / manual transfer | Reject cross-owner control by default; no implicit liquidation. |
| TD-P5-027 | Settlement model | PROPOSED | immediate internal / T+1/T+2 simulation | Immediate internal accounting initially, clearly not real settlement. |
| TD-P5-028 | Session policy | PROPOSED | regular only / extended sessions / provider-defined | Regular session only first; fewer hidden liquidity assumptions. |
| TD-P5-029 | Kill switch | PROPOSED | pause new orders / cancel pending / force flat | Pause new orders and strategies; no automatic liquidation; cancel semantics need approval. |
| TD-P5-030 | Transaction boundary | APPROVED | single writer / row locks / optimistic only | Single Account Writer with PostgreSQL row lock/version protection; no balance-check and reserve split. |
| TD-P5-031 | Recovery policy | APPROVED | replay all / state-only replay / manual reset | State-only Replay with fail-closed verification; no historical order, fill, fee or ledger replay. |
| TD-P5-032 | Persistence source of truth | APPROVED | memory / database projections / append-only ledger | Append-only Durable Ledger plus Verified Projections; snapshots never replace history. |
| TD-P5-033 | Runtime checkpoint | PROPOSED | event cursor only / cursor plus context hash / full state | Cursor, watermarks, versions and context hash; full state remains ledger-derived. |

## Human decision checklist

P5-01-02 has frozen liquidity, order scope, transaction boundary, recovery
replay semantics and persistence authority. It still must answer: exact quote
freshness threshold; same-time event precedence; market-order delay and quote
selection; FIFO details; reservation amounts and buffer; strategy ownership and
transfer; settlement wording; regular versus extended sessions; kill-switch
cancellation/recovery; calendar and clock anomalies; unknown commit-result
reconciliation; commission/slippage defaults; and checkpoint content. Until
those details are approved, they are not implementation permission.
