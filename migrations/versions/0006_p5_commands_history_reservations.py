"""Create command, order-history and reservation records."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0006_commands_history_reservations"
down_revision: str | None = "0005_paper_orders"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_ORDER_STATUSES = (
    "'created', 'risk_check', 'accepted', 'pending', 'filled', "
    "'cancelled', 'rejected', 'expired', 'reconciliation_required'"
)


def upgrade() -> None:
    """Create command identity, status history and resource reservations."""

    op.create_table(
        "paper_command_records",
        sa.Column("account_id", sa.Text(), nullable=False),
        sa.Column("command_id", sa.Text(), nullable=False),
        sa.Column("content_digest", sa.Text(), nullable=False),
        sa.Column("command_type", sa.Text(), nullable=False),
        sa.Column("order_id", sa.Text(), nullable=True),
        sa.Column("execution_attempt_id", sa.Text(), nullable=True),
        sa.Column("first_result", sa.Text(), nullable=False),
        sa.Column("reconciliation_state", sa.Text(), nullable=False),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("completed_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("record_version", sa.BigInteger(), nullable=False),
        sa.PrimaryKeyConstraint("account_id", "command_id"),
        sa.ForeignKeyConstraint(
            ["account_id"], ["paper_accounts.account_id"], name="fk_command_records_account"
        ),
        sa.ForeignKeyConstraint(
            ["account_id", "order_id"],
            ["paper_orders.account_id", "paper_orders.order_id"],
            name="fk_command_records_account_order",
        ),
        sa.UniqueConstraint("execution_attempt_id", name="uq_command_records_execution_attempt"),
        sa.UniqueConstraint(
            "account_id",
            "command_id",
            "execution_attempt_id",
            name="uq_command_records_account_command_attempt",
        ),
        sa.CheckConstraint(
            "reconciliation_state IN ('none', 'reconciliation_required', 'resolved')",
            name="ck_command_records_reconciliation_state",
        ),
        sa.CheckConstraint("record_version >= 0", name="ck_command_records_version_nonnegative"),
        sa.CheckConstraint(
            "execution_attempt_id IS NULL OR length(trim(execution_attempt_id)) > 0",
            name="ck_command_records_attempt_id_nonempty",
        ),
        sa.CheckConstraint("length(trim(command_id)) > 0", name="ck_command_records_id_nonempty"),
    )
    op.create_table(
        "paper_order_status_history",
        sa.Column("status_event_id", sa.Text(), nullable=False),
        sa.Column("account_id", sa.Text(), nullable=False),
        sa.Column("order_id", sa.Text(), nullable=False),
        sa.Column("command_id", sa.Text(), nullable=False),
        sa.Column("previous_status", sa.Text(), nullable=True),
        sa.Column("new_status", sa.Text(), nullable=False),
        sa.Column("event_time", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("recorded_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("reason_code", sa.Text(), nullable=False),
        sa.Column("diagnostic", JSONB(), nullable=False),
        sa.PrimaryKeyConstraint("status_event_id"),
        sa.ForeignKeyConstraint(
            ["account_id"], ["paper_accounts.account_id"], name="fk_status_history_account"
        ),
        sa.ForeignKeyConstraint(
            ["account_id", "order_id"],
            ["paper_orders.account_id", "paper_orders.order_id"],
            name="fk_status_history_account_order",
        ),
        sa.CheckConstraint(
            f"new_status IN ({_ORDER_STATUSES})", name="ck_status_history_new_status"
        ),
        sa.CheckConstraint(
            f"previous_status IS NULL OR previous_status IN ({_ORDER_STATUSES})",
            name="ck_status_history_previous_status",
        ),
        sa.CheckConstraint(
            "(new_status = 'created' AND previous_status IS NULL) OR "
            "(new_status <> 'created' AND previous_status IS NOT NULL)",
            name="ck_status_history_created_previous",
        ),
        sa.CheckConstraint(
            "length(trim(status_event_id)) > 0", name="ck_status_history_id_nonempty"
        ),
    )
    op.create_table(
        "paper_cash_reservations",
        sa.Column("reservation_id", sa.Text(), nullable=False),
        sa.Column("account_id", sa.Text(), nullable=False),
        sa.Column("order_id", sa.Text(), nullable=False),
        sa.Column("strategy_run_id", sa.Text(), nullable=False),
        sa.Column("original_amount", sa.Numeric(38, 10, asdecimal=True), nullable=False),
        sa.Column("remaining_amount", sa.Numeric(38, 10, asdecimal=True), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("terminal_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("version", sa.BigInteger(), nullable=False),
        sa.PrimaryKeyConstraint("reservation_id"),
        sa.ForeignKeyConstraint(
            ["account_id"], ["paper_accounts.account_id"], name="fk_cash_reservations_account"
        ),
        sa.ForeignKeyConstraint(
            ["account_id", "order_id"],
            ["paper_orders.account_id", "paper_orders.order_id"],
            name="fk_cash_reservations_account_order",
        ),
        sa.ForeignKeyConstraint(
            ["account_id", "strategy_run_id"],
            ["strategy_runs.account_id", "strategy_runs.strategy_run_id"],
            name="fk_cash_reservations_account_strategy_run",
        ),
        sa.UniqueConstraint("account_id", "order_id", name="uq_cash_reservations_account_order"),
        sa.CheckConstraint("original_amount > 0", name="ck_cash_reservations_original_positive"),
        sa.CheckConstraint(
            "remaining_amount >= 0 AND remaining_amount <= original_amount",
            name="ck_cash_reservations_remaining_bounds",
        ),
        sa.CheckConstraint(
            "status IN ('active', 'released', 'consumed', 'reconciliation_required')",
            name="ck_cash_reservations_status",
        ),
        sa.CheckConstraint(
            "((status IN ('active', 'reconciliation_required') AND terminal_at IS NULL) OR "
            "(status IN ('released', 'consumed') AND terminal_at IS NOT NULL))",
            name="ck_cash_reservations_terminal_pair",
        ),
        sa.CheckConstraint(
            "(status IN ('active', 'reconciliation_required') AND remaining_amount > 0) OR "
            "(status IN ('released', 'consumed') AND remaining_amount = 0)",
            name="ck_cash_reservations_remaining_by_status",
        ),
        sa.CheckConstraint("version >= 0", name="ck_cash_reservations_version_nonnegative"),
        sa.CheckConstraint(
            "length(trim(reservation_id)) > 0", name="ck_cash_reservations_id_nonempty"
        ),
    )
    op.create_table(
        "paper_position_reservations",
        sa.Column("reservation_id", sa.Text(), nullable=False),
        sa.Column("account_id", sa.Text(), nullable=False),
        sa.Column("order_id", sa.Text(), nullable=False),
        sa.Column("strategy_run_id", sa.Text(), nullable=False),
        sa.Column("instrument_id", sa.Text(), nullable=False),
        sa.Column("original_quantity", sa.Numeric(38, 10, asdecimal=True), nullable=False),
        sa.Column("remaining_quantity", sa.Numeric(38, 10, asdecimal=True), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("terminal_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("version", sa.BigInteger(), nullable=False),
        sa.PrimaryKeyConstraint("reservation_id"),
        sa.ForeignKeyConstraint(
            ["account_id"],
            ["paper_accounts.account_id"],
            name="fk_position_reservations_account",
        ),
        sa.ForeignKeyConstraint(
            ["instrument_id"],
            ["instruments.instrument_id"],
            name="fk_position_reservations_instrument",
        ),
        sa.ForeignKeyConstraint(
            ["account_id", "order_id"],
            ["paper_orders.account_id", "paper_orders.order_id"],
            name="fk_position_reservations_account_order",
        ),
        sa.ForeignKeyConstraint(
            ["account_id", "strategy_run_id"],
            ["strategy_runs.account_id", "strategy_runs.strategy_run_id"],
            name="fk_position_reservations_account_strategy_run",
        ),
        sa.UniqueConstraint(
            "account_id", "order_id", name="uq_position_reservations_account_order"
        ),
        sa.CheckConstraint(
            "original_quantity > 0", name="ck_position_reservations_original_positive"
        ),
        sa.CheckConstraint(
            "remaining_quantity >= 0 AND remaining_quantity <= original_quantity",
            name="ck_position_reservations_remaining_bounds",
        ),
        sa.CheckConstraint(
            "status IN ('active', 'released', 'consumed', 'reconciliation_required')",
            name="ck_position_reservations_status",
        ),
        sa.CheckConstraint(
            "((status IN ('active', 'reconciliation_required') AND terminal_at IS NULL) OR "
            "(status IN ('released', 'consumed') AND terminal_at IS NOT NULL))",
            name="ck_position_reservations_terminal_pair",
        ),
        sa.CheckConstraint(
            "(status IN ('active', 'reconciliation_required') AND remaining_quantity > 0) OR "
            "(status IN ('released', 'consumed') AND remaining_quantity = 0)",
            name="ck_position_reservations_remaining_by_status",
        ),
        sa.CheckConstraint("version >= 0", name="ck_position_reservations_version_nonnegative"),
        sa.CheckConstraint(
            "length(trim(reservation_id)) > 0", name="ck_position_reservations_id_nonempty"
        ),
    )


def downgrade() -> None:
    """Remove reservations, status history and command records."""

    op.drop_table("paper_position_reservations")
    op.drop_table("paper_cash_reservations")
    op.drop_table("paper_order_status_history")
    op.drop_table("paper_command_records")
