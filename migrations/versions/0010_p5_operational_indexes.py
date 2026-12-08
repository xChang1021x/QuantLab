"""Create operational indexes and the Opening Cash partial unique index."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0010_operational_indexes"
down_revision: str | None = "0009_attempts_recovery"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create only indexes declared by the reviewed ORM metadata."""

    indexes = (
        ("ix_instruments_exchange_symbol", "instruments", ("exchange", "symbol"), False),
        ("ix_strategies_name_version", "strategies", ("strategy_name", "strategy_version"), False),
        (
            "ix_trading_sessions_exchange_day",
            "trading_sessions",
            ("exchange", "trading_day"),
            False,
        ),
        (
            "ix_paper_accounts_gate_state",
            "paper_accounts",
            ("execution_gate_state", "kill_switch_state"),
            False,
        ),
        (
            "ix_market_events_instrument_available",
            "market_data_events",
            ("instrument_id", "available_at"),
            False,
        ),
        (
            "ix_market_events_source_sequence",
            "market_data_events",
            ("source", "source_sequence"),
            False,
        ),
        ("ix_market_events_quote_id", "market_data_events", ("quote_id",), False),
        (
            "ix_strategy_runs_account_status_time",
            "strategy_runs",
            ("account_id", "status", "started_at"),
            False,
        ),
        (
            "ix_paper_orders_account_status_sequence",
            "paper_orders",
            ("account_id", "status", "accepted_sequence"),
            False,
        ),
        ("ix_paper_orders_strategy_time", "paper_orders", ("strategy_run_id", "created_at"), False),
        (
            "ix_command_records_account_created",
            "paper_command_records",
            ("account_id", "created_at"),
            False,
        ),
        ("ix_command_records_order", "paper_command_records", ("order_id",), False),
        (
            "ix_status_history_order_time",
            "paper_order_status_history",
            ("order_id", "event_time"),
            False,
        ),
        (
            "ix_status_history_account_time",
            "paper_order_status_history",
            ("account_id", "event_time"),
            False,
        ),
        (
            "ix_cash_reservations_account_status",
            "paper_cash_reservations",
            ("account_id", "status"),
            False,
        ),
        (
            "ix_position_reservations_account_instrument_status",
            "paper_position_reservations",
            ("account_id", "instrument_id", "status"),
            False,
        ),
        ("ix_paper_fills_account_executed", "paper_fills", ("account_id", "executed_at"), False),
        (
            "ix_paper_fills_market_event",
            "paper_fills",
            ("market_event_id", "quote_event_time"),
            False,
        ),
        (
            "ix_risk_decisions_account_order_time",
            "risk_decisions",
            ("account_id", "order_id", "event_time"),
            False,
        ),
        ("ix_risk_decisions_result", "risk_decisions", ("account_id", "status"), False),
        (
            "ix_risk_events_account_type_time",
            "risk_events",
            ("account_id", "event_type", "event_time"),
            False,
        ),
        (
            "ix_system_events_source_type_time",
            "system_events",
            ("source", "event_type", "event_time"),
            False,
        ),
        ("ix_system_events_account_time", "system_events", ("account_id", "event_time"), False),
        (
            "ix_ledger_account_sequence",
            "paper_ledger_entries",
            ("account_id", "ledger_sequence"),
            False,
        ),
        ("ix_ledger_fill", "paper_ledger_entries", ("fill_id",), False),
        (
            "ix_snapshots_account_version_time",
            "paper_account_snapshots",
            ("account_id", "account_version", "created_at"),
            False,
        ),
        (
            "ix_positions_account_version",
            "paper_positions",
            ("account_id", "account_version"),
            False,
        ),
        (
            "ix_strategy_positions_account_instrument",
            "paper_strategy_positions",
            ("account_id", "instrument_id"),
            False,
        ),
        (
            "ix_recovery_checkpoints_account_status_time",
            "recovery_checkpoints",
            ("account_id", "status", "event_time"),
            False,
        ),
        (
            "ix_runtime_checkpoints_run_version",
            "strategy_runtime_checkpoints",
            ("strategy_run_id", "checkpoint_version"),
            False,
        ),
        (
            "ix_runtime_checkpoints_run_history",
            "strategy_runtime_checkpoints",
            ("strategy_run_id", "history_sequence"),
            False,
        ),
        (
            "ix_runtime_checkpoints_source_sequence",
            "strategy_runtime_checkpoints",
            ("source_sequence", "available_watermark"),
            False,
        ),
        (
            "ix_attempt_events_account_attempt",
            "paper_command_attempt_events",
            ("account_id", "execution_attempt_id"),
            False,
        ),
        (
            "ix_attempt_events_command_time",
            "paper_command_attempt_events",
            ("account_id", "command_id", "recorded_at"),
            False,
        ),
    )
    for index_name, table_name, columns, unique in indexes:
        op.create_index(index_name, table_name, list(columns), unique=unique)
    op.create_index(
        "uq_ledger_one_opening_cash_per_account",
        "paper_ledger_entries",
        ["account_id"],
        unique=True,
        postgresql_where=sa.text("entry_type = 'opening_cash'"),
    )


