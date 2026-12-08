"""Recovery and strategy-runtime checkpoint history models."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    ForeignKeyConstraint,
    Index,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.db.base import Base
from backend.app.db.models.common import JSONB, non_empty_check, utc_datetime


class RecoveryCheckpoint(Base):
    """Immutable account recovery attempt and verification evidence."""

    __tablename__ = "recovery_checkpoints"
    __table_args__ = (
        ForeignKeyConstraint(
            ["account_id"],
            ["paper_accounts.account_id"],
            name="fk_recovery_checkpoints_account",
        ),
        ForeignKeyConstraint(
            ["account_id", "strategy_run_id"],
            ["strategy_runs.account_id", "strategy_runs.strategy_run_id"],
            name="fk_recovery_checkpoints_account_strategy_run",
        ),
        CheckConstraint("account_version >= 0", name="ck_recovery_account_version"),
        CheckConstraint("ledger_sequence >= 0", name="ck_recovery_ledger_sequence"),
        CheckConstraint(
            "status IN ('started', 'verified', 'paused', 'failed')",
            name="ck_recovery_checkpoint_status",
        ),
        CheckConstraint(
            "(verified = false) OR (verification_digest IS NOT NULL)",
            name="ck_recovery_verified_digest",
        ),
        non_empty_check("recovery_checkpoint_id", "ck_recovery_id_nonempty"),
        Index("ix_recovery_checkpoints_account_status_time", "account_id", "status", "event_time"),
    )

    recovery_checkpoint_id: Mapped[str] = mapped_column(Text, primary_key=True)
    account_id: Mapped[str] = mapped_column(Text, nullable=False)
    strategy_run_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    phase: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    account_version: Mapped[int] = mapped_column(BigInteger, nullable=False)
    ledger_sequence: Mapped[int] = mapped_column(BigInteger, nullable=False)
    verified: Mapped[bool] = mapped_column(Boolean, nullable=False)
    verification_digest: Mapped[str | None] = mapped_column(Text, nullable=True)
    event_time: Mapped[datetime] = mapped_column(utc_datetime(), nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(utc_datetime(), nullable=False)
    diagnostic: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)


class StrategyRuntimeCheckpoint(Base):
    """Append-only strategy cursor, watermark and context evidence."""

    __tablename__ = "strategy_runtime_checkpoints"
    __table_args__ = (
        ForeignKeyConstraint(
            ["account_id"],
            ["paper_accounts.account_id"],
            name="fk_runtime_checkpoints_account",
        ),
        ForeignKeyConstraint(
            ["account_id", "strategy_run_id"],
            ["strategy_runs.account_id", "strategy_runs.strategy_run_id"],
            name="fk_runtime_checkpoints_account_strategy_run",
        ),
        ForeignKeyConstraint(
            ["last_market_event_id"],
            ["market_data_events.market_event_id"],
            name="fk_runtime_checkpoints_last_event",
        ),
        ForeignKeyConstraint(
            ["last_event_instrument_id"],
            ["instruments.instrument_id"],
            name="fk_runtime_checkpoints_last_instrument",
        ),
        ForeignKeyConstraint(
            ["session_id"], ["trading_sessions.session_id"], name="fk_runtime_checkpoints_session"
        ),
        UniqueConstraint(
            "strategy_run_id",
            "history_sequence",
            name="uq_runtime_checkpoints_run_history",
        ),
        CheckConstraint(
            "length(trim(checkpoint_version)) > 0", name="ck_runtime_checkpoint_version"
        ),
        CheckConstraint("source_sequence >= 0", name="ck_runtime_checkpoint_sequence"),
        CheckConstraint("history_sequence >= 0", name="ck_runtime_checkpoint_history_sequence"),
        CheckConstraint("account_version >= 0", name="ck_runtime_checkpoint_account_version"),
        CheckConstraint(
            "available_watermark <= processing_watermark",
            name="ck_runtime_checkpoint_watermark_order",
        ),
        non_empty_check("strategy_version", "ck_runtime_checkpoint_strategy_version_nonempty"),
        non_empty_check("last_event_id", "ck_runtime_checkpoint_event_id_nonempty"),
        non_empty_check("last_event_source", "ck_runtime_checkpoint_event_source_nonempty"),
        non_empty_check(
            "last_event_instrument_id", "ck_runtime_checkpoint_event_instrument_nonempty"
        ),
        non_empty_check("last_market_event_id", "ck_runtime_checkpoint_market_event_nonempty"),
        non_empty_check("session_id", "ck_runtime_checkpoint_session_nonempty"),
        non_empty_check("context_hash", "ck_runtime_checkpoint_context_nonempty"),
        non_empty_check("checkpoint_id", "ck_runtime_checkpoint_id_nonempty"),
        Index("ix_runtime_checkpoints_run_version", "strategy_run_id", "checkpoint_version"),
        Index(
            "ix_runtime_checkpoints_run_history",
            "strategy_run_id",
            "history_sequence",
        ),
        Index(
            "ix_runtime_checkpoints_source_sequence",
            "source_sequence",
            "available_watermark",
        ),
    )

    checkpoint_id: Mapped[str] = mapped_column(Text, primary_key=True)
    account_id: Mapped[str] = mapped_column(Text, nullable=False)
    strategy_run_id: Mapped[str] = mapped_column(Text, nullable=False)
    strategy_version: Mapped[str] = mapped_column(Text, nullable=False)
    checkpoint_version: Mapped[str] = mapped_column(Text, nullable=False)
    history_sequence: Mapped[int] = mapped_column(BigInteger, nullable=False)
    last_event_id: Mapped[str] = mapped_column(Text, nullable=False)
    last_event_source: Mapped[str] = mapped_column(Text, nullable=False)
    last_event_instrument_id: Mapped[str] = mapped_column(Text, nullable=False)
    last_market_event_id: Mapped[str] = mapped_column(Text, nullable=False)
    source_sequence: Mapped[int] = mapped_column(BigInteger, nullable=False)
    available_watermark: Mapped[datetime] = mapped_column(utc_datetime(), nullable=False)
    processing_watermark: Mapped[datetime] = mapped_column(utc_datetime(), nullable=False)
    session_id: Mapped[str] = mapped_column(Text, nullable=False)
    context_hash: Mapped[str] = mapped_column(Text, nullable=False)
    account_version: Mapped[int] = mapped_column(BigInteger, nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(utc_datetime(), nullable=False)


__all__ = ["RecoveryCheckpoint", "StrategyRuntimeCheckpoint"]
