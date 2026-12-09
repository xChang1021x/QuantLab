"""Cash and position reservation projections."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal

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
from backend.app.db.models.common import (
    financial_numeric,
    finite_numeric_check,
    non_empty_check,
    utc_datetime,
)


class PaperCashReservation(Base):
    """BUY cash reservation with retained terminal history."""

    __tablename__ = "paper_cash_reservations"
    __table_args__ = (
        ForeignKeyConstraint(
            ["account_id"],
            ["paper_accounts.account_id"],
            name="fk_cash_reservations_account",
        ),
        ForeignKeyConstraint(
            ["account_id", "order_id"],
            ["paper_orders.account_id", "paper_orders.order_id"],
            name="fk_cash_reservations_account_order",
        ),
        ForeignKeyConstraint(
            ["account_id", "strategy_run_id"],
            ["strategy_runs.account_id", "strategy_runs.strategy_run_id"],
            name="fk_cash_reservations_account_strategy_run",
        ),
        finite_numeric_check(
            "original_amount", "ck_paper_cash_reservations_original_amount_finite"
        ),
        finite_numeric_check(
            "remaining_amount", "ck_paper_cash_reservations_remaining_amount_finite"
        ),
        UniqueConstraint("account_id", "order_id", name="uq_cash_reservations_account_order"),
        CheckConstraint("original_amount > 0", name="ck_cash_reservations_original_positive"),
        CheckConstraint(
            "remaining_amount >= 0 AND remaining_amount <= original_amount",
            name="ck_cash_reservations_remaining_bounds",
        ),
        CheckConstraint(
            "status IN ('active', 'released', 'consumed', 'reconciliation_required')",
            name="ck_cash_reservations_status",
        ),
        CheckConstraint(
            "((status IN ('active', 'reconciliation_required') AND terminal_at IS NULL) OR "
            "(status IN ('released', 'consumed') AND terminal_at IS NOT NULL))",
            name="ck_cash_reservations_terminal_pair",
        ),
        CheckConstraint(
            "(status IN ('active', 'reconciliation_required') AND remaining_amount > 0) OR "
            "(status IN ('released', 'consumed') AND remaining_amount = 0)",
            name="ck_cash_reservations_remaining_by_status",
        ),
        CheckConstraint("version >= 0", name="ck_cash_reservations_version_nonnegative"),
        non_empty_check("reservation_id", "ck_cash_reservations_id_nonempty"),
        Index("ix_cash_reservations_account_status", "account_id", "status"),
    )

    reservation_id: Mapped[str] = mapped_column(Text, primary_key=True)
    account_id: Mapped[str] = mapped_column(Text, nullable=False)
    order_id: Mapped[str] = mapped_column(Text, nullable=False)
    strategy_run_id: Mapped[str] = mapped_column(Text, nullable=False)
    original_amount: Mapped[Decimal] = mapped_column(financial_numeric(), nullable=False)
    remaining_amount: Mapped[Decimal] = mapped_column(financial_numeric(), nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(utc_datetime(), nullable=False)
    terminal_at: Mapped[datetime | None] = mapped_column(utc_datetime(), nullable=True)
    version: Mapped[int] = mapped_column(BigInteger, nullable=False)


class PaperPositionReservation(Base):
    """SELL position reservation retaining strategy ownership."""

    __tablename__ = "paper_position_reservations"
    __table_args__ = (
        ForeignKeyConstraint(
            ["account_id"],
            ["paper_accounts.account_id"],
            name="fk_position_reservations_account",
        ),
        ForeignKeyConstraint(
            ["instrument_id"],
            ["instruments.instrument_id"],
            name="fk_position_reservations_instrument",
        ),
        ForeignKeyConstraint(
            ["account_id", "order_id"],
            ["paper_orders.account_id", "paper_orders.order_id"],
            name="fk_position_reservations_account_order",
        ),
        ForeignKeyConstraint(
            ["account_id", "strategy_run_id"],
            ["strategy_runs.account_id", "strategy_runs.strategy_run_id"],
            name="fk_position_reservations_account_strategy_run",
        ),
        finite_numeric_check(
            "original_quantity", "ck_paper_position_reservations_original_quantity_finite"
        ),
        finite_numeric_check(
            "remaining_quantity", "ck_paper_position_reservations_remaining_quantity_finite"
        ),
        UniqueConstraint("account_id", "order_id", name="uq_position_reservations_account_order"),
        CheckConstraint("original_quantity > 0", name="ck_position_reservations_original_positive"),
        CheckConstraint(
            "remaining_quantity >= 0 AND remaining_quantity <= original_quantity",
            name="ck_position_reservations_remaining_bounds",
        ),
        CheckConstraint(
            "status IN ('active', 'released', 'consumed', 'reconciliation_required')",
            name="ck_position_reservations_status",
        ),
        CheckConstraint(
            "((status IN ('active', 'reconciliation_required') AND terminal_at IS NULL) OR "
            "(status IN ('released', 'consumed') AND terminal_at IS NOT NULL))",
            name="ck_position_reservations_terminal_pair",
        ),
        CheckConstraint(
            "(status IN ('active', 'reconciliation_required') AND remaining_quantity > 0) OR "
            "(status IN ('released', 'consumed') AND remaining_quantity = 0)",
            name="ck_position_reservations_remaining_by_status",
        ),
        CheckConstraint("version >= 0", name="ck_position_reservations_version_nonnegative"),
        non_empty_check("reservation_id", "ck_position_reservations_id_nonempty"),
        Index(
            "ix_position_reservations_account_instrument_status",
            "account_id",
            "instrument_id",
            "status",
        ),
    )

    reservation_id: Mapped[str] = mapped_column(Text, primary_key=True)
    account_id: Mapped[str] = mapped_column(Text, nullable=False)
    order_id: Mapped[str] = mapped_column(Text, nullable=False)
    strategy_run_id: Mapped[str] = mapped_column(Text, nullable=False)
    instrument_id: Mapped[str] = mapped_column(Text, nullable=False)
    original_quantity: Mapped[Decimal] = mapped_column(financial_numeric(), nullable=False)
    remaining_quantity: Mapped[Decimal] = mapped_column(financial_numeric(), nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(utc_datetime(), nullable=False)
    terminal_at: Mapped[datetime | None] = mapped_column(utc_datetime(), nullable=True)
    version: Mapped[int] = mapped_column(BigInteger, nullable=False)


__all__ = ["PaperCashReservation", "PaperPositionReservation"]
