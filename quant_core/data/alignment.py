"""Availability-time utilities for multi-timeframe market data."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

from quant_core.data.contracts import Instrument, MarketBar


class AlignmentError(ValueError):
    """Raised when bars cannot be aligned without making hidden repairs."""


@dataclass(frozen=True, slots=True)
class AvailabilityAlignedBar:
    """An anchor bar and the latest reference bar known at its availability."""

    anchor: MarketBar
    reference: MarketBar | None


def latest_available_bar(
    bars: Sequence[MarketBar],
    *,
    as_of: datetime,
) -> MarketBar | None:
    """Return the latest bar with ``available_at <= as_of``.

    The input must be chronologically ordered and have non-decreasing
    availability times. A future or unavailable bar is never returned.
    """

    _validate_utc(as_of, "as_of")
    _validate_sequence(bars, "bars")

    latest: MarketBar | None = None
    for bar in bars:
        if bar.available_at <= as_of:
            latest = bar
        else:
            break
    return latest


def align_by_availability(
    anchor_bars: Sequence[MarketBar],
    reference_bars: Sequence[MarketBar],
) -> tuple[AvailabilityAlignedBar, ...]:
    """Align reference bars to anchors using availability time.

    For each anchor, the result contains the most recent reference bar whose
    ``available_at`` is no later than the anchor's ``available_at``. The
    function requires both sequences to be ordered and to represent the same
    instrument. Missing reference data is represented by ``None`` rather than
    being forward-filled from unavailable data.
    """

    _validate_sequence(anchor_bars, "anchor_bars")
    _validate_sequence(reference_bars, "reference_bars")

    if not anchor_bars:
        return ()

    anchor_instrument = anchor_bars[0].instrument
    _validate_instrument(anchor_bars, anchor_instrument, "anchor_bars")
    _validate_instrument(reference_bars, anchor_instrument, "reference_bars")

    aligned: list[AvailabilityAlignedBar] = []
    reference_index = 0
    latest_reference: MarketBar | None = None

    for anchor in anchor_bars:
        while (
            reference_index < len(reference_bars)
            and reference_bars[reference_index].available_at <= anchor.available_at
        ):
            latest_reference = reference_bars[reference_index]
            reference_index += 1
        aligned.append(
            AvailabilityAlignedBar(anchor=anchor, reference=latest_reference)
        )

    return tuple(aligned)


def _validate_sequence(bars: Sequence[MarketBar], name: str) -> None:
    """Require timestamp order and non-decreasing availability order."""

    previous_timestamp: datetime | None = None
    previous_available_at: datetime | None = None
    for index, bar in enumerate(bars):
        if previous_timestamp is not None and bar.timestamp <= previous_timestamp:
            raise AlignmentError(f"{name}[{index}] timestamps must be strictly increasing")
        if previous_available_at is not None and bar.available_at < previous_available_at:
            raise AlignmentError(
                f"{name}[{index}] availability times must be non-decreasing"
            )
        previous_timestamp = bar.timestamp
        previous_available_at = bar.available_at


def _validate_instrument(
    bars: Sequence[MarketBar],
    expected: Instrument,
    name: str,
) -> None:
    """Require every bar in a sequence to represent one instrument."""

    for index, bar in enumerate(bars):
        if bar.instrument != expected:
            raise AlignmentError(f"{name}[{index}] instrument does not match anchor")


def _validate_utc(value: datetime, field_name: str) -> None:
    """Require an aware UTC datetime for an alignment query."""

    if value.tzinfo is None or value.utcoffset() != timedelta(0):
        raise ValueError(f"{field_name} must be an aware UTC datetime")
