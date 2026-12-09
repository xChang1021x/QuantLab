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
| P5-01-03 | P5-01-02 | Package skeletons, ports, test fixtures and logging boundaries | Complete; imports/type checks pass with no business side effects. |
| P5-02 | P5-01-03 | Market events, Fake Provider, subscriptions, quality, gaps and session policy | Complete; deterministic quote/event tests and no future/retroactive data. |
| P5-03-01 | P5-02 | Immutable paper-order intent, order, status-event and cancel-command contracts | Complete; Decimal/UTC/identity/status contract tests pass without execution behavior. |
| P5-03-02 | P5-03-01 | Order Manager and account-writer submission boundary | Complete; lifecycle idempotency, accepted-sequence assignment, cancellation boundary and diagnostic tests. |
| P5-03-03 | P5-03-02 | Quote validation and paper execution policy | Complete; point-in-time Bid/Ask qualification, Decimal pricing, model identity and no-Fill decision tests. |
| P5-03-04 | P5-03-03 | Paper Fill contracts and idempotency | Complete; immutable candidate/fact conversion, deterministic identity and process-local duplicate/conflict tests. |
| P5-03-05-01 | P5-03-04 | Execution integration design and transaction-boundary review | Complete; actual component audit, responsibility matrix, atomic commit target, failure/recovery rules and implementation split documented without Python changes. |
| P5-03-05-02 | P5-03-05-01 | Pure-Python execution coordinator boundary | Complete; accepted FIFO orders, quality-gated snapshots, existing policy, Fill contracts and Account Execution Port are connected without account mutation. |
| P5-03-05-03 | P5-03-05-02 | Shared-account execution boundary | Complete for the pure-Python account/risk boundary; durable transaction remains P5-05. |
| P5-03 | P5-03-02 + risk minimum | Paper order lifecycle, quote-driven full fills, cancel and diagnostics | Pure-Python execution boundary complete; durable settlement remains P5-05. |
| P5-04 | P5-03 | Shared account, reservations, attribution, minimum risk and kill switch | Pure-Python boundary complete; durable implementation is P5-05. |
| P5-05-01 | P5-04 | PostgreSQL persistence design review and implementation plan | Complete as documentation; implementation remains gated by approved design blockers. |
| P5-05-02 | P5-05-01 | Technical decision approval and precision/schema freeze | Complete; TD-P5-034 through TD-P5-041 approved; implementation not started. |
| P5-05-03 | P5-05-02 | SQLAlchemy domain models and mappings | Static ORM scope complete; model constraints/import checks pass without side effects. |
| P5-05-04 | P5-05-03 | Ordered Alembic migrations | Closed for approved PostgreSQL 17 Retry 3 migration-verification scope; durable persistence remains separate. |
| P5-05-05 | P5-05-04 | Persistence repositories and identity queries | In progress — P5-05-05-01 design complete, pending human review; implementation not started. |
| P5-05-06 | P5-05-05 | Durable ledger, Fill and normalized projections | Pending; replay and integrity tests pass. |
| P5-05-07 | P5-05-06 | Atomic Account Writer transactions | Pending; lock/version/race and durable FILLED tests pass. |
| P5-05-08 | P5-05-07 | UNKNOWN reconciliation and State-only recovery | Pending; restart/lost-response/mismatch tests pass. |
| P5-05-09 | P5-05-08 | PostgreSQL integration and concurrency tests | Pending; multi-connection scenarios pass. |
| P5-05-10 | P5-05-09 | Final persistence acceptance | Pending human safety and regression review. |
| P5-06 | P5-02/P5-04/P5-05 | Strategy runtime, multi-run isolation, checkpoints and recovery | Restart, exception isolation and P4 regression suites pass. |
| P5-07 | P5-05/P5-06 | REST, WebSocket and React paper workbench | API/UI contract, reconnect and paper-mode labeling tests pass. |
| P5-08 | All prior packages | Long-running, failure, recovery, audit, backup and P4 regression acceptance | Human acceptance; live trading remains disabled. |

## P5-01-03 completed skeleton

The implemented pure-core package is documented in
`docs/p5_engineering_skeleton.md`. At the P5-01-03 baseline it contained only
immutable contracts, Protocol ports, validation helpers, error categories and
a logging boundary; later P5-02 through P5-04 packages added the deterministic
Fake Provider, execution boundary, reservations and pure-Python risk/account
state. Backend repositories, durable ledgers and migrations still wait for later
P5-05 work packages.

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

## P5-02 completed infrastructure

