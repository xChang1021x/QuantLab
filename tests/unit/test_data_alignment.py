"""Tests for multi-timeframe availability-time alignment."""

from dataclasses import replace
from datetime import timedelta, timezone

import pytest

from quant_core.data import (
    AlignmentError,
    Timeframe,
    align_by_availability,
    latest_available_bar,
)
from tests.unit.test_data_providers import make_bar, make_request


def test_latest_available_bar_never_returns_unavailable_data() -> None:
    """The utility returns the newest bar known at the as-of instant."""

    request = make_request()
    bars = (
        make_bar(request.start),
        make_bar(request.start + timedelta(minutes=5)),
    )

    assert latest_available_bar(bars, as_of=request.start) is None
    assert latest_available_bar(
        bars,
        as_of=request.start + timedelta(seconds=1),
    ) == bars[0]
    assert latest_available_bar(
        bars,
        as_of=request.start + timedelta(minutes=5, seconds=1),
    ) == bars[1]


def test_alignment_uses_reference_availability_not_reference_timestamp() -> None:
    """A later-timestamp reference bar is usable only after it is available."""

    request = make_request()
    anchor_before_reference = make_bar(request.start)
    reference = replace(
        make_bar(request.start + timedelta(minutes=5)),
        timeframe=Timeframe.HOUR_1,
        available_at=request.start + timedelta(minutes=5, seconds=30),
    )
    anchor_after_reference = make_bar(request.start + timedelta(minutes=10))

    aligned = align_by_availability(
        (anchor_before_reference, anchor_after_reference),
        (reference,),
    )

    assert aligned[0].reference is None
    assert aligned[1].reference == reference


def test_alignment_includes_reference_available_at_same_instant() -> None:
    """Availability equality is sufficient for a reference bar to be used."""

    request = make_request()
    anchor = make_bar(request.start + timedelta(minutes=5))
    reference = replace(
        make_bar(request.start),
        timeframe=Timeframe.HOUR_1,
        available_at=anchor.available_at,
    )

    aligned = align_by_availability((anchor,), (reference,))

    assert aligned[0].reference == reference


def test_alignment_rejects_out_of_order_or_mixed_instrument_sequences() -> None:
    """The utility does not silently sort or combine different instruments."""

    request = make_request()
    first = make_bar(request.start)
    second = make_bar(request.start + timedelta(minutes=5))

    with pytest.raises(AlignmentError, match="timestamps must be strictly increasing"):
        align_by_availability((second, first), (first,))

    other_instrument = replace(first, instrument=replace(first.instrument, symbol="QQQ"))
    with pytest.raises(AlignmentError, match="instrument does not match"):
        align_by_availability((first,), (other_instrument,))


def test_alignment_rejects_availability_time_regression() -> None:
    """Availability ordering must be explicit for deterministic two-pointer alignment."""

    request = make_request()
    first = replace(
        make_bar(request.start),
        available_at=request.start + timedelta(minutes=10),
    )
    second = make_bar(request.start + timedelta(minutes=5))

    with pytest.raises(AlignmentError, match="availability times must be non-decreasing"):
        align_by_availability((first, second), (first,))


def test_latest_available_bar_requires_utc_as_of() -> None:
    """An alignment query cannot use an ambiguous local or naive clock."""

    request = make_request()

    with pytest.raises(ValueError, match="as_of must be an aware UTC datetime"):
        latest_available_bar((), as_of=request.start.replace(tzinfo=None))

    with pytest.raises(ValueError, match="as_of must be an aware UTC datetime"):
        latest_available_bar(
            (),
            as_of=request.start.replace(tzinfo=timezone(timedelta(hours=-5))),
        )
