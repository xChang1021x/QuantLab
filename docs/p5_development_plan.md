# P5 Development Plan

## Workflow

Each work package follows:

```text
Inspect → Plan → Implement → Test → Review → Repair → Verify → Document → Commit
```

P5 implementation starts after the completed P5-01-02 freeze. A deterministic
Fake Provider is preferred before any vendor evaluation. No package may enable
live trading.

## Work packages

| Package | Depends on | Scope | Completion gate |
| --- | --- | --- | --- |
| P5-01-01 | P4 closure | Architecture review and complete design | This document set committed; decision statuses explicit. |
| P5-01-02 | P5-01-01 | Review and approve/freeze proposed TDs | Complete; all transaction, execution, account, recovery and checkpoint rules frozen except API contract. |
| P5-01-03 | P5-01-02 | Package skeletons, ports, test fixtures and logging boundaries | Next after human confirmation; imports/type checks pass with no business side effects. |
| P5-02 | P5-01-03 | Market events, Fake Provider, subscriptions, quality, gaps and session policy | Deterministic quote/event tests and no future/retroactive data. |
| P5-03 | P5-02 + risk minimum | Paper order lifecycle, quote-driven full fills, cancel and diagnostics | Ask/Bid, freshness, idempotency, reservation and ledger tests pass. |
| P5-04 | P5-03 | Shared account, reservations, attribution, minimum risk and kill switch | Cash competition and strategy conflict scenarios pass. |
| P5-05 | P5-04 | SQLAlchemy models, repositories, Alembic, transaction and recovery persistence | Migrations and PostgreSQL integration pass with no destructive operations. |
| P5-06 | P5-02/P5-04/P5-05 | Strategy runtime, multi-run isolation, checkpoints and recovery | Restart, exception isolation and P4 regression suites pass. |
| P5-07 | P5-05/P5-06 | REST, WebSocket and React paper workbench | API/UI contract, reconnect and paper-mode labeling tests pass. |
| P5-08 | All prior packages | Long-running, failure, recovery, audit, backup and P4 regression acceptance | Human acceptance; live trading remains disabled. |

## P5-01-03 expected skeleton

No files are created by P5-01-01. After approval, likely pure-core packages are
`quant_core/paper/market_events.py`, `clock.py`, `orders.py`, `account.py`,
`risk.py`, `execution.py`, and `recovery.py`; exact names must follow the
approved dependency design. Backend repositories and migrations wait for
P5-05.

## Independent acceptance scenarios

1. **Cash competition:** A and B each request 8,000 from 10,000; one full
   reservation at most, deterministic priority, explicit rejection.
2. **Stale quote:** no fill or ledger mutation; diagnostic recorded.
3. **Missing Bid/Ask:** Last Trade is not substituted.
4. **Duplicate fill:** no repeated cash, fee, quantity or P&L mutation; conflict
   IDs fail closed.
5. **Commit failure:** no false success; reconciliation-required state.
6. **Restart:** filled orders, pending orders and reservations restore once.
7. **Strategy conflict:** one strategy cannot liquidate another's attributed
   shares without approved transfer.
8. **Gap recovery:** context may recover, but missed fills are not backdated.
9. **Cancel:** remaining reservation releases and history remains immutable.
10. **P4 regression:** Golden, Runner and reproducibility tests remain green.

## Human approval gates

P5-01-02 has frozen Unlimited Simulated Liquidity, the v1 market-order/full-
fill-or-reject scope, 0 ms processing delay, 3-second quote freshness, 10 bps
adverse slippage, zero-USD commission, accepted-sequence FIFO, acceptance-time
cash/position reservations, strategy virtual attribution, immediate internal
accounting, regular-session execution, Kill Switch behavior, reconciliation
handling, State-only Replay, the Append-only Durable Ledger source of truth and
the Runtime Checkpoint fields. TD-P5-013 remains proposed; real provider
selection and credentials are later gates.

## Recovery position

After this package, resume at `P5-01-03 — Module Infrastructure and Engineering
Skeleton` on branch `codex/p5-01-paper-trading-architecture`, at the commit
recorded in `docs/development_status.md`.
