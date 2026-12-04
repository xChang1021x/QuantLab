# QuantLab Development Status

## Current position

- Current phase: P4 — reproducible backtesting.
- Current task: P4-02 — implement the event-driven backtest clock and event loop.
- Working branch: `codex/p4-01-backtest-contracts`.
- P4 design baseline: `docs/backtesting_contracts.md`, TD-017 through TD-020.
- P4-01 implementation and validation: complete; see the record below.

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

## P2-01 completed

- Added `quant_core/data/contracts.py` with provider-neutral `Instrument`,
  `Timeframe`, `DataSourceMetadata`, `PriceAdjustment`, and `MarketBar`.
- Enforced canonical symbol/exchange identifiers, Decimal OHLC values,
  positive prices, valid high/low envelopes, and non-negative integer volume.
- Enforced aware UTC timestamps and `available_at >= timestamp` to make
  availability semantics explicit and prevent future-data leakage.
- Recorded data source, data version, and raw/adjusted price state on every
  bar contract.
- Added unit tests for valid contracts, UTC requirements, availability order,
  OHLCV validation, and provenance fields.
- Added `docs/market_data_contracts.md` describing the provider adapter boundary.
- Validation: 11 Pytest tests passed, Ruff passed, and Mypy passed for 22 source
  files. Pytest emitted one existing FastAPI/httpx deprecation warning.

## P2-02 completed

- Added `HistoricalDataRequest` with UTC half-open intervals `[start, end)`.
- Added the `HistoricalDataProvider` Protocol without a vendor SDK or network
  dependency.
- Added `ingest_historical_bars` to enforce request identity, time range,
  source, price state, single data version, and strict chronological order.
- The ingestion boundary rejects duplicates and invalid output instead of
  silently sorting or repairing provider data.
- Added `docs/market_data_provider_boundary.md` and fake-provider unit tests.
- Validation: 20 Pytest tests passed, Ruff passed, and Mypy passed for 23 source
  files. Pytest emitted one existing FastAPI/httpx deprecation warning.

## P2-03 completed

- Added deterministic `DataQualityReport`, `DataQualityIssue`, severity, and
  stable issue-code types.
- Validation detects empty batches, duplicates, out-of-order bars, request
  range violations, identity mismatches, mixed source/version metadata, and
  mixed raw/adjusted price states without repairing the input.
- Added immutable `MarketDataProvenance` records and a
  `MarketDataProvenanceStore` Protocol as the future persistence boundary.
- Added `build_provenance` and unit tests for quality reports and provenance
  metadata validation.
- No SQLAlchemy model, Alembic migration, database write, or concrete provider
  storage adapter was added.
- Validation: 27 Pytest tests passed, Ruff passed, and Mypy passed for 25 source
  files. Pytest emitted one existing FastAPI/httpx deprecation warning.

## P2-04 completed

- Added availability-time utilities for selecting the latest known bar and
  aligning anchor/reference timeframes.
- Alignment only uses a reference bar when
  `reference.available_at <= anchor.available_at`.
- Inputs must be timestamp-ordered with non-decreasing availability times and
  must represent one instrument; violations are rejected without repair.
- Missing reference data remains `None` instead of being invented or silently
  forward-filled.
- Added `docs/multi_timeframe_alignment.md` and tests for delayed availability,
  equality, missing data, ordering, instrument identity, and UTC queries.
- Validation: 33 Pytest tests passed, Ruff passed, and Mypy passed for 26 source
  files. Pytest emitted one existing FastAPI/httpx deprecation warning.

## P3-01 completed

- Added `ResearchDataset` and immutable `InMemoryResearchDataset` foundations
  with dataset IDs and data versions.
- Dataset queries enforce point-in-time visibility using
  `bar.available_at <= as_of` and half-open timestamp windows.
- Added `StrategyContext` with instrument, timeframe, UTC decision time,
  point-in-time bars, dataset ID, and data version.
- Added the reusable `Strategy` Protocol and `StrategySignal` intent types;
  strategy output is not a broker order and contains no execution logic.
- Added `docs/research_strategy_foundation.md` and tests for future-data
  rejection, reproducibility metadata, and strategy signal boundaries.
- Validation: 41 Pytest tests passed, Ruff passed, and Mypy passed for 29 source
  files. Pytest emitted one existing FastAPI/httpx deprecation warning.

## P3-02 completed

- Added `IndicatorContext` with point-in-time bars, dataset identity, and data
  version checks.
- Added the `Indicator` Protocol and reproducible `IndicatorResult` metadata.
- Added `SimpleMovingAverage` as the minimal Decimal reference indicator.
- Indicator calculations return no value until the full lookback is available
  and cannot see bars unavailable at `as_of`.
- Added `docs/indicator_contracts.md` and explicit future-data leakage tests.
- Validation: 45 Pytest tests passed, Ruff passed, and Mypy passed for 30 source
  files. Pytest emitted one existing FastAPI/httpx deprecation warning.

## P3-03 completed

- Added immutable `StrategyParameters` records with deterministic JSON
  serialization and validation of names, duplicates, and non-JSON values.
- Added `StrategyDefinition` for stable strategy name/version/parameters.
- Added `StrategyRunIdentity` with dataset/data-version identity and a
  deterministic SHA-256 fingerprint for future backtest records.
- Added `docs/strategy_versioning.md` and unit tests for reproducibility.
- Validation: 48 Pytest tests passed, Ruff passed, and Mypy passed for 31
  source files. Pytest emitted one existing FastAPI/httpx deprecation warning.

## P4-01 completed

- Added immutable event/decision/execution contracts with UTC validation and
  next-eligible-bar-open enforcement that rejects same-bar fills.
- Added pluggable `CommissionModel` and `SlippageModel` protocols plus
  explicit per-share commission and basis-point slippage reference models.
- Added named/versioned intrabar ambiguity policy and diagnostic types without
  inventing an OHLC price path.
- Added complete `BacktestConfig` and `BacktestRunIdentity` canonical JSON and
  SHA-256 fingerprint coverage for all TD-020 inputs.
- Added independent UUID-backed `BacktestResultId` values for repeated runs.
- Added focused unit tests; no engine, ledger, metrics, persistence, broker,
  API, frontend, or live-order path was added.
- Validation: 58 Pytest tests passed, Ruff passed, Mypy passed for 35 source
  files, and `git diff --check` passed. Pytest emitted one existing
  FastAPI/httpx deprecation warning.

## Next task

P4-02: implement the event-driven clock and event loop only. Preserve the
P4-01 contracts and do not add portfolio accounting, performance metrics,
database persistence, broker integration, API, frontend, or live-order paths.

## Recovery instructions

From the repository root:

```powershell
git status
git switch codex/p4-01-backtest-contracts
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
