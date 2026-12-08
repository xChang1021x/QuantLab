# P5 PostgreSQL and Transaction Design

## Scope

This is a logical design companion to the static P5-05-03 SQLAlchemy mappings.
The mappings do not create tables or run migrations. Any future schema change
must use Alembic, and applying a migration remains a separate approval-gated
action.

## Persistence principles

- PostgreSQL is the durable audit store; in-memory runtime state is a cache or
  working projection.
- Ledger entries, fills, order status history, risk decisions and system
  events are append-only.
- Amounts, prices, quantities and fees use PostgreSQL `NUMERIC` with explicit
  scale/precision chosen per domain; no binary floating point is stored.
- Event timestamps use `TIMESTAMPTZ` and are normalized from aware UTC values.
- IDs are stable application IDs with database uniqueness constraints.
- JSONB is reserved for versioned provider payloads/diagnostic extensions, not
  used as a substitute for queryable order, fill or ledger columns.
- Retention must never delete the audit source without an approved archival
  policy.

## Candidate logical entities

| Entity | Responsibility and key constraints |
| --- | --- |
| `instruments` | Canonical symbol/exchange identity; unique symbol/exchange. |
| `market_data_events` | Normalized Quote/Trade/Bar envelope; unique source/event ID and source/sequence index. |
| `market_data_subscriptions` | Desired subscription state, provider-independent instrument/timeframe set and lifecycle timestamps. |
| `strategies` | Stable strategy name/version/parameter identity; unique strategy identity. |
| `strategy_runs` | One strategy instance, account attribution, state, config fingerprint and lifecycle times. |
| `strategy_runtime_checkpoints` | Last processed event cursor, context watermark and checkpoint version. |
| `paper_accounts` | One USD account state, status, policy version and current projection version. |
| `paper_orders` | Client order identity, strategy run, account, instrument, side, quantity, type, time-in-force and current status. |
| `paper_order_status_history` | Append-only transition history with reason and command/event identity. |
| `paper_cash_reservations` | Order-linked cash reservation, amount, remaining amount, status and release event. |
| `paper_position_reservations` | Order-linked sell reservation, quantity, remaining quantity and release event. |
| `paper_fills` | Immutable fill identity, order, quote reference, quantity, price, commission, slippage and event times. |
| `paper_ledger_entries` | Immutable account transition with unique entry ID/fill ID and before/after audit references. |
| `paper_account_snapshots` | Reconstructable account projection at a versioned event cursor. |
| `risk_decisions` | Rule-level pre-trade decision, inputs, result, reason and audit timestamp. |
| `risk_events` | Kill-switch, halt, stale-data and exceptional risk events. |
| `trading_sessions` | Exchange session, timezone, session state and regular/extended-hours policy. |
| `system_events` | Connection, recovery, gap and operator-control events. |
| `recovery_checkpoints` | Durable recovery phase, cursor, verification status and diagnostics. |

No table is mandatory merely because it appears in this list. P5-05 must
collapse or split entities only through a reviewed migration design.

## Core constraints and indexes

`paper_orders.client_order_id`, `paper_fills.fill_id`,
`paper_ledger_entries.ledger_entry_id`, and source/event identity pairs require
unique constraints. Foreign keys connect orders to accounts, strategy runs and
instruments; fills to orders and quote events; ledger entries to fills when
applicable; reservations to orders; checkpoints to strategy runs/accounts.

Check constraints enforce positive quantities, non-negative remaining
reservations, allowed status transitions at the service layer, UTC-normalized
timestamps, and supported account currency. Indexes target account/status,
strategy-run/time, instrument/event time, order lifecycle time and ledger
sequence. Creation and update timestamps are explicit; append-only entities
do not expose mutable business content.

## Entity relationship diagram

```mermaid
erDiagram
    PAPER_ACCOUNTS ||--o{ STRATEGY_RUNS : hosts
    PAPER_ACCOUNTS ||--o{ PAPER_ORDERS : owns
    STRATEGY_RUNS ||--o{ PAPER_ORDERS : attributes
    INSTRUMENTS ||--o{ PAPER_ORDERS : targets
    PAPER_ORDERS ||--o{ PAPER_ORDER_STATUS_HISTORY : records
    PAPER_ORDERS ||--o{ PAPER_FILLS : produces
    PAPER_ORDERS ||--o{ PAPER_CASH_RESERVATIONS : reserves_cash
    PAPER_ORDERS ||--o{ PAPER_POSITION_RESERVATIONS : reserves_position
    PAPER_FILLS ||--o| PAPER_LEDGER_ENTRIES : books
    PAPER_ACCOUNTS ||--o{ PAPER_LEDGER_ENTRIES : contains
    PAPER_ACCOUNTS ||--o{ PAPER_ACCOUNT_SNAPSHOTS : snapshots
    MARKET_DATA_EVENTS ||--o{ PAPER_FILLS : referenced_by
    STRATEGY_RUNS ||--o{ STRATEGY_RUNTIME_CHECKPOINTS : checkpoints
    PAPER_ACCOUNTS ||--o{ RISK_DECISIONS : evaluated
    PAPER_ORDERS ||--o{ RISK_DECISIONS : checked
```

## Transaction boundaries

TD-P5-030 approves one Single Account Writer and PostgreSQL row-lock/version
protection. TD-P5-032 approves the append-only durable ledger as the financial
source of truth. TD-P5-033 approves runtime checkpoints. The implementation
uses one database transaction per account command/event:

1. lock or serialize the account aggregate;
2. load account projection, active reservations and account version;
3. validate order, quote, session and risk state;
4. assign the next account `accepted_sequence` and insert order/status and
   reservation atomically;