The P5-02 implementation is documented in `docs/p5_market_data_design.md` and
adds only normalized Quote/Trade records, a deterministic Fake Provider,
manual UTC clock, quality/identity/sequence gate, explicit gap watermark and
an implementation of the existing P4 exchange-calendar Protocol. It does not
implement orders, fills, reservations, accounts, persistence or APIs.

## P5-03-01 completed order contracts

The immutable order-domain records and their validation rules are documented in
`docs/p5_execution_design.md`. This package does not assign accepted sequence,
store idempotency keys, mutate status, reserve funds, create fills or connect
to an account writer. Those responsibilities begin in P5-03-02.

## P5-03-02 completed submission boundary

The pure-Python implementation is documented in the P5 execution, accounting
and recovery designs. `PaperOrderManager` evaluates an injected risk-check
port and delegates accepted command handling to the single-account
`InMemoryAccountWriter`. The writer serializes commands with an account-local
lock, assigns `accepted_sequence` only after risk approval, keeps append-only
status history, and provides command, order and client-order idempotency with
identity-conflict detection. It also implements the pending-order cancellation
boundary without creating fills, reservations or ledger entries.

Commit outcomes are explicitly fault-injectable. A result unknown before
acceptance enters reconciliation without acceptance metadata; a result unknown
after acceptance retains `accepted_at` and `accepted_sequence`. Neither case
is success or ordinary rejection, and neither is automatically resubmitted or
resumed. Missing, invalid or failed risk evaluation fails closed at the
pre-acceptance reconciliation boundary.

This package is intentionally not durable: it does not provide PostgreSQL
transactions, restart recovery, cash/position reservations, fills, quote
selection, execution costs, or ledger updates. Those responsibilities remain
in later P5 packages.

## P5-03-05-01 integration design completed

The execution integration review is recorded in
`docs/p5_execution_integration_design.md`. It confirms that P5-03-05-02 must
use an explicit account-execution port and may create only decisions and
candidate/fact values. P5-04 owns shared-account reservations, attribution,
minimum risk and Kill Switch behavior. P5-05 owns durable models,
repositories, migrations, row-lock/version protection, append-only ledger
commit and state-only recovery. No current in-memory Fill Registry result may
be reported as a durable `FILLED` order.

P5-03-05-02 is complete. `PaperExecutionCoordinator` provides the pure
orchestration boundary and `AccountExecutionPort` provides explicit result
classes for accepted-by-port, duplicate, definitely-not-committed, unknown
and identity-conflict outcomes. It never mutates order status or account
state. See `docs/p5_execution_coordinator.md` for the actual contract and
tests.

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

After this package, pause for human review and then resume at `P5-03 — Quote-
driven Paper Trading Engine` on branch `codex/p5-01-paper-trading-architecture`,
at the commit recorded in `docs/development_status.md`.

## P5-03-05-02 final review fixes

The pure coordinator hardening is complete in the implementation boundary:

- acceptance-time quote causality and execution-time freshness/session checks;
- mandatory explicit exchange calendar;
- first-result idempotency for quality/session/provider rejections;
- cancellation-safe account submission evidence and no automatic retry;
- shared process-local attempt storage distinct from the Fill Registry;
- accepted-sequence FIFO blocking before later financial execution;
- QuoteSnapshot identity validation and USD commission enforcement.

The corresponding acceptance scenarios are unit-tested, but this does not
approve P5-04 account reservations or P5-05 durable transactions. The next
implementation must keep the account port as the single writer boundary and
re-read current order/account/strategy/version state inside its transaction.

## P5-03-05-03 completion

Completed the process-local shared USD account boundary: cash and position
reservations, strategy virtual attribution, explicit minimum risk checks,
account-level serialization, Kill Switch cancellation/release, Fill
idempotency and atomic prepare-then-commit projection updates. This package
does not add database models, migrations, durable ledger writes, restart
recovery or an order `FILLED` transition. P5-05 must replace the in-memory
writer boundary with the approved PostgreSQL transaction before durable paper
execution is enabled.

## P5-05-01 persistence design review completed

Reviewed the actual Paper account, order, Fill, reservation, attribution,
minimum-risk, coordinator and recovery contracts. Added the logical entity
disposition, proposed NUMERIC policy, append-only ledger semantics, account-row
lock/version strategy, five transaction sequences, unknown-commit reconciliation
rules and ordered Alembic plan in
`docs/p5_persistence_implementation_plan.md`.

No SQLAlchemy business model, migration or database write was implemented.
P5-05-02 was subsequently frozen by human approval; the remaining work is
implementation and verification of the approved design, not further decision
approval.

## P5-05-02 decision-freeze preparation — historical record

