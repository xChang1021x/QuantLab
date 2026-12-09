"""Durable risk and operational event evidence models."""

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


class RiskDecision(Base):
    """Immutable pre-trade decision bound to its auditable input identity."""

    __tablename__ = "risk_decisions"
    __table_args__ = (
        ForeignKeyConstraint(
            ["account_id"], ["paper_accounts.account_id"], name="fk_risk_decisions_account"
        ),
        ForeignKeyConstraint(
            ["account_id", "command_id"],
            ["paper_command_records.account_id", "paper_command_records.command_id"],
            name="fk_risk_decisions_command",
        ),
        ForeignKeyConstraint(
            ["account_id", "order_id"],
            ["paper_orders.account_id", "paper_orders.order_id"],
            name="fk_risk_decisions_account_order",
        ),
        ForeignKeyConstraint(
            ["account_id", "strategy_run_id"],
            ["strategy_runs.account_id", "strategy_runs.strategy_run_id"],
            name="fk_risk_decisions_account_strategy_run",
        ),
        ForeignKeyConstraint(
            ["input_event_id"],
            ["market_data_events.market_event_id"],
            name="fk_risk_decisions_input_event",
        ),
        ForeignKeyConstraint(
            ["session_id"],
            ["trading_sessions.session_id"],
            name="fk_risk_decisions_session",
        ),
        UniqueConstraint(
            "account_id",
            "order_id",
            "decision_digest",
            name="uq_risk_decisions_order_digest",
        ),
        CheckConstraint(
            "status IN ('approved', 'rejected', 'unknown')", name="ck_risk_decisions_status"
        ),
        CheckConstraint("account_version >= 0", name="ck_risk_decisions_account_version"),
        CheckConstraint("quantity IS NULL OR quantity > 0", name="ck_risk_decisions_quantity"),
        CheckConstraint("notional IS NULL OR notional >= 0", name="ck_risk_decisions_notional"),
        CheckConstraint(
            "execution_price IS NULL OR execution_price > 0",
            name="ck_risk_decisions_execution_price",
        ),
        finite_numeric_check("quantity", "ck_risk_decisions_quantity_finite", nullable=True),
        finite_numeric_check(
            "execution_price", "ck_risk_decisions_execution_price_finite", nullable=True
        ),
        finite_numeric_check("notional", "ck_risk_decisions_notional_finite", nullable=True),
        CheckConstraint(
            "status <> 'approved' OR "
            "(session_id IS NOT NULL AND input_snapshot IS NOT NULL "
            "AND input_event_id IS NOT NULL "
            "AND quote_id IS NOT NULL AND quantity IS NOT NULL "
            "AND execution_price IS NOT NULL AND notional IS NOT NULL)",
            name="ck_risk_decisions_approved_input_complete",
        ),
        non_empty_check("decision_id", "ck_risk_decisions_id_nonempty"),
        Index("ix_risk_decisions_account_order_time", "account_id", "order_id", "event_time"),
        Index("ix_risk_decisions_result", "account_id", "status"),
    )

    decision_id: Mapped[str] = mapped_column(Text, primary_key=True)
    account_id: Mapped[str] = mapped_column(Text, nullable=False)
    command_id: Mapped[str] = mapped_column(Text, nullable=False)
    requested_order_identity: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    order_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    strategy_run_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    account_version: Mapped[int] = mapped_column(BigInteger, nullable=False)
    session_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    rule_id: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    reason_code: Mapped[str] = mapped_column(Text, nullable=False)
    input_snapshot_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    input_snapshot: Mapped[dict[str, object] | None] = mapped_column(JSONB, nullable=True)
    input_event_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    quantity: Mapped[Decimal | None] = mapped_column(financial_numeric(), nullable=True)
    execution_price: Mapped[Decimal | None] = mapped_column(financial_numeric(), nullable=True)
    notional: Mapped[Decimal | None] = mapped_column(financial_numeric(), nullable=True)
    quote_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    decision_digest: Mapped[str] = mapped_column(Text, nullable=False)
    risk_policy_version: Mapped[str] = mapped_column(Text, nullable=False)
    processing_time: Mapped[datetime] = mapped_column(utc_datetime(), nullable=False)
    event_time: Mapped[datetime] = mapped_column(utc_datetime(), nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(utc_datetime(), nullable=False)


class RiskEvent(Base):
    """Append-only risk, halt and Kill Switch audit event."""

    __tablename__ = "risk_events"
    __table_args__ = (
        ForeignKeyConstraint(
            ["account_id"], ["paper_accounts.account_id"], name="fk_risk_events_account"
        ),
        ForeignKeyConstraint(
            ["account_id", "order_id"],
            ["paper_orders.account_id", "paper_orders.order_id"],
            name="fk_risk_events_account_order",
        ),
        ForeignKeyConstraint(
            ["account_id", "strategy_run_id"],
            ["strategy_runs.account_id", "strategy_runs.strategy_run_id"],
            name="fk_risk_events_account_strategy_run",
        ),
        CheckConstraint(
            "result IN ('allowed', 'blocked', 'unknown')", name="ck_risk_events_result"
        ),
        CheckConstraint(
            "account_id IS NOT NULL OR (order_id IS NULL AND strategy_run_id IS NULL)",
            name="ck_risk_events_optional_account_scope",
        ),
        non_empty_check("risk_event_id", "ck_risk_events_id_nonempty"),
        Index("ix_risk_events_account_type_time", "account_id", "event_type", "event_time"),
    )

    risk_event_id: Mapped[str] = mapped_column(Text, primary_key=True)
    account_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    order_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    strategy_run_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    event_type: Mapped[str] = mapped_column(Text, nullable=False)
    result: Mapped[str] = mapped_column(Text, nullable=False)
    event_time: Mapped[datetime] = mapped_column(utc_datetime(), nullable=False)
    source: Mapped[str] = mapped_column(Text, nullable=False)
    diagnostic: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)


