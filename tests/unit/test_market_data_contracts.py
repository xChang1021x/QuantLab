"""Tests for provider-neutral market data contracts."""

from datetime import UTC, datetime, timedelta, timezone
from decimal import Decimal

import pytest

from quant_core.data import (
    DataSourceMetadata,
    Instrument,
    MarketBar,
    PriceAdjustment,
    Timeframe,
)


def make_bar(**overrides: object) -> MarketBar:
    """Build a valid test bar with explicit UTC timestamps."""

    values: dict[str, object] = {
        "instrument": Instrument(symbol="spy", exchange="arca"),
        "timeframe": Timeframe.MINUTE_5,
        "timestamp": datetime(2026, 1, 2, 14, 35, tzinfo=UTC),
        "available_at": datetime(2026, 1, 2, 14, 35, 1, tzinfo=UTC),
        "open": Decimal("100.00"),
        "high": Decimal("101.00"),
        "low": Decimal("99.50"),
        "close": Decimal("100.50"),
        "volume": 1000,
        "metadata": DataSourceMetadata(
            source="test-provider",
            data_version="test-v1",
            price_adjustment=PriceAdjustment.RAW,
        ),
    }
    values.update(overrides)
    return MarketBar(**values)  # type: ignore[arg-type]


def test_market_bar_canonicalizes_identifiers_and_preserves_metadata() -> None:
    """A valid bar has canonical identifiers and explicit provenance."""

    bar = make_bar()

    assert bar.instrument == Instrument(symbol="SPY", exchange="ARCA")
    assert bar.timeframe is Timeframe.MINUTE_5
    assert bar.metadata.source == "test-provider"
    assert bar.metadata.data_version == "test-v1"
    assert bar.metadata.price_adjustment is PriceAdjustment.RAW


def test_market_bar_rejects_non_utc_timestamps() -> None:
    """Naive and non-UTC timestamps cannot enter the core contract."""

    with pytest.raises(ValueError, match="timestamp must be an aware UTC datetime"):
        make_bar(timestamp=datetime(2026, 1, 2, 14, 35))

    with pytest.raises(ValueError, match="available_at must be an aware UTC datetime"):
        make_bar(available_at=datetime(2026, 1, 2, 14, 35, tzinfo=timezone(timedelta(hours=-5))))


def test_market_bar_rejects_future_data_availability() -> None:
    """A bar cannot become available before its timestamp."""

    with pytest.raises(ValueError, match="available_at must be greater than or equal"):
        make_bar(available_at=datetime(2026, 1, 2, 14, 34, 59, tzinfo=UTC))


def test_market_bar_rejects_invalid_ohlcv() -> None:
    """Invalid prices and volume are rejected before provider data spreads."""

    with pytest.raises(ValueError, match="high must be at least"):
        make_bar(high=Decimal("100.25"))

    with pytest.raises(ValueError, match="OHLC values must be positive"):
        make_bar(low=Decimal("0"))

    with pytest.raises(ValueError, match="volume must not be negative"):
        make_bar(volume=-1)


def test_instrument_and_metadata_reject_empty_values() -> None:
    """Provider identity fields are required for reproducible data."""

    with pytest.raises(ValueError, match="symbol must not be empty"):
        Instrument(symbol=" ", exchange="NYSE")

    with pytest.raises(ValueError, match="source must not be empty"):
        DataSourceMetadata(source=" ", data_version="v1")
