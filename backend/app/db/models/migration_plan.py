"""Static migration ownership plan for the P5-05 ORM metadata.

This module is a reviewable dependency plan, not an Alembic revision and not
an instruction to execute DDL.
"""

from __future__ import annotations

MIGRATION_TABLES: dict[str, tuple[str, ...]] = {
    "0002": ("instruments", "strategies", "trading_sessions"),
    "0003": ("paper_accounts",),
    "0004": ("strategy_runs", "market_data_events"),
    "0005": ("paper_orders",),
    "0006": (
        "paper_command_records",
        "paper_order_status_history",
        "paper_cash_reservations",
        "paper_position_reservations",
    ),
    "0007": ("paper_fills", "risk_decisions", "risk_events", "system_events"),
    "0008": (
        "paper_ledger_entries",
        "paper_account_snapshots",
        "paper_positions",
        "paper_strategy_positions",
    ),
    "0009": (
        "paper_command_attempt_events",
        "recovery_checkpoints",
        "strategy_runtime_checkpoints",
    ),
    "0010": (),
}

# All current ORM foreign keys can be created with their owning table because
# the table plan places every parent revision first. No deferred FK is needed.
DEFERRED_FOREIGN_KEYS: dict[str, tuple[str, ...]] = {}


def revision_for_table(table_name: str) -> str:
    """Return the planned revision for one table."""

    for revision, tables in MIGRATION_TABLES.items():
        if table_name in tables:
            return revision
    raise KeyError(table_name)


__all__ = ["DEFERRED_FOREIGN_KEYS", "MIGRATION_TABLES", "revision_for_table"]
