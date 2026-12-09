# P5-05-04-02-B PostgreSQL 17 Actual Integration Verification

Status: `FAILED` — real PostgreSQL verification reached the migration chain and
found a historical schema defect.

## Environment

| Item | Result |
| --- | --- |
| Branch | `codex/p5-01-paper-trading-architecture` |
| Baseline | `2ebae93` |
| Docker CLI | Available, version `27.2.0` |
| Docker Engine | Available, Server `27.2.0` |
| PostgreSQL 17 | Container verified; migration reached revision `0006` |
| Python | `3.12.6` |
| SQLAlchemy | `2.1.9` |
| Alembic | `1.20.1` |
| Psycopg | `3.3.9` |
| Test database identity | Random dedicated identity verified by Harness; credentials omitted |
| Temporary container | Created and successfully cleaned by Harness |
| Volume | No temporary Volume created or modified |

The temporary resource was isolated by the Harness. No business `.env`, Docker
Compose resource, existing business container, formal database role or existing
Volume was accessed.

## Migration, schema, numeric and transaction evidence

Online evidence is `FAILED` at the first complete migration blocker:

- `0001` through `0005`: applied successfully in the lifecycle database.
- `0005` → `0006`: failed with PostgreSQL `StringDataRightTruncation`, SQLSTATE
  `22001`, because `alembic_version.version_num VARCHAR(32)` cannot store the
  33-character revision `0006_commands_history_reservations`.
- Revisions `0006` through `0010`: not completed.
- Downgrade `0010` to `0001`: not run.
- Re-upgrade and Schema Fingerprint comparison: not run.
- Direct Upgrade database: not created.
- ORM/PostgreSQL parity and 22-table inspection: not run.
- PostgreSQL constraints, SQLSTATE and savepoint evidence: not run.
- NUMERIC(38,10), NUMERIC(12,6), overflow, special-value and rounding behavior:
  not run.
- Commit, rollback and DDL rollback against PostgreSQL: not run.

Offline tests and metadata checks do not replace this evidence. This is a
historical Migration/baseline defect; this task did not modify it.

## Cleanup

The Harness performed ownership-checked cleanup after the failed test run. A
post-run Docker inspection found no temporary `quantlab-p5-migration-test-*`
container. No Docker prune, database deletion or Volume operation was executed.

## Resume gate

After the historical Migration/baseline defect is reviewed and a separately
approved fix is prepared, rerun the existing opt-in entry point:

```powershell
.venv\Scripts\python.exe scripts\run_p5_postgresql_migration_verification.py
```

The script must create only its random, labeled, loopback-only temporary
PostgreSQL 17 resource and must complete ownership-checked cleanup before this
package can be marked complete.

Final state for this attempt:

- P5-05-04-02-B: `FAILED`
- P5-05-04: `NOT_CLOSED`
- P5-05-05: `NOT_STARTED`
- Live Trading: `DISABLED`

## Retry on 2026-12-09

Docker Engine was available and the same isolated Harness was run again. The
temporary resource was created and cleaned successfully. This retry reached
the migration/head setup and ran the PostgreSQL Schema and constraint suite;
the command reported `15 passed, 4 failed, 402 deselected`.

The four failures were:

1. `test_schema_parity_constraints_and_defaults`: normalized live Schema and
   ORM metadata differed in 65 reported semantic entries.
2. `test_numeric_special_values_are_rejected[NaN]`: PostgreSQL accepted
   `NUMERIC` NaN, while the approved finite-Decimal test expects rejection.
3. `test_fill_and_ledger_identity_constraints`: SQLSTATE `23505` occurred for
   the partial unique Opening Cash index, but PostgreSQL did not expose the
   expected name through `diag.constraint_name`.
4. `test_runtime_checkpoint_history_and_watermark_constraints`: SQLSTATE
   `23505` occurred for the runtime-checkpoint unique index, but the expected
   name was likewise absent from `diag.constraint_name`.

The failures are retained as acceptance failures, not converted to skips. No
Migration, test expectation, P4 code, `.env`, Volume or business container was
modified. The temporary container was absent after cleanup verification.

The previous attempt's `0005 → 0006` version-width failure and this retry's
downstream failures are both retained in the working evidence; the migration
package is not being altered in this task to reconcile them.

## P5-05-04-02-F offline review boundary

F fixes are offline-only and do not revise the historical PostgreSQL failures
above. The direct-upgrade Fixture is now function-scoped and explicitly
prepares an identity-verified empty `0001_baseline` before each use. R31 also
repeats that preparation before the `0010` setup. Its failure assertion now
uses a complete normalized, catalog-only Schema Snapshot read through a fresh
Connection after the failed `0011` upgrade.

No PostgreSQL retry was run for F. PostgreSQL Integration remains
`NOT_VERIFIED`; P5-05-04 remains `NOT_CLOSED`.

## Retry 3 — 2026-12-09

Retry 3 was executed with the identity-guarded PostgreSQL 17 Harness after the
R31 lifecycle and Schema Snapshot fixes. The full actual suite passed:

```text
54 passed, 443 deselected, 2 warnings
```

The targeted Schema Parity rerun passed independently with `1 passed, 496
deselected, 1 warning`. The run verified the migration chain through
`0011_numeric_finite_checks`, PostgreSQL constraints and numeric behavior,
R31's expected atomic failure and fresh-connection catalog/data evidence, and
ownership-checked cleanup. No temporary container or test Volume remained.

The prior failed attempts remain historical evidence above. Retry 3 corrected
the Harness normalization and fixture reliability defects without changing
historical migrations, ORM models, P4 code, `.env`, or business database
resources. See `docs/p5_postgresql_retry3_verification_report.md` for the
complete evidence and command boundary.

Current status after Retry 3:

- P5-05-04-02-B Retry 3: `COMPLETED_FOR_ACTUAL_POSTGRESQL_SCOPE`
- P5-05-04: `CLOSED_FOR_APPROVED_MIGRATION_VERIFICATION_SCOPE`
- P5-05-05: `NOT_STARTED`
- Live Trading: `DISABLED`
