# QuantLab Development Status

## Current position

- Current phase: P2 — market data system.
- Current task: P2-01 — provider-neutral market data contracts and metadata.
- Branch: `codex/p1-03-03-alembic`.
- Recovery point before this task: commit `a8a49a1` on the prior feature branch.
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
- Alembic configuration and an empty baseline revision exist; the baseline is
  applied to PostgreSQL at `0001_baseline`.
- No business table exists.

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

## P1-03-03 implementation record

- Added `alembic.ini`, `migrations/env.py`,
  `migrations/script.py.mako`, and the empty `0001_baseline` revision.
- Alembic reuses the existing Pydantic Settings, SQLAlchemy Engine, and
  `Base.metadata`; no credentials are stored in migration configuration.
- `alembic heads`, `alembic history`, and `alembic upgrade head --sql` passed.
- The generated offline SQL contains only the Alembic version table and no
  business tables.
- `alembic current` reports `0001_baseline (head)`.
- `alembic check` reports no new upgrade operations.

## P1-03-03 completed

- The development database now reports revision `0001_baseline (head)`.
- `alembic check` reports no new upgrade operations.
- The database contains the Alembic version table and no business tables.

## P1-03-04 completed

- Added `tests/integration/conftest.py` with a PostgreSQL-aware Session fixture.
- The fixture skips clearly when PostgreSQL is unavailable and always rolls
  back and closes the Session after each test.
- Added a session-level `SELECT 1` integration test without creating tables or
  persistent test data.
- Validation: 6 Pytest tests passed, Ruff passed, and Mypy passed.

## Next task

P2-01: define provider-neutral market data contracts, including symbol,
exchange, timeframe, timestamp, availability timestamp, source, and data
version metadata. Do not implement a concrete provider before the contracts
and validation rules are documented.

## Recovery instructions

From the repository root:

```powershell
git status
git switch codex/p1-03-03-alembic
docker compose ps
```

Do not delete the PostgreSQL Volume or reset the branch. Continue from the
latest status entry and the current Git diff.

## Known limitations

- No business schema has been added yet; future schema changes must use
  Alembic.
- The frontend is still a placeholder.
- Live trading is not implemented and must remain disabled.
- Pytest emits one existing FastAPI/httpx deprecation warning.
