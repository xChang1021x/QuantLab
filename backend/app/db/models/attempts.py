"""Durable command-attempt event history for reconciliation."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    ForeignKeyConstraint,
    Index,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.db.base import Base
from backend.app.db.models.common import JSONB, non_empty_check, utc_datetime


class PaperCommandAttemptEvent(Base):
    """Append-only event within one execution attempt.

    ``execution_attempt_id`` is intentionally not unique: one attempt may
    produce CREATED, SUBMITTED, COMMIT_UNKNOWN and COMMITTED evidence rows.
    """

    __tablename__ = "paper_command_attempt_events"
    __table_args__ = (
        ForeignKeyConstraint(
            ["account_id"],
            ["paper_accounts.account_id"],
            name="fk_attempt_events_account",
        ),
        ForeignKeyConstraint(
            ["account_id", "command_id"],
            ["paper_command_records.account_id", "paper_command_records.command_id"],
            name="fk_attempt_events_command",
        ),
        ForeignKeyConstraint(
            ["account_id", "command_id", "execution_attempt_id"],
            [
                "paper_command_records.account_id",
                "paper_command_records.command_id",
                "paper_command_records.execution_attempt_id",
            ],
            name="fk_attempt_events_attempt_owner",
        ),
        ForeignKeyConstraint(
            ["account_id", "order_id"],
            ["paper_orders.account_id", "paper_orders.order_id"],
            name="fk_attempt_events_order",
        ),
        ForeignKeyConstraint(
            ["account_id", "ledger_entry_id"],
            ["paper_ledger_entries.account_id", "paper_ledger_entries.ledger_entry_id"],
            name="fk_attempt_events_ledger",
        ),
        ForeignKeyConstraint(
            ["account_id", "fill_id"],
            ["paper_fills.account_id", "paper_fills.fill_id"],
            name="fk_attempt_events_fill",
        ),
        ForeignKeyConstraint(
            ["market_event_id"],
            ["market_data_events.market_event_id"],
            name="fk_attempt_events_market_event",
        ),
        ForeignKeyConstraint(
            ["session_id"],
            ["trading_sessions.session_id"],
            name="fk_attempt_events_session",
        ),
        UniqueConstraint(
            "execution_attempt_id",
            "attempt_event_sequence",
            name="uq_attempt_events_attempt_sequence",
        ),
        CheckConstraint(
            "attempt_event_sequence >= 0", name="ck_attempt_events_sequence_nonnegative"
        ),
        CheckConstraint(
            "attempt_phase IN ("
            "'created', 'validated', 'submitted', 'not_committed', "
            "'commit_unknown', 'reconciliation_required', 'committed', "
            "'identity_conflict')",
            name="ck_attempt_events_phase",
        ),
        CheckConstraint(
            "account_version IS NULL OR account_version >= 0", name="ck_attempt_events_version"
        ),
        CheckConstraint(
            "attempt_phase NOT IN ('submitted', 'commit_unknown', 'committed') OR "
            "(candidate_fill_id IS NOT NULL AND candidate_digest IS NOT NULL "
            "AND candidate_payload IS NOT NULL "
            "AND jsonb_typeof(candidate_payload) = 'object' "
            "AND candidate_payload <> '{}'::jsonb "
            "AND candidate_payload_schema_version IS NOT NULL "
            "AND execution_policy_version IS NOT NULL AND slippage_model_identity IS NOT NULL "
            "AND commission_model_identity IS NOT NULL "
            "AND accounting_precision_policy_version IS NOT NULL "
            "AND market_event_id IS NOT NULL AND session_id IS NOT NULL "
            "AND accepted_at IS NOT NULL)",
            name="ck_attempt_events_candidate_before_submit",
        ),
        CheckConstraint(
            "attempt_phase <> 'committed' OR "
            "(fill_id IS NOT NULL AND ledger_entry_id IS NOT NULL "
            "AND fill_id = candidate_fill_id AND account_version IS NOT NULL "
            "AND commit_evidence IS NOT NULL AND executed_at IS NOT NULL)",
            name="ck_attempt_events_committed_evidence",
        ),
        CheckConstraint(
            "attempt_phase <> 'not_committed' OR (fill_id IS NULL AND ledger_entry_id IS NULL)",
            name="ck_attempt_events_not_committed_no_financial_ref",
        ),
        CheckConstraint(
            "candidate_payload_schema_version IS NULL OR "
            "length(trim(candidate_payload_schema_version)) > 0",
            name="ck_attempt_events_payload_schema_version",
        ),
        CheckConstraint(
            "slippage_model_identity IS NULL OR "
            "(jsonb_typeof(slippage_model_identity) = 'object' "
            "AND slippage_model_identity <> '{}'::jsonb)",
            name="ck_attempt_events_slippage_identity_object",
        ),
        CheckConstraint(
            "commission_model_identity IS NULL OR "
            "(jsonb_typeof(commission_model_identity) = 'object' "
            "AND commission_model_identity <> '{}'::jsonb)",
            name="ck_attempt_events_commission_identity_object",
        ),
        CheckConstraint(
            "accepted_at IS NULL OR executed_at IS NULL OR accepted_at <= executed_at",
            name="ck_attempt_events_time_causality",
        ),
        non_empty_check("attempt_event_id", "ck_attempt_events_id_nonempty"),
        non_empty_check("execution_attempt_id", "ck_attempt_events_attempt_id_nonempty"),
        CheckConstraint(
            "candidate_digest IS NULL OR length(trim(candidate_digest)) > 0",
            name="ck_attempt_events_digest_nonempty",
        ),
        Index("ix_attempt_events_account_attempt", "account_id", "execution_attempt_id"),
        Index("ix_attempt_events_command_time", "account_id", "command_id", "recorded_at"),
    )

    attempt_event_id: Mapped[str] = mapped_column(Text, primary_key=True)
    execution_attempt_id: Mapped[str] = mapped_column(Text, nullable=False)
    attempt_event_sequence: Mapped[int] = mapped_column(BigInteger, nullable=False)
    account_id: Mapped[str] = mapped_column(Text, nullable=False)
    command_id: Mapped[str] = mapped_column(Text, nullable=False)
    order_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    candidate_fill_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    fill_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    candidate_digest: Mapped[str | None] = mapped_column(Text, nullable=True)
    candidate_payload: Mapped[dict[str, object] | None] = mapped_column(JSONB, nullable=True)
    candidate_payload_schema_version: Mapped[str | None] = mapped_column(Text, nullable=True)
    execution_policy_version: Mapped[str | None] = mapped_column(Text, nullable=True)
    slippage_model_identity: Mapped[dict[str, object] | None] = mapped_column(JSONB, nullable=True)
    commission_model_identity: Mapped[dict[str, object] | None] = mapped_column(
        JSONB, nullable=True
    )
    accounting_precision_policy_version: Mapped[str | None] = mapped_column(Text, nullable=True)
    market_event_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    session_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    accepted_at: Mapped[datetime | None] = mapped_column(utc_datetime(), nullable=True)
    executed_at: Mapped[datetime | None] = mapped_column(utc_datetime(), nullable=True)
    attempt_phase: Mapped[str] = mapped_column(Text, nullable=False)
    commit_evidence: Mapped[dict[str, object] | None] = mapped_column(JSONB, nullable=True)
    account_version: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    ledger_entry_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    event_time: Mapped[datetime] = mapped_column(utc_datetime(), nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(utc_datetime(), nullable=False)
    diagnostic: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)


__all__ = ["PaperCommandAttemptEvent"]
