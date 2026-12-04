"""Market data domain types and provider adapters."""

from quant_core.data.contracts import (
    DataSourceMetadata,
    Instrument,
    MarketBar,
    PriceAdjustment,
    Timeframe,
)
from quant_core.data.providers import (
    HistoricalDataProvider,
    HistoricalDataRequest,
    MarketDataIngestionError,
    ingest_historical_bars,
)

__all__ = [
    "DataSourceMetadata",
    "HistoricalDataProvider",
    "HistoricalDataRequest",
    "Instrument",
    "MarketDataIngestionError",
    "MarketBar",
    "PriceAdjustment",
    "Timeframe",
    "ingest_historical_bars",
]
