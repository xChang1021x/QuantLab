"""Create immutable reference and trading-session entities."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002_reference_entities"
down_revision: str | None = "0001_baseline"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create instruments, strategies and trading sessions."""

    op.create_table(
        "instruments",
        sa.Column("instrument_id", sa.Text(), nullable=False),
        sa.Column("exchange", sa.Text(), nullable=False),
        sa.Column("symbol", sa.Text(), nullable=False),
        sa.Column("asset_class", sa.Text(), nullable=False),
        sa.Column("currency", sa.CHAR(length=3), nullable=False),
        sa.Column("identity_version", sa.Text(), nullable=False),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("instrument_id"),
        sa.UniqueConstraint("exchange", "symbol", name="uq_instruments_exchange_symbol"),
        sa.CheckConstraint("length(trim(instrument_id)) > 0", name="ck_instruments_id_nonempty"),
        sa.CheckConstraint("length(trim(exchange)) > 0", name="ck_instruments_exchange_nonempty"),
        sa.CheckConstraint("length(trim(symbol)) > 0", name="ck_instruments_symbol_nonempty"),
    )
    op.create_table(
        "strategies",
        sa.Column("strategy_id", sa.Text(), nullable=False),
        sa.Column("strategy_name", sa.Text(), nullable=False),
        sa.Column("strategy_version", sa.Text(), nullable=False),
        sa.Column("parameter_fingerprint", sa.Text(), nullable=False),
        sa.Column("data_version", sa.Text(), nullable=False),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("strategy_id"),
        sa.UniqueConstraint(
            "strategy_name",
            "strategy_version",
            "parameter_fingerprint",
            name="uq_strategies_version_parameters",
        ),
        sa.CheckConstraint("length(trim(strategy_id)) > 0", name="ck_strategies_id_nonempty"),
    )
    op.create_table(
        "trading_sessions",
        sa.Column("session_id", sa.Text(), nullable=False),
        sa.Column("exchange", sa.Text(), nullable=False),
        sa.Column("trading_day", sa.Date(), nullable=False),
        sa.Column("timezone", sa.Text(), nullable=False),
        sa.Column("opened_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("closed_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("session_state", sa.Text(), nullable=False),
        sa.Column("policy_version", sa.Text(), nullable=False),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("session_id"),
        sa.CheckConstraint("closed_at > opened_at", name="ck_trading_sessions_close_after_open"),
        sa.CheckConstraint(
            "session_state IN ('scheduled', 'open', 'closed', 'halted')",
            name="ck_trading_sessions_state",
        ),
        sa.CheckConstraint("length(trim(session_id)) > 0", name="ck_trading_sessions_id_nonempty"),
    )


def downgrade() -> None:
    """Remove reference and session entities in reverse dependency order."""

    op.drop_table("trading_sessions")
    op.drop_table("strategies")
    op.drop_table("instruments")
