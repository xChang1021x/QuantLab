"""Persistence boundary for market data provenance metadata."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Protocol

from quant_core.data.contracts import Instrument, PriceAdjustment, Timeframe
from quant_core.data.providers import HistoricalDataRequest


@dataclass(frozen=True, slots=True)
class MarketDataProvenance:
    """Immutable metadata describing one ingested historical data batch."""

    instrument: Instrument
    timeframe: Timeframe
    source: str
    data_version: str
    price_adjustment: PriceAdjustment
    requested_start: datetime
    requested_end: datetime
    ingested_at: datetime
    bar_count: int

    def __post_init__(self) -> None:
        """Validate identifiers, timestamps, and batch size."""

        if not self.source.strip():
            raise ValueError("source must not be empty")
        if not self.data_version.strip():
            raise ValueError("data_version must not be empty")
        for field_name, value in (
            ("requested_start", self.requested_start),
            ("requested_end", self.requested_end),
            ("ingested_at", self.ingested_at),
        ):
            _validate_utc(value, field_name)
        if self.requested_start >= self.requested_end:
            raise ValueError("requested_start must be earlier than requested_end")
        if isinstance(self.bar_count, bool) or not isinstance(self.bar_count, int):
            raise TypeError("bar_count must be an integer")
        if self.bar_count < 0:
            raise ValueError("bar_count must not be negative")


class MarketDataProvenanceStore(Protocol):
    """Port implemented by a future database or file provenance store."""

    def save(self, provenance: MarketDataProvenance) -> None:
        """Persist one validated batch provenance record."""


def build_provenance(
    request: HistoricalDataRequest,
    *,
    source: str,
    data_version: str,
    ingested_at: datetime,
    bar_count: int,
) -> MarketDataProvenance:
    """Build a provenance record at the ingestion-to-storage boundary."""

    return MarketDataProvenance(
        instrument=request.instrument,
        timeframe=request.timeframe,
        source=source,
        data_version=data_version,
        price_adjustment=request.price_adjustment,
        requested_start=request.start,
        requested_end=request.end,
        ingested_at=ingested_at,
        bar_count=bar_count,
    )


def _validate_utc(value: datetime, field_name: str) -> None:
    """Require an aware UTC datetime for provenance fields."""

    if value.tzinfo is None or value.utcoffset() != timedelta(0):
        raise ValueError(f"{field_name} must be an aware UTC datetime")
