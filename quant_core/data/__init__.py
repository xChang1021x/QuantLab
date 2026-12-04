"""Market data domain types and provider adapters."""

from quant_core.data.alignment import (
    AlignmentError,
    AvailabilityAlignedBar,
    align_by_availability,
    latest_available_bar,
)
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
    "AlignmentError",
    "AvailabilityAlignedBar",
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
    "align_by_availability",
    "ingest_historical_bars",
    "latest_available_bar",
    "validate_market_bars",
]
