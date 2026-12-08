"""Reference and trading-session ORM models."""

from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import (
    CHAR,
    CheckConstraint,
    Date,
    ForeignKeyConstraint,
    Index,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.db.base import Base
from backend.app.db.models.common import non_empty_check, utc_datetime


class Instrument(Base):
    """Canonical exchange and symbol identity."""

    __tablename__ = "instruments"
    __table_args__ = (
        UniqueConstraint("exchange", "symbol", name="uq_instruments_exchange_symbol"),
        non_empty_check("instrument_id", "ck_instruments_id_nonempty"),
        non_empty_check("exchange", "ck_instruments_exchange_nonempty"),
        non_empty_check("symbol", "ck_instruments_symbol_nonempty"),
        Index("ix_instruments_exchange_symbol", "exchange", "symbol"),
    )

    instrument_id: Mapped[str] = mapped_column(Text, primary_key=True)
    exchange: Mapped[str] = mapped_column(Text, nullable=False)
    symbol: Mapped[str] = mapped_column(Text, nullable=False)
    asset_class: Mapped[str] = mapped_column(Text, nullable=False)
    currency: Mapped[str] = mapped_column(CHAR(3), nullable=False)
    identity_version: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(utc_datetime(), nullable=False)


class Strategy(Base):
    """Immutable strategy version and parameter identity."""

    __tablename__ = "strategies"
    __table_args__ = (
        UniqueConstraint(
            "strategy_name",
            "strategy_version",
            "parameter_fingerprint",
            name="uq_strategies_version_parameters",
        ),
        non_empty_check("strategy_id", "ck_strategies_id_nonempty"),
        Index("ix_strategies_name_version", "strategy_name", "strategy_version"),
    )

    strategy_id: Mapped[str] = mapped_column(Text, primary_key=True)
    strategy_name: Mapped[str] = mapped_column(Text, nullable=False)
    strategy_version: Mapped[str] = mapped_column(Text, nullable=False)
    parameter_fingerprint: Mapped[str] = mapped_column(Text, nullable=False)
    data_version: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(utc_datetime(), nullable=False)


class TradingSession(Base):
    """Auditable exchange session and timezone boundary."""

    __tablename__ = "trading_sessions"
    __table_args__ = (
        CheckConstraint("closed_at > opened_at", name="ck_trading_sessions_close_after_open"),
        CheckConstraint(
            "session_state IN ('scheduled', 'open', 'closed', 'halted')",
            name="ck_trading_sessions_state",
        ),
        non_empty_check("session_id", "ck_trading_sessions_id_nonempty"),
        Index("ix_trading_sessions_exchange_day", "exchange", "trading_day"),
    )

    session_id: Mapped[str] = mapped_column(Text, primary_key=True)
    exchange: Mapped[str] = mapped_column(Text, nullable=False)
    trading_day: Mapped[date] = mapped_column(Date, nullable=False)
    timezone: Mapped[str] = mapped_column(Text, nullable=False)
    opened_at: Mapped[datetime] = mapped_column(utc_datetime(), nullable=False)
    closed_at: Mapped[datetime] = mapped_column(utc_datetime(), nullable=False)
    session_state: Mapped[str] = mapped_column(Text, nullable=False)
    policy_version: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(utc_datetime(), nullable=False)


class StrategyRun(Base):
    """Strategy execution instance owned by one paper account."""

    __tablename__ = "strategy_runs"
    __table_args__ = (
        UniqueConstraint("account_id", "strategy_run_id", name="uq_strategy_runs_account_id"),
        ForeignKeyConstraint(
            ["account_id"], ["paper_accounts.account_id"], name="fk_strategy_runs_account"
        ),
        ForeignKeyConstraint(
            ["strategy_id"], ["strategies.strategy_id"], name="fk_strategy_runs_strategy"
        ),
        CheckConstraint(
            "status IN ('created', 'running', 'paused', 'completed', 'failed')",
            name="ck_strategy_runs_status",
        ),
        non_empty_check("strategy_run_id", "ck_strategy_runs_id_nonempty"),
        Index("ix_strategy_runs_account_status_time", "account_id", "status", "started_at"),
    )

    strategy_run_id: Mapped[str] = mapped_column(Text, primary_key=True)
    account_id: Mapped[str] = mapped_column(Text, nullable=False)
    strategy_id: Mapped[str] = mapped_column(Text, nullable=False)
    config_fingerprint: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    started_at: Mapped[datetime] = mapped_column(utc_datetime(), nullable=False)
    ended_at: Mapped[datetime | None] = mapped_column(utc_datetime(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(utc_datetime(), nullable=False)


__all__ = ["Instrument", "Strategy", "StrategyRun", "TradingSession"]
