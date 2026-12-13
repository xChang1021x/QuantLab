# P5-05 PostgreSQL Persistence Implementation Plan

> Historical-status note: Sections 1–13 record the P5-05-01 design review
> before final approval. Their `PROPOSED` labels describe that pre-freeze
> state. The owner approved TD-P5-034 through TD-P5-041 on 2026-12-08; the
> current frozen baseline is in Section 16 and
> `docs/p5_persistence_final_freeze.md`. Approval does not authorize models,
> migrations, database writes or runtime trading.

## 1. Review scope and current implementation

This document is the P5-05-01 design review output. It is an implementation
plan, not a schema migration and not an approval to create business ORM models.
It is based on the actual code at the review baseline:

- `PaperOrderIntent`, `PaperOrder` and `PaperOrderStatusEvent` are immutable
  in-process order contracts.
- `PaperFillCandidate` and `PaperFill` are immutable Fill contracts;
  `InMemoryFillRegistry` is process-local identity evidence only.
- `SharedPaperAccountWriter` owns the current in-memory account projection,
  reservations, strategy attribution, minimum risk boundary and Kill Switch.
- `ReservationBook` and `StrategyAttributionBook` are synchronous value/state
  helpers called under the shared account writer lock.
- `PaperExecutionCoordinator` produces candidates and calls an explicit
  `AccountExecutionPort`; it does not own durable financial state.
- `RiskDecision` contains deterministic audit identity fields, but there is no
  durable risk-decision repository yet.
- `RuntimeCheckpoint` is the existing checkpoint value contract. There is no
  persistence adapter for it.
- `migrations/versions/0001_baseline.py` is an empty Alembic baseline. No
  business table exists in the repository or may be assumed to exist in the
  P1 PostgreSQL database.

The design preserves the approved rules: one USD long-only account, immediate
internal accounting, acceptance-time reservations, FIFO by account-assigned
`accepted_sequence`, Bid/Ask execution, unlimited simulated liquidity, full
fill or reject, append-only ledger source of truth, Single Account Writer and
State-only Recovery.

No Python business code, SQLAlchemy model, migration, `.env`, Docker Volume or
database data was changed by P5-05-01.

## 1.1 P5-03/P5-04 acceptance gap review

The current pure-Python boundary is not equivalent to durable acceptance:

| Review item | Status | Finding / P5-05 prerequisite |
| --- | --- | --- |
| Order, Fill and projection lifecycle | `PARTIALLY_IMPLEMENTED` | `SharedPaperAccountWriter.submit_fill()` mutates the in-memory cash/position projection but deliberately leaves the order `PENDING`; a later in-memory cancel can therefore observe a pending order after financial effects. Durable Fill must atomically append Fill, ledger, reservation consumption, projection and `FILLED`. |
| SELL cash and commission | `NOT_IMPLEMENTED` | The current in-memory SELL branch reduces position and attribution but does not credit sale proceeds or debit commission in `next_cash`. This blocks durable Fill integration until explicitly fixed. |
| Fill account gates | `PARTIALLY_IMPLEMENTED` | `submit_fill()` rechecks order, identity and reservation, but does not recheck enabled/halted/Kill Switch state. P5-05 must define the authoritative transaction-time execution gate. |
| UNKNOWN / identity-conflict financial blocking | `PARTIALLY_IMPLEMENTED` | The Coordinator blocks unresolved attempt results, but the shared writer has no durable attempt/reconciliation store and `submit_fill()` does not itself resolve an execution attempt. Durable Account Writer must fail closed on unresolved attempt identity. |
| Minimum risk connection | `PARTIALLY_IMPLEMENTED` | `MinimumRiskChecker` is independently testable. `SharedPaperAccountWriter` accepts an externally supplied approved `RiskDecision` and validates audit identity, but does not invoke the checker with a live account/session/quote context. P5-05 must persist and transactionally bind the decision to the accepted command. |
| In-memory atomicity | `PARTIALLY_IMPLEMENTED` | Prepare-then-commit protects most Fill failures, but a failure after projection assignment and before reservation transition could leave partial state. Durable transaction must make all effects one database commit. |
| Quote recovery and execution qualification | `VERIFIED` at Coordinator boundary | Coordinator checks ACTIVE provider snapshots, acceptance-time causality, quality and session rules. Durable persistence must store the evidence and must not treat historical quality as a current execution grant. |
| Durable ledger / restart recovery | `NOT_IMPLEMENTED` | No business SQLAlchemy model, repository, ledger, restart replay or reconciliation adapter exists. |

These are implementation prerequisites, not silently repaired in this
documentation-only task. P5-05-02 must either implement the explicit fixes in
its scope or block durable Fill work until they are resolved.

## 2. Entity disposition