The pre-approval persistence decision review draft is recorded in
`docs/p5_persistence_decision_review.md`. TD-P5-034 through TD-P5-041 are all
`PROPOSED` in that historical draft; the final registry is now approved and
P5-05-03 is now complete for static ORM metadata; the draft
covers field-level schema identity, Decimal precision and quantization,
single-account ledger semantics, retention, PostgreSQL locking/retry,
Alembic ordering, verified projection rebuild and durable execution-attempt
reconciliation.

The actual P5-03/P5-04 pure-Python gaps remain implementation blockers: SELL cash
settlement, pending-to-Filled atomicity, Fill-time account gates, durable
account-wide UNKNOWN blocking, live-context RiskDecision binding and recovery
quality-watermark isolation. These are assigned to P5-05-05 through
P5-05-08 and cannot be marked complete from documentation or in-memory tests.

## P5-05-03 final review fixes

The static model review fixes R5–R12 are complete. The dependency registry,
Attempt payload evidence, runtime checkpoint mapping, account-scoped foreign
keys, ledger/projection constraints, risk input evidence, market-only order
contract and Fill/reservation causality are covered by metadata tests and
`docs/p5_sqlalchemy_model_review_fixes.md`. This does not start P5-05-04;
Alembic and PostgreSQL validation remain the next separately authorized gate.

## P5-05-04-01 completed

Explicit Alembic revisions through `0010_operational_indexes` and offline
schema tests are complete.

## P5-05-04-02 Harness implemented; PostgreSQL verification blocked

The opt-in PostgreSQL 17 migration/schema Harness and online Alembic Connection
injection are implemented. It requires an owned, labeled, loopback-only
temporary database and an explicit destructive-test flag. Docker Desktop's
Linux Engine was unavailable during this run, so PostgreSQL integration is
`NOT_VERIFIED`; no container or database was created or modified. P5-05-05
remains not started.

## P5-05-04-02-A Harness review fixes completed

R13–R18 are complete for the offline scope: target identity and redirection
guards, explicit upgrade/downgrade dispatch, caller-owned transactions,
independent lifecycle fixtures, fingerprint/lifecycle coverage, constraint
evidence and Decimal NUMERIC boundary tests. The executable resource script is
implemented but was not run because Docker Engine is unavailable. Actual
PostgreSQL evidence remains `NOT_VERIFIED`; P5-05-04-02-B is the next
authorized execution package and P5-05-05 remains not started.

## P5-05-04-02-E corrective migration

The offline corrective package adds the independent `0011_numeric_finite_checks`
revision, synchronizes 28 ORM finite-value checks, corrects the two diagnostic
fixtures, and strengthens schema parity normalization. It does not claim
PostgreSQL enforcement. The next gate is a separately authorized PostgreSQL 17
verification of the corrected head; P5-05-05 must not start before that gate.

## P5-05-05-01 Repository Architecture Review

The PostgreSQL 17 Retry 3 migration verification is complete for its approved
scope, but durable repositories remain unimplemented. P5-05-05-01 completed a
documentation-only review of the actual 22-table ORM metadata, pure-Python
Paper runtime, migration chain and test Harness. It produced the Repository
ownership matrix, Domain-to-ORM mapping boundary, Repository contracts,
Unit-of-Work/Transaction A-B design, Decimal/serialization policy, schema-gap
review and acceptance matrix.

Current status:

- P5-05-05-01: `COMPLETED_FOR_DESIGN_SCOPE`
- Repository Design: `READY_FOR_HUMAN_REVIEW`
- P5-05-05-02: `NOT_STARTED`
- Repository Implementation: `NOT_IMPLEMENTED`
- Durable Ledger Runtime: `NOT_IMPLEMENTED`
- Durable Account Transaction Integration: `NOT_VERIFIED`
- PostgreSQL Migration Integration: `VERIFIED_FOR_RETRY_3_SCOPE`
- Alembic Head: `0011_numeric_finite_checks`
- Live Trading: `DISABLED`

The historical pre-freeze sections above are retained for audit. No code or
schema work begins until the Repository Architecture, contracts and Human
Approval Registry are reviewed.

## P5-05-05-01-A Repository design freeze

The project-owner approval gate is complete for design scope. R-REPO-001 to
R-REPO-009 are recorded with their limits; no new TD-P5 decision was created,
TD-P5-013 remains PROPOSED, TD-P5-016/017 remain DEFERRED, and no code, ORM,
migration, SQL, Docker or database operation was authorized.

Next position: P5-05-05-02 READY_FOR_HUMAN_IMPLEMENTATION_APPROVAL. The package
remains unstarted until separately authorized. Command evidence, physical
append-only protection, Durable Commit Handoff and the PostgreSQL runtime
fixture remain explicit gates.
