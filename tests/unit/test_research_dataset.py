"""Tests for point-in-time research dataset snapshots."""

from dataclasses import replace
from datetime import timedelta

import pytest

from quant_core.data import Timeframe
from quant_core.research import InMemoryResearchDataset
from tests.unit.test_data_providers import make_bar, make_request


def test_dataset_exposes_only_bars_available_at_as_of() -> None:
    """A research query cannot see a bar before its availability time."""

    request = make_request()
    first = make_bar(request.start)
    second = make_bar(request.start + timedelta(minutes=5))
    dataset = InMemoryResearchDataset(
        dataset_id="research-snapshot-1",
        data_version="test-v1",
        bars=(first, second),
    )

    before_second = dataset.get_bars(
        request.instrument,
        Timeframe.MINUTE_5,
        as_of=request.start + timedelta(minutes=5),
    )
    after_second = dataset.get_bars(
        request.instrument,
        Timeframe.MINUTE_5,
        as_of=request.start + timedelta(minutes=5, seconds=1),
    )

    assert before_second == (first,)
    assert after_second == (first, second)


def test_dataset_applies_half_open_timestamp_window() -> None:
    """Dataset windows include start and exclude end."""

    request = make_request()
    first = make_bar(request.start)
    second = make_bar(request.start + timedelta(minutes=5))
    dataset = InMemoryResearchDataset("snapshot", "test-v1", (first, second))

    result = dataset.get_bars(
        request.instrument,
        request.timeframe,
        as_of=request.end,
        start=request.start,
        end=second.timestamp,
    )

    assert result == (first,)


def test_dataset_rejects_mixed_versions_and_unordered_series() -> None:
    """A snapshot must be reproducible and chronologically stable."""

    request = make_request()
    with pytest.raises(ValueError, match="data_version"):
        InMemoryResearchDataset(
            "snapshot",
            "test-v1",
            (make_bar(request.start, data_version="other-v2"),),
        )

    first = replace(
        make_bar(request.start),
        available_at=request.start + timedelta(minutes=10),
    )
    second = make_bar(request.start + timedelta(minutes=5))
    with pytest.raises(ValueError, match="availability times"):
        InMemoryResearchDataset("snapshot", "test-v1", (first, second))


def test_dataset_rejects_invalid_query_clock() -> None:
    """Point-in-time queries require UTC and a valid time range."""

    request = make_request()
    dataset = InMemoryResearchDataset(
        "snapshot",
        "test-v1",
        (make_bar(request.start),),
    )

    with pytest.raises(ValueError, match="as_of must be an aware UTC datetime"):
        dataset.get_bars(
            request.instrument,
            request.timeframe,
            as_of=request.start.replace(tzinfo=None),
        )

    with pytest.raises(ValueError, match="start must be earlier than end"):
        dataset.get_bars(
            request.instrument,
            request.timeframe,
            as_of=request.end,
            start=request.end,
            end=request.start,
        )
