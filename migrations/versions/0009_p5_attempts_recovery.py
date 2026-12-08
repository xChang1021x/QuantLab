"""Create durable attempt evidence and recovery/runtime checkpoints."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0009_attempts_recovery"
down_revision: str | None = "0008_ledger_projections"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create immutable attempt events and checkpoint history."""

    op.create_table(
        "paper_command_attempt_events",
        sa.Column("attempt_event_id", sa.Text(), nullable=False),
        sa.Column("execution_attempt_id", sa.Text(), nullable=False),
        sa.Column("attempt_event_sequence", sa.BigInteger(), nullable=False),
        sa.Column("account_id", sa.Text(), nullable=False),
        sa.Column("command_id", sa.Text(), nullable=False),
        sa.Column("order_id", sa.Text(), nullable=True),
        sa.Column("candidate_fill_id", sa.Text(), nullable=True),
        sa.Column("fill_id", sa.Text(), nullable=True),
        sa.Column("candidate_digest", sa.Text(), nullable=True),
        sa.Column("candidate_payload", JSONB(), nullable=True),
        sa.Column("candidate_payload_schema_version", sa.Text(), nullable=True),
        sa.Column("execution_policy_version", sa.Text(), nullable=True),
        sa.Column("slippage_model_identity", JSONB(), nullable=True),
        sa.Column("commission_model_identity", JSONB(), nullable=True),
        sa.Column("accounting_precision_policy_version", sa.Text(), nullable=True),
        sa.Column("market_event_id", sa.Text(), nullable=True),
        sa.Column("session_id", sa.Text(), nullable=True),
        sa.Column("accepted_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("executed_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("attempt_phase", sa.Text(), nullable=False),
        sa.Column("commit_evidence", JSONB(), nullable=True),
        sa.Column("account_version", sa.BigInteger(), nullable=True),
        sa.Column("ledger_entry_id", sa.Text(), nullable=True),
        sa.Column("event_time", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("recorded_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("diagnostic", JSONB(), nullable=False),
        sa.PrimaryKeyConstraint("attempt_event_id"),
        sa.UniqueConstraint(
            "execution_attempt_id",
            "attempt_event_sequence",
            name="uq_attempt_events_attempt_sequence",
        ),
        sa.ForeignKeyConstraint(
            ["account_id"], ["paper_accounts.account_id"], name="fk_attempt_events_account"
        ),
        sa.ForeignKeyConstraint(
            ["account_id", "command_id"],
            ["paper_command_records.account_id", "paper_command_records.command_id"],
            name="fk_attempt_events_command",
        ),
        sa.ForeignKeyConstraint(
            ["account_id", "command_id", "execution_attempt_id"],
            [
                "paper_command_records.account_id",
                "paper_command_records.command_id",
                "paper_command_records.execution_attempt_id",
            ],
            name="fk_attempt_events_attempt_owner",
        ),
        sa.ForeignKeyConstraint(
            ["account_id", "order_id"],
            ["paper_orders.account_id", "paper_orders.order_id"],
            name="fk_attempt_events_order",
        ),
        sa.ForeignKeyConstraint(
            ["account_id", "ledger_entry_id"],
            ["paper_ledger_entries.account_id", "paper_ledger_entries.ledger_entry_id"],
            name="fk_attempt_events_ledger",
        ),
        sa.ForeignKeyConstraint(
            ["account_id", "fill_id"],
            ["paper_fills.account_id", "paper_fills.fill_id"],
            name="fk_attempt_events_fill",
        ),
        sa.ForeignKeyConstraint(
            ["market_event_id"],
            ["market_data_events.market_event_id"],
            name="fk_attempt_events_market_event",
        ),
        sa.ForeignKeyConstraint(
            ["session_id"], ["trading_sessions.session_id"], name="fk_attempt_events_session"
        ),
        sa.CheckConstraint(
            "attempt_event_sequence >= 0", name="ck_attempt_events_sequence_nonnegative"
        ),
        sa.CheckConstraint(
            "attempt_phase IN ('created', 'validated', 'submitted', 'not_committed', "
            "'commit_unknown', 'reconciliation_required', 'committed', 'identity_conflict')",
            name="ck_attempt_events_phase",
        ),
        sa.CheckConstraint(
            "account_version IS NULL OR account_version >= 0",
            name="ck_attempt_events_version",
        ),
        sa.CheckConstraint(
            "attempt_phase NOT IN ('submitted', 'commit_unknown', 'committed') OR "
            "(candidate_fill_id IS NOT NULL AND candidate_digest IS NOT NULL "
            "AND candidate_payload IS NOT NULL AND jsonb_typeof(candidate_payload) = 'object' "
            "AND candidate_payload <> '{}'::jsonb "
            "AND candidate_payload_schema_version IS NOT NULL "
            "AND execution_policy_version IS NOT NULL "
            "AND slippage_model_identity IS NOT NULL "
            "AND commission_model_identity IS NOT NULL "
            "AND accounting_precision_policy_version IS NOT NULL "
            "AND market_event_id IS NOT NULL AND session_id IS NOT NULL "
            "AND accepted_at IS NOT NULL)",
            name="ck_attempt_events_candidate_before_submit",
        ),
        sa.CheckConstraint(
            "attempt_phase <> 'committed' OR "
            "(fill_id IS NOT NULL AND ledger_entry_id IS NOT NULL "
            "AND fill_id = candidate_fill_id AND account_version IS NOT NULL "
            "AND commit_evidence IS NOT NULL AND executed_at IS NOT NULL)",
            name="ck_attempt_events_committed_evidence",
        ),
        sa.CheckConstraint(
            "attempt_phase <> 'not_committed' OR (fill_id IS NULL AND ledger_entry_id IS NULL)",
            name="ck_attempt_events_not_committed_no_financial_ref",
        ),
        sa.CheckConstraint(
            "candidate_payload_schema_version IS NULL OR "
            "length(trim(candidate_payload_schema_version)) > 0",
            name="ck_attempt_events_payload_schema_version",
        ),
        sa.CheckConstraint(
            "slippage_model_identity IS NULL OR "
            "(jsonb_typeof(slippage_model_identity) = 'object' "
            "AND slippage_model_identity <> '{}'::jsonb)",
            name="ck_attempt_events_slippage_identity_object",
        ),
        sa.CheckConstraint(
            "commission_model_identity IS NULL OR "
            "(jsonb_typeof(commission_model_identity) = 'object' "
            "AND commission_model_identity <> '{}'::jsonb)",
            name="ck_attempt_events_commission_identity_object",
        ),
        sa.CheckConstraint(
            "accepted_at IS NULL OR executed_at IS NULL OR accepted_at <= executed_at",
            name="ck_attempt_events_time_causality",
        ),
        sa.CheckConstraint(
            "length(trim(attempt_event_id)) > 0", name="ck_attempt_events_id_nonempty"
        ),
        sa.CheckConstraint(
            "length(trim(execution_attempt_id)) > 0",
            name="ck_attempt_events_attempt_id_nonempty",
        ),
        sa.CheckConstraint(
            "candidate_digest IS NULL OR length(trim(candidate_digest)) > 0",
            name="ck_attempt_events_digest_nonempty",
        ),
    )
    op.create_table(
        "recovery_checkpoints",
        sa.Column("recovery_checkpoint_id", sa.Text(), nullable=False),
        sa.Column("account_id", sa.Text(), nullable=False),
        sa.Column("strategy_run_id", sa.Text(), nullable=True),
        sa.Column("phase", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("account_version", sa.BigInteger(), nullable=False),
        sa.Column("ledger_sequence", sa.BigInteger(), nullable=False),
        sa.Column("verified", sa.Boolean(), nullable=False),
        sa.Column("verification_digest", sa.Text(), nullable=True),
        sa.Column("event_time", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("recorded_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("diagnostic", JSONB(), nullable=False),
        sa.PrimaryKeyConstraint("recovery_checkpoint_id"),
        sa.ForeignKeyConstraint(
            ["account_id"],
            ["paper_accounts.account_id"],
            name="fk_recovery_checkpoints_account",
        ),
        sa.ForeignKeyConstraint(
            ["account_id", "strategy_run_id"],
            ["strategy_runs.account_id", "strategy_runs.strategy_run_id"],
            name="fk_recovery_checkpoints_account_strategy_run",
        ),
        sa.CheckConstraint("account_version >= 0", name="ck_recovery_account_version"),
        sa.CheckConstraint("ledger_sequence >= 0", name="ck_recovery_ledger_sequence"),
        sa.CheckConstraint(
            "status IN ('started', 'verified', 'paused', 'failed')",
            name="ck_recovery_checkpoint_status",
        ),
        sa.CheckConstraint(
            "(verified = false) OR (verification_digest IS NOT NULL)",
            name="ck_recovery_verified_digest",
        ),
        sa.CheckConstraint(
            "length(trim(recovery_checkpoint_id)) > 0", name="ck_recovery_id_nonempty"
        ),
    )
    op.create_table(
        "strategy_runtime_checkpoints",
        sa.Column("checkpoint_id", sa.Text(), nullable=False),
        sa.Column("account_id", sa.Text(), nullable=False),
        sa.Column("strategy_run_id", sa.Text(), nullable=False),
        sa.Column("strategy_version", sa.Text(), nullable=False),
        sa.Column("checkpoint_version", sa.Text(), nullable=False),
        sa.Column("history_sequence", sa.BigInteger(), nullable=False),
        sa.Column("last_event_id", sa.Text(), nullable=False),
        sa.Column("last_event_source", sa.Text(), nullable=False),
        sa.Column("last_event_instrument_id", sa.Text(), nullable=False),
        sa.Column("last_market_event_id", sa.Text(), nullable=False),
        sa.Column("source_sequence", sa.BigInteger(), nullable=False),
        sa.Column("available_watermark", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("processing_watermark", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("session_id", sa.Text(), nullable=False),
        sa.Column("context_hash", sa.Text(), nullable=False),
        sa.Column("account_version", sa.BigInteger(), nullable=False),
        sa.Column("recorded_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("checkpoint_id"),
        sa.UniqueConstraint(
            "strategy_run_id", "history_sequence", name="uq_runtime_checkpoints_run_history"
        ),
        sa.ForeignKeyConstraint(
            ["account_id"], ["paper_accounts.account_id"], name="fk_runtime_checkpoints_account"
        ),
        sa.ForeignKeyConstraint(
            ["account_id", "strategy_run_id"],
            ["strategy_runs.account_id", "strategy_runs.strategy_run_id"],
            name="fk_runtime_checkpoints_account_strategy_run",
        ),
        sa.ForeignKeyConstraint(
            ["last_market_event_id"],
            ["market_data_events.market_event_id"],
            name="fk_runtime_checkpoints_last_event",
        ),
        sa.ForeignKeyConstraint(
            ["last_event_instrument_id"],
            ["instruments.instrument_id"],
            name="fk_runtime_checkpoints_last_instrument",
        ),
        sa.ForeignKeyConstraint(
            ["session_id"], ["trading_sessions.session_id"], name="fk_runtime_checkpoints_session"
        ),
        sa.CheckConstraint(
            "length(trim(checkpoint_version)) > 0", name="ck_runtime_checkpoint_version"
        ),
        sa.CheckConstraint("source_sequence >= 0", name="ck_runtime_checkpoint_sequence"),
        sa.CheckConstraint("history_sequence >= 0", name="ck_runtime_checkpoint_history_sequence"),
        sa.CheckConstraint("account_version >= 0", name="ck_runtime_checkpoint_account_version"),
        sa.CheckConstraint(
            "available_watermark <= processing_watermark",
            name="ck_runtime_checkpoint_watermark_order",
        ),
        sa.CheckConstraint(
            "length(trim(strategy_version)) > 0",
            name="ck_runtime_checkpoint_strategy_version_nonempty",
        ),
        sa.CheckConstraint(
            "length(trim(last_event_id)) > 0", name="ck_runtime_checkpoint_event_id_nonempty"
        ),
        sa.CheckConstraint(
            "length(trim(last_event_source)) > 0",
            name="ck_runtime_checkpoint_event_source_nonempty",
        ),
        sa.CheckConstraint(
            "length(trim(last_event_instrument_id)) > 0",
            name="ck_runtime_checkpoint_event_instrument_nonempty",
        ),
        sa.CheckConstraint(
            "length(trim(last_market_event_id)) > 0",
            name="ck_runtime_checkpoint_market_event_nonempty",
        ),
        sa.CheckConstraint(
            "length(trim(session_id)) > 0", name="ck_runtime_checkpoint_session_nonempty"
        ),
        sa.CheckConstraint(
            "length(trim(context_hash)) > 0", name="ck_runtime_checkpoint_context_nonempty"
        ),
        sa.CheckConstraint(
            "length(trim(checkpoint_id)) > 0", name="ck_runtime_checkpoint_id_nonempty"
        ),
    )


def downgrade() -> None:
    """Remove checkpoint and attempt history in reverse dependency order."""

    op.drop_table("strategy_runtime_checkpoints")
    op.drop_table("recovery_checkpoints")
    op.drop_table("paper_command_attempt_events")