5. for a fill, insert immutable fill, apply ledger entry, release consumed
   reservation and append status in the same transaction;
6. insert a snapshot/checkpoint when required;
7. commit and publish an outbox/event notification only after commit.

The preferred concurrency control is a single writer per account in the
modular monolith, backed by a PostgreSQL row lock/version check. Pure
optimistic reads followed by separate writes are forbidden because they can
over-reserve shared cash. The service must not hold a database transaction
while waiting for a provider message.

If commit outcome is unknown, the service enters
`RECONCILIATION_REQUIRED`, queries the original command/order/fill identities,
and retries only with the same idempotency identity after a definitive
not-committed result. It never creates a new Fill ID to bypass ambiguity. A
later state-only recovery pass compares durable order, fill and ledger
identities. Account snapshots and projections never replace the append-only
ledger history.

## P5-05 migration gate

Naming, precision/scale, retention, account attribution, source-of-truth rules,
and transaction boundaries are approved. P5-05-03 provides static SQLAlchemy
metadata only. Alembic migrations, rollback tests and PostgreSQL integration
remain later gates; no database write is part of P5-05-03.

## P5-05-01 design review disposition

The detailed implementation plan is in
`docs/p5_persistence_implementation_plan.md`. It is the current P5-05 logical
schema review and does not authorize model or migration creation. The expanded
22 candidate entities are classified across the design documents with their
identities, foreign keys, uniqueness/check constraints, indexes, append/update
policy, Python correspondence and retention policy.

The complete expanded catalog is in `docs/p5_persistence_schema_design.md`,
and the A–G transaction boundaries, idempotency matrix and recovery ordering
are in `docs/p5_transaction_design.md`.

The durable source of truth remains the append-only Fill-linked ledger.
`paper_account_snapshots`, `paper_accounts` and reservation projections are
verified projections; they cannot replace ledger history. In v1 one signed
ledger transition per Fill is proposed because the account is a single USD
long-only cash account with no financing or external settlement legs. A future
double-entry journal is not silently introduced by this review.

TD-P5-034 freezes `NUMERIC(38,10)` for USD, prices, quantities, commissions,
reservations, average cost and PnL, plus `NUMERIC(12,6)` for BPS parameters,
with precision 80 local Decimal calculation and explicit overflow handling.
The empty `0001_baseline` is preserved; the first business migration must be
additive and Alembic-managed. Implementation verification remains required.

The earlier candidate list also mentions `market_data_subscriptions` and
`trading_sessions`. In the expanded review, `trading_sessions` is retained as
a required immutable session-evidence entity because regular-session and
early-close decisions must remain auditable. `market_data_subscriptions` is
deferred infrastructure: no P5-05-02 model depends on it until a later review
assigns it a concrete provider-runtime owner and migration responsibility.

## P5-05-02 final freeze implementation baseline

TD-P5-034 through TD-P5-041 are approved. The expanded review resolves
the previous identity ambiguity as follows: command and client-order IDs are
account-scoped; order, status, reservation, Fill, ledger, risk and execution
attempt IDs are stable globally unique TEXT identities; accepted and ledger
sequences are unique per account. Composite account foreign keys are required
where a child identity could otherwise cross accounts.

The static schema metadata has 22 reviewed entities. `market_data_subscriptions`
is deferred; `trading_sessions`, command records, account/position/strategy
projections and durable attempt evidence have explicit ownership in the
proposed migration plan. Attempt evidence is currently modeled as an immutable
child history of `paper_command_records`; an independent attempts table remains
the fallback if query/locking review requires it.

The frozen ledger remains a single-account event ledger with
`OPENING_CASH`, `OPENING_POSITION`, `BUY` and `SELL`. Opening entries may have
NULL Fill/order references but require an initialization identity. The ledger
is the financial authority; projections and snapshots are rebuildable and
verified.

The approved numeric policy is `NUMERIC(38,10)` for financial values and
`NUMERIC(12,6)` for BPS, with an application-local Decimal context precision
of 80. PostgreSQL implicit rounding, universal rounding, destructive
downgrade and data deletion remain forbidden. Implementation must verify the
frozen rules without changing them.

## P5-05-03 static ORM review amendment

The static ORM review now reflects the corrected migration topology: command
records and reservations precede risk/system evidence, fills precede ledger
and projections, and Attempt Event history follows the ledger. No current FK
is deferred. The model intentionally excludes `time_in_force`/GTC semantics
from v1 PaperOrder, and runtime/database enforcement is still a future
Alembic/Repository gate.

P5-05-04-01 adds explicit Alembic ownership for the reviewed schema and keeps
the append-only database permission boundary unimplemented. Offline SQL
generation is not PostgreSQL upgrade evidence.

## Final TD-P5-041 transaction correction

The earlier high-level transaction list is refined for execution attempts:
Attempt Evidence is committed in a separate Transaction A before financial
submission. Transaction B then atomically commits PaperFill, one Ledger Entry,
cash, positions, strategy attribution, Reservation consumption, `FILLED`,
Attempt `COMMITTED` and the reconciliation-gate transition. A lost response
from either transaction is not treated as rollback proof; the original
identities must be reconciled.

An unresolved UNKNOWN gate blocks account financial operations but permits
emergency Kill Switch activation under the account lock. Kill Switch activation
is durable and audited, does not release UNKNOWN Reservations or clear the
gate, and does not make the unknown order `CANCELLED` or `FILLED`. The
frozen timeout/retry parameters remain `lock_timeout=2000ms`,
`statement_timeout=10000ms` and at most two additional retries for confirmed
concurrency SQLSTATEs; implementation verification remains pending.
