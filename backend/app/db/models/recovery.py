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
            ["account_id", "strategy_run_id"],
            ["strategy_runs.account_id", "strategy_runs.strategy_run_id"],
            name="fk_runtime_checkpoints_account_strategy_run",
        ),
        ForeignKeyConstraint(
            ["last_event_id"],
            ["market_data_events.market_event_id"],
            name="fk_runtime_checkpoints_last_event",
        ),
        ForeignKeyConstraint(
            ["session_id"], ["trading_sessions.session_id"], name="fk_runtime_checkpoints_session"
        ),
        UniqueConstraint(
            "strategy_run_id",
            "checkpoint_version",
            name="uq_runtime_checkpoints_run_version",
        ),
        CheckConstraint("checkpoint_version >= 0", name="ck_runtime_checkpoint_version"),
        CheckConstraint("source_sequence >= 0", name="ck_runtime_checkpoint_sequence"),
        CheckConstraint("account_version >= 0", name="ck_runtime_checkpoint_account_version"),
        non_empty_check("checkpoint_id", "ck_runtime_checkpoint_id_nonempty"),
        Index("ix_runtime_checkpoints_run_version", "strategy_run_id", "checkpoint_version"),
        Index("ix_runtime_checkpoints_source_sequence", "source_sequence", "available_at"),
    )

    checkpoint_id: Mapped[str] = mapped_column(Text, primary_key=True)
    account_id: Mapped[str] = mapped_column(Text, nullable=False)
    strategy_run_id: Mapped[str] = mapped_column(Text, nullable=False)
    checkpoint_version: Mapped[int] = mapped_column(BigInteger, nullable=False)
    last_event_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_sequence: Mapped[int] = mapped_column(BigInteger, nullable=False)
    available_at: Mapped[datetime] = mapped_column(utc_datetime(), nullable=False)
    session_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    context_hash: Mapped[str] = mapped_column(Text, nullable=False)
    account_version: Mapped[int] = mapped_column(BigInteger, nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(utc_datetime(), nullable=False)


__all__ = ["RecoveryCheckpoint", "StrategyRuntimeCheckpoint"]
