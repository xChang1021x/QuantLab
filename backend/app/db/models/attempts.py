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
            ["account_id", "command_id"],
            ["paper_command_records.account_id", "paper_command_records.command_id"],
            name="fk_attempt_events_command",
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
        non_empty_check("attempt_event_id", "ck_attempt_events_id_nonempty"),
        non_empty_check("execution_attempt_id", "ck_attempt_events_attempt_id_nonempty"),
        non_empty_check("candidate_digest", "ck_attempt_events_digest_nonempty"),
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
    candidate_digest: Mapped[str] = mapped_column(Text, nullable=False)
    attempt_phase: Mapped[str] = mapped_column(Text, nullable=False)
    commit_evidence: Mapped[dict[str, object] | None] = mapped_column(JSONB, nullable=True)
    account_version: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    ledger_entry_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    event_time: Mapped[datetime] = mapped_column(utc_datetime(), nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(utc_datetime(), nullable=False)
    diagnostic: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)


__all__ = ["PaperCommandAttemptEvent"]
