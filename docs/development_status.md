# QuantLab Development Status

## Current position

- Current phase: P1 — engineering and database infrastructure.
- Current task: P1-03-03 — Alembic baseline and migration workflow.
- Branch: `codex/p1-03-02-sqlalchemy-db`.
- Recovery point before this task: commit `4cf2ba5` on `main`.
- Working tree at task start: clean.

## Completed work

- P1-01: Monorepo directories, Python packaging, project rules, and local
  development configuration.
- P1-02: FastAPI application, `/api/v1/health`, settings model, logging,
  CORS, and health tests.
- P1-03-01: PostgreSQL 17 Compose service, localhost-only port binding,
  healthcheck, and Named Volume `quantlab_postgres_data`.

## Configuration and safety state

- The project-root `.env` is local-only and ignored by Git.
- PostgreSQL credentials were validated against the running container without
  exposing them in logs or documentation.
- `LIVE_TRADING_ENABLED` remains disabled.
- SQLAlchemy 2 and Psycopg 3 connection infrastructure is implemented.
- No Alembic migration or business table exists.

## P1-03-02 completed

- Added `backend/app/db/base.py` with a `DeclarativeBase` and no business models.
- Added `backend/app/db/session.py` with a synchronous SQLAlchemy 2 engine,
  Psycopg 3, `pool_pre_ping`, bounded local connection-pool settings, and a
  five-second connection timeout.
- Added a non-global `sessionmaker` with explicit request-scoped lifecycle.
- Added a FastAPI `get_db` generator dependency that always closes sessions.
- Added a `SELECT 1` connection helper without import-time database I/O.
- Added unit tests for engine/session configuration and session closure.
- Added a marked PostgreSQL integration test that skips clearly when the
  database is unavailable.
- Validation: 5 Pytest tests passed, Ruff passed, and Mypy passed for 21 source
  files. Pytest emitted one existing FastAPI/httpx deprecation warning.

## Next task

P1-03-03: establish the Alembic baseline and migration workflow. Do not add
business tables until that workflow is accepted.

## Recovery instructions

From the repository root:

```powershell
git status
git switch codex/p1-03-02-sqlalchemy-db
docker compose ps
```

Do not delete the PostgreSQL Volume or reset the branch. Continue from the
latest status entry and the current Git diff.

## Known limitations

- Alembic and business schema work are intentionally deferred.
- The frontend is still a placeholder.
- Live trading is not implemented and must remain disabled.
