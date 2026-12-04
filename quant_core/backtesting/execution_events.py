"""Explicit next-bar opening events without exposing completed OHLCV early."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal

from quant_core.data.contracts import (
    DataSourceMetadata,
    Instrument,
    PriceAdjustment,
    Timeframe,
)


@dataclass(frozen=True, slots=True)
class OpeningEvent:
    """Validated raw opening price event for one real market-data bar."""

    instrument: Instrument
    open_event_at: datetime
    open_price: Decimal
    bar_start_at: datetime
    bar_end_at: datetime
    available_at: datetime
    session_id: str
    source_bar_id: str
    source: DataSourceMetadata
    timeframe: Timeframe | None = None

    def __post_init__(self) -> None:
        """Validate timing, raw-price state, and source identity."""

        _validate_utc(self.open_event_at, "open_event_at")
        _validate_utc(self.bar_start_at, "bar_start_at")
        _validate_utc(self.bar_end_at, "bar_end_at")
        _validate_utc(self.available_at, "available_at")
        _validate_positive(self.open_price, "open_price")
        if self.open_event_at != self.bar_start_at:
            raise ValueError("open_event_at must equal bar_start_at")
        if self.bar_start_at >= self.bar_end_at:
            raise ValueError("bar_start_at must be before bar_end_at")
        if self.available_at > self.open_event_at:
            raise ValueError("opening price must be available at open_event_at")
        if not self.session_id.strip():
            raise ValueError("session_id must not be empty")
        if not self.source_bar_id.strip():
            raise ValueError("source_bar_id must not be empty")
        if self.source.price_adjustment is not PriceAdjustment.RAW:
            raise ValueError("opening execution price must use raw price data")


def _validate_utc(value: datetime, field_name: str) -> None:
    """Require an aware UTC datetime for execution events."""

    if value.tzinfo is None or value.utcoffset() != timedelta(0):
        raise ValueError(f"{field_name} must be an aware UTC datetime")


def _validate_positive(value: Decimal, field_name: str) -> None:
    """Require a finite positive Decimal opening price."""

    if not isinstance(value, Decimal):
        raise TypeError(f"{field_name} must use Decimal")
    if not value.is_finite():
        raise ValueError(f"{field_name} must be finite")
    if value <= Decimal("0"):
        raise ValueError(f"{field_name} must be positive")
