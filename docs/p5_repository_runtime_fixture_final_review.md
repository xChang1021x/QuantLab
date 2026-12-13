# P5-05-05-04-00-A Runtime Fixture Final Review

Status: `COMPLETED_FOR_APPROVED_RUNTIME_REVIEW_SCOPE`

This review records the R46-R53 hardening work for the isolated PostgreSQL
runtime fixture. It does not authorize SQLAlchemy Repository implementation,
Durable Ledger implementation, or P5-05-05-04 repository work.

## R46-R53 disposition

| Review item | Resolution | Evidence |
| --- | --- | --- |
| R46 target identity and environment | Reject implicit Docker/PG redirection; require explicit `desktop-linux`, named pipe, content-addressed image, clean child environment, and exact URL identity. | Offline safety tests; runtime identity checks |
| R47 database and driver identity | Verify PostgreSQL 17, database/user/session identity, server address/port, cluster and database OID before SQL. | Runtime schema/identity test and connection guard |
| R48 migration-time identity | Revalidate the owned container and connection before initialization and schema inspection; never call Alembic after a failed guard. | Offline guard tests; successful isolated initialization |
| R49 empty-schema and initialization | Require a clean public schema, run the existing Alembic chain normally, and verify head/schema parity afterwards. | `0011_numeric_finite_checks`; runtime schema test |
| R50 transaction and concurrency evidence | Cover commit visibility, rollback/savepoints, READ COMMITTED row locks, timeout SQLSTATEs, close rollback, and concurrent unique insert. | 13/13 runtime tests |
| R51 financial and error semantics | Exercise all 28 registered financial fields, finite boundaries, NaN pre-bind rejection, SQLSTATE diagnostics, and typed JSONB/timestamp behavior. | Decimal matrix and SQLSTATE runtime tests |
| R52 cross-process and cleanup safety | Verify committed/uncommitted visibility in a child process; cleanup uses full identity, exit code, post-inspect, and no volume deletion. | Cross-process test; cleanup report |
| R53 verification evidence | Require a fresh JUnit report containing every required test with no failure/error/skip/xfail. | Structured report: 13 collected, 13 passed |

## Required runtime test set

The explicit runner requires these exact tests and validates them from a fresh
JUnit XML report:

1. `test_runtime_schema_and_identity`
2. `test_direct_engine_connection_is_identity_guarded`
3. `test_commit_visibility_and_rollback`
4. `test_atomic_rollback_and_savepoint`
5. `test_read_committed_row_lock_and_statement_timeout`
6. `test_unique_constraint_sqlstate_and_diagnostic`
7. `test_session_close_rolls_back_uncommitted_write`
8. `test_concurrent_unique_insert_has_one_winner`
9. `test_sqlstate_matrix_and_negative_database_probes`
10. `test_decimal_roundtrip_matrix_and_reject_before_bind`
11. `test_decimal_boundaries_and_driver_behavior`
12. `test_timestamp_and_canonical_jsonb_roundtrip`
13. `test_cross_process_commit_visibility`

The final runtime report contained 13 collected, 13 passed, 0 failed, 0
errors, 0 skipped and 0 xfailed cases. The child output was redacted before
the report was emitted; no password or complete database URL is part of the
evidence.

## Isolation and cleanup evidence

Stage B used a temporary PostgreSQL 17 container with a random database,
role, password and loopback-only host port. Storage was tmpfs at
`/var/lib/postgresql/data` with no named or anonymous volume. The image was
validated by immutable image ID and digest. The existing `quantlab-postgres`
Compose container and its named volume were not used, stopped, inspected for
ownership, or modified.

The runner revalidated context, full container ID, resource labels, image,
running state, port mapping and tmpfs before removal. It checked the removal
exit code and confirmed the full ID and owned name were absent afterwards.
Cleanup status was `VERIFIED`.

## Stage results

- Stage A offline: `683 passed, 67 skipped, 1 warning`; the dedicated runtime
  tests were skipped as `SKIPPED / NOT_VERIFIED` because no runtime URL was
  exported.
