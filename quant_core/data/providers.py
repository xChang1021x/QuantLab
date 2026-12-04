"""Provider-neutral historical market data adapter contracts."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Protocol

from quant_core.data.contracts import (
    Instrument,
    MarketBar,
    PriceAdjustment,
    Timeframe,
)


@dataclass(frozen=True, slots=True)
class HistoricalDataRequest:
    """A half-open historical bar request: ``[start, end)`` in UTC."""

    instrument: Instrument
    timeframe: Timeframe
    start: datetime
    end: datetime
    price_adjustment: PriceAdjustment = PriceAdjustment.RAW

    def __post_init__(self) -> None:
        """Validate the request's time boundaries."""

        _validate_utc(self.start, "start")
        _validate_utc(self.end, "end")
        if self.start >= self.end:
            raise ValueError("start must be earlier than end")


class HistoricalDataProvider(Protocol):
    """Interface implemented by concrete historical data adapters."""

    @property
    def source(self) -> str:
        """Return the stable source identifier for emitted bars."""

    def fetch_historical_bars(
        self,
        request: HistoricalDataRequest,
    ) -> Iterable[MarketBar]:
        """Fetch normalized bars for the requested interval."""


class MarketDataIngestionError(ValueError):
    """Raised when a provider violates the normalized ingestion contract."""


def ingest_historical_bars(
    provider: HistoricalDataProvider,
    request: HistoricalDataRequest,
) -> tuple[MarketBar, ...]:
    """Validate and collect normalized bars from a provider adapter.

    The ingestion boundary intentionally rejects unsorted or duplicated bars
    instead of silently sorting or deduplicating them. This keeps provider
    normalization decisions visible and prevents ambiguous historical data
    from entering later research or backtest stages.
    """

    source = provider.source.strip()
    if not source:
        raise MarketDataIngestionError("provider source must not be empty")

    collected: list[MarketBar] = []
    previous_timestamp: datetime | None = None
    data_version: str | None = None

    for bar in provider.fetch_historical_bars(request):
        if bar.instrument != request.instrument:
            raise MarketDataIngestionError("bar instrument does not match request")
        if bar.timeframe is not request.timeframe:
            raise MarketDataIngestionError("bar timeframe does not match request")
        if not request.start <= bar.timestamp < request.end:
            raise MarketDataIngestionError("bar timestamp is outside the request interval")
        if bar.metadata.source != source:
            raise MarketDataIngestionError("bar source does not match provider source")
        if bar.metadata.price_adjustment is not request.price_adjustment:
            raise MarketDataIngestionError("bar price adjustment does not match request")
        if previous_timestamp is not None and bar.timestamp <= previous_timestamp:
            raise MarketDataIngestionError("provider bars must be strictly chronological")

        if data_version is None:
            data_version = bar.metadata.data_version
        elif bar.metadata.data_version != data_version:
            raise MarketDataIngestionError("provider bars must use one data version")

        collected.append(bar)
        previous_timestamp = bar.timestamp

    return tuple(collected)


def _validate_utc(value: datetime, field_name: str) -> None:
    """Require an aware UTC datetime for a request field."""

    if value.tzinfo is None or value.utcoffset() != timedelta(0):
        raise ValueError(f"{field_name} must be an aware UTC datetime")
