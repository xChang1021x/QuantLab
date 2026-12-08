"""Create the paper-order projection and accepted-sequence contract."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005_paper_orders"
down_revision: str | None = "0004_strategy_runs_market_events"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create market-only paper orders."""

    statuses = (
        "'created', 'risk_check', 'accepted', 'pending', 'filled', "
        "'cancelled', 'rejected', 'expired', 'reconciliation_required'"
    )
    op.create_table(
        "paper_orders",
        sa.Column("order_id", sa.Text(), nullable=False),
        sa.Column("account_id", sa.Text(), nullable=False),
        sa.Column("command_id", sa.Text(), nullable=False),
        sa.Column("client_order_id", sa.Text(), nullable=False),
        sa.Column("strategy_run_id", sa.Text(), nullable=False),
        sa.Column("instrument_id", sa.Text(), nullable=False),
        sa.Column("side", sa.Text(), nullable=False),
        sa.Column("order_type", sa.Text(), nullable=False),
        sa.Column("quantity", sa.Numeric(38, 10, asdecimal=True), nullable=False),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("accepted_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("accepted_sequence", sa.BigInteger(), nullable=True),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("status_version", sa.BigInteger(), nullable=False),
        sa.Column("updated_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("order_id"),
        sa.UniqueConstraint("account_id", "command_id", name="uq_paper_orders_account_command"),
        sa.UniqueConstraint("account_id", "client_order_id", name="uq_paper_orders_account_client"),
        sa.UniqueConstraint("account_id", "order_id", name="uq_paper_orders_account_order"),
        sa.UniqueConstraint(
            "account_id", "accepted_sequence", name="uq_paper_orders_account_accept_sequence"
        ),
        sa.ForeignKeyConstraint(
            ["account_id"], ["paper_accounts.account_id"], name="fk_paper_orders_account"
        ),
        sa.ForeignKeyConstraint(
            ["instrument_id"], ["instruments.instrument_id"], name="fk_paper_orders_instrument"
        ),
        sa.ForeignKeyConstraint(
            ["account_id", "strategy_run_id"],
            ["strategy_runs.account_id", "strategy_runs.strategy_run_id"],
            name="fk_paper_orders_account_strategy_run",
        ),
        sa.CheckConstraint("quantity > 0", name="ck_paper_orders_quantity_positive"),
        sa.CheckConstraint("order_type = 'market'", name="ck_paper_orders_market_only"),
        sa.CheckConstraint("side IN ('buy', 'sell')", name="ck_paper_orders_side"),
        sa.CheckConstraint(f"status IN ({statuses})", name="ck_paper_orders_status"),
        sa.CheckConstraint(
            "(accepted_at IS NULL AND accepted_sequence IS NULL) OR "
            "(accepted_at IS NOT NULL AND accepted_sequence IS NOT NULL AND accepted_sequence > 0)",
            name="ck_paper_orders_acceptance_pair",
        ),
        sa.CheckConstraint(
            "accepted_at IS NULL OR accepted_at >= created_at",
            name="ck_paper_orders_acceptance_after_creation",
        ),
        sa.CheckConstraint(
            "updated_at >= created_at", name="ck_paper_orders_update_after_creation"
        ),
        sa.CheckConstraint(
            "accepted_at IS NULL OR updated_at >= accepted_at",
            name="ck_paper_orders_update_after_acceptance",
        ),
        sa.CheckConstraint(
            "status NOT IN ('accepted', 'pending', 'filled', 'cancelled', 'expired') OR "
            "(accepted_at IS NOT NULL AND accepted_sequence IS NOT NULL)",
            name="ck_paper_orders_accepted_status_metadata",
        ),
        sa.CheckConstraint(
            "status NOT IN ('created', 'risk_check') OR "
            "(accepted_at IS NULL AND accepted_sequence IS NULL)",
            name="ck_paper_orders_pre_acceptance_metadata",
        ),
        sa.CheckConstraint(
            "status_version >= 0", name="ck_paper_orders_status_version_nonnegative"
        ),
        sa.CheckConstraint("length(trim(order_id)) > 0", name="ck_paper_orders_id_nonempty"),
    )


def downgrade() -> None:
    """Remove paper orders."""

    op.drop_table("paper_orders")