- Stage B actual PostgreSQL 17: migration initialization `VERIFIED`; runtime
  report `13 passed, 737 deselected, 1 warning`; cleanup `VERIFIED`.
- Stage C full regression: `683 passed, 67 skipped, 1 warning`.
- Ruff: passed.
- Mypy: passed, 102 source files.
- P4 cross-process reproducibility: passed with an empty failure list.
- `git diff --check`: passed.

The 67 default-suite skips remain explicit PostgreSQL `SKIPPED / NOT_VERIFIED`
cases for environments without their dedicated database URLs. They are not
counted as runtime passes.

## Evidence matrices

### Financial field matrix

The runtime helper iterated the official 28-entry financial policy registry.
For every entry it recorded policy identity, PostgreSQL type/precision/scale,
nullability, test row identity, validation result, affected-row count, bind
result and read-back validation. All 28 entries had one affected row and a
successful read-back. The four nullable entries were independently exercised
as legal `NULL` values:

- `paper_ledger_entries.sold_cost_basis`
- `risk_decisions.quantity`
- `risk_decisions.execution_price`
- `risk_decisions.notional`

NaN and out-of-policy scale/precision inputs were rejected before SQL
execution. Extreme zero exponents were recorded as a driver-boundary case:
the validator accepts the finite mathematical value, while the driver may
return `22003`; no rounding or float conversion is used.

### SQLSTATE matrix

| SQLSTATE | Probe | Result |
| --- | --- | --- |
| 23502 | null primary-key insert | verified |
| 23503 | missing account foreign key | verified |
| 23505 | duplicate account identity | verified |
| 23514 | negative cash check | verified |
| 22001 | temporary varchar length overflow | verified |
| 22003 | numeric range overflow | verified |
| 55P03 | lock timeout / unavailable row lock | verified |
| 57014 | statement timeout | verified |

### Lifecycle and visibility matrix

| Area | Evidence |
| --- | --- |
| Atomic rollback | Two writes disappeared from an independent connection after rollback |
| Savepoint | Outer writes A/B committed; failed savepoint write absent |
| Session close | Flushed uncommitted write absent from an independent connection |
| Row lock | READ COMMITTED, 55P03 contention, release and reacquire verified |
| Frozen timeouts | `lock_timeout=2000ms`, `statement_timeout=10000ms`; short timeout only used to accelerate negative probes |
| Concurrent unique insert | Two independent connections; one 23505 loser and one committed row |
| Cross-process uncommitted | Child could not see the parent’s uncommitted record |
| Cross-process committed | Child saw the committed record and business field; backend/process identities differed |

Persistence reproducibility also passed: equivalent processes matched and
changed content, order and domain produced distinct digests.

## Integrity and migration evidence

- Alembic head: `0011_numeric_finite_checks`.
- Offline upgrade SQL: passed.
- Offline downgrade SQL (`0011_numeric_finite_checks:base`): passed.
- Migration files `0001` through `0011`: 11/11 SHA-256 values checked and
  unchanged.
- Frozen TD registry: 41 unique `TD-P5` identifiers; no TD was changed.
- No ORM, migration, `migrations/env.py`, P4 business code, `.env`, Compose,
  production Session Factory, application container or volume was modified.

## Scope boundary and remaining work

This package verifies runtime fixture safety and PostgreSQL persistence
primitives only. It does not implement SQLAlchemy Repositories, durable
account transactions, Durable Ledger replay, UNKNOWN commit recovery, or live
trading. SQLAlchemy Repository implementation remains `NOT_STARTED`, Durable
Ledger remains `NOT_IMPLEMENTED`, and Live Trading remains `DISABLED`.

## P5-05-05-04-01 runtime amendment

The original 13 required runtime cases remain unchanged. Five additional
required cases for the injected SQLAlchemy UoW adapter and exact Decimal bind
were registered and passed in the next isolated run: `18/18 passed`, with
Alembic initialization and identity-verified cleanup confirmed. The temporary
resource was separate from the existing application container, and no volume
was deleted. Default pytest still reports the opt-in runtime cases as
`SKIPPED / NOT_VERIFIED` without the dedicated runtime environment.