def downgrade() -> None:
    """Remove only indexes owned by this revision."""

    op.drop_index("uq_ledger_one_opening_cash_per_account", table_name="paper_ledger_entries")
    indexes = (
        ("ix_attempt_events_command_time", "paper_command_attempt_events"),
        ("ix_attempt_events_account_attempt", "paper_command_attempt_events"),
        ("ix_runtime_checkpoints_source_sequence", "strategy_runtime_checkpoints"),
        ("ix_runtime_checkpoints_run_history", "strategy_runtime_checkpoints"),
        ("ix_runtime_checkpoints_run_version", "strategy_runtime_checkpoints"),
        ("ix_recovery_checkpoints_account_status_time", "recovery_checkpoints"),
        ("ix_strategy_positions_account_instrument", "paper_strategy_positions"),
        ("ix_positions_account_version", "paper_positions"),
        ("ix_snapshots_account_version_time", "paper_account_snapshots"),
        ("ix_ledger_fill", "paper_ledger_entries"),
        ("ix_ledger_account_sequence", "paper_ledger_entries"),
        ("ix_system_events_account_time", "system_events"),
        ("ix_system_events_source_type_time", "system_events"),
        ("ix_risk_events_account_type_time", "risk_events"),
        ("ix_risk_decisions_result", "risk_decisions"),
        ("ix_risk_decisions_account_order_time", "risk_decisions"),
        ("ix_paper_fills_market_event", "paper_fills"),
        ("ix_paper_fills_account_executed", "paper_fills"),
        ("ix_position_reservations_account_instrument_status", "paper_position_reservations"),
        ("ix_cash_reservations_account_status", "paper_cash_reservations"),
        ("ix_status_history_account_time", "paper_order_status_history"),
        ("ix_status_history_order_time", "paper_order_status_history"),
        ("ix_command_records_order", "paper_command_records"),
        ("ix_command_records_account_created", "paper_command_records"),
        ("ix_paper_orders_strategy_time", "paper_orders"),
        ("ix_paper_orders_account_status_sequence", "paper_orders"),
        ("ix_strategy_runs_account_status_time", "strategy_runs"),
        ("ix_market_events_quote_id", "market_data_events"),
        ("ix_market_events_source_sequence", "market_data_events"),
        ("ix_market_events_instrument_available", "market_data_events"),
        ("ix_paper_accounts_gate_state", "paper_accounts"),
        ("ix_trading_sessions_exchange_day", "trading_sessions"),
        ("ix_strategies_name_version", "strategies"),
        ("ix_instruments_exchange_symbol", "instruments"),
    )
    for index_name, table_name in indexes:
        op.drop_index(index_name, table_name=table_name)
