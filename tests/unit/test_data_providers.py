"""Tests for historical data provider and ingestion boundaries."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from quant_core.data import (
    DataSourceMetadata,
    HistoricalDataRequest,
    Instrument,
    MarketBar,
    MarketDataIngestionError,
    PriceAdjustment,
    Timeframe,
    ingest_historical_bars,
)

UTC_START = datetime(2026, 1, 2, 14, 30, tzinfo=UTC)
INSTRUMENT = Instrument(symbol="SPY", exchange="ARCA")


def make_bar(
    timestamp: datetime,
    *,
    source: str = "test-provider",
    data_version: str = "test-v1",
    price_adjustment: PriceAdjustment = PriceAdjustment.RAW,
) -> MarketBar:
    """Build a valid normalized bar for adapter tests."""

    return MarketBar(
        instrument=INSTRUMENT,
        timeframe=Timeframe.MINUTE_5,
        timestamp=timestamp,
        available_at=timestamp + timedelta(seconds=1),
        open=Decimal("100.00"),
        high=Decimal("101.00"),
        low=Decimal("99.50"),
        close=Decimal("100.50"),
        volume=1000,
        metadata=DataSourceMetadata(
            source=source,
            data_version=data_version,
            price_adjustment=price_adjustment,
        ),
    )


@dataclass(frozen=True, slots=True)
class FakeProvider:
    """Small provider double representing a normalized adapter."""

    bars: tuple[MarketBar, ...]
    source: str = "test-provider"

    def fetch_historical_bars(
        self,
        request: HistoricalDataRequest,
    ) -> tuple[MarketBar, ...]:
        """Return pre-normalized bars without vendor-specific types."""

        return self.bars


def make_request(**overrides: object) -> HistoricalDataRequest:
    """Build a valid half-open historical request."""

    values: dict[str, object] = {
        "instrument": INSTRUMENT,
        "timeframe": Timeframe.MINUTE_5,
        "start": UTC_START,
        "end": UTC_START + timedelta(minutes=20),
        "price_adjustment": PriceAdjustment.RAW,
    }
    values.update(overrides)
    return HistoricalDataRequest(**values)  # type: ignore[arg-type]


def test_ingestion_accepts_normalized_chronological_bars() -> None:
    """Valid bars pass through unchanged and retain provenance."""

    bars = (make_bar(UTC_START), make_bar(UTC_START + timedelta(minutes=5)))

    result = ingest_historical_bars(FakeProvider(bars), make_request())

    assert result == bars
    assert result[0].metadata.source == "test-provider"
    assert result[0].metadata.data_version == "test-v1"


def test_request_requires_utc_half_open_interval() -> None:
    """Requests reject non-UTC times and empty or reversed intervals."""

    with pytest.raises(ValueError, match="start must be an aware UTC datetime"):
        make_request(start=datetime(2026, 1, 2, 14, 30))

    with pytest.raises(ValueError, match="start must be earlier than end"):
        make_request(end=UTC_START)


@pytest.mark.parametrize(
    ("bars", "message"),
    [
        (
            (make_bar(UTC_START + timedelta(minutes=5)), make_bar(UTC_START)),
            "strictly chronological",
        ),
        (
            (make_bar(UTC_START), make_bar(UTC_START)),
            "strictly chronological",
        ),
        (
            (make_bar(UTC_START - timedelta(minutes=5)),),
            "outside the request interval",
        ),
        (
            (make_bar(UTC_START, source="other-provider"),),
            "source does not match",
        ),
        (
            (
                make_bar(UTC_START, data_version="test-v1"),
                make_bar(
                    UTC_START + timedelta(minutes=5),
                    data_version="test-v2",
                ),
            ),
            "one data version",
        ),
    ],
)
def test_ingestion_rejects_provider_contract_violations(
    bars: tuple[MarketBar, ...],
    message: str,
) -> None:
    """Invalid provider output cannot enter the normalized boundary."""

    with pytest.raises(MarketDataIngestionError, match=message):
        ingest_historical_bars(FakeProvider(bars), make_request())


def test_ingestion_rejects_price_adjustment_mismatch() -> None:
    """Raw and adjusted data cannot be mixed implicitly."""

    bars = (make_bar(UTC_START, price_adjustment=PriceAdjustment.ADJUSTED),)

    with pytest.raises(MarketDataIngestionError, match="price adjustment"):
        ingest_historical_bars(FakeProvider(bars), make_request())


def test_ingestion_allows_empty_provider_result() -> None:
    """An empty provider result is valid and remains distinguishable."""

    assert ingest_historical_bars(FakeProvider(()), make_request()) == ()
