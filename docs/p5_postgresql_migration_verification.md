# P5-05-04-02 PostgreSQL Migration Verification

Status: `NOT_VERIFIED`.

This package adds an opt-in PostgreSQL 17 verification harness. The current
Windows environment could not connect to the Docker Desktop Linux Engine, so
no temporary container, database, migration, DDL, DML, downgrade, or cleanup
operation was executed.

## Test environment

The harness requires all of the following before it will write to a database:

- `QUANTLAB_P5_TEST_DATABASE_URL`, supplied only to the current test process.
- `QUANTLAB_P5_TEST_SCOPE=p5-05-04-02`.
- `QUANTLAB_P5_TEST_CONTAINER_NAME`, whose Docker label
  `quantlab.test_scope` must equal `p5-05-04-02` and whose state must be
  running.
- `QUANTLAB_P5_TEST_CONTAINER_ID` and `QUANTLAB_P5_TEST_RESOURCE_ID`, both
  matching the inspected container and its random resource label.
- `QUANTLAB_P5_TEST_DATABASE_NAME`, `QUANTLAB_P5_TEST_DATABASE_USER` and
  `QUANTLAB_P5_TEST_HOST_PORT`, matching the live connection and Docker port
  mapping.
- A loopback host and database name beginning with
  `quantlab_p5_migration_test_`.
- `QUANTLAB_P5_ALLOW_DESTRUCTIVE_MIGRATION_TESTS=1` for upgrade/downgrade
  tests.

The harness never reads the project `.env` as a fallback and never prints the
connection URL or password. It checks `current_database()`, server version,
server address/port, the dedicated database namespace, and the initial public
table inventory before migration.

Observed environment for this run:

| Item | Result |
| --- | --- |
| Branch | `codex/p5-01-paper-trading-architecture` |
| Commit before this package | `0a15f08` |
| Python | 3.12.6 |
| SQLAlchemy | 2.1.9 |
| Alembic | 1.20.1 |
| Psycopg | 3.3.9 |
| Docker CLI | installed |
| Docker Engine | `NOT_AVAILABLE` — Docker Desktop Linux named pipe unavailable |
| PostgreSQL version | `NOT_VERIFIED` |
| Temporary container | not created |
| Temporary storage | not created |

## Migration and schema evidence

The offline baseline remains valid:

- One Alembic head: `0010_operational_indexes`.
- `0001_baseline.py` unchanged.
- Explicit revisions `0002` through `0010` form one linear chain.
- The static ownership matrix covers the 22 approved MUST tables.
- `market_data_subscriptions` remains deferred.
- Offline upgrade and downgrade SQL pass.

The following actual-database evidence is pending and therefore not claimed:

- Per-revision online upgrade to `0010_operational_indexes`.
- Actual table/column/type/nullability inventory.
- PK, FK, composite-FK, UNIQUE, CHECK and index inspection.
- Partial unique predicate for `uq_ledger_one_opening_cash_per_account`.
- Actual ORM/PostgreSQL schema fingerprint comparison.

The 22 expected tables are defined by the approved migration plan:

```text
instruments, strategies, strategy_runs, trading_sessions,
market_data_events, paper_accounts, paper_orders,
paper_order_status_history, paper_command_records,
paper_cash_reservations, paper_position_reservations, paper_fills,
paper_command_attempt_events, paper_ledger_entries, paper_account_snapshots,
paper_positions, paper_strategy_positions, risk_decisions, risk_events,
system_events, recovery_checkpoints, strategy_runtime_checkpoints
```

This is an expected inventory, not an actual PostgreSQL result.

## Constraint and numeric test matrix

The opt-in tests cover account, order, identity, nullable composite FK,
reservation, Fill, Ledger, Attempt evidence, RiskDecision, RuntimeCheckpoint,
rollback/savepoint and schema-index checks. They were not executed against
PostgreSQL in this run because the dedicated test connection was unavailable.

The pending database evidence includes:

- PostgreSQL SQLSTATE and constraint names for negative cases.
- `NUMERIC(38,10)` round-trip, overflow and implicit rounding behavior.
- NaN and Infinity behavior, including whether checks reject them.
- DML rollback, savepoint isolation and read-after-rollback.
- Controlled DDL rollback and Alembic version behavior.
- Head downgrade to `0001_baseline` and re-upgrade fingerprint equality.

