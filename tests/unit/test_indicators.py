"""Tests for point-in-time indicator contracts."""

from dataclasses import replace
from datetime import timedelta
from decimal import Decimal

import pytest

from quant_core.data import Timeframe
from quant_core.research import (
    IndicatorContext,
    InMemoryResearchDataset,
    SimpleMovingAverage,
)
from tests.unit.test_data_providers import make_bar, make_request


def test_sma_uses_only_bars_available_at_as_of() -> None:
    """A future bar cannot make an insufficient lookback appear complete."""

    request = make_request()
    first = make_bar(request.start)
    second = replace(
        make_bar(request.start + timedelta(minutes=5)),
        close=Decimal("102.00"),
        high=Decimal("103.00"),
    )
    dataset = InMemoryResearchDataset("snapshot", "test-v1", (first, second))
    indicator = SimpleMovingAverage(period=2)

    before_second = indicator.calculate(
        IndicatorContext.from_dataset(
            dataset,
            request.instrument,
            Timeframe.MINUTE_5,
            as_of=request.start + timedelta(minutes=5),
        )
    )
    after_second = indicator.calculate(
        IndicatorContext.from_dataset(
            dataset,
            request.instrument,
            Timeframe.MINUTE_5,
            as_of=request.start + timedelta(minutes=5, seconds=1),
        )
    )

    assert before_second.value is None
    assert after_second.value == Decimal("101.25")
    assert after_second.input_end_timestamp == second.timestamp


def test_indicator_result_records_reproducibility_metadata() -> None:
    """Results identify indicator version, parameters, dataset, and data version."""

    request = make_request()
    dataset = InMemoryResearchDataset(
        "snapshot",
        "test-v1",
        (make_bar(request.start),),
    )
    context = IndicatorContext.from_dataset(
        dataset,
        request.instrument,
        request.timeframe,
        as_of=request.start + timedelta(seconds=1),
    )

    result = SimpleMovingAverage(period=1).calculate(context)

    assert result.name == "simple_moving_average"
    assert result.version == "1.0.0"
    assert result.parameters == (("period", "1"),)
    assert result.dataset_id == "snapshot"
    assert result.data_version == "test-v1"


def test_indicator_context_rejects_unavailable_or_wrong_version_bars() -> None:
    """Indicator inputs cannot bypass point-in-time or version checks."""

    request = make_request()
    future_bar = replace(
        make_bar(request.start),
        available_at=request.start + timedelta(minutes=10),
    )
    with pytest.raises(ValueError, match="not available at context as_of"):
        IndicatorContext(
            instrument=request.instrument,
            timeframe=request.timeframe,
            as_of=request.start + timedelta(minutes=1),
            bars=(future_bar,),
            dataset_id="snapshot",
            data_version="test-v1",
        )

    wrong_version = replace(
        make_bar(request.start),
        metadata=replace(make_bar(request.start).metadata, data_version="other-v2"),
    )
    with pytest.raises(ValueError, match="data_version does not match context"):
        IndicatorContext(
            instrument=request.instrument,
            timeframe=request.timeframe,
            as_of=request.start + timedelta(seconds=1),
            bars=(wrong_version,),
            dataset_id="snapshot",
            data_version="test-v1",
        )


def test_sma_requires_positive_period() -> None:
    """A zero or negative lookback is not a meaningful indicator contract."""

    with pytest.raises(ValueError, match="period must be a positive integer"):
        SimpleMovingAverage(period=0)
