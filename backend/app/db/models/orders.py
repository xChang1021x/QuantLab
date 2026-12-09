"""Paper order and append-only status-history models."""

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
    JSONB,
    financial_numeric,
    finite_numeric_check,
    non_empty_check,
    utc_datetime,
)


class PaperOrder(Base):
    """Current order projection; lifecycle history is stored separately."""

    __tablename__ = "paper_orders"
    __table_args__ = (
        ForeignKeyConstraint(
            ["account_id"], ["paper_accounts.account_id"], name="fk_paper_orders_account"
        ),
        ForeignKeyConstraint(
            ["instrument_id"], ["instruments.instrument_id"], name="fk_paper_orders_instrument"
        ),
        ForeignKeyConstraint(
            ["account_id", "strategy_run_id"],
            ["strategy_runs.account_id", "strategy_runs.strategy_run_id"],
            name="fk_paper_orders_account_strategy_run",
        ),
        UniqueConstraint("account_id", "command_id", name="uq_paper_orders_account_command"),
        UniqueConstraint("account_id", "client_order_id", name="uq_paper_orders_account_client"),
        UniqueConstraint("account_id", "order_id", name="uq_paper_orders_account_order"),
        UniqueConstraint(
            "account_id", "accepted_sequence", name="uq_paper_orders_account_accept_sequence"
        ),
        finite_numeric_check("quantity", "ck_paper_orders_quantity_finite"),
        CheckConstraint("quantity > 0", name="ck_paper_orders_quantity_positive"),
        CheckConstraint("order_type = 'market'", name="ck_paper_orders_market_only"),
        CheckConstraint(
            "side IN ('buy', 'sell')",
            name="ck_paper_orders_side",
        ),
        CheckConstraint(
            "status IN ("
            "'created', 'risk_check', 'accepted', 'pending', 'filled', "
            "'cancelled', 'rejected', 'expired', 'reconciliation_required')",
            name="ck_paper_orders_status",
        ),
        CheckConstraint(
            "(accepted_at IS NULL AND accepted_sequence IS NULL) OR "
            "(accepted_at IS NOT NULL AND accepted_sequence IS NOT NULL AND "
            "accepted_sequence > 0)",
            name="ck_paper_orders_acceptance_pair",
        ),
        CheckConstraint(
            "accepted_at IS NULL OR accepted_at >= created_at",
            name="ck_paper_orders_acceptance_after_creation",
        ),
        CheckConstraint(
            "updated_at >= created_at",
            name="ck_paper_orders_update_after_creation",
        ),
        CheckConstraint(
            "accepted_at IS NULL OR updated_at >= accepted_at",
            name="ck_paper_orders_update_after_acceptance",
        ),
        CheckConstraint(
            "status NOT IN ('accepted', 'pending', 'filled', 'cancelled', 'expired') OR "
            "(accepted_at IS NOT NULL AND accepted_sequence IS NOT NULL)",
            name="ck_paper_orders_accepted_status_metadata",
        ),
        CheckConstraint(
            "status NOT IN ('created', 'risk_check') OR "
            "(accepted_at IS NULL AND accepted_sequence IS NULL)",
            name="ck_paper_orders_pre_acceptance_metadata",
        ),
        CheckConstraint("status_version >= 0", name="ck_paper_orders_status_version_nonnegative"),
        non_empty_check("order_id", "ck_paper_orders_id_nonempty"),
        Index(
            "ix_paper_orders_account_status_sequence", "account_id", "status", "accepted_sequence"
        ),
        Index("ix_paper_orders_strategy_time", "strategy_run_id", "created_at"),
    )

    order_id: Mapped[str] = mapped_column(Text, primary_key=True)
    account_id: Mapped[str] = mapped_column(Text, nullable=False)
    command_id: Mapped[str] = mapped_column(Text, nullable=False)
    client_order_id: Mapped[str] = mapped_column(Text, nullable=False)
    strategy_run_id: Mapped[str] = mapped_column(Text, nullable=False)
    instrument_id: Mapped[str] = mapped_column(Text, nullable=False)
    side: Mapped[str] = mapped_column(Text, nullable=False)
    order_type: Mapped[str] = mapped_column(Text, nullable=False)
    quantity: Mapped[Decimal] = mapped_column(financial_numeric(), nullable=False)
    created_at: Mapped[datetime] = mapped_column(utc_datetime(), nullable=False)
    accepted_at: Mapped[datetime | None] = mapped_column(utc_datetime(), nullable=True)
    accepted_sequence: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    status_version: Mapped[int] = mapped_column(BigInteger, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(utc_datetime(), nullable=False)


class PaperOrderStatusHistory(Base):
    """Append-only order transition evidence."""

    __tablename__ = "paper_order_status_history"
    __table_args__ = (
        ForeignKeyConstraint(
            ["account_id"],
            ["paper_accounts.account_id"],
            name="fk_status_history_account",
        ),
        ForeignKeyConstraint(
            ["account_id", "order_id"],
            ["paper_orders.account_id", "paper_orders.order_id"],
            name="fk_status_history_account_order",
        ),
        CheckConstraint(
            "new_status IN ("
            "'created', 'risk_check', 'accepted', 'pending', 'filled', "
            "'cancelled', 'rejected', 'expired', 'reconciliation_required')",
            name="ck_status_history_new_status",
        ),
        CheckConstraint(
            "previous_status IS NULL OR previous_status IN ("
            "'created', 'risk_check', 'accepted', 'pending', 'filled', "
            "'cancelled', 'rejected', 'expired', 'reconciliation_required')",
            name="ck_status_history_previous_status",
        ),
        CheckConstraint(
            "(new_status = 'created' AND previous_status IS NULL) OR "
            "(new_status <> 'created' AND previous_status IS NOT NULL)",
            name="ck_status_history_created_previous",
        ),
        non_empty_check("status_event_id", "ck_status_history_id_nonempty"),
        Index("ix_status_history_order_time", "order_id", "event_time"),
        Index("ix_status_history_account_time", "account_id", "event_time"),
    )

    status_event_id: Mapped[str] = mapped_column(Text, primary_key=True)
    account_id: Mapped[str] = mapped_column(Text, nullable=False)
    order_id: Mapped[str] = mapped_column(Text, nullable=False)
    command_id: Mapped[str] = mapped_column(Text, nullable=False)
    previous_status: Mapped[str | None] = mapped_column(Text, nullable=True)
    new_status: Mapped[str] = mapped_column(Text, nullable=False)
    event_time: Mapped[datetime] = mapped_column(utc_datetime(), nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(utc_datetime(), nullable=False)
    reason_code: Mapped[str] = mapped_column(Text, nullable=False)
    diagnostic: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)


__all__ = ["PaperOrder", "PaperOrderStatusHistory"]