No result in these categories is marked passed.

The Harness also has an independent direct-upgrade fixture. It requires a
separate `QUANTLAB_P5_TEST_DIRECT_DATABASE_URL` and matching
`QUANTLAB_P5_TEST_DIRECT_DATABASE_NAME`; without that second identity it is
skipped rather than reusing the lifecycle database.

## Transaction and append-only scope

The current Harness verifies PostgreSQL migration/schema behavior only. It does
not verify Transaction A/B, cash or position contention, multi-process account
writing, UNKNOWN commit recovery, durable ledger settlement or Repository
Decimal validation.

The migrations do not install database-role permissions or immutable-row
triggers. Ledger, status, Fill and audit history are not yet database-level
append-only guarantees. That remains a later P5 persistence gate.

## Findings

### F-001 — Docker Engine unavailable

- Actual behavior: Docker CLI cannot connect to the Docker Desktop Linux named
  pipe on this host.
- Expected behavior: an owned PostgreSQL 17 container is available for
  migration verification.
- Severity: `BLOCKED` for PostgreSQL integration; no migration defect inferred.
- Action: start Docker Desktop manually, create the isolated labeled resource,
  set only the process-local test variables, and rerun the opt-in tests.

No schema or migration defect was identified from the offline evidence in this
package. Absence of an offline defect is not PostgreSQL verification.

## Commands

When the isolated resource is available, use the following PowerShell pattern
with a process-local password and URL; do not write them to `.env` or Git:

```powershell
$env:QUANTLAB_P5_TEST_SCOPE = "p5-05-04-02"
$env:QUANTLAB_P5_TEST_CONTAINER_NAME = "quantlab-p5-migration-test-<unique-suffix>"
$env:QUANTLAB_P5_TEST_CONTAINER_ID = "<container-id-prefix>"
$env:QUANTLAB_P5_TEST_RESOURCE_ID = "p5-<random-resource-id>"
$env:QUANTLAB_P5_TEST_HOST_PORT = "<loopback-port>"
$env:QUANTLAB_P5_TEST_DATABASE_NAME = "quantlab_p5_migration_test_<suffix>"
$env:QUANTLAB_P5_TEST_DATABASE_USER = "<test-user>"
$env:QUANTLAB_P5_ALLOW_DESTRUCTIVE_MIGRATION_TESTS = "1"
$env:QUANTLAB_P5_TEST_DATABASE_URL = "postgresql+psycopg://<user>:<password>@127.0.0.1:<port>/quantlab_p5_migration_test_<suffix>"
.venv\Scripts\python.exe scripts\run_p5_postgresql_migration_verification.py
```

The final report must separately record migration, schema, constraint,
numeric, rollback, downgrade and re-upgrade outcomes.

## Cleanup

No temporary resource was created in this run, so no resource was removed.
When the test is run, the session fixture downgrades only the verified owned
database to `0001_baseline`, checks that no business tables remain, disposes
connections, and leaves existing QuantLab containers and Volumes untouched.

Cleanup uses an explicit Alembic downgrade command, never an upgrade command,
and refuses to clean an ambiguous or identity-mismatched target.

## Remaining blockers

- PostgreSQL 17 integration is `NOT_VERIFIED` until Docker is available.
- PostgreSQL repository, Decimal admission, durable ledger, account
  transaction, recovery and concurrency work remain unimplemented.
- P5-05-05 Persistence Repository has not started.
- Live Trading remains disabled.

## Final Harness Review R19–R22

Before every destructive migration or reset, the Harness rechecks the complete
owned Docker and PostgreSQL target. Schema fixtures fail when the prepared
head is wrong rather than skipping. The normalized schema comparison covers
semantic defaults, foreign-key actions, checks and explicit index keys/order,
uniqueness and predicates. Cleanup verifies ownership before removal, checks
the remove exit code, and proves the container is absent afterward.

These are offline-scope changes only. No Docker container or PostgreSQL
migration was run for this review.

## P5-05-04-02-E corrective implementation

The approved corrective offline scope is implemented. The chain now has head
`0011_numeric_finite_checks`, which follows unchanged revisions `0001`–`0010`
and adds 28 finite-value checks. Schema parity normalization now preserves
literal case, canonicalizes equivalent PostgreSQL/SQLAlchemy expressions and
types, and compares all explicit indexes rather than a fixed index-name list.
The R25 Opening Cash and R26 Runtime Checkpoint fixtures isolate their intended
unique constraints.

