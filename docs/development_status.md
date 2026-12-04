# QuantLab Development Status

## Current position

- Current phase: P4 — reproducible backtesting.
- Current task: P4-01 — implement the approved backtest simulation contracts.
- Working branch: `codex/p4-01-backtest-contracts`.
- P4 design baseline: `docs/backtesting_contracts.md`, TD-017 through TD-020.
- P3 recovery point: `d6a79192f9d01541c715e8a21044bc5f80809a6f`.
- P4-01 implementation and validation: not yet recorded.

## Completed work

- P1: Engineering and database infrastructure complete.
- P2: Market data providers, normalization, validation, provenance, and
  availability-time alignment complete.
- P3-01: Research dataset and strategy interface foundation complete.
- P3-02: Indicator contracts and look-ahead tests complete.
- P3-03: Strategy versioning and parameter records complete.

## P3-03 validation record

- 48 Pytest tests passed.
- Ruff passed.
- Mypy passed for 31 source files.
- Pytest emitted one existing FastAPI/httpx deprecation warning.

## P4 approved design decisions

- TD-017: Event-driven clock; consume only available bars; signal-generated
  OHLC market orders use the next eligible bar open, never the signal bar.
- TD-018: Pluggable commission and basis-point slippage models; Decimal money
  arithmetic; adverse buy/sell slippage.
- TD-019: Do not infer intrabar price paths from OHLC; ambiguous execution must
  be conservatively handled, explicitly diagnosed, or rejected.
- TD-020: Deterministic run fingerprint covers strategy, data, cost models,
  execution policies, run configuration, and engine version; distinguish it
  from a unique execution result ID.

The full normative specification and Codex work instructions are in
`docs/backtesting_contracts.md`.

## Next task

P4-01: implement immutable, validated, framework-independent backtesting
contracts/configuration and focused tests only. Do not implement the complete
event loop, portfolio ledger, performance metrics, database persistence,
broker integration, API, frontend, or live-order path.

## Recovery instructions

From the repository root:

```powershell
git status
git switch codex/p4-01-backtest-contracts
git log -5 --oneline
```

Preserve local changes. Do not delete the PostgreSQL Volume, reset the branch,
or alter database state. Read `AGENTS.md` and
`docs/backtesting_contracts.md` before implementation.

## Known limitations

- No complete backtest engine exists yet.
- No business schema has been added; future schema changes must use Alembic.
- The frontend is still a placeholder.
- Live trading is not implemented and must remain disabled.
- Pytest emits one existing FastAPI/httpx deprecation warning.
