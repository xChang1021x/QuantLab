"""Provider-neutral market data contracts.

These contracts deliberately use standard-library types so ``quant_core`` does
not depend on FastAPI, SQLAlchemy, or a concrete market data provider.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from enum import StrEnum


class Timeframe(StrEnum):
    """Supported bar aggregation periods."""

    MINUTE_1 = "1m"
    MINUTE_5 = "5m"
    MINUTE_15 = "15m"
    MINUTE_30 = "30m"
    HOUR_1 = "1h"
    HOUR_4 = "4h"
    DAY_1 = "1d"
    WEEK_1 = "1w"


class PriceAdjustment(StrEnum):
    """Price transformation represented by a bar's OHLC values."""

    RAW = "raw"
    ADJUSTED = "adjusted"


@dataclass(frozen=True, slots=True)
class Instrument:
    """A tradeable US stock or ETF identified by symbol and exchange."""

    symbol: str
    exchange: str

    def __post_init__(self) -> None:
        """Validate and canonicalize instrument identifiers."""

        symbol = self.symbol.strip().upper()
        exchange = self.exchange.strip().upper()
        if not symbol:
            raise ValueError("symbol must not be empty")
        if not exchange:
            raise ValueError("exchange must not be empty")
        object.__setattr__(self, "symbol", symbol)
        object.__setattr__(self, "exchange", exchange)


@dataclass(frozen=True, slots=True)
class DataSourceMetadata:
    """Provenance and price-state metadata for a market data bar."""

    source: str
    data_version: str
    price_adjustment: PriceAdjustment = PriceAdjustment.RAW

    def __post_init__(self) -> None:
        """Require stable provenance identifiers."""

        source = self.source.strip()
        data_version = self.data_version.strip()
        if not source:
            raise ValueError("source must not be empty")
        if not data_version:
            raise ValueError("data_version must not be empty")
        object.__setattr__(self, "source", source)
        object.__setattr__(self, "data_version", data_version)


@dataclass(frozen=True, slots=True)
class MarketBar:
    """A validated OHLCV bar with explicit data availability semantics.

    ``timestamp`` identifies the end of the bar in UTC. ``available_at`` is
    the earliest UTC instant at which a consumer may use the completed bar.
    Requiring availability to be no earlier than the bar timestamp prevents a
    provider from silently introducing future information into a backtest.
    """

    instrument: Instrument
    timeframe: Timeframe
    timestamp: datetime
    available_at: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: int
    metadata: DataSourceMetadata

    def __post_init__(self) -> None:
        """Validate time, price, and volume invariants."""

        self._validate_utc(self.timestamp, "timestamp")
        self._validate_utc(self.available_at, "available_at")
        if self.available_at < self.timestamp:
            raise ValueError("available_at must be greater than or equal to timestamp")

        prices = (self.open, self.high, self.low, self.close)
        if any(not isinstance(price, Decimal) for price in prices):
            raise TypeError("OHLC values must use Decimal")
        if any(price <= Decimal("0") for price in prices):
            raise ValueError("OHLC values must be positive")
        if self.high < max(self.open, self.close, self.low):
            raise ValueError("high must be at least open, low, and close")
        if self.low > min(self.open, self.close, self.high):
            raise ValueError("low must be at most open, high, and close")

        if isinstance(self.volume, bool) or not isinstance(self.volume, int):
            raise TypeError("volume must be an integer")
        if self.volume < 0:
            raise ValueError("volume must not be negative")

    @staticmethod
    def _validate_utc(value: datetime, field_name: str) -> None:
        """Require an aware UTC datetime for a contract field."""

        if value.tzinfo is None or value.utcoffset() != timedelta(0):
            raise ValueError(f"{field_name} must be an aware UTC datetime")