The following is the proposed P5-05 logical model. `Required` means required by
the first durable paper-account implementation; it does not mean that the
table is already approved for creation. All business tables depend on the
empty `0001_baseline` revision and must be introduced through reviewed
Alembic revisions.

| Entity | Disposition and responsibility | Primary key and foreign keys | Required uniqueness/checks/indexes | Append/update policy | Current Python correspondence | Retention |
| --- | --- | --- | --- | --- | --- | --- |
| `paper_accounts` | Required. Durable shared USD account aggregate and version gate. | `account_id TEXT`; no business FK. | `currency = 'USD'`; non-negative cash; `account_version >= 0`; one row per account. Index status/state. | Current state is updated under row lock; state changes are audited in events. | `AccountId`, `PaperAccountSnapshot`, `SharedPaperAccountWriter`. | Current row retained while account exists; history comes from ledger/events. |
| `paper_orders` | Required. Durable order identity, lifecycle and acceptance metadata. | `order_id TEXT`; FKs to account, strategy run and instrument. | Unique `client_order_id`; unique `(account_id, command_id)`; positive quantity; market-only v1; valid side/status; acceptance fields paired. Index `(account_id, status, accepted_sequence)`, client ID and strategy/time. | Current status may update only through an append-only status event in the same transaction; identity/content is immutable. | `PaperOrderIntent`, `PaperOrder`. | Indefinite audit retention; archive only under an approved policy. |
| `paper_order_status_history` | Required. Append-only lifecycle transition and diagnostic history. | `status_event_id TEXT`; FK order and account. | Unique event ID; transition validity enforced by service and check-compatible status values; occurrence time UTC. Index order/time and account/time. | INSERT only. No update/delete. | `PaperOrderStatusEvent`, `InMemoryAccountWriter.status_history`. | Indefinite. |
| `paper_fills` | Required. Immutable durable execution fact, one full Fill per v1 order. | `fill_id TEXT`; FKs order, account, strategy run, instrument and market event/quote identity. | Unique Fill ID; v1 unique order success; positive quantity/price; USD commission; `executed_at >= accepted_at`; immutable model/policy identities. Index account/time, order and quote event. | INSERT only. No update/delete. | `PaperFill`, `PaperFillCandidate`; never `InMemoryFillRegistry` as source of truth. | Indefinite audit retention. |
| `paper_cash_reservations` | Required. Durable BUY reservation lifecycle. | `reservation_id TEXT`; FKs account, order, strategy run. | Unique order/reservation identity; positive original amount; `0 <= remaining <= original`; one active cash reservation per order. Index account/status and order. | Insert once; status/remaining may transition only in the owning account transaction with an append-only reservation event or versioned row update. | `Reservation`, `ReservationKind.CASH`, `ReservationStatus`. | Retain consumed/released history; active rows must be recoverable. |
| `paper_position_reservations` | Required. Durable SELL quantity reservation and strategy ownership gate. | `reservation_id TEXT`; FKs account, order, strategy run, instrument. | Unique order/reservation identity; positive quantity; remaining bounds; one active position reservation per order. Index account/instrument/status and strategy/time. | Same controlled lifecycle as cash reservations; no silent release. | `Reservation`, `ReservationKind.POSITION`, `StrategyAttributionBook`. | Retain terminal history; active rows required for recovery. |
| `paper_ledger_entries` | Required. Append-only financial fact and sole durable source of truth. | `ledger_entry_id TEXT`; FKs account, optional fill/order, strategy run, instrument. | Unique ledger ID; unique Fill ID for v1 financial effect; signed deltas; no all-zero entry; account version monotonic within account. Index account/version, fill and event time. | INSERT only. No update/delete. | No durable Python object yet; derived from `PaperFill` plus P4 ledger semantics. | Indefinite; archival requires a separate approved policy and verifiable archive. |
| `paper_account_snapshots` | Required. Verifiable projection checkpoint, never financial authority. | `snapshot_id TEXT`; FK account, optional checkpoint. | Unique `(account_id, account_version)`; non-negative cash/positions; snapshot identity and hash. Index account/version/time. | INSERT only. Never overwrite a prior version. | `PaperAccountSnapshot`. | Periodic snapshots may be retained by policy, but enough history must remain to support audit/rebuild verification. |
| `risk_decisions` | Required for durable pre-trade audit. | `decision_id TEXT`; FKs account, order, strategy run, optional input event/snapshot. | Unique decision ID; identity fields must match order; immutable result/rule/input snapshot/event time. Index account/order/time and result. | INSERT only. | `RiskDecision`, `MinimumRiskChecker`, `RiskEvaluationContext`. | Indefinite while related order/account audit exists. |
| `risk_events` | Required for account-level risk gates and Kill Switch audit. | `risk_event_id TEXT`; FK account, optional order/strategy run. | Unique event ID; allowed event type; UTC event time; immutable diagnostic. Index account/time/type. | INSERT only. | `KillSwitchController`, `Diagnostic`, risk/quality/session diagnostics. | Indefinite audit retention. |
| `instruments` | Required reference table before durable orders/fills/events. | Stable `instrument_id TEXT`; no required business FK. | Unique `(exchange, symbol)`; canonical non-empty values. Index exchange/symbol. | Reference corrections require controlled versioned change; identity is immutable. | `Instrument`. | Retain as long as referenced; never delete referenced identity. |
| `strategies` | Required reference table if strategy attribution is persisted. | `strategy_id TEXT`; no required business FK. | Unique strategy identity/version; immutable version fingerprint. Index name/version. | New versions insert new identity; no destructive overwrite. | No complete current object; `strategy_run_id` currently carries runtime identity. | Retain referenced versions indefinitely. |
| `strategy_runs` | Required for strategy ownership and risk/audit FKs. | `strategy_run_id TEXT`; FKs account and strategy. | Unique run identity; account ownership immutable; lifecycle/status checks. Index account/status/time. | Lifecycle fields may update through audited events; attribution identity is immutable. | `StrategyRunId`, `PaperOrderIntent`, `StrategyPositionSnapshot`. | Retain all referenced runs and their configuration identity. |
| `market_data_events` | Required for durable quote provenance and Fill references. | `market_event_id TEXT`; FK instrument. | Unique `(source, event_id)` and `(source, instrument, source_sequence)`; `available_at >= event_time` and `received_at`; UTC timestamps. Index instrument/available time, source/sequence and quote ID. | INSERT only; duplicate payload is idempotent, conflicting payload is rejected. | `MarketEvent`, `PaperQuote`, `MarketEventAssessment`, `QuoteSnapshot`. | Retain at least all events referenced by fills and recovery watermarks; broader raw retention needs a later policy. |
| `strategy_runtime_checkpoints` | Required for strategy cursor/context recovery. | `checkpoint_id TEXT`; FKs account and strategy run. | Unique `(strategy_run_id, checkpoint_version)`; non-negative source sequence; valid watermark ordering; context hash. Index run/version and source/sequence. | INSERT-only checkpoint history; latest pointer may be a projection. | `RuntimeCheckpoint`. | Retain checkpoints needed for restart audit; archive only by approved policy. |
| `recovery_checkpoints` | Required for account/application recovery phase, distinct from strategy cursor. | `recovery_checkpoint_id TEXT`; FK account, optional strategy run. | Unique checkpoint identity; phase/status and verification result required; no resume when unverified. Index account/status/time. | INSERT only for attempts/results; current recovery phase is a projection. | `RecoveryStatus`, `RecoveryResult`, `RuntimeCheckpoint` fields. | Indefinite while unresolved; resolved history retained. |
| `system_events` | Required for provider disconnects, gaps, recovery, operator control and exceptional system audit. | `system_event_id TEXT`; optional FKs account, instrument, strategy run. | Unique event ID; event type, source, UTC time and diagnostic required. Index account/time, source/type. | INSERT only. | `MarketDataQualityGate`, `MarketDataConnectionState`, `Diagnostic`, recovery/kill-switch operations. | Indefinite audit retention; archival requires approval. |

