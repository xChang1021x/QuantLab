"""Create immutable Fill and risk/system evidence tables."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0007_fills_risk_events"
down_revision: str | None = "0006_commands_history_reservations"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create Fill facts and auditable risk/system events."""

    op.create_table(
        "paper_fills",
        sa.Column("fill_id", sa.Text(), nullable=False),
        sa.Column("account_id", sa.Text(), nullable=False),
        sa.Column("order_id", sa.Text(), nullable=False),
        sa.Column("strategy_run_id", sa.Text(), nullable=False),
        sa.Column("instrument_id", sa.Text(), nullable=False),
        sa.Column("market_event_id", sa.Text(), nullable=False),
        sa.Column("quote_source", sa.Text(), nullable=False),
        sa.Column("quote_payload_identity", sa.Text(), nullable=False),
        sa.Column("quote_id", sa.Text(), nullable=False),
        sa.Column("quote_event_time", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("quote_available_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("reference_price", sa.Numeric(38, 10, asdecimal=True), nullable=False),
        sa.Column("execution_price", sa.Numeric(38, 10, asdecimal=True), nullable=False),
        sa.Column("quantity", sa.Numeric(38, 10, asdecimal=True), nullable=False),
        sa.Column("side", sa.Text(), nullable=False),
        sa.Column("commission", sa.Numeric(38, 10, asdecimal=True), nullable=False),
        sa.Column("commission_currency", sa.CHAR(length=3), nullable=False),
        sa.Column("slippage_model_identity", JSONB(), nullable=False),
        sa.Column("commission_model_identity", JSONB(), nullable=False),
        sa.Column("execution_policy_version", sa.Text(), nullable=False),
        sa.Column("accounting_precision_policy_version", sa.Text(), nullable=False),
        sa.Column("accepted_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("executed_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("candidate_digest", sa.Text(), nullable=False),
        sa.PrimaryKeyConstraint("fill_id"),
        sa.UniqueConstraint("account_id", "fill_id", name="uq_paper_fills_account_fill"),
        sa.UniqueConstraint("order_id", name="uq_paper_fills_order_success"),
        sa.ForeignKeyConstraint(
            ["account_id"], ["paper_accounts.account_id"], name="fk_paper_fills_account"
        ),
        sa.ForeignKeyConstraint(
            ["account_id", "order_id"],
            ["paper_orders.account_id", "paper_orders.order_id"],
            name="fk_paper_fills_account_order",
        ),
        sa.ForeignKeyConstraint(
            ["account_id", "strategy_run_id"],
            ["strategy_runs.account_id", "strategy_runs.strategy_run_id"],
            name="fk_paper_fills_account_strategy_run",
        ),
        sa.ForeignKeyConstraint(
            ["instrument_id"], ["instruments.instrument_id"], name="fk_paper_fills_instrument"
        ),
        sa.ForeignKeyConstraint(
            ["market_event_id"],
            ["market_data_events.market_event_id"],
            name="fk_paper_fills_market_event",
        ),
        sa.CheckConstraint("quantity > 0", name="ck_paper_fills_quantity_positive"),
        sa.CheckConstraint("reference_price > 0", name="ck_paper_fills_reference_price_positive"),
        sa.CheckConstraint("execution_price > 0", name="ck_paper_fills_execution_price_positive"),
        sa.CheckConstraint("commission >= 0", name="ck_paper_fills_commission_nonnegative"),
        sa.CheckConstraint("commission_currency = 'USD'", name="ck_paper_fills_usd_commission"),
        sa.CheckConstraint("side IN ('buy', 'sell')", name="ck_paper_fills_side"),
        sa.CheckConstraint(
            "quote_event_time <= quote_available_at",
            name="ck_paper_fills_quote_event_before_available",
        ),
        sa.CheckConstraint(
            "quote_available_at <= accepted_at",
            name="ck_paper_fills_quote_available_before_acceptance",
        ),
        sa.CheckConstraint(
            "accepted_at <= executed_at", name="ck_paper_fills_acceptance_before_execution"
        ),
        sa.CheckConstraint("length(trim(fill_id)) > 0", name="ck_paper_fills_id_nonempty"),
    )
    op.create_table(
        "risk_decisions",
        sa.Column("decision_id", sa.Text(), nullable=False),
        sa.Column("account_id", sa.Text(), nullable=False),
        sa.Column("command_id", sa.Text(), nullable=False),
        sa.Column("requested_order_identity", JSONB(), nullable=False),
        sa.Column("order_id", sa.Text(), nullable=True),
        sa.Column("strategy_run_id", sa.Text(), nullable=True),
        sa.Column("account_version", sa.BigInteger(), nullable=False),
        sa.Column("session_id", sa.Text(), nullable=True),
        sa.Column("rule_id", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("reason_code", sa.Text(), nullable=False),
        sa.Column("input_snapshot_id", sa.Text(), nullable=True),
        sa.Column("input_snapshot", JSONB(), nullable=True),
        sa.Column("input_event_id", sa.Text(), nullable=True),
        sa.Column("quantity", sa.Numeric(38, 10, asdecimal=True), nullable=True),
        sa.Column("execution_price", sa.Numeric(38, 10, asdecimal=True), nullable=True),
        sa.Column("notional", sa.Numeric(38, 10, asdecimal=True), nullable=True),
        sa.Column("quote_id", sa.Text(), nullable=True),
        sa.Column("decision_digest", sa.Text(), nullable=False),
        sa.Column("risk_policy_version", sa.Text(), nullable=False),
        sa.Column("processing_time", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("event_time", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("recorded_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("decision_id"),
        sa.UniqueConstraint(
            "account_id", "order_id", "decision_digest", name="uq_risk_decisions_order_digest"
        ),
        sa.ForeignKeyConstraint(
            ["account_id"], ["paper_accounts.account_id"], name="fk_risk_decisions_account"
        ),
        sa.ForeignKeyConstraint(
            ["account_id", "command_id"],
            ["paper_command_records.account_id", "paper_command_records.command_id"],
            name="fk_risk_decisions_command",
        ),
        sa.ForeignKeyConstraint(
            ["account_id", "order_id"],
            ["paper_orders.account_id", "paper_orders.order_id"],
            name="fk_risk_decisions_account_order",
        ),
        sa.ForeignKeyConstraint(
            ["account_id", "strategy_run_id"],
            ["strategy_runs.account_id", "strategy_runs.strategy_run_id"],
            name="fk_risk_decisions_account_strategy_run",
        ),
        sa.ForeignKeyConstraint(
            ["input_event_id"],
            ["market_data_events.market_event_id"],
            name="fk_risk_decisions_input_event",
        ),
        sa.ForeignKeyConstraint(
            ["session_id"], ["trading_sessions.session_id"], name="fk_risk_decisions_session"
        ),
        sa.CheckConstraint(
            "status IN ('approved', 'rejected', 'unknown')", name="ck_risk_decisions_status"
        ),
        sa.CheckConstraint("account_version >= 0", name="ck_risk_decisions_account_version"),
        sa.CheckConstraint("quantity IS NULL OR quantity > 0", name="ck_risk_decisions_quantity"),
        sa.CheckConstraint("notional IS NULL OR notional >= 0", name="ck_risk_decisions_notional"),
        sa.CheckConstraint(
            "execution_price IS NULL OR execution_price > 0",
            name="ck_risk_decisions_execution_price",
        ),
        sa.CheckConstraint(
            "status <> 'approved' OR "
            "(session_id IS NOT NULL AND input_snapshot IS NOT NULL "
            "AND input_event_id IS NOT NULL AND quote_id IS NOT NULL "
            "AND quantity IS NOT NULL AND execution_price IS NOT NULL "
            "AND notional IS NOT NULL)",
            name="ck_risk_decisions_approved_input_complete",
        ),
        sa.CheckConstraint("length(trim(decision_id)) > 0", name="ck_risk_decisions_id_nonempty"),
    )
    op.create_table(
        "risk_events",
        sa.Column("risk_event_id", sa.Text(), nullable=False),
        sa.Column("account_id", sa.Text(), nullable=True),
        sa.Column("order_id", sa.Text(), nullable=True),
        sa.Column("strategy_run_id", sa.Text(), nullable=True),
        sa.Column("event_type", sa.Text(), nullable=False),
        sa.Column("result", sa.Text(), nullable=False),
        sa.Column("event_time", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("diagnostic", JSONB(), nullable=False),
        sa.PrimaryKeyConstraint("risk_event_id"),
        sa.ForeignKeyConstraint(
            ["account_id"], ["paper_accounts.account_id"], name="fk_risk_events_account"
        ),
        sa.ForeignKeyConstraint(
            ["account_id", "order_id"],
            ["paper_orders.account_id", "paper_orders.order_id"],
            name="fk_risk_events_account_order",
        ),
        sa.ForeignKeyConstraint(
            ["account_id", "strategy_run_id"],
            ["strategy_runs.account_id", "strategy_runs.strategy_run_id"],
            name="fk_risk_events_account_strategy_run",
        ),
        sa.CheckConstraint(
            "result IN ('allowed', 'blocked', 'unknown')", name="ck_risk_events_result"
        ),
        sa.CheckConstraint(
            "account_id IS NOT NULL OR (order_id IS NULL AND strategy_run_id IS NULL)",
            name="ck_risk_events_optional_account_scope",
        ),
        sa.CheckConstraint("length(trim(risk_event_id)) > 0", name="ck_risk_events_id_nonempty"),
    )
    op.create_table(
        "system_events",
        sa.Column("system_event_id", sa.Text(), nullable=False),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("event_type", sa.Text(), nullable=False),
        sa.Column("account_id", sa.Text(), nullable=True),
        sa.Column("order_id", sa.Text(), nullable=True),
        sa.Column("instrument_id", sa.Text(), nullable=True),
        sa.Column("strategy_run_id", sa.Text(), nullable=True),
        sa.Column("event_time", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("source_sequence", sa.BigInteger(), nullable=True),
        sa.Column("payload_identity", sa.Text(), nullable=False),
        sa.Column("payload", JSONB(), nullable=False),
        sa.Column("diagnostic", JSONB(), nullable=False),
        sa.PrimaryKeyConstraint("system_event_id"),
        sa.ForeignKeyConstraint(
            ["account_id"], ["paper_accounts.account_id"], name="fk_system_events_account"
        ),
        sa.ForeignKeyConstraint(
            ["account_id", "order_id"],
            ["paper_orders.account_id", "paper_orders.order_id"],
            name="fk_system_events_account_order",
        ),
        sa.ForeignKeyConstraint(
            ["account_id", "strategy_run_id"],
            ["strategy_runs.account_id", "strategy_runs.strategy_run_id"],
            name="fk_system_events_account_strategy_run",
        ),
        sa.ForeignKeyConstraint(
            ["instrument_id"], ["instruments.instrument_id"], name="fk_system_events_instrument"
        ),
        sa.CheckConstraint(
            "source_sequence IS NULL OR source_sequence >= 0", name="ck_system_events_sequence"
        ),
        sa.CheckConstraint(
            "account_id IS NOT NULL OR "
            "(order_id IS NULL AND strategy_run_id IS NULL AND instrument_id IS NULL)",
            name="ck_system_events_optional_account_scope",
        ),
        sa.CheckConstraint(
            "length(trim(system_event_id)) > 0", name="ck_system_events_id_nonempty"
        ),
    )


def downgrade() -> None:
    """Remove risk/system evidence and Fill facts."""

    op.drop_table("system_events")
    op.drop_table("risk_events")
    op.drop_table("risk_decisions")
    op.drop_table("paper_fills")
