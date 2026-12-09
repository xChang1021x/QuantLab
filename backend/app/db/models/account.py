"""Paper account and durable command identity models."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    CHAR,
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
from backend.app.db.models.common import (
    JSONB,
    financial_numeric,
    finite_numeric_check,
    non_empty_check,
    utc_datetime,
)


class PaperAccount(Base):
    """Mutable account projection and persisted gate ownership state."""

    __tablename__ = "paper_accounts"
    __table_args__ = (
        CheckConstraint("currency = 'USD'", name="ck_paper_accounts_usd"),
        finite_numeric_check("cash_balance", "ck_paper_accounts_cash_balance_finite"),
        finite_numeric_check(
            "total_reserved_cash", "ck_paper_accounts_total_reserved_cash_finite"
        ),
        CheckConstraint("cash_balance >= 0", name="ck_paper_accounts_cash_nonnegative"),
        CheckConstraint(
            "total_reserved_cash >= 0", name="ck_paper_accounts_reserved_cash_nonnegative"
        ),
        CheckConstraint("account_version >= 0", name="ck_paper_accounts_version_nonnegative"),
        CheckConstraint(
            "accepted_sequence >= 0", name="ck_paper_accounts_accepted_sequence_nonnegative"
        ),
        CheckConstraint(
            "ledger_sequence >= 0", name="ck_paper_accounts_ledger_sequence_nonnegative"
        ),
        CheckConstraint(
            "kill_switch_state IN ('inactive', 'active')",
            name="ck_paper_accounts_kill_switch_state",
        ),
        CheckConstraint(
            "execution_gate_state IN ("
            "'normal', 'in_flight', 'reconciliation_required', 'identity_conflict')",
            name="ck_paper_accounts_execution_gate_state",
        ),
        CheckConstraint(
            "total_reserved_cash <= cash_balance",
            name="ck_paper_accounts_reserved_cash_lte_cash",
        ),
        CheckConstraint(
            "(execution_gate_state = 'normal' AND gate_owner_execution_attempt_id IS NULL "
            "AND gate_owner_command_id IS NULL) OR "
            "(execution_gate_state <> 'normal' AND gate_owner_execution_attempt_id IS NOT NULL "
            "AND gate_owner_command_id IS NOT NULL)",
            name="ck_paper_accounts_gate_owner_pair",
        ),
        CheckConstraint(
            "execution_gate_state = 'normal' OR "
            "(length(trim(gate_owner_execution_attempt_id)) > 0 AND "
            "length(trim(gate_owner_command_id)) > 0)",
            name="ck_paper_accounts_gate_owner_nonempty",
        ),
        non_empty_check("account_id", "ck_paper_accounts_id_nonempty"),
        Index("ix_paper_accounts_gate_state", "execution_gate_state", "kill_switch_state"),
    )

    account_id: Mapped[str] = mapped_column(Text, primary_key=True)
    currency: Mapped[str] = mapped_column(CHAR(3), nullable=False)
    cash_balance: Mapped[Decimal] = mapped_column(financial_numeric(), nullable=False)
    total_reserved_cash: Mapped[Decimal] = mapped_column(financial_numeric(), nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False)
    halted: Mapped[bool] = mapped_column(Boolean, nullable=False)
    kill_switch_state: Mapped[str] = mapped_column(Text, nullable=False)
    execution_gate_state: Mapped[str] = mapped_column(Text, nullable=False)
    gate_owner_execution_attempt_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    gate_owner_command_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    gate_diagnostic: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    account_version: Mapped[int] = mapped_column(BigInteger, nullable=False)
    accepted_sequence: Mapped[int] = mapped_column(BigInteger, nullable=False)
    ledger_sequence: Mapped[int] = mapped_column(BigInteger, nullable=False)
    created_at: Mapped[datetime] = mapped_column(utc_datetime(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(utc_datetime(), nullable=False)


class PaperCommandRecord(Base):
    """Immutable original command identity and durable first outcome."""

    __tablename__ = "paper_command_records"
    __table_args__ = (
        ForeignKeyConstraint(
            ["account_id"],
            ["paper_accounts.account_id"],
            name="fk_command_records_account",
        ),
        ForeignKeyConstraint(
            ["account_id", "order_id"],
            ["paper_orders.account_id", "paper_orders.order_id"],
            name="fk_command_records_account_order",
        ),
        UniqueConstraint("execution_attempt_id", name="uq_command_records_execution_attempt"),
        UniqueConstraint(
            "account_id",
            "command_id",
            "execution_attempt_id",
            name="uq_command_records_account_command_attempt",
        ),
        CheckConstraint(
            "reconciliation_state IN ('none', 'reconciliation_required', 'resolved')",
            name="ck_command_records_reconciliation_state",
        ),
        CheckConstraint("record_version >= 0", name="ck_command_records_version_nonnegative"),
        CheckConstraint(
            "execution_attempt_id IS NULL OR length(trim(execution_attempt_id)) > 0",
            name="ck_command_records_attempt_id_nonempty",
        ),
        non_empty_check("command_id", "ck_command_records_id_nonempty"),
        Index("ix_command_records_account_created", "account_id", "created_at"),
        Index("ix_command_records_order", "order_id"),
    )

    account_id: Mapped[str] = mapped_column(Text, primary_key=True)
    command_id: Mapped[str] = mapped_column(Text, primary_key=True)
    content_digest: Mapped[str] = mapped_column(Text, nullable=False)
    command_type: Mapped[str] = mapped_column(Text, nullable=False)
    order_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    execution_attempt_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    first_result: Mapped[str] = mapped_column(Text, nullable=False)
    reconciliation_state: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(utc_datetime(), nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(utc_datetime(), nullable=True)
    record_version: Mapped[int] = mapped_column(BigInteger, nullable=False)


__all__ = ["PaperAccount", "PaperCommandRecord"]