No separate `ledger_accounts`, `double_entry_lines` or `quote_cache` table is
introduced in v1. Their responsibilities are either the shared account row,
the signed Fill-linked ledger entry, or the immutable market-event store. A
future multi-currency, financing or broker-settlement design may require a
different journal model and must be separately approved.

## 3. Financial precision proposal

The current Python contracts use `Decimal` and do not freeze a PostgreSQL
precision/scale. The following is therefore a **PROPOSED implementation
baseline**, not a new approved TD:

| Value | Proposed PostgreSQL type | Meaning |
| --- | --- | --- |
| USD cash, cash delta, reservation amount | `NUMERIC(38,10)` | Signed cash facts and non-negative reservation balances. |
| Execution/reference/mark price | `NUMERIC(38,10)` | Unadjusted USD price values. |
| Quantity and position quantity | `NUMERIC(38,10)` | Positive order and long-only position quantities, allowing fractional shares. |
| Commission and fee delta | `NUMERIC(38,10)` | USD commission; currency remains explicit. |
| Slippage amount | `NUMERIC(38,10)` | Price/cash slippage amount when persisted. |
| Slippage bps | `NUMERIC(12,6)` | Model parameter only; never a float. |
| Average cost | `NUMERIC(38,10)` | Derived USD cost basis per unit. |
| Realized/unrealized PnL | `NUMERIC(38,10)` | Signed USD accounting values. |

The proposed rules are:

1. Python `Decimal` remains the calculation type. No float conversion is
   allowed in the application or ORM boundary.
2. Intermediate multiplication, cost basis and PnL calculations are not
   rounded. PostgreSQL `NUMERIC` arithmetic is exact for values within the
   selected bounds.
