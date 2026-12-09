"""Immutable Fill facts and verified financial projection models."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    CHAR,
    BigInteger,
    CheckConstraint,
    ForeignKeyConstraint,
    Index,
    Text,
    UniqueConstraint,
    text,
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


class PaperFill(Base):
    """Immutable durable execution fact; it does not perform settlement."""

    __tablename__ = "paper_fills"
    __table_args__ = (
        ForeignKeyConstraint(
            ["account_id"], ["paper_accounts.account_id"], name="fk_paper_fills_account"
        ),
        ForeignKeyConstraint(
            ["account_id", "order_id"],
            ["paper_orders.account_id", "paper_orders.order_id"],
            name="fk_paper_fills_account_order",
        ),
        ForeignKeyConstraint(
            ["account_id", "strategy_run_id"],
            ["strategy_runs.account_id", "strategy_runs.strategy_run_id"],
            name="fk_paper_fills_account_strategy_run",
        ),
        ForeignKeyConstraint(
            ["instrument_id"], ["instruments.instrument_id"], name="fk_paper_fills_instrument"
        ),
        ForeignKeyConstraint(
            ["market_event_id"],
            ["market_data_events.market_event_id"],
            name="fk_paper_fills_market_event",
        ),
        UniqueConstraint("account_id", "fill_id", name="uq_paper_fills_account_fill"),
        UniqueConstraint("order_id", name="uq_paper_fills_order_success"),
        finite_numeric_check("reference_price", "ck_paper_fills_reference_price_finite"),
        finite_numeric_check("execution_price", "ck_paper_fills_execution_price_finite"),
        finite_numeric_check("quantity", "ck_paper_fills_quantity_finite"),
        finite_numeric_check("commission", "ck_paper_fills_commission_finite"),
        CheckConstraint("quantity > 0", name="ck_paper_fills_quantity_positive"),
        CheckConstraint("reference_price > 0", name="ck_paper_fills_reference_price_positive"),
        CheckConstraint("execution_price > 0", name="ck_paper_fills_execution_price_positive"),
        CheckConstraint("commission >= 0", name="ck_paper_fills_commission_nonnegative"),
        CheckConstraint("commission_currency = 'USD'", name="ck_paper_fills_usd_commission"),
        CheckConstraint("side IN ('buy', 'sell')", name="ck_paper_fills_side"),
        CheckConstraint(
            "quote_event_time <= quote_available_at",
            name="ck_paper_fills_quote_event_before_available",
        ),
        CheckConstraint(
            "quote_available_at <= accepted_at",
            name="ck_paper_fills_quote_available_before_acceptance",
        ),
        CheckConstraint(
            "accepted_at <= executed_at",
            name="ck_paper_fills_acceptance_before_execution",
        ),
        non_empty_check("fill_id", "ck_paper_fills_id_nonempty"),
        Index("ix_paper_fills_account_executed", "account_id", "executed_at"),
        Index("ix_paper_fills_market_event", "market_event_id", "quote_event_time"),
    )

    fill_id: Mapped[str] = mapped_column(Text, primary_key=True)
    account_id: Mapped[str] = mapped_column(Text, nullable=False)
    order_id: Mapped[str] = mapped_column(Text, nullable=False)
    strategy_run_id: Mapped[str] = mapped_column(Text, nullable=False)
    instrument_id: Mapped[str] = mapped_column(Text, nullable=False)
    market_event_id: Mapped[str] = mapped_column(Text, nullable=False)
    quote_source: Mapped[str] = mapped_column(Text, nullable=False)
    quote_payload_identity: Mapped[str] = mapped_column(Text, nullable=False)
    quote_id: Mapped[str] = mapped_column(Text, nullable=False)
    quote_event_time: Mapped[datetime] = mapped_column(utc_datetime(), nullable=False)
    quote_available_at: Mapped[datetime] = mapped_column(utc_datetime(), nullable=False)
    reference_price: Mapped[Decimal] = mapped_column(financial_numeric(), nullable=False)
    execution_price: Mapped[Decimal] = mapped_column(financial_numeric(), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(financial_numeric(), nullable=False)
    side: Mapped[str] = mapped_column(Text, nullable=False)
    commission: Mapped[Decimal] = mapped_column(financial_numeric(), nullable=False)
    commission_currency: Mapped[str] = mapped_column(CHAR(3), nullable=False)
    slippage_model_identity: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    commission_model_identity: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    execution_policy_version: Mapped[str] = mapped_column(Text, nullable=False)
    accounting_precision_policy_version: Mapped[str] = mapped_column(Text, nullable=False)
    accepted_at: Mapped[datetime] = mapped_column(utc_datetime(), nullable=False)
    executed_at: Mapped[datetime] = mapped_column(utc_datetime(), nullable=False)
    candidate_digest: Mapped[str] = mapped_column(Text, nullable=False)


class PaperLedgerEntry(Base):
    """Append-only signed account event and sole durable financial fact."""

    __tablename__ = "paper_ledger_entries"
    __table_args__ = (
        ForeignKeyConstraint(
            ["account_id"], ["paper_accounts.account_id"], name="fk_ledger_account"
        ),
        ForeignKeyConstraint(
            ["account_id", "fill_id"],
            ["paper_fills.account_id", "paper_fills.fill_id"],
            name="fk_ledger_account_fill",
        ),
        ForeignKeyConstraint(
            ["account_id", "order_id"],
            ["paper_orders.account_id", "paper_orders.order_id"],
            name="fk_ledger_account_order",
        ),
        ForeignKeyConstraint(
            ["account_id", "strategy_run_id"],
            ["strategy_runs.account_id", "strategy_runs.strategy_run_id"],
            name="fk_ledger_account_strategy_run",
        ),
        ForeignKeyConstraint(
            ["instrument_id"], ["instruments.instrument_id"], name="fk_ledger_instrument"
        ),
        UniqueConstraint("fill_id", name="uq_ledger_one_effect_per_fill"),
        UniqueConstraint("account_id", "ledger_entry_id", name="uq_ledger_account_entry"),
        UniqueConstraint("account_id", "ledger_sequence", name="uq_ledger_account_sequence"),
        UniqueConstraint("account_id", "idempotency_key", name="uq_ledger_account_idempotency"),
        finite_numeric_check(
            "quantity_delta", "ck_paper_ledger_entries_quantity_delta_finite"
        ),
        finite_numeric_check("cash_delta", "ck_paper_ledger_entries_cash_delta_finite"),
        finite_numeric_check("fee_delta", "ck_paper_ledger_entries_fee_delta_finite"),
        finite_numeric_check(
            "realized_pnl_delta", "ck_paper_ledger_entries_realized_pnl_delta_finite"
        ),
        finite_numeric_check(
            "cost_basis_delta", "ck_paper_ledger_entries_cost_basis_delta_finite"
        ),
        finite_numeric_check(
            "sold_cost_basis", "ck_paper_ledger_entries_sold_cost_basis_finite", nullable=True
        ),
        Index(
            "uq_ledger_one_opening_cash_per_account",
            "account_id",
            unique=True,
            postgresql_where=text("entry_type = 'opening_cash'"),
        ),
        CheckConstraint(
            "entry_type IN ('opening_cash', 'opening_position', 'buy', 'sell')",
            name="ck_ledger_entry_type",
        ),
        CheckConstraint("account_version >= 0", name="ck_ledger_account_version_nonnegative"),
        CheckConstraint("ledger_sequence >= 0", name="ck_ledger_sequence_nonnegative"),
        CheckConstraint("fee_delta >= 0", name="ck_ledger_fee_nonnegative"),
        CheckConstraint(
            "quantity_delta <> 0 OR cash_delta <> 0 OR fee_delta <> 0 OR "
            "realized_pnl_delta <> 0 OR cost_basis_delta <> 0",
            name="ck_ledger_not_all_zero",
        ),
        CheckConstraint(
            "(entry_type IN ('buy', 'sell') AND fill_id IS NOT NULL "
            "AND order_id IS NOT NULL AND strategy_run_id IS NOT NULL "
            "AND instrument_id IS NOT NULL) OR "
            "(entry_type = 'opening_cash' AND fill_id IS NULL AND order_id IS NULL "
            "AND strategy_run_id IS NULL AND instrument_id IS NULL "
            "AND quantity_delta = 0 AND cost_basis_delta = 0 "
            "AND fee_delta = 0 AND realized_pnl_delta = 0 AND cash_delta > 0) OR "
            "(entry_type = 'opening_position' AND fill_id IS NULL AND order_id IS NULL "
            "AND strategy_run_id IS NOT NULL AND instrument_id IS NOT NULL "
            "AND quantity_delta > 0 AND cost_basis_delta >= 0 "
            "AND cash_delta = 0 AND fee_delta = 0 AND realized_pnl_delta = 0)",
            name="ck_ledger_entry_identity_by_type",
        ),
        CheckConstraint(
            "entry_type <> 'buy' OR quantity_delta > 0", name="ck_ledger_buy_quantity_positive"
        ),
        CheckConstraint(
            "entry_type <> 'sell' OR quantity_delta < 0", name="ck_ledger_sell_quantity_negative"
        ),
        non_empty_check("ledger_entry_id", "ck_ledger_id_nonempty"),
        Index("ix_ledger_account_sequence", "account_id", "ledger_sequence"),
        Index("ix_ledger_fill", "fill_id"),
    )

    ledger_entry_id: Mapped[str] = mapped_column(Text, primary_key=True)
    account_id: Mapped[str] = mapped_column(Text, nullable=False)
    entry_type: Mapped[str] = mapped_column(Text, nullable=False)
    fill_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    order_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    strategy_run_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    instrument_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    quantity_delta: Mapped[Decimal] = mapped_column(financial_numeric(), nullable=False)
    cash_delta: Mapped[Decimal] = mapped_column(financial_numeric(), nullable=False)
    fee_delta: Mapped[Decimal] = mapped_column(financial_numeric(), nullable=False)
    realized_pnl_delta: Mapped[Decimal] = mapped_column(financial_numeric(), nullable=False)
    cost_basis_delta: Mapped[Decimal] = mapped_column(financial_numeric(), nullable=False)
    sold_cost_basis: Mapped[Decimal | None] = mapped_column(financial_numeric(), nullable=True)
    accounting_precision_policy_version: Mapped[str] = mapped_column(Text, nullable=False)
    event_time: Mapped[datetime] = mapped_column(utc_datetime(), nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(utc_datetime(), nullable=False)
    account_version: Mapped[int] = mapped_column(BigInteger, nullable=False)
    ledger_sequence: Mapped[int] = mapped_column(BigInteger, nullable=False)
    idempotency_key: Mapped[str] = mapped_column(Text, nullable=False)


class PaperAccountSnapshot(Base):
    """Immutable verified projection snapshot, never the financial authority."""

    __tablename__ = "paper_account_snapshots"
    __table_args__ = (
        ForeignKeyConstraint(
            ["account_id"], ["paper_accounts.account_id"], name="fk_snapshots_account"
        ),
        UniqueConstraint("account_id", "account_version", name="uq_snapshots_account_version"),
        finite_numeric_check(
            "cash_balance", "ck_paper_account_snapshots_cash_balance_finite"
        ),
        finite_numeric_check(
            "total_reserved_cash", "ck_paper_account_snapshots_total_reserved_cash_finite"
        ),
        CheckConstraint("account_version >= 0", name="ck_snapshots_account_version_nonnegative"),
        CheckConstraint("ledger_sequence >= 0", name="ck_snapshots_ledger_sequence_nonnegative"),
        CheckConstraint("cash_balance >= 0", name="ck_snapshots_cash_nonnegative"),
        CheckConstraint("total_reserved_cash >= 0", name="ck_snapshots_reserved_cash_nonnegative"),
        CheckConstraint(
            "total_reserved_cash <= cash_balance",
            name="ck_snapshots_reserved_cash_lte_cash",
        ),
        non_empty_check("snapshot_id", "ck_snapshots_id_nonempty"),
        Index("ix_snapshots_account_version_time", "account_id", "account_version", "created_at"),
    )

    snapshot_id: Mapped[str] = mapped_column(Text, primary_key=True)
    account_id: Mapped[str] = mapped_column(Text, nullable=False)
    account_version: Mapped[int] = mapped_column(BigInteger, nullable=False)
    ledger_sequence: Mapped[int] = mapped_column(BigInteger, nullable=False)
    cash_balance: Mapped[Decimal] = mapped_column(financial_numeric(), nullable=False)
    total_reserved_cash: Mapped[Decimal] = mapped_column(financial_numeric(), nullable=False)
    position_digest: Mapped[str] = mapped_column(Text, nullable=False)
    strategy_attribution_digest: Mapped[str] = mapped_column(Text, nullable=False)
    snapshot_hash: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(utc_datetime(), nullable=False)


class PaperPosition(Base):
    """Current account-level position projection."""

    __tablename__ = "paper_positions"
    __table_args__ = (
        ForeignKeyConstraint(
            ["account_id"], ["paper_accounts.account_id"], name="fk_positions_account"
        ),
        ForeignKeyConstraint(
            ["instrument_id"], ["instruments.instrument_id"], name="fk_positions_instrument"
        ),
        finite_numeric_check("quantity", "ck_paper_positions_quantity_finite"),
        finite_numeric_check("reserved_quantity", "ck_paper_positions_reserved_quantity_finite"),
        finite_numeric_check("cost_basis", "ck_paper_positions_cost_basis_finite"),
        CheckConstraint("quantity >= 0", name="ck_positions_quantity_nonnegative"),
        CheckConstraint("reserved_quantity >= 0", name="ck_positions_reserved_nonnegative"),
        CheckConstraint("reserved_quantity <= quantity", name="ck_positions_reserved_lte_quantity"),
        CheckConstraint("cost_basis >= 0", name="ck_positions_cost_basis_nonnegative"),
        CheckConstraint(
            "quantity <> 0 OR cost_basis = 0", name="ck_positions_zero_quantity_zero_basis"
        ),
        CheckConstraint("account_version >= 0", name="ck_positions_version_nonnegative"),
        Index("ix_positions_account_version", "account_id", "account_version"),
    )

    account_id: Mapped[str] = mapped_column(Text, primary_key=True)
    instrument_id: Mapped[str] = mapped_column(Text, primary_key=True)
    quantity: Mapped[Decimal] = mapped_column(financial_numeric(), nullable=False)
    reserved_quantity: Mapped[Decimal] = mapped_column(financial_numeric(), nullable=False)
    cost_basis: Mapped[Decimal] = mapped_column(financial_numeric(), nullable=False)
    account_version: Mapped[int] = mapped_column(BigInteger, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(utc_datetime(), nullable=False)


class PaperStrategyPosition(Base):
    """Current strategy-attribution position projection."""

    __tablename__ = "paper_strategy_positions"
    __table_args__ = (
        ForeignKeyConstraint(
            ["account_id"], ["paper_accounts.account_id"], name="fk_strategy_positions_account"
        ),
        ForeignKeyConstraint(
            ["account_id", "strategy_run_id"],
            ["strategy_runs.account_id", "strategy_runs.strategy_run_id"],
            name="fk_strategy_positions_account_strategy_run",
        ),
        ForeignKeyConstraint(
            ["instrument_id"],
            ["instruments.instrument_id"],
            name="fk_strategy_positions_instrument",
        ),
        finite_numeric_check("quantity", "ck_paper_strategy_positions_quantity_finite"),
        finite_numeric_check(
            "reserved_quantity", "ck_paper_strategy_positions_reserved_quantity_finite"
        ),
        finite_numeric_check("cost_basis", "ck_paper_strategy_positions_cost_basis_finite"),
        CheckConstraint("quantity >= 0", name="ck_strategy_positions_quantity_nonnegative"),
        CheckConstraint(
            "reserved_quantity >= 0", name="ck_strategy_positions_reserved_nonnegative"
        ),
        CheckConstraint(
            "reserved_quantity <= quantity", name="ck_strategy_positions_reserved_lte_quantity"
        ),
        CheckConstraint("cost_basis >= 0", name="ck_strategy_positions_cost_basis_nonnegative"),
        CheckConstraint(
            "quantity <> 0 OR cost_basis = 0",
            name="ck_strategy_positions_zero_quantity_zero_basis",
        ),
        CheckConstraint("account_version >= 0", name="ck_strategy_positions_version_nonnegative"),
        Index("ix_strategy_positions_account_instrument", "account_id", "instrument_id"),
    )

    account_id: Mapped[str] = mapped_column(Text, primary_key=True)
    strategy_run_id: Mapped[str] = mapped_column(Text, primary_key=True)
    instrument_id: Mapped[str] = mapped_column(Text, primary_key=True)
    quantity: Mapped[Decimal] = mapped_column(financial_numeric(), nullable=False)
    reserved_quantity: Mapped[Decimal] = mapped_column(financial_numeric(), nullable=False)
    cost_basis: Mapped[Decimal] = mapped_column(financial_numeric(), nullable=False)
    account_version: Mapped[int] = mapped_column(BigInteger, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(utc_datetime(), nullable=False)


__all__ = [
    "PaperAccountSnapshot",
    "PaperFill",
    "PaperLedgerEntry",
    "PaperPosition",
    "PaperStrategyPosition",
]
