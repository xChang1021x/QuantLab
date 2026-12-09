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
    "0011": (),
}

MIGRATION_INDEXES: dict[str, tuple[str, ...]] = {
    "0010": (
        "ix_instruments_exchange_symbol",
        "ix_strategies_name_version",
        "ix_trading_sessions_exchange_day",
        "ix_paper_accounts_gate_state",
        "ix_market_events_instrument_available",
        "ix_market_events_source_sequence",
        "ix_market_events_quote_id",
        "ix_strategy_runs_account_status_time",
        "ix_paper_orders_account_status_sequence",
        "ix_paper_orders_strategy_time",
        "ix_command_records_account_created",
        "ix_command_records_order",
        "ix_status_history_order_time",
        "ix_status_history_account_time",
        "ix_cash_reservations_account_status",
        "ix_position_reservations_account_instrument_status",
        "ix_paper_fills_account_executed",
        "ix_paper_fills_market_event",
        "ix_risk_decisions_account_order_time",
        "ix_risk_decisions_result",
        "ix_risk_events_account_type_time",
        "ix_system_events_source_type_time",
        "ix_system_events_account_time",
        "ix_ledger_account_sequence",
        "ix_ledger_fill",
        "ix_snapshots_account_version_time",
        "ix_positions_account_version",
        "ix_strategy_positions_account_instrument",
        "ix_recovery_checkpoints_account_status_time",
        "ix_runtime_checkpoints_run_version",
        "ix_runtime_checkpoints_run_history",
        "ix_runtime_checkpoints_source_sequence",
        "ix_attempt_events_account_attempt",
        "ix_attempt_events_command_time",
        "uq_ledger_one_opening_cash_per_account",
    )
}

# Fixed corrective-migration ownership registry.  This is intentionally kept
# independent of ORM inspection so the 0011 revision cannot silently change
# when a model is edited.
MIGRATION_FINITE_NUMERIC_CHECKS: tuple[tuple[str, str, str, bool], ...] = (
    (
        "paper_account_snapshots",
        "cash_balance",
        "ck_paper_account_snapshots_cash_balance_finite",
        False,
    ),
    (
        "paper_account_snapshots",
        "total_reserved_cash",
        "ck_paper_account_snapshots_total_reserved_cash_finite",
        False,
    ),
    ("paper_accounts", "cash_balance", "ck_paper_accounts_cash_balance_finite", False),
    (
        "paper_accounts",
        "total_reserved_cash",
        "ck_paper_accounts_total_reserved_cash_finite",
        False,
    ),
    (
        "paper_cash_reservations",
        "original_amount",
        "ck_paper_cash_reservations_original_amount_finite",
        False,
    ),
    (
        "paper_cash_reservations",
        "remaining_amount",
        "ck_paper_cash_reservations_remaining_amount_finite",
        False,
    ),
    ("paper_fills", "reference_price", "ck_paper_fills_reference_price_finite", False),
    ("paper_fills", "execution_price", "ck_paper_fills_execution_price_finite", False),
    ("paper_fills", "quantity", "ck_paper_fills_quantity_finite", False),
    ("paper_fills", "commission", "ck_paper_fills_commission_finite", False),
    (
        "paper_ledger_entries",
        "quantity_delta",
        "ck_paper_ledger_entries_quantity_delta_finite",
        False,
    ),
    ("paper_ledger_entries", "cash_delta", "ck_paper_ledger_entries_cash_delta_finite", False),
    ("paper_ledger_entries", "fee_delta", "ck_paper_ledger_entries_fee_delta_finite", False),
    (
        "paper_ledger_entries",
        "realized_pnl_delta",
        "ck_paper_ledger_entries_realized_pnl_delta_finite",
        False,
    ),
    (
        "paper_ledger_entries",
        "cost_basis_delta",
        "ck_paper_ledger_entries_cost_basis_delta_finite",
        False,
    ),
    (
        "paper_ledger_entries",
        "sold_cost_basis",
        "ck_paper_ledger_entries_sold_cost_basis_finite",
        True,
    ),
    ("paper_orders", "quantity", "ck_paper_orders_quantity_finite", False),
    (
        "paper_position_reservations",
        "original_quantity",
        "ck_paper_position_reservations_original_quantity_finite",
        False,
    ),
    (
        "paper_position_reservations",
        "remaining_quantity",
        "ck_paper_position_reservations_remaining_quantity_finite",
        False,
    ),
    ("paper_positions", "quantity", "ck_paper_positions_quantity_finite", False),
    ("paper_positions", "reserved_quantity", "ck_paper_positions_reserved_quantity_finite", False),
    ("paper_positions", "cost_basis", "ck_paper_positions_cost_basis_finite", False),
    ("paper_strategy_positions", "quantity", "ck_paper_strategy_positions_quantity_finite", False),
    (
        "paper_strategy_positions",
        "reserved_quantity",
        "ck_paper_strategy_positions_reserved_quantity_finite",
        False,
    ),
    (
        "paper_strategy_positions",
        "cost_basis",
        "ck_paper_strategy_positions_cost_basis_finite",
        False,
    ),
    ("risk_decisions", "quantity", "ck_risk_decisions_quantity_finite", True),
    ("risk_decisions", "execution_price", "ck_risk_decisions_execution_price_finite", True),
    ("risk_decisions", "notional", "ck_risk_decisions_notional_finite", True),
)

# All current ORM foreign keys can be created with their owning table because
# the table plan places every parent revision first. No deferred FK is needed.
DEFERRED_FOREIGN_KEYS: dict[str, tuple[str, ...]] = {}


def revision_for_table(table_name: str) -> str:
    """Return the planned revision for one table."""

    for revision, tables in MIGRATION_TABLES.items():
        if table_name in tables:
            return revision
    raise KeyError(table_name)


__all__ = [
    "DEFERRED_FOREIGN_KEYS",
    "MIGRATION_INDEXES",
    "MIGRATION_FINITE_NUMERIC_CHECKS",
    "MIGRATION_TABLES",
    "revision_for_table",
]