3. Persistence uses an explicit versioned quantization policy. The recommended
   mode is `ROUND_HALF_EVEN` at the final persistence boundary only.
4. Integer-digit overflow, NaN, Infinity, negative values where forbidden and
   values outside the approved scale must fail closed before commit. No silent
   truncation is permitted.
5. If final-boundary quantization changes a financial fact, the policy version
   and original Decimal representation must be auditable, or the operation
   must be rejected. This choice requires human approval before models exist.

The precision, scale, quantization and overflow policy are open P5-05 approval
items. They must not be inferred from the current in-memory Decimal behavior.

## 4. Append-only ledger semantics

`paper_ledger_entries` is the sole durable financial fact source. The account
row, reservation rows and account snapshots are projections that must be
rebuildable and verifiable from ledger and immutable event history.

Proposed fields:

```text
ledger_entry_id       stable immutable identity
account_id             shared USD account
fill_id                source Fill identity, unique for v1 financial effect
order_id               source order identity
strategy_run_id        attribution identity
instrument_id          canonical instrument
entry_type             BUY, SELL, FEE, or ADJUSTMENT (ADJUSTMENT deferred)
quantity_delta         signed position delta
cash_delta             signed net cash movement
fee_delta              non-negative fee component in USD
realized_pnl_delta     signed realized PnL component
event_time             business event time, UTC
recorded_at            durable recording time, UTC
account_version        version after the account transaction
idempotency_key        deterministic command/fill identity
```

For v1 a single Fill-linked account transition row is sufficient; a separate
double-entry journal is not required because the approved account is a single
USD long-only cash account with no financing, margin, liabilities or external
settlement legs. The signed invariants are:

- BUY: `quantity_delta = +quantity` and
  `cash_delta = -(quantity × execution_price + commission)`;
- SELL: `quantity_delta = -quantity` and
  `cash_delta = quantity × execution_price - commission`;
- `fee_delta = commission`, and the realized PnL delta follows the approved
  moving-average cost basis;
- no ledger entry may be all-zero, and a Fill cannot produce a second
  financial entry.

The ledger insert, Fill identity insert, reservation consumption and account
version update occur in one transaction. A duplicate Fill returns the original
fact without another ledger entry. A conflicting Fill or ledger identity
fails closed. Any projection mismatch pauses the account and creates a
reconciliation/system event; it is never repaired by editing a ledger row.

## 5. PostgreSQL concurrency and lock order

The durable adapter retains TD-P5-030:

1. A Single Account Writer serializes commands for an account in the
   application process.
2. The database transaction locks the `paper_accounts` row with
   `SELECT ... FOR UPDATE` before reading available cash, positions,
   reservations or the next accepted sequence.
3. It then locks the target order and all target reservation rows in
   deterministic identity order. Kill Switch scans pending orders in
   `accepted_sequence, order_id` order under the same account lock.
4. It checks `account_version` and updates it with a version predicate. A
   zero-row update rolls back and can be retried a bounded number of times for
   a known concurrency/deadlock error using the same command identity.
5. No provider, clock or user callback is awaited while the transaction is
   open.

`READ COMMITTED` plus the account row lock is the proposed minimum isolation
level. `SERIALIZABLE` is not required for the first account aggregate if all
  writes follow the lock order, but PostgreSQL integration tests must prove
  that assumption. Deadlock/serialization failures may receive a bounded,
  deterministic retry; validation failures and unknown commit results must not
  be blindly retried. Concurrent BUY, SELL, Fill, Cancel and Kill Switch
  commands all serialize on the same account row before resource checks.

Same-Fill concurrency uses the account lock and a unique Fill constraint:
identical content returns the original Fill/ledger result, while different
content returns an identity conflict. Cancel and Fill race on the account then
order lock; the first committed terminal transition wins and the second sees
the current state without changing financial facts.

## 6. Atomic transaction designs

### A. Submit Order + Reservation

```mermaid
sequenceDiagram
    participant W as Single Account Writer
    participant DB as PostgreSQL
    W->>DB: BEGIN READ COMMITTED
    W->>DB: SELECT paper_accounts FOR UPDATE
    W->>DB: Check command/order/client identity
    W->>DB: SELECT active reservations and account version
    W->>DB: Validate risk, quote, session, limits and account state
    W->>DB: INSERT order/status/risk decision
    W->>DB: INSERT cash or position reservation
    W->>DB: UPDATE account version with version predicate
    W->>DB: COMMIT
    DB-->>W: accepted + original sequence
```

Before commit, all checks and reservation capacity are evaluated under the
account lock. Any failure rolls back all inserts and returns a deterministic
rejection. An unknown commit returns `RECONCILIATION_REQUIRED` and does not
create a second command identity.

### B. Cancel Order + Reservation Release