class SystemEvent(Base):
    """Append-only provider, recovery and operator-control system evidence."""

    __tablename__ = "system_events"
    __table_args__ = (
        ForeignKeyConstraint(
            ["account_id"], ["paper_accounts.account_id"], name="fk_system_events_account"
        ),
        ForeignKeyConstraint(
            ["account_id", "order_id"],
            ["paper_orders.account_id", "paper_orders.order_id"],
            name="fk_system_events_account_order",
        ),
        ForeignKeyConstraint(
            ["account_id", "strategy_run_id"],
            ["strategy_runs.account_id", "strategy_runs.strategy_run_id"],
            name="fk_system_events_account_strategy_run",
        ),
        ForeignKeyConstraint(
            ["instrument_id"],
            ["instruments.instrument_id"],
            name="fk_system_events_instrument",
        ),
        CheckConstraint(
            "source_sequence IS NULL OR source_sequence >= 0", name="ck_system_events_sequence"
        ),
        CheckConstraint(
            "account_id IS NOT NULL OR "
            "(order_id IS NULL AND strategy_run_id IS NULL AND instrument_id IS NULL)",
            name="ck_system_events_optional_account_scope",
        ),
        non_empty_check("system_event_id", "ck_system_events_id_nonempty"),
        Index("ix_system_events_source_type_time", "source", "event_type", "event_time"),
        Index("ix_system_events_account_time", "account_id", "event_time"),
    )

    system_event_id: Mapped[str] = mapped_column(Text, primary_key=True)
    source: Mapped[str] = mapped_column(Text, nullable=False)
    event_type: Mapped[str] = mapped_column(Text, nullable=False)
    account_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    order_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    instrument_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    strategy_run_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    event_time: Mapped[datetime] = mapped_column(utc_datetime(), nullable=False)
    source_sequence: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    payload_identity: Mapped[str] = mapped_column(Text, nullable=False)
    payload: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    diagnostic: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)


__all__ = ["RiskDecision", "RiskEvent", "SystemEvent"]
