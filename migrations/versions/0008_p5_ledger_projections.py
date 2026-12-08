"""Create the append-only financial ledger and verified projections."""

from collections.abc import Sequence
from decimal import Decimal

import sqlalchemy as sa
from alembic import op

revision: str = "0008_ledger_projections"
down_revision: str | None = "0007_fills_risk_events"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create ledger facts, snapshots and account/strategy projections."""

    def numeric() -> sa.Numeric[Decimal]:
        """Return the frozen financial Numeric type."""

        return sa.Numeric(38, 10, asdecimal=True)
    op.create_table(
        "paper_ledger_entries",
        sa.Column("ledger_entry_id", sa.Text(), nullable=False),
        sa.Column("account_id", sa.Text(), nullable=False),
        sa.Column("entry_type", sa.Text(), nullable=False),
        sa.Column("fill_id", sa.Text(), nullable=True),
        sa.Column("order_id", sa.Text(), nullable=True),
        sa.Column("strategy_run_id", sa.Text(), nullable=True),
        sa.Column("instrument_id", sa.Text(), nullable=True),
        sa.Column("quantity_delta", numeric(), nullable=False),
        sa.Column("cash_delta", numeric(), nullable=False),
        sa.Column("fee_delta", numeric(), nullable=False),
        sa.Column("realized_pnl_delta", numeric(), nullable=False),
        sa.Column("cost_basis_delta", numeric(), nullable=False),
        sa.Column("sold_cost_basis", numeric(), nullable=True),
        sa.Column("accounting_precision_policy_version", sa.Text(), nullable=False),
        sa.Column("event_time", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("recorded_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("account_version", sa.BigInteger(), nullable=False),
        sa.Column("ledger_sequence", sa.BigInteger(), nullable=False),
        sa.Column("idempotency_key", sa.Text(), nullable=False),
        sa.PrimaryKeyConstraint("ledger_entry_id"),
        sa.UniqueConstraint("fill_id", name="uq_ledger_one_effect_per_fill"),
        sa.UniqueConstraint("account_id", "ledger_entry_id", name="uq_ledger_account_entry"),
        sa.UniqueConstraint("account_id", "ledger_sequence", name="uq_ledger_account_sequence"),
        sa.UniqueConstraint("account_id", "idempotency_key", name="uq_ledger_account_idempotency"),
        sa.ForeignKeyConstraint(
            ["account_id"], ["paper_accounts.account_id"], name="fk_ledger_account"
        ),
        sa.ForeignKeyConstraint(
            ["account_id", "fill_id"],
            ["paper_fills.account_id", "paper_fills.fill_id"],
            name="fk_ledger_account_fill",
        ),
        sa.ForeignKeyConstraint(
            ["account_id", "order_id"],
            ["paper_orders.account_id", "paper_orders.order_id"],
            name="fk_ledger_account_order",
        ),
        sa.ForeignKeyConstraint(
            ["account_id", "strategy_run_id"],
            ["strategy_runs.account_id", "strategy_runs.strategy_run_id"],
            name="fk_ledger_account_strategy_run",
        ),
        sa.ForeignKeyConstraint(
            ["instrument_id"], ["instruments.instrument_id"], name="fk_ledger_instrument"
        ),
        sa.CheckConstraint(
            "entry_type IN ('opening_cash', 'opening_position', 'buy', 'sell')",
            name="ck_ledger_entry_type",
        ),
        sa.CheckConstraint("account_version >= 0", name="ck_ledger_account_version_nonnegative"),
        sa.CheckConstraint("ledger_sequence >= 0", name="ck_ledger_sequence_nonnegative"),
        sa.CheckConstraint("fee_delta >= 0", name="ck_ledger_fee_nonnegative"),
        sa.CheckConstraint(
            "quantity_delta <> 0 OR cash_delta <> 0 OR fee_delta <> 0 OR "
            "realized_pnl_delta <> 0 OR cost_basis_delta <> 0",
            name="ck_ledger_not_all_zero",
        ),
        sa.CheckConstraint(
            "(entry_type IN ('buy', 'sell') AND fill_id IS NOT NULL AND order_id IS NOT NULL "
            "AND strategy_run_id IS NOT NULL AND instrument_id IS NOT NULL) OR "
            "(entry_type = 'opening_cash' AND fill_id IS NULL AND order_id IS NULL "
            "AND strategy_run_id IS NULL AND instrument_id IS NULL AND quantity_delta = 0 "
            "AND cost_basis_delta = 0 AND fee_delta = 0 AND realized_pnl_delta = 0 "
            "AND cash_delta > 0) OR "
            "(entry_type = 'opening_position' AND fill_id IS NULL AND order_id IS NULL "
            "AND strategy_run_id IS NOT NULL AND instrument_id IS NOT NULL "
            "AND quantity_delta > 0 AND cost_basis_delta >= 0 AND cash_delta = 0 "
            "AND fee_delta = 0 AND realized_pnl_delta = 0)",
            name="ck_ledger_entry_identity_by_type",
        ),
        sa.CheckConstraint(
            "entry_type <> 'buy' OR quantity_delta > 0",
            name="ck_ledger_buy_quantity_positive",
        ),
        sa.CheckConstraint(
            "entry_type <> 'sell' OR quantity_delta < 0",
            name="ck_ledger_sell_quantity_negative",
        ),
        sa.CheckConstraint("length(trim(ledger_entry_id)) > 0", name="ck_ledger_id_nonempty"),
    )
    op.create_table(
        "paper_account_snapshots",
        sa.Column("snapshot_id", sa.Text(), nullable=False),
        sa.Column("account_id", sa.Text(), nullable=False),
        sa.Column("account_version", sa.BigInteger(), nullable=False),
        sa.Column("ledger_sequence", sa.BigInteger(), nullable=False),
        sa.Column("cash_balance", numeric(), nullable=False),
        sa.Column("total_reserved_cash", numeric(), nullable=False),
        sa.Column("position_digest", sa.Text(), nullable=False),
        sa.Column("strategy_attribution_digest", sa.Text(), nullable=False),
        sa.Column("snapshot_hash", sa.Text(), nullable=False),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("snapshot_id"),
        sa.ForeignKeyConstraint(
            ["account_id"], ["paper_accounts.account_id"], name="fk_snapshots_account"
        ),
        sa.UniqueConstraint("account_id", "account_version", name="uq_snapshots_account_version"),
        sa.CheckConstraint("account_version >= 0", name="ck_snapshots_account_version_nonnegative"),
        sa.CheckConstraint("ledger_sequence >= 0", name="ck_snapshots_ledger_sequence_nonnegative"),
        sa.CheckConstraint("cash_balance >= 0", name="ck_snapshots_cash_nonnegative"),
        sa.CheckConstraint(
            "total_reserved_cash >= 0", name="ck_snapshots_reserved_cash_nonnegative"
        ),
        sa.CheckConstraint(
            "total_reserved_cash <= cash_balance",
            name="ck_snapshots_reserved_cash_lte_cash",
        ),
        sa.CheckConstraint("length(trim(snapshot_id)) > 0", name="ck_snapshots_id_nonempty"),
    )
    op.create_table(
        "paper_positions",
        sa.Column("account_id", sa.Text(), nullable=False),
        sa.Column("instrument_id", sa.Text(), nullable=False),
        sa.Column("quantity", numeric(), nullable=False),
        sa.Column("reserved_quantity", numeric(), nullable=False),
        sa.Column("cost_basis", numeric(), nullable=False),
        sa.Column("account_version", sa.BigInteger(), nullable=False),
        sa.Column("updated_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("account_id", "instrument_id"),
        sa.ForeignKeyConstraint(
            ["account_id"], ["paper_accounts.account_id"], name="fk_positions_account"
        ),
        sa.ForeignKeyConstraint(
            ["instrument_id"], ["instruments.instrument_id"], name="fk_positions_instrument"
        ),
        sa.CheckConstraint("quantity >= 0", name="ck_positions_quantity_nonnegative"),
        sa.CheckConstraint("reserved_quantity >= 0", name="ck_positions_reserved_nonnegative"),
        sa.CheckConstraint(
            "reserved_quantity <= quantity", name="ck_positions_reserved_lte_quantity"
        ),
        sa.CheckConstraint("cost_basis >= 0", name="ck_positions_cost_basis_nonnegative"),
        sa.CheckConstraint(
            "quantity <> 0 OR cost_basis = 0",
            name="ck_positions_zero_quantity_zero_basis",
        ),
        sa.CheckConstraint("account_version >= 0", name="ck_positions_version_nonnegative"),
    )
    op.create_table(
        "paper_strategy_positions",
        sa.Column("account_id", sa.Text(), nullable=False),
        sa.Column("strategy_run_id", sa.Text(), nullable=False),
        sa.Column("instrument_id", sa.Text(), nullable=False),
        sa.Column("quantity", numeric(), nullable=False),
        sa.Column("reserved_quantity", numeric(), nullable=False),
        sa.Column("cost_basis", numeric(), nullable=False),
        sa.Column("account_version", sa.BigInteger(), nullable=False),
        sa.Column("updated_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("account_id", "strategy_run_id", "instrument_id"),
        sa.ForeignKeyConstraint(
            ["account_id"], ["paper_accounts.account_id"], name="fk_strategy_positions_account"
        ),
        sa.ForeignKeyConstraint(
            ["account_id", "strategy_run_id"],
            ["strategy_runs.account_id", "strategy_runs.strategy_run_id"],
            name="fk_strategy_positions_account_strategy_run",
        ),
        sa.ForeignKeyConstraint(
            ["instrument_id"],
            ["instruments.instrument_id"],
            name="fk_strategy_positions_instrument",
        ),
        sa.CheckConstraint("quantity >= 0", name="ck_strategy_positions_quantity_nonnegative"),
        sa.CheckConstraint(
            "reserved_quantity >= 0", name="ck_strategy_positions_reserved_nonnegative"
        ),
        sa.CheckConstraint(
            "reserved_quantity <= quantity",
            name="ck_strategy_positions_reserved_lte_quantity",
        ),
        sa.CheckConstraint("cost_basis >= 0", name="ck_strategy_positions_cost_basis_nonnegative"),
        sa.CheckConstraint(
            "quantity <> 0 OR cost_basis = 0",
            name="ck_strategy_positions_zero_quantity_zero_basis",
        ),
        sa.CheckConstraint(
            "account_version >= 0", name="ck_strategy_positions_version_nonnegative"
        ),
    )


def downgrade() -> None:
    """Remove projections and ledger in reverse dependency order."""

    op.drop_table("paper_strategy_positions")
    op.drop_table("paper_positions")
    op.drop_table("paper_account_snapshots")
    op.drop_table("paper_ledger_entries")