```mermaid
sequenceDiagram
    participant W as Single Account Writer
    participant DB as PostgreSQL
    W->>DB: BEGIN
    W->>DB: Lock account, target order and reservation
    W->>DB: Check command identity and current PENDING state
    W->>DB: Append CANCELLED status event
    W->>DB: Mark/release reservation and update account version
    W->>DB: COMMIT
    DB-->>W: cancellation result
```

An already cancelled command is idempotent. A Fill that won the race makes
cancel a non-success without releasing consumed resources. No partial status
or reservation release is visible after rollback.

### C. Fill + Ledger + Account Projection + FILLED

```mermaid
sequenceDiagram
    participant C as Coordinator
    participant W as Single Account Writer
    participant DB as PostgreSQL
    C->>W: Submit original PaperFill candidate
    W->>DB: BEGIN
    W->>DB: Lock account, order and reservation
    W->>DB: Check Fill identity, order PENDING, reservation and risk state
    W->>DB: INSERT immutable paper_fill
    W->>DB: INSERT one Fill-linked ledger entry
    W->>DB: Consume reservation and update account projection/version
    W->>DB: Append FILLED status event
    W->>DB: COMMIT
    DB-->>W: durable committed result
    W-->>C: account result after commit
```

The order becomes `FILLED` only in this same durable transaction. Any error
rolls back Fill, ledger, projection, reservation and status together. A
process-local `COMMITTED` result from the current in-memory writer is not this
durable state.

### D. Kill Switch + Pending Cancellation + Reservation Release

```mermaid
sequenceDiagram
    participant O as Operator/Control
    participant W as Single Account Writer
    participant DB as PostgreSQL
    O->>W: Activate Kill Switch
    W->>DB: BEGIN
    W->>DB: Lock account
    W->>DB: Mark Kill Switch active / append risk event
    W->>DB: Lock pending orders and reservations in FIFO order
    W->>DB: Append cancellation events and release reservations
    W->>DB: Increment account version
    W->>DB: COMMIT
    DB-->>W: stopped account state
```

No Fill is force-created and no position is liquidated. A concurrent Fill
either commits before the account lock and is included as completed history,
or observes the active/terminal state and is rejected. Unknown commit leaves
the account stopped and requires reconciliation.

### E. Unknown Commit Reconciliation

```mermaid
sequenceDiagram
    participant R as Reconciliation Worker
    participant DB as PostgreSQL
    R->>DB: Lock account and load original command identity
    R->>DB: Query order, status history, Fill and ledger identity
    R->>DB: Compare account version and reservation state
    alt Original transaction committed
        DB-->>R: Restore original result; no new side effect
    else Definitively not committed
        DB-->>R: Verify no original identity exists
        R->>DB: Retry original command identity only
    else Still unknown or inconsistent
        DB-->>R: Keep RECONCILIATION_REQUIRED and paused
    end
```

Reconciliation never creates a new Fill ID, recomputes slippage/commission or
replays a historical order. It records the diagnostic and requires an
explicit controlled resolution before normal execution resumes.

## 7. Unknown commit and State-only Recovery

The durable reconciliation query order is:

1. command identity and idempotency record;
2. `order_id` plus append-only status history;
3. original `fill_id` and complete Fill content;
4. original `ledger_entry_id`/`idempotency_key`;
5. account version and current projection;
6. active/terminal reservation rows;
7. risk and system/recovery diagnostics.

If the original transaction is found committed, return its original immutable
result and verify its projection. If it is proven absent after the database
has provided a definitive outcome, the same command identity may be retried.
If any identity or projection check is inconclusive, remain paused in
`RECONCILIATION_REQUIRED`. State-only Replay rebuilds projections from ledger
facts and snapshots; it never calls an order executor or applies fees again.

## 8. Alembic implementation sequence

The existing `0001_baseline` remains unchanged. The proposed expansion is:

| Revision | Scope | Dependency |
| --- | --- | --- |
| `0002_reference_sessions` | instruments, strategies, trading_sessions | `0001_baseline` |
| `0003_paper_accounts` | paper_accounts and account gate/version state | `0002` |
| `0004_strategy_runs_market_events` | strategy_runs, market_data_events and quote evidence | `0002`, `0003` |
| `0005_paper_orders` | paper_orders | `0004` |
| `0006_commands_history_reservations` | commands, status history and reservations | `0005` |
| `0007_fills_risk_events` | paper_fills, risk events/decisions and system events | `0006` |
| `0008_ledger_projections` | ledger entries, account snapshots, positions and strategy projections | `0007` |
| `0009_attempts_recovery` | Attempt Event History and recovery/runtime checkpoints | `0004`, `0008` |
| `0010_operational_indexes` | dependent indexes, partial unique indexes and validated operational constraints | `0009` |

