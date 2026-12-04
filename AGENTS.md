# QuantLab - AGENTS.md

## Project Overview

QuantLab is a personal quantitative trading platform
for US stocks and ETFs.

The development lifecycle is:

Research -> Backtest -> Paper Trading -> Live Trading.

The platform runs locally on a personal computer.

## Technology Stack

- Python 3.12+
- FastAPI
- React + TypeScript
- PostgreSQL
- SQLAlchemy 2
- Alembic
- Pandas / NumPy / Polars
- Pytest
- Ruff
- Docker Compose

## Architecture Rules

1. Keep quant_core independent of FastAPI and frontend.
2. Separate strategy logic from broker execution.
3. Use provider adapters for market data.
4. Use broker adapters for order execution.
5. Reuse strategy interfaces across backtest and paper trading.
6. Do not introduce microservices without explicit approval.
7. Keep business logic out of API route handlers.
8. All database schema changes must use Alembic.

## Quantitative Trading Rules

1. Never use future data in strategy calculations.
2. Every market bar must have a clear availability timestamp.
3. Multi-timeframe data must be aligned by availability time.
4. Backtests must model commissions and slippage.
5. Do not assume OHLC data reveals intrabar price sequence.
6. Use Decimal for money and order quantities where appropriate.
7. Store timestamps in UTC.
8. Use America/New_York for US market sessions.
9. Record strategy version, parameters and data version
   for every backtest run.

## Trading Safety

1. Live trading must be disabled by default.
2. Never place live orders without explicit approval.
3. Never hardcode API keys or credentials.
4. Never log secrets.
5. Every order must pass risk validation.
6. Orders must have unique client_order_id values.
7. Never blindly resubmit orders after a timeout.
8. Reconcile account positions and orders with broker state.
9. All destructive database operations require confirmation.

## Coding Standards

- Use type hints.
- Write docstrings for public interfaces.
- Prefer small, focused functions.
- Avoid unnecessary abstractions.
- Follow existing architecture.
- Do not introduce dependencies without justification.
- Write tests for new functionality.

## Required Validation

Before completing a task:

1. Run relevant Pytest tests.
2. Run Ruff.
3. Run type checks when applicable.
4. Review the complete Git diff.
5. Explain any known limitations.

## Development Workflow

- Work on one focused task at a time.
- Read existing code before editing.
- Propose a plan for non-trivial changes.
- Do not silently change public interfaces.
- Do not claim tests passed unless they were executed.
- Update documentation when architecture changes.
- Git Commit when A Mission Completed