# P5 Repository Runtime Fixture Verification Report

## Final status

- `P5-05-05-04-00`: `COMPLETED_FOR_APPROVED_RUNTIME_FIXTURE_SCOPE`
- PostgreSQL 17 runtime verification: `VERIFIED_FOR_APPROVED_RUNTIME_FIXTURE_SCOPE`
- SQLAlchemy Repository: `NOT_STARTED`
- Durable Ledger: `NOT_IMPLEMENTED`
- Durable Account Transaction: `NOT_VERIFIED`
- UNKNOWN Recovery Runtime: `NOT_IMPLEMENTED`
- Live Trading: `DISABLED`

## Final review amendment: R46-R53

The previous eight-test report above is retained as historical evidence. The
final review added direct-engine identity guards, atomic rollback/savepoint,
session-close rollback, concurrent unique insertion, a complete SQLSTATE
matrix, the 28-field Decimal matrix, explicit timestamp/JSONB semantics and
cross-process visibility. It also made Docker cleanup and JUnit evidence
fail-closed.

The final Stage B report was 13 collected and 13 passed, with zero failures,
errors, skips or xfails; Alembic initialization and cleanup were `VERIFIED`.
Stage C full regression was `683 passed, 67 skipped, 1 warning`. The skipped
cases remain explicit PostgreSQL `SKIPPED / NOT_VERIFIED` cases without a
dedicated URL. Ruff, Mypy (102 source files), P4 reproducibility and
`git diff --check` passed.

## Environment and safety evidence

The explicit runner used the local Docker Desktop `desktop-linux` context and
the local Windows named pipe. It used the pre-existing local `postgres:17`
image and created a separate random resource with loopback-only port mapping
and tmpfs storage. No Docker Compose service, existing application container,
named volume or `.env` file was used or modified.

The final runner report confirmed:

- image: `postgres:17`;
- image digest: `postgres@sha256:97fb53376be3e4fb1a8a61421daa69dcc3bf2fa39bda3259f5245f9a455af1a9`;
- Alembic initialization: `VERIFIED`;
- runtime tests: `8 passed, 713 deselected, 1 warning`;
- cleanup: `VERIFIED`;
- credentials: redacted from the report.

The existing application container remained running on its original loopback
port after cleanup.

## Verification commands and results

Offline checks:

| Command | Result |
| --- | --- |
| `.venv\Scripts\python.exe -m pytest -q` | `659 passed, 62 skipped, 1 warning` |
| `.venv\Scripts\ruff.exe check .` | passed |
| `.venv\Scripts\mypy.exe quant_core backend` | passed, 102 source files |
| `.venv\Scripts\python.exe scripts\verify_backtest_reproducibility.py` | passed |
| `git diff --check` | passed |

Runtime checks:

| Check | Result |
| --- | --- |
| Temporary PostgreSQL 17 creation and identity verification | passed |
| Alembic upgrade through `0011_numeric_finite_checks` | passed |
| Runtime fixture tests | `8 passed, 713 deselected, 1 warning` |
| Identity-guarded cleanup | passed |

The full offline suite was rerun after the final test-fixture edits and passed;
the PostgreSQL migration/schema suites remain skipped when their separate
dedicated URLs are not configured.

## Known limitations

The fixture proves the approved PostgreSQL runtime boundary and persistence
primitive behavior only. It does not prove production Repository behavior,
durable account transactions, append-only role/trigger enforcement, UNKNOWN
commit reconciliation, or live/paper execution integration.