The actual migration may split a revision further after model review, but
foreign keys and unique constraints must be created in dependency order. The
current graph has no deferred foreign keys: the Attempt Event Ledger FK is in
`0009`, after the Ledger table in `0008`. Check
constraints and indexes are part of the migration and are tested against a
fresh PostgreSQL database and the existing empty baseline.

P5-05-04-01 implements the listed chain as explicit revisions through 0010
and validates upgrade/downgrade SQL offline. PostgreSQL execution, actual
schema introspection and migration rollback remain P5-05-04-02 work.

Downgrade is allowed only in disposable migration-test databases unless a
separate destructive-operation approval exists. Production-like downgrade
must be expand/contract and preserve append-only facts; it must never delete
the PostgreSQL Volume, truncate business tables, or silently drop audit data.
No migration may alter existing P1 connection configuration or credentials.

## 9. Implementation gates and pending approval

This review adds no TD-P5 row and changes no approved decision. Before
P5-05-02 implementation, the project owner must approve:

- the NUMERIC precision/scale and final quantization/overflow policy;
- whether the v1 one-row-per-Fill ledger is sufficient or a future journal is
  required;
- exact table/column naming and text/UUID identifier representation;
- retention and archival policy for ledger, market events, snapshots and
  checkpoints;
- PostgreSQL isolation level and bounded retry policy;
- migration revision split and downgrade policy;
- exact account projection fields needed for rebuild verification.

All are implementation gates, not silently approved technical decisions. No
database table or SQLAlchemy model should be created until they are approved.

## 10. P5-05-02 acceptance gate

The next implementation package may begin only after human approval of this
plan. It must create models and migrations in a separate task, prove the
following against PostgreSQL, and preserve all P4/P5 regression suites:

- fresh migration from `0001_baseline` with no destructive operation;
- account row lock prevents over-reservation under concurrent BUY/SELL;
- duplicate and conflicting command/Fill identities are deterministic;
- Cancel/Fill/Kill Switch races have one atomic winner;
- Fill, ledger, reservation, projection and durable `FILLED` status commit
  together;
- unknown commit reconciliation never duplicates financial effects;
- State-only Replay rebuilds the same projection without re-execution;
- all audit tables are append-only and projection mismatch pauses the account.

## 11. Expanded review artifacts and Decimal examples

The expanded schema and transaction details are separated into:

- `docs/p5_persistence_schema_design.md` — 22 candidate entities, including
  command records, normalized position projections, trading sessions and
  subscription disposition;
- `docs/p5_transaction_design.md` — identity matrix and transactions A–G,
  including rejection and projection rebuild.

The following independent examples validate the proposed `NUMERIC(38,10)`
candidate without freezing it:

1. BUY reservation: `quantity = 10`, `Ask = 100.00`, `10 bps`, maximum
   commission `1.00`. Execution price is `100.100`; reserved cash is
   `10 × 100.100 + 1.00 = 1002.000`. Available cash is
   `cash_balance - total_reserved_cash`, never `cash_balance - available_cash`.
2. Moving average: buy 100 at `100.00` with commission `1.00`, then 50 at
   `101.00` with commission `0.50`. Cost basis is
   `100 × 100 + 1 + 50 × 101 + 0.50 = 15051.50`; quantity is 150 and the
   exact average is `100.343333333333...`. Ten-place illustrative storage is
   `100.3433333333`, subject to the pending quantization decision.
3. SELL PnL: sell 25 at `102.00` with commission `0.25` using the exact average
   above. Net proceeds are `2549.75`; realized PnL is
   `25 × (102 - 100.343333333333...) - 0.25 = 41.4166666666...`, illustrated
   at ten places as `41.4166666667`. Intermediate values are not rounded.

These examples are documentation checks only. Before implementation, the
approved policy must define Decimal context, persistence quantization,
PostgreSQL implicit cast/scale behavior and rejection of overflow. Python and
database round trips must compare canonical Decimal values, not binary floats.

## 12. P5-03/P5-04 actual code findings carried into persistence work

The implementation review identified these blocking or cautionary items; this
task records them without changing Python:

- `SharedPaperAccountWriter.submit_fill()` currently mutates an in-memory
  projection while leaving the order `PENDING`; a later cancellation can
  therefore be inconsistent with the financial effect.
- Its SELL branch currently does not add sale proceeds to cash or subtract the
  commission from cash. Durable settlement must not copy this behavior.
- Fill submission rechecks order/identity/reservation but not account enabled,
  halted or Kill Switch state.
- Coordinator attempt blocking is not a durable Account Writer reconciliation
  store; unresolved UNKNOWN/IDENTITY_CONFLICT must be a transaction-time
  failure-closed condition.
- MinimumRiskChecker is independently testable but is not invoked by the
  Shared Writer with a live context; an externally supplied APPROVED decision
  is only identity/audit-validated today.
- In-memory prepare-then-commit is not equivalent to database atomicity; a
  failure after projection assignment must be impossible to expose in the
  durable transaction.

