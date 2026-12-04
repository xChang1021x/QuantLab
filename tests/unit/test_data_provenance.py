"""Tests for the market data provenance persistence boundary."""

from datetime import UTC, datetime

import pytest

from quant_core.data import (
    MarketDataProvenance,
    MarketDataProvenanceStore,
    build_provenance,
)
from tests.unit.test_data_providers import make_request


class InMemoryProvenanceStore:
    """Test double for a future database-backed provenance store."""

    def __init__(self) -> None:
        self.records: list[MarketDataProvenance] = []

    def save(self, provenance: MarketDataProvenance) -> None:
        self.records.append(provenance)


def test_build_provenance_creates_persistable_record() -> None:
    """Provenance preserves request identity and ingestion metadata."""

    request = make_request()
    record = build_provenance(
        request,
        source="test-provider",
        data_version="test-v1",
        ingested_at=datetime(2026, 1, 2, 15, 0, tzinfo=UTC),
        bar_count=2,
    )
    store: MarketDataProvenanceStore = InMemoryProvenanceStore()

    store.save(record)

    assert record.instrument == request.instrument
    assert record.timeframe is request.timeframe
    assert record.requested_start == request.start
    assert record.requested_end == request.end
    assert record.bar_count == 2
    assert isinstance(store, InMemoryProvenanceStore)
    assert store.records == [record]  # type: ignore[attr-defined]


def test_provenance_rejects_invalid_ingestion_metadata() -> None:
    """Persistence records cannot contain empty IDs or non-UTC timestamps."""

    request = make_request()

    with pytest.raises(ValueError, match="source must not be empty"):
        build_provenance(
            request,
            source=" ",
            data_version="test-v1",
            ingested_at=datetime(2026, 1, 2, 15, 0, tzinfo=UTC),
            bar_count=1,
        )

    with pytest.raises(ValueError, match="ingested_at must be an aware UTC datetime"):
        build_provenance(
            request,
            source="test-provider",
            data_version="test-v1",
            ingested_at=datetime(2026, 1, 2, 15, 0),
            bar_count=1,
        )
