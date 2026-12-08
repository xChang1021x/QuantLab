"""Immutable market-data evidence ORM model."""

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


class MarketDataEvent(Base):
    """Provider event envelope retained for quote and recovery evidence."""

    __tablename__ = "market_data_events"
    __table_args__ = (
        ForeignKeyConstraint(
            ["instrument_id"], ["instruments.instrument_id"], name="fk_market_events_instrument"
        ),
        UniqueConstraint("source", "source_event_id", name="uq_market_events_source_event"),
        UniqueConstraint(
            "source",
            "instrument_id",
            "source_sequence",
            name="uq_market_events_source_instrument_sequence",
        ),
        CheckConstraint("source_sequence >= 0", name="ck_market_events_sequence_nonnegative"),
        CheckConstraint(
            "available_at >= event_time", name="ck_market_events_available_after_event"
        ),
        CheckConstraint(
            "available_at >= received_at", name="ck_market_events_available_after_received"
        ),
        non_empty_check("market_event_id", "ck_market_events_id_nonempty"),
        non_empty_check("source", "ck_market_events_source_nonempty"),
        non_empty_check("source_event_id", "ck_market_events_source_event_nonempty"),
        Index("ix_market_events_instrument_available", "instrument_id", "available_at"),
        Index("ix_market_events_source_sequence", "source", "source_sequence"),
        Index("ix_market_events_quote_id", "quote_id"),
    )

    market_event_id: Mapped[str] = mapped_column(Text, primary_key=True)
    source: Mapped[str] = mapped_column(Text, nullable=False)
    source_event_id: Mapped[str] = mapped_column(Text, nullable=False)
    instrument_id: Mapped[str] = mapped_column(Text, nullable=False)
    event_type: Mapped[str] = mapped_column(Text, nullable=False)
    event_time: Mapped[datetime] = mapped_column(utc_datetime(), nullable=False)
    received_at: Mapped[datetime] = mapped_column(utc_datetime(), nullable=False)
    available_at: Mapped[datetime] = mapped_column(utc_datetime(), nullable=False)
    source_sequence: Mapped[int] = mapped_column(BigInteger, nullable=False)
    payload_identity: Mapped[str] = mapped_column(Text, nullable=False)
    quote_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    price_type: Mapped[str] = mapped_column(Text, nullable=False)
    payload: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)


__all__ = ["MarketDataEvent"]