P5-05-02 must either implement and test these preconditions or explicitly
block the affected durable work. They must not be silently marked as P5-04
complete.

## 13. P5-05 work package split

| Package | Input dependency | Scope | Acceptance / human gate | Explicitly prohibited |
| --- | --- | --- | --- | --- |
| P5-05-01 | P5-04 pure boundary | Persistence design review and gap audit. | This document set reviewed; no code. | Models, DDL, DML. |
| P5-05-02 | Approved P5-05-01 | Technical decision approval and precision/schema freeze. | Owner approval recorded; frozen design is ready for a separate implementation task. | Auto-creating models, migrations or database writes. |
| P5-05-03 | P5-05-02 | SQLAlchemy domain models and immutable/ projection mappings. | Model constraints match schema design and import without side effects. | Migration execution, live database writes. |
| P5-05-04 | P5-05-03 | Alembic revisions from `0001_baseline`. | Fresh upgrade/downgrade tests in disposable PostgreSQL database. | Volume deletion, destructive production downgrade. |
| P5-05-05 | P5-05-04 | Repositories and command/identity queries. | Cross-process idempotency and append-only constraints verified. | API or broker integration. |
| P5-05-06 | P5-05-05 | Durable ledger, Fill and normalized projections. | Opening facts, BUY/SELL/fee/PnL replay and integrity checks pass. | Copying current SELL cash bug. |
| P5-05-07 | P5-05-06 | Atomic Account Writer transactions A–E. | Lock/version/race tests and durable FILLED boundary pass. | Waiting for provider inside transaction. |
| P5-05-08 | P5-05-07 | UNKNOWN reconciliation and State-only recovery F–G. | Restart, lost response, mismatch and paused-resume tests pass. | New Fill IDs or automatic replay side effects. |
| P5-05-09 | P5-05-08 | PostgreSQL integration and concurrency suite. | Multi-connection BUY/SELL/Fill/Cancel/Kill Switch tests pass. | Expanding skip scope or claiming unavailable DB evidence. |
| P5-05-10 | P5-05-09 | Final P5-05 acceptance. | Full regression, migration, recovery and human safety review. | Auto-starting Live Trading or API deployment. |

## 14. P5-05-02 decision-freeze preparation — historical pre-approval record

The eight persistence decisions TD-P5-034 through TD-P5-041 were documented as
`PROPOSED` in this pre-approval record. The review details are in
`docs/p5_persistence_decision_review.md`; the schema and transaction companion
documents contain the field and sequence updates. The final freeze has since
approved these decisions, but no model, migration or database write is
authorized by this planning document.

The precision proposal is deliberately field-specific. Candidate
`NUMERIC(38,10)` storage and a local Decimal context candidate of precision 80
must not be interpreted as permission for implicit rounding. Authoritative
facts that cannot be represented at the approved scale fail closed; the BUY
reservation policy must never round down. Cost basis remains authoritative and
average cost remains derived.

The proposed command identity is `(account_id, command_id)` and
`(account_id, client_order_id)`; order, Fill, ledger, reservation, status,
risk and attempt IDs are stable globally unique identities. Accepted and ledger
sequences are account-local unique values. A durable attempt event is recorded
before financial submission and unresolved UNKNOWN or identity conflict blocks
the entire account, not just FIFO's next order.

## 15. P5-03/P5-04 blocking findings carried into the freeze

The following findings remain explicit prerequisites for P5-05 implementation:

- in-memory Fill effects can coexist with a still-cancellable `PENDING` order;
- the P5 shared SELL branch lacks cash proceeds and commission settlement;
- Fill-time account, halted and Kill Switch gates are not independently
  rechecked;
- Attempt Store and Fill Registry evidence are process-local and not restart
  durable;
- the externally supplied RiskDecision must be bound to live account/session/
  quote inputs;
- in-memory prepare/commit is not a cross-process transaction;
- recovery watermark and prior invalid-quality evidence must remain isolated
  from new execution eligibility;
- direct Account Execution Port calls must not bypass durable accepted-order,
  FIFO and attempt evidence;
- rejected or definitely-not-committed commands must leave no reservation;
- a new command ID must not bypass an account-wide reconciliation gate.

P5-05-06 and P5-05-07 must either repair and test these conditions or block
the affected durable paper-account path. They must not be marked complete from
the current pure-Python test evidence alone.

## 16. Final decision-review corrections

TD-P5-034 now uses residual-preserving moving-average allocation. For a
partial SELL, the sold Cost Basis is quantized to ten decimal places with the
versioned `ROUND_HALF_EVEN` policy; the remaining Cost Basis is the exact
subtraction from the current authoritative basis. A full close assigns the
entire remainder to the final sale and writes exact zero quantity and basis.
The same Fill supplies `cash_delta` and `realized_pnl_delta`, and replay does
not charge commission again.

