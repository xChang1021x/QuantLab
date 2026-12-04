# Codex Task: P4-01 Backtest Simulation Contracts

## Assignment

Implement P4-01 only on branch `codex/p4-01-backtest-contracts`.

Read first:
- `AGENTS.md`
- `docs/backtesting_contracts.md`
- `docs/development_roadmap.md`
- `docs/acceptance_criteria.md`
- Existing contracts and tests under `quant_core/data`,
  `quant_core/research`, `quant_core/strategies`, and `tests`.

The four design decisions TD-017 through TD-020 in
`docs/backtesting_contracts.md` are approved and frozen. Do not reopen them
or substitute different semantics. If implementation reveals a genuine
contradiction or an underspecified behavior that blocks correctness, stop at
that boundary, document the precise question, and request human clarification.

## Required implementation scope

Create a focused, immutable, validated contract/configuration layer under
`quant_core/backtesting`. Use existing project conventions and standard
library types wherever practical. Keep `quant_core` independent of FastAPI,
SQLAlchemy, concrete market-data vendors, brokers, and frontend code.

The exact class/module names are an implementation choice, but the public
contracts must express:

1. Event/decision/execution time as aware UTC instants.
2. A signal's source bar and availability time, with validation that a fill
   cannot be assigned to that same bar and is eligible only on a later bar
   under the approved next-eligible-bar-open policy.
3. Explicit, named/versioned commission and slippage model identities and
   validated parameters.
4. Slippage in basis points with adverse direction: buy execution price above
   reference, sell execution price below reference. Use Decimal arithmetic.
5. Explicit intrabar ambiguity policy/diagnostic types. Do not implement
   invented OHLC paths or claim intrabar stop/limit simulation is supported.
6. A complete immutable backtest configuration identity containing strategy
   identity/parameters, dataset ID/data version, instrument/timeframe scope,
   time interval, initial capital/base currency, cost model identities and
   parameters, execution/ambiguity policies, and engine version.
7. Canonical JSON and SHA-256 run fingerprint, stable across mapping insertion
   order and rejecting non-finite numeric values.
8. A separate unique backtest result/execution ID type; repeated executions
   of one configuration must not be represented as the same result ID.

Avoid duplicate or conflicting representations of existing
`StrategyRunIdentity`. Compose/reuse existing strategy and dataset identity
where appropriate rather than silently changing P3 public interfaces.

## Required tests

Add focused pytest coverage for at least:

- Naive/non-UTC timestamps and invalid intervals/configurations are rejected.
- A bar unavailable at decision time cannot be consumed.
- A signal cannot fill against its source bar; next-bar-open eligibility is
  represented without requiring a full event loop.
- Buy and sell slippage directions are both adverse and use Decimal arithmetic.
- Commission/slippage configuration rejects invalid names, versions, rates,
  currencies, and non-finite values as applicable.
- Equivalent mappings with different insertion order produce the same
  canonical JSON/fingerprint.
- Changing each identity dimension (strategy/version/parameters, dataset or
  data version, instrument/timeframe/range, capital/currency, commission,
  slippage, execution/ambiguity policy, engine version) changes the
  fingerprint.
- Two actual execution IDs are distinct even when run fingerprints match.
- OHLC ambiguity is represented explicitly and never silently resolved in a
  favorable direction.

Tests must be deterministic and must not call network services or a broker.

## Explicit non-goals

Do NOT implement:
- A complete event loop or backtest engine.
- Portfolio/cash/position accounting or equity curves.
- Performance metrics (Sharpe, drawdown, returns, etc.).
- Stop/limit intrabar fills or inferred intrabar price paths.
- Broker adapters, paper trading, or live trading.
- API routes, frontend work, SQLAlchemy models, database writes, or Alembic
  migrations.
- Real order submission or changes to live-trading settings.

Do not add a dependency unless strictly necessary and justified.

## Documentation and status

Update `docs/acceptance_criteria.md` only for criteria genuinely implemented;
keep P4-02 through P4-06 unchecked. Update `docs/development_status.md` with
the P4-01 implementation details and exact validation results. Update the
roadmap only if the work-package status needs to change.

## Validation and completion report

Run from repository root:

```powershell
pytest
ruff check .
mypy quant_core backend
git diff --check
git status --short
git diff --stat
git diff
```

Do not claim a check passed unless it was actually executed. If a command
cannot run because the environment is unavailable, report that explicitly and
include the exact error. Review the complete diff for scope creep, future-data
leakage, float money arithmetic, and accidental live/broker paths.

At completion, report:
- Files added/changed.
- Public contracts and semantics implemented.
- Tests added and exact test/lint/type-check results.
- Any warnings or limitations.
- Confirmation that no database schema, live-trading setting, or broker path
  was changed.

Do not merge, open a pull request, or modify `main` without separate human
authorization.