This is not actual PostgreSQL evidence: Docker was not started and no online
Alembic command was executed. Corrected PostgreSQL schema parity, NUMERIC
rejection, and SQLSTATE evidence remain `NOT_VERIFIED`.

## P5-05-04-02-B actual verification attempt

The retry reached real PostgreSQL 17, but the online migration failed at
`0005 → 0006` with SQLSTATE `22001`: the historical
`alembic_version.version_num VARCHAR(32)` cannot store
`0006_commands_history_reservations`. The temporary resource was cleaned by
the verified Harness. No historical Migration was changed. Therefore
P5-05-04-02-B is `FAILED` and P5-05-04 remains `NOT_CLOSED`. See
`docs/p5_postgresql_actual_verification_report.md` for the evidence boundary.

The 2026-12-09 retry reached the real Schema/constraint suite and reported
`15 passed, 4 failed, 402 deselected`. Failures covered ORM parity, PostgreSQL
NUMERIC NaN admission, and missing `diag.constraint_name` evidence for two
unique indexes. The temporary Harness resource was cleaned successfully.
These failures remain unresolved and no historical Migration was changed.

## P5-05-04-02-D analysis

The complete failure classification is recorded in
`docs/p5_postgresql_failure_analysis.md`. The 65 Schema Parity paths are
normalization defects (PostgreSQL canonical CHECK/partial-index expressions,
timezone-aware timestamp rendering and generated primary-key names), with no
confirmed actual Schema Drift. The NUMERIC inventory contains 28 financial
fields and proposes a design-only 0011 finite-value correction with 28 named
checks. R25/R26 were fixture collisions; corrected isolated rows reached the
intended unique rules and produced the expected SQLSTATE/diagnostic names.

No implementation, ORM change or historical Migration change was performed.
P5-05-04-02-D analysis is complete and awaits human approval before corrective
implementation.

## Current position after P5-05-04-02-E

The historical D text above is retained as evidence. It is superseded for the
current branch by the offline corrective implementation: head
`0011_numeric_finite_checks`, 28 ORM/migration finite checks, corrected R25/R26
fixtures, and semantic schema normalization are complete for offline scope.
Docker was not started and corrected PostgreSQL parity remains `NOT_VERIFIED`.
P5-05-04 is `NOT_CLOSED`; P5-05-05 is `NOT_STARTED`.

## P5-05-04-02-E final offline review

R27–R31 are complete for offline scope. Structured temporal types, bounded SQL
normalization, explicit primary-key identity, full catalog state, the 28-field
NUMERIC matrix, independent NULL cases, the 0010↔0011 boundary, and atomic
invalid-data migration behavior are covered by code and tests. No PostgreSQL 17
run was performed; corrected integration remains `NOT_VERIFIED`. Earlier
PostgreSQL failures remain historical evidence.

## P5-05-04-02-F final offline review

R31-A is isolated by a function-scoped direct-database Fixture and an explicit
identity-checked reset to empty `0001_baseline` before each direct-upgrade use.
R31 repeats the preparation itself, so it does not depend on test order or a
previous head upgrade.

R31-B now compares a canonical, catalog-only normalized Schema Snapshot with
columns/types/precision, nullability/defaults, PK/FK/unique objects, CHECK
validation, and complete index properties. The failed migration result is
read through a fresh Connection. No PostgreSQL run occurred for F; integration
remains `NOT_VERIFIED` and P5-05-04 remains `NOT_CLOSED`.

## Retry 3 actual verification result — 2026-12-09

The existing secure Harness was executed against a temporary PostgreSQL 17
container. The full migration/schema suite completed with:

```text
54 passed, 443 deselected, 2 warnings
```

The temporary container used a random identity, loopback-only port and no
Volume. Identity-checked cleanup verified that it was absent afterward. The
R31 test independently prepared an empty `0001_baseline`, upgraded through
`0010_operational_indexes`, inserted the invalid historical value, and verified
the expected `23514` rollback and complete catalog/data preservation through a
fresh connection.

Retry 3 is verified for the approved PostgreSQL migration Harness scope. It
does not start P5-05-05, implement repositories or durable account
transactions, or enable Live Trading. Earlier failure evidence remains above.