TD-P5-041 now explicitly separates two database transactions. Transaction A
persists Attempt Evidence and `SUBMITTED` before Transaction B can start.
Transaction B atomically writes Fill, one Ledger Entry, cash, positions,
attribution, Reservation consumption, `FILLED`, Attempt `COMMITTED` and the
gate transition. A lost response remains UNKNOWN and does not permit new
identities or blind retry.

The reconciliation gate blocks account financial operations, but emergency
Kill Switch activation remains allowed under the account lock. Activation is
durable, versioned and audited; it does not clear the gate, release an UNKNOWN
Reservation or change the unknown order state. PostgreSQL outage permits only
local fail-closed stopping, not a claim of durable activation.

TD-P5-038 frozen parameters are `READ COMMITTED`,
`lock_timeout=2000ms`, `statement_timeout=10000ms`, and at most two additional
retries for confirmed `40P01`/applicable `40001`. `55P03`, `57014` and commit
connection loss require reconciliation. These values are approved and frozen;
real PostgreSQL contention tests remain implementation verification evidence,
not a prerequisite to the approval status.

## P5-05-04-02 PostgreSQL integration status

The opt-in migration and schema verification Harness is implemented, including
database identity checks, owned-container checks, online Alembic Connection
injection, transaction-isolated constraint fixtures and controlled cleanup.
The current machine cannot connect to Docker Desktop's Linux Engine, so the
actual PostgreSQL migration, schema parity, SQLSTATE, NUMERIC, rollback,
downgrade and re-upgrade evidence remains `NOT_VERIFIED`. See
`docs/p5_postgresql_migration_verification.md`.

## P5-05-04-02-E corrective migration gate

The offline corrective package adds `0011_numeric_finite_checks`, synchronizes
28 ORM finite-value checks, corrects R25/R26 fixture identities, and strengthens
schema parity normalization. It does not alter the approved persistence
transaction plan, ledger authority, precision policy, or recovery semantics.
The corrected head must be verified against PostgreSQL 17 in a separately
authorized run before P5-05-04 can close. P5-05-05 remains blocked until that
verification gate is resolved.

## 17. P5-05-05-01 Repository Architecture Review — current amendment

Retry 3 subsequently verified the corrected migration/schema Harness against
PostgreSQL 17 for its approved scope. This does not imply that a Repository,
durable Ledger, durable Account Writer or UNKNOWN recovery exists.

The current Repository design is documented in:

- `docs/p5_repository_architecture.md`
- `docs/p5_repository_contracts.md`
- `docs/p5_repository_existing_code_review.md`
- `docs/p5_repository_financial_validation.md`
- `docs/p5_repository_implementation_plan.md`
- `docs/p5_repository_acceptance_criteria.md`
- `docs/p5_repository_human_approval_registry.md`

P5-05-05-01 is `COMPLETED_FOR_DESIGN_SCOPE` and
`READY_FOR_HUMAN_REVIEW`. P5-05-05-02 remains `NOT_STARTED`. No Python
Repository/UoW code, ORM change, Migration, database write, Docker operation,
or runtime trading change is authorized by this amendment.

## 18. P5-05-05-01-A design-freeze amendment

The owner has approved the nine Repository design items with the scoped states
in docs/p5_repository_human_approval_registry.md. This changes the design
status from READY_FOR_HUMAN_REVIEW to FROZEN_FOR_APPROVED_SCOPE; it does not
authorize implementation. P5-05-05-02 is ready for a separate human
implementation approval.

The corrected dependency order is: offline UoW/contracts; Decimal and
versioned persistence serialization; runtime fixture gate; reference
repositories; command-evidence gate; order/command/reservation repositories;
Fill/Ledger/projection primitives; risk/audit/attempt/recovery repositories;
identity/idempotency and approved append-only protection; PostgreSQL
integration; final acceptance. Durable Ledger, atomic account transactions,
UNKNOWN recovery and full concurrency remain separate work packages.

## 12. Runtime fixture gate

P5-05-05-04-00 completed the approved PostgreSQL runtime fixture gate. The
fixture is separate from the migration harness, uses an identity-guarded
temporary PostgreSQL 17 resource with tmpfs, and is skipped by default unless
explicitly configured. Its final runtime evidence is recorded in
`docs/p5_repository_runtime_fixture_verification_report.md`.

The gate does not implement SQLAlchemy Repositories, Durable Ledger behavior,
account transaction orchestration or UNKNOWN recovery.

### Final runtime fixture review amendment

R46-R53 completed the approved PostgreSQL runtime-fixture review. The final
evidence is 13/13 required runtime tests passed, migration initialization and
identity-checked cleanup verified, with the default suite remaining Docker-free
and explicit PostgreSQL skips preserved. This gate does not advance SQLAlchemy
Repository implementation or P5-05-05-04 repository work.
