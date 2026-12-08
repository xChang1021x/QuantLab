"""Create strategy-run and immutable market-event evidence tables."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0004_strategy_runs_market_events"
down_revision: str | None = "0003_paper_accounts"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create strategy runs and provider event envelopes."""

    op.create_table(
        "strategy_runs",
        sa.Column("strategy_run_id", sa.Text(), nullable=False),
        sa.Column("account_id", sa.Text(), nullable=False),
        sa.Column("strategy_id", sa.Text(), nullable=False),
        sa.Column("config_fingerprint", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("started_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("ended_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("strategy_run_id"),
        sa.UniqueConstraint("account_id", "strategy_run_id", name="uq_strategy_runs_account_id"),
        sa.ForeignKeyConstraint(
            ["account_id"], ["paper_accounts.account_id"], name="fk_strategy_runs_account"
        ),
        sa.ForeignKeyConstraint(
            ["strategy_id"], ["strategies.strategy_id"], name="fk_strategy_runs_strategy"
        ),
        sa.CheckConstraint(
            "status IN ('created', 'running', 'paused', 'completed', 'failed')",
            name="ck_strategy_runs_status",
        ),
        sa.CheckConstraint(
            "length(trim(strategy_run_id)) > 0", name="ck_strategy_runs_id_nonempty"
        ),
    )
    op.create_table(
        "market_data_events",
        sa.Column("market_event_id", sa.Text(), nullable=False),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("source_event_id", sa.Text(), nullable=False),
        sa.Column("instrument_id", sa.Text(), nullable=False),
        sa.Column("event_type", sa.Text(), nullable=False),
        sa.Column("event_time", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("received_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("available_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("source_sequence", sa.BigInteger(), nullable=False),
        sa.Column("payload_identity", sa.Text(), nullable=False),
        sa.Column("quote_id", sa.Text(), nullable=True),
        sa.Column("price_type", sa.Text(), nullable=False),
        sa.Column("payload", JSONB(), nullable=False),
        sa.PrimaryKeyConstraint("market_event_id"),
        sa.UniqueConstraint("source", "source_event_id", name="uq_market_events_source_event"),
        sa.UniqueConstraint(
            "source",
            "instrument_id",
            "source_sequence",
            name="uq_market_events_source_instrument_sequence",
        ),
        sa.ForeignKeyConstraint(
            ["instrument_id"],
            ["instruments.instrument_id"],
            name="fk_market_events_instrument",
        ),
        sa.CheckConstraint("source_sequence >= 0", name="ck_market_events_sequence_nonnegative"),
        sa.CheckConstraint(
            "available_at >= event_time", name="ck_market_events_available_after_event"
        ),
        sa.CheckConstraint(
            "available_at >= received_at", name="ck_market_events_available_after_received"
        ),
        sa.CheckConstraint(
            "length(trim(market_event_id)) > 0", name="ck_market_events_id_nonempty"
        ),
        sa.CheckConstraint("length(trim(source)) > 0", name="ck_market_events_source_nonempty"),
        sa.CheckConstraint(
            "length(trim(source_event_id)) > 0",
            name="ck_market_events_source_event_nonempty",
        ),
    )


def downgrade() -> None:
    """Remove market events before their instrument parent and runs first."""

    op.drop_table("market_data_events")
    op.drop_table("strategy_runs")
