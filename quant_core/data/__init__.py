"""Market data domain types and provider adapters."""

from quant_core.data.contracts import (
    DataSourceMetadata,
    Instrument,
    MarketBar,
    PriceAdjustment,
    Timeframe,
)
from quant_core.data.provenance import (
    MarketDataProvenance,
    MarketDataProvenanceStore,
    build_provenance,
)
from quant_core.data.providers import (
    HistoricalDataProvider,
    HistoricalDataRequest,
    MarketDataIngestionError,
    ingest_historical_bars,
)
from quant_core.data.quality import (
    DataQualityIssue,
    DataQualityReport,
    QualityIssueCode,
    QualitySeverity,
    validate_market_bars,
)

__all__ = [
    "DataSourceMetadata",
    "HistoricalDataProvider",
    "HistoricalDataRequest",
    "Instrument",
    "MarketDataProvenance",
    "MarketDataProvenanceStore",
    "MarketDataIngestionError",
    "MarketBar",
    "PriceAdjustment",
    "Timeframe",
    "DataQualityIssue",
    "DataQualityReport",
    "QualityIssueCode",
    "QualitySeverity",
    "build_provenance",
    "ingest_historical_bars",
    "validate_market_bars",
]
