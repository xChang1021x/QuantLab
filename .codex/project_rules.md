# QuantLab Codex Project Rules

These rules supplement the repository `AGENTS.md` for autonomous development.

## Working loop

1. Read `AGENTS.md`, `README.md`, and the current documents in `docs/`.
2. Inspect Git status and existing changes before editing.
3. Work on a `codex/` feature branch; never force-push or rewrite history.
4. Preserve user changes and do not commit `.env`, local storage, or secrets.
5. Make one focused change set, add tests, run the relevant checks, and review
   the complete diff.
6. Update `docs/development_status.md`, `docs/development_roadmap.md`, and
   `docs/technical_decisions.md` when a phase changes.
7. Stop and request confirmation for destructive database actions, credential
   changes, system configuration, remote changes, or real trading actions.

## Architecture guardrails

- Keep `quant_core` independent of FastAPI and frontend code.
- Keep strategy logic independent of broker execution.
- Use provider and broker adapters at explicit boundaries.
- Route handlers must not contain business logic.
- Use Alembic for all database schema changes.
- Use UTC timestamps and explicit market-session time zones.
- Keep live trading disabled by default.

## Validation commands

```powershell
python -m pytest -v
python -m ruff check .
python -m mypy backend quant_core
docker compose config --quiet
docker compose ps
```

Never claim a check passed unless it was actually executed.
