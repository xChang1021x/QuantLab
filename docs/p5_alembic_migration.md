# P5-05-04-01 Alembic Migration Implementation

Status: `OFFLINE_VALIDATED`; P5-05-04-02 PostgreSQL integration is
`NOT_VERIFIED`. The revisions are explicit historical schema definitions. No
account, order, Fill or Ledger business facts are seeded.

## Revision chain and ownership

```text
0001_baseline
  -> 0002_reference_entities
  -> 0003_paper_accounts
  -> 0004_strategy_runs_market_events
  -> 0005_paper_orders
  -> 0006_p5_commands
  -> 0007_fills_risk_events
  -> 0008_ledger_projections
  -> 0009_attempts_recovery
  -> 0010_operational_indexes
  -> 0011_numeric_finite_checks
```

The chain has one head, preserves the unchanged empty `0001_baseline`, and
contains the 22 MUST tables exactly once:

| Revision | Tables / objects |
| --- | --- |
| 0002 | instruments, strategies, trading_sessions |
| 0003 | paper_accounts |
| 0004 | strategy_runs, market_data_events |
| 0005 | paper_orders |
| 0006 | paper_command_records, paper_order_status_history, paper_cash_reservations, paper_position_reservations |
| 0007 | paper_fills, risk_decisions, risk_events, system_events |
| 0008 | paper_ledger_entries, paper_account_snapshots, paper_positions, paper_strategy_positions |
| 0009 | paper_command_attempt_events, recovery_checkpoints, strategy_runtime_checkpoints |
| 0010 | Reviewed operational indexes and the Opening Cash partial unique index |
| 0011 | Finite-value checks for reviewed financial NUMERIC fields |

All current FK parents are created before their children. No deferred FK is
needed. Account gate owner IDs intentionally remain service/locked-transaction
validated rather than introducing a circular FK from `paper_accounts` back to
later Attempt/Command rows.

## Schema corrections before migration

- Rejected and UNKNOWN `RiskDecision` rows may have a NULL `session_id` so a
  missing session is recorded honestly. APPROVED rows require a session and
  the complete input evidence check.
- Runtime `checkpoint_version` is a contract/schema version. Independent
  `history_sequence` plus `checkpoint_id` permits multiple historical rows for
  one strategy run and contract version.
- Attempt submission evidence requires an object Candidate payload that is not
  JSON null or `{}`, model/policy identities, market event, session and
  acceptance evidence. COMMITTED additionally requires the same Fill ID as the
  Candidate, Ledger identity, Account Version, execution time and commit
  evidence. Canonical serialization, Decimal losslessness and cross-row
  validation remain Repository responsibilities.

## Explicit schema rules

Every revision declares its columns, primary keys, foreign keys, unique and
check constraints directly. NUMERIC financial values use `NUMERIC(38,10)`;
timestamps use `TIMESTAMP WITH TIME ZONE`; provider and audit payloads use
PostgreSQL `JSONB`. `0010` creates the reviewed indexes, including the partial
unique index allowing one `opening_cash` fact per account.

`0011_numeric_finite_checks` adds exactly 28 named checks for financial
`NUMERIC(38,10)` columns. Four nullable fields allow NULL but reject
`NaN`/infinity; all other reviewed numeric fields reject all three non-finite
sentinels. The revision is independent of ORM inspection and has no table
ownership.

Downgrades remove objects in reverse dependency order without `DROP CASCADE`,
TRUNCATE, DELETE, role changes or schema/database removal. Downgrade support
is only for an explicitly authorized disposable test database; it is not
permission to downgrade a working database.

## Append-only boundary

The schema provides immutable identity, foreign-key and row-level check
constraints for market events, Fills, Ledger entries, status history, command
Attempt events, risk/system events, snapshots and recovery checkpoints. It does
not yet provide database-role permissions, UPDATE/DELETE triggers, Repository
write restrictions, transaction locking or concurrency enforcement. Those are
future P5-05-05 through P5-05-09 implementation gates.

## Offline validation

The reproducible commands are:

```powershell
.venv\Scripts\python.exe -m alembic heads
.venv\Scripts\python.exe -m alembic history --verbose
.venv\Scripts\python.exe -m alembic upgrade head --sql
.venv\Scripts\python.exe -m alembic downgrade head:0001_baseline --sql
```

The migration tests capture SQL output only. They verify all 22 tables,
deferred-table absence, parent ordering, PostgreSQL types, composite account
FKs, Fill/order uniqueness, Opening Cash partial uniqueness, Attempt identity,
gate/recovery fields, reverse downgrade order and destructive-DDL safety. No
PostgreSQL connection is opened by these checks.

P5-05-04-02 adds an opt-in, identity-guarded Harness and SQLAlchemy Connection
injection for online Alembic commands. The current run could not connect to
Docker Desktop's Linux Engine, so no online migration was attempted. Evidence
and rerun instructions are recorded in
`docs/p5_postgresql_migration_verification.md`; the final Harness fixes are
recorded in `docs/p5_postgresql_harness_review_fixes.md`.

## P5-05-04-02 plan

The next separately authorized package must use an isolated test database,
verify its identity and empty precondition, upgrade through every revision,
introspect actual PostgreSQL schema, test constraints and numeric edge cases,
exercise downgrade/re-upgrade only in that disposable database, and report
`NOT_VERIFIED` if PostgreSQL is unavailable. It must never use the default
business `DATABASE_URL` accidentally or delete the existing Docker Volume.

## Remaining limitations

Migration completion does not implement Repository Decimal validation or
idempotency, durable Ledger settlement, SELL cash settlement, Cost Basis
runtime allocation, Fill-time risk/Kill Switch checks, Transaction A/B,
UNKNOWN recovery, account-wide reconciliation, FIFO transaction enforcement,
reservation atomic lifecycle, append-only database permissions or PostgreSQL
concurrency behavior. Live Trading remains disabled.
