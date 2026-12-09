# P5-05-04-02-B Retry 3 — PostgreSQL 17 Actual Verification

Date: 2026-12-09
Branch: `codex/p5-01-paper-trading-architecture`
Baseline: `8ac1b1d fix: isolate p5 migration atomicity verification`

## Final status

`P5-05-04-02-B Retry 3: PASSED FOR THE APPROVED ACTUAL INTEGRATION SCOPE`

The isolated PostgreSQL 17 migration, schema, constraint, numeric, rollback,
and R31 atomicity checks completed successfully. This does not authorize
P5-05-05 or durable account execution.

## Environment and safety boundary

| Item | Result |
| --- | --- |
| PostgreSQL | PostgreSQL 17 in a temporary `postgres:17` container |
| Docker Engine | Available; Server 27.2.0 |
| Python | CPython 3.12.6 |
| SQLAlchemy | 2.1.9 |
| Alembic | 1.20.1 |
| Psycopg | 3.3.9 |
| Database identity | Random dedicated database/user; credentials omitted |
| Network | Loopback-only temporary port |
| Volume | No Volume created, mounted, deleted, or modified |
| Cleanup | Ownership-checked; container absent after each actual run |

The verification used the existing identity-guarded Harness. It did not read
or modify the project `.env`, Compose services, existing business containers,
formal databases, or credentials. No password or complete database URL was
printed.

## Actual verification evidence

Command:

```powershell
.venv\Scripts\python.exe scripts\run_p5_postgresql_migration_verification.py
```

Result:

```text
54 passed, 443 deselected, 2 warnings
```

The targeted Schema Parity rerun also passed independently:

```text
1 passed, 496 deselected, 1 warning
```

The actual suite exercised PostgreSQL 17 container and connection identity,
the migration chain through `0011_numeric_finite_checks`, direct-upgrade and
lifecycle-isolated R31 preparation, full ORM/catalog parity, constraints and
SQLSTATE behavior, the NUMERIC finite-value matrix, the `0010` ↔ `0011`
boundary, and verified downgrade cleanup. R31 confirmed the expected
`23514` failure for `ck_paper_strategy_positions_cost_basis_finite`, fresh
connection revision and Schema Snapshot evidence, unchanged invalid data and
no partial finite-check creation.

The two warnings were the pre-existing Starlette/httpx deprecation warning and
the existing SQLAlchemy transaction rollback warning. Neither caused a test
failure.

## Retry 3 fixes validated

The minimal Harness/test fixes made before this run were:

1. Docker and pytest subprocess timeouts were bounded; `pg_isready` timeout is
   retried during startup.
2. R31 direct-upgrade Fixtures explicitly reset an owned database to an empty
   `0001_baseline` and independently revalidate identity and revision.
3. R31 uses a stable catalog-only Schema Snapshot read through a fresh
   connection after the failed migration.
4. Schema expression normalization is token-aware. It preserves string and
   quoted-identifier contents while canonicalizing reviewed PostgreSQL versus
   SQLAlchemy equivalents, including table-qualified ORM index keys,
   `BigInteger`/`BIGINT`, safe numeric literal casts and redundant boolean
   grouping.
5. Numeric matrix fixtures use valid BUY/SELL ledger rows and assert rowcount,
   readback, SQLSTATE and unchanged values for rejected writes.
6. Schema parity assertions retain complete semantic diagnostics.

No migration source, ORM model, P4 code, database data, or Docker Volume was
modified.

## Offline and project regression evidence

| Check | Result |
| --- | --- |
| Full local Pytest | `448 passed, 54 skipped, 1 warning` |
| PostgreSQL integration | `54 passed, 443 deselected, 2 warnings` |
| Ruff | Passed |
| Mypy `quant_core backend` | Passed; 89 source files |
| Backtest cross-process reproducibility | Passed; no failures |
| Alembic heads | `0011_numeric_finite_checks (head)` |
| Alembic offline upgrade/downgrade | Passed |
| `git diff --check` | Passed |

The 54 local skips are explicit PostgreSQL `NOT_VERIFIED` skips because the
project environment variables are not set outside the isolated Harness. They
are not used to classify the actual Retry 3 run.

## Migration integrity

SHA-256 checks of migrations `0001` through `0011` remained unchanged after
the run. No historical revision was edited and no `0012` migration was added.

## Final project state

- `P5-05-04-02-F`: `COMPLETED_FOR_OFFLINE_SCOPE`
- `P5-05-04-02-B Retry 3`: `COMPLETED_FOR_ACTUAL_POSTGRESQL_SCOPE`
- PostgreSQL Integration: `VERIFIED_FOR_RETRY_3_SCOPE`
- `P5-05-04`: `CLOSED_FOR_APPROVED_MIGRATION_VERIFICATION_SCOPE`
- `P5-05-05`: `NOT_STARTED`
- Durable account transaction integration: `NOT_VERIFIED`
- Live Trading: `DISABLED`

P5-05-05 remains a separate, human-approved implementation step. This
verification did not create repositories, durable ledger behavior, or live
trading paths.
