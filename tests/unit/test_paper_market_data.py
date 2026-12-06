"""Deterministic P5-02 market-event, provider, quality, and session tests."""

from __future__ import annotations

import asyncio
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest

from quant_core.backtesting.calendar import NEW_YORK, ExchangeSession
from quant_core.data.contracts import Instrument
from quant_core.paper import (
    ConnectionState,
    ContractViolation,
    DeterministicPaperClock,
    ExplicitExchangeCalendar,
    FakeMarketDataProvider,
    MarketDataConnectionState,
    MarketDataProvider,
    MarketDataQualityGate,
    MarketEvent,
    MarketEventType,
    MarketQualityCode,
    MarketQualityStatus,
    PaperQuote,
    PaperTrade,
    SessionEventStatus,
    assess_session,
)
from quant_core.paper.errors import InvalidStateError, ValidationError

UTC_NOW = datetime(2026, 1, 2, 14, 30, tzinfo=UTC)
AAPL = Instrument(symbol="AAPL", exchange="NASDAQ")
MSFT = Instrument(symbol="MSFT", exchange="NASDAQ")


def _event(
    *,
    event_id: str,
    instrument: Instrument = AAPL,
    event_type: MarketEventType = MarketEventType.QUOTE,
    sequence: int = 1,
    event_time: datetime = UTC_NOW,
    received_at: datetime | None = None,
    available_at: datetime | None = None,
    payload_identity: str | None = None,
    data_quality_status: str = "VALID",
    trading_status: str = "ACTIVE",
) -> MarketEvent:
    received = received_at or event_time + timedelta(milliseconds=100)
    available = available_at or received
    return MarketEvent(
        event_id=event_id,
        instrument=instrument,
        event_type=event_type,
        event_time=event_time,
        received_at=received,
        available_at=available,
        source="fake-provider",
        source_sequence=sequence,
        schema_version="1",
        payload_identity=payload_identity or f"payload-{event_id}",
        data_quality_status=data_quality_status,
        trading_status=trading_status,
    )


def _quote(
    *,
    event_id: str,
    sequence: int = 1,
    instrument: Instrument = AAPL,
    bid: str = "100",
    ask: str = "100.10",
    bid_size: str = "10",
    ask_size: str = "10",
    **event_kwargs: object,
) -> PaperQuote:
    return PaperQuote(
        quote_id=f"quote-{event_id}",
        event=_event(
            event_id=event_id,
            instrument=instrument,
            sequence=sequence,
            **event_kwargs,
        ),
        bid_price=Decimal(bid),
        ask_price=Decimal(ask),
        bid_size=Decimal(bid_size),
        ask_size=Decimal(ask_size),
    )


def _trade(*, event_id: str, sequence: int = 1) -> PaperTrade:
    return PaperTrade(
        event=_event(event_id=event_id, event_type=MarketEventType.TRADE, sequence=sequence),
        trade_price=Decimal("100.05"),
        trade_size=Decimal("5"),
    )


def _calendar() -> ExplicitExchangeCalendar:
    return ExplicitExchangeCalendar(
        (
            ExchangeSession(
                session_id="2024-01-02",
                trading_day=date(2024, 1, 2),
                open_at=datetime(2024, 1, 2, 9, 30, tzinfo=NEW_YORK),
                close_at=datetime(2024, 1, 2, 16, 0, tzinfo=NEW_YORK),
            ),
            ExchangeSession(
                session_id="2024-01-03-early",
                trading_day=date(2024, 1, 3),
                open_at=datetime(2024, 1, 3, 9, 30, tzinfo=NEW_YORK),
                close_at=datetime(2024, 1, 3, 13, 0, tzinfo=NEW_YORK),
                early_close=True,
            ),
            ExchangeSession(
                session_id="2024-03-08",
                trading_day=date(2024, 3, 8),
                open_at=datetime(2024, 3, 8, 9, 30, tzinfo=NEW_YORK),
                close_at=datetime(2024, 3, 8, 16, 0, tzinfo=NEW_YORK),
            ),
            ExchangeSession(
                session_id="2024-03-11",
                trading_day=date(2024, 3, 11),
                open_at=datetime(2024, 3, 11, 9, 30, tzinfo=NEW_YORK),
                close_at=datetime(2024, 3, 11, 16, 0, tzinfo=NEW_YORK),
            ),
        )
    )


def _codes(assessment: object) -> set[str]:
    return {diagnostic.code for diagnostic in assessment.diagnostics}  # type: ignore[attr-defined]


def test_fake_provider_connect_subscribe_multi_instrument_and_manual_advance() -> None:
    provider = FakeMarketDataProvider(
        (_quote(event_id="aapl-1").event, _quote(event_id="msft-1", instrument=MSFT).event)
    )
    assert isinstance(provider, MarketDataProvider)
    with pytest.raises(InvalidStateError):
        provider.advance()

    async def setup() -> None:
        await provider.connect()
        await provider.subscribe((AAPL, MSFT, AAPL))

    asyncio.run(setup())
    assert provider.connection_state is ConnectionState.CONNECTED
    assert provider.subscriptions == frozenset((AAPL, MSFT))
    first = provider.advance()
    second = provider.advance()
    assert first is not None and first.instrument == AAPL
    assert second is not None and second.instrument == MSFT
    assert provider.advance() is None


def test_fake_provider_unsubscribe_disconnect_and_reconnect_preserve_cursor() -> None:
    event = _quote(event_id="aapl-1").event
    provider = FakeMarketDataProvider((event,))

    async def scenario() -> None:
        await provider.connect()
        await provider.subscribe((AAPL,))
        await provider.unsubscribe((AAPL,))
        assert provider.advance() is None
        await provider.subscribe((AAPL,))
        await provider.disconnect()
        with pytest.raises(InvalidStateError):
            provider.advance()
        await provider.connect()

    asyncio.run(scenario())
    assert provider.cursor == 1
    assert provider.advance() is None


def test_quote_and_trade_are_standardized_without_last_trade_execution() -> None:
    quote = _quote(event_id="quote-1")
    trade = _trade(event_id="trade-1", sequence=2)
    assert quote.event.event_type is MarketEventType.QUOTE
    assert trade.event.event_type is MarketEventType.TRADE

    gate = MarketDataQualityGate()
    quote_result = gate.process(quote, processing_time=UTC_NOW + timedelta(seconds=1))
    trade_result = gate.process(trade, processing_time=UTC_NOW + timedelta(seconds=1))
    assert quote_result.execution_eligible is True
    assert trade_result.context_eligible is True
    assert trade_result.execution_eligible is False
    assert MarketQualityCode.TRADE_CONTEXT_ONLY.value in _codes(trade_result)


def test_event_id_duplicate_is_idempotent_and_payload_conflict_is_rejected() -> None:
    gate = MarketDataQualityGate()
    original = _quote(event_id="same", bid="100")
    duplicate = _quote(event_id="same", bid="100")
    conflict = _quote(event_id="same", bid="101", payload_identity="different")

    first = gate.process(original, processing_time=UTC_NOW + timedelta(seconds=1))
    repeated = gate.process(duplicate, processing_time=UTC_NOW + timedelta(seconds=1))
    conflicted = gate.process(conflict, processing_time=UTC_NOW + timedelta(seconds=1))
    assert first.status is MarketQualityStatus.ACCEPTED
    assert repeated.status is MarketQualityStatus.DUPLICATE
    assert MarketQualityCode.DUPLICATE_IDEMPOTENT.value in _codes(repeated)
    assert conflicted.status is MarketQualityStatus.REJECTED
    assert MarketQualityCode.IDENTITY_CONFLICT.value in _codes(conflicted)
    assert gate.latest_context_quote(AAPL) == original


@pytest.mark.parametrize(
    ("quote_kwargs", "expected_code"),
    [
        ({}, None),
        ({"bid": "101", "ask": "100"}, MarketQualityCode.CROSSED_MARKET.value),
        ({"bid": "0"}, MarketQualityCode.MISSING_BID.value),
        ({"data_quality_status": "STALE"}, MarketQualityCode.INVALID_QUALITY.value),
    ],
)
def test_duplicate_preserves_first_quality_result(
    quote_kwargs: dict[str, str],
    expected_code: str | None,
) -> None:
    gate = MarketDataQualityGate()
    original = _quote(event_id=f"duplicate-{expected_code}", **quote_kwargs)
    first = gate.process(original, processing_time=UTC_NOW + timedelta(seconds=1))
    repeated = gate.process(original, processing_time=UTC_NOW + timedelta(seconds=2))

    assert repeated.status is MarketQualityStatus.DUPLICATE
    assert repeated.event_valid is first.event_valid
    assert repeated.context_eligible is first.context_eligible
    assert repeated.execution_eligible is first.execution_eligible
    if expected_code is not None:
        assert expected_code in _codes(repeated)
    assert gate.latest_context_quote(AAPL) == (
        original if first.context_eligible else None
    )


def test_duplicate_gap_event_does_not_clear_gap_or_change_quote() -> None:
    gate = MarketDataQualityGate()
    gate.process(
        _quote(event_id="baseline", sequence=100),
        processing_time=UTC_NOW + timedelta(seconds=1),
    )
    gap = _quote(event_id="gap", sequence=102, bid="102", ask="102.10")
    first = gate.process(gap, processing_time=UTC_NOW + timedelta(seconds=1))
    repeated = gate.process(gap, processing_time=UTC_NOW + timedelta(seconds=2))

    assert first.context_eligible is False
    assert repeated.status is MarketQualityStatus.DUPLICATE
    assert repeated.context_eligible is False
    assert repeated.execution_eligible is False
    assert gate.gap_is_active("fake-provider", AAPL)
    assert gate.latest_context_quote(AAPL) == _quote(
        event_id="baseline", sequence=100
    )


def test_sequence_gap_blocks_qualification_until_explicit_recovery() -> None:
    gate = MarketDataQualityGate()
    first = gate.process(
        _quote(event_id="one", sequence=1),
        processing_time=UTC_NOW + timedelta(seconds=1),
    )
    gap = gate.process(
        _quote(event_id="three", sequence=3),
        processing_time=UTC_NOW + timedelta(seconds=1),
    )
    assert first.context_eligible is True
    assert gap.status is MarketQualityStatus.BLOCKED
    assert gap.execution_eligible is False
    assert MarketQualityCode.SEQUENCE_GAP.value in _codes(gap)
    assert gate.gap_is_active("fake-provider", AAPL)
    assert gate.latest_context_quote(AAPL) == _quote(event_id="one", sequence=1)

    watermark = gate.recover_gap("fake-provider", AAPL, 3, UTC_NOW + timedelta(seconds=1))
    assert watermark.source_sequence == 3
    assert gate.gap_is_active("fake-provider", AAPL) is False
    after_recovery = gate.process(
        _quote(event_id="four", sequence=4),
        processing_time=UTC_NOW + timedelta(seconds=1),
    )
    assert after_recovery.context_eligible is True
    assert gate.latest_context_quote(AAPL) == _quote(event_id="four", sequence=4)


def test_out_of_order_event_never_replaces_newer_context_quote() -> None:
    gate = MarketDataQualityGate()
    newer = _quote(event_id="newer", sequence=2, bid="102", ask="102.10")
    older = _quote(event_id="older", sequence=1, bid="101")
    gate.process(
        _quote(event_id="first", sequence=1),
        processing_time=UTC_NOW + timedelta(seconds=1),
    )
    accepted = gate.process(newer, processing_time=UTC_NOW + timedelta(seconds=1))
    rejected = gate.process(older, processing_time=UTC_NOW + timedelta(seconds=1))
    assert accepted.context_eligible is True
    assert rejected.status is MarketQualityStatus.REJECTED
    assert MarketQualityCode.OUT_OF_ORDER.value in _codes(rejected)
    assert gate.latest_context_quote(AAPL) == newer


def test_stale_and_future_events_are_not_exposed_to_context() -> None:
    gate = MarketDataQualityGate()
    processing = UTC_NOW + timedelta(seconds=4)
    stale = gate.process(_quote(event_id="stale"), processing_time=processing)
    future = gate.process(
        _quote(event_id="future", available_at=processing + timedelta(seconds=1)),
        processing_time=processing,
    )
    assert stale.event_valid is False and stale.context_eligible is False
    assert MarketQualityCode.STALE_EVENT.value in _codes(stale)
    assert future.event_valid is False and future.context_eligible is False
    assert MarketQualityCode.FUTURE_EVENT.value in _codes(future)


def test_missing_crossed_and_nonfinite_or_invalid_values_fail_closed() -> None:
    gate = MarketDataQualityGate()
    missing = gate.process(
        _quote(event_id="missing", bid="0"),
        processing_time=UTC_NOW + timedelta(seconds=1),
    )
    crossed = gate.process(
        _quote(event_id="crossed", sequence=2, bid="101", ask="100"),
        processing_time=UTC_NOW + timedelta(seconds=1),
    )
    assert missing.event_valid is False
    assert MarketQualityCode.MISSING_BID.value in _codes(missing)
    assert crossed.event_valid is False
    assert MarketQualityCode.CROSSED_MARKET.value in _codes(crossed)

    with pytest.raises(ValidationError):
        _quote(event_id="nonfinite", bid="NaN")
    with pytest.raises(ValidationError):
        _quote(event_id="invalid-size", bid_size="-1")
    with pytest.raises(ValidationError):
        PaperTrade(
            event=_event(event_id="negative-trade", event_type=MarketEventType.TRADE),
            trade_price=Decimal("100"),
            trade_size=Decimal("-1"),
        )


def test_provider_disconnect_and_quality_gate_pause_are_fail_closed() -> None:
    gate = MarketDataQualityGate()
    assert gate.connection_state is MarketDataConnectionState.ACTIVE
    gate.set_connection_state(ConnectionState.DISCONNECTED)
    blocked = gate.process(
        _quote(event_id="blocked"),
        processing_time=UTC_NOW + timedelta(seconds=1),
    )
    assert blocked.status is MarketQualityStatus.BLOCKED
    assert MarketQualityCode.PROVIDER_DISCONNECTED.value in _codes(blocked)
    gate.set_connection_state(ConnectionState.CONNECTED)
    assert gate.connection_state is MarketDataConnectionState.RECOVERY_REQUIRED
    not_recovered = gate.process(
        _quote(event_id="not-recovered"),
        processing_time=UTC_NOW + timedelta(seconds=1),
    )
    assert not_recovered.execution_eligible is False
    gate.begin_recovery("fake-provider", AAPL)
    assert gate.connection_state_for("fake-provider", AAPL) is (
        MarketDataConnectionState.RECOVERING
    )
    gate.recover_gap("fake-provider", AAPL, 1, UTC_NOW + timedelta(seconds=1))
    assert gate.connection_state_for("fake-provider", AAPL) is (
        MarketDataConnectionState.ACTIVE
    )
    recovered = gate.process(
        _quote(event_id="recovered", sequence=2),
        processing_time=UTC_NOW + timedelta(seconds=1),
    )
    assert recovered.execution_eligible is True


def test_reconnect_requires_recovery_and_recovery_is_stream_local() -> None:
    gate = MarketDataQualityGate()
    gate.set_connection_state(
        ConnectionState.DISCONNECTED,
        source="fake-provider",
        instrument=AAPL,
    )
    gate.set_connection_state(
        ConnectionState.DISCONNECTED,
        source="other-provider",
        instrument=MSFT,
    )
    gate.set_connection_state(
        ConnectionState.CONNECTED,
        source="fake-provider",
        instrument=AAPL,
    )
    assert gate.connection_state_for("fake-provider", AAPL) is (
        MarketDataConnectionState.RECOVERY_REQUIRED
    )
    assert gate.connection_state_for("other-provider", MSFT) is (
        MarketDataConnectionState.DISCONNECTED
    )
    gate.begin_recovery("fake-provider", AAPL)
    gate.recover_gap("fake-provider", AAPL, 10, UTC_NOW + timedelta(seconds=1))
    assert gate.connection_state_for("fake-provider", AAPL) is (
        MarketDataConnectionState.ACTIVE
    )
    assert gate.connection_state_for("other-provider", MSFT) is (
        MarketDataConnectionState.DISCONNECTED
    )


def test_recovery_state_rejects_invalid_or_repeated_commands_atomically() -> None:
    gate = MarketDataQualityGate()
    gate.set_connection_state(ConnectionState.DISCONNECTED, source="fake-provider", instrument=AAPL)
    gate.set_connection_state(ConnectionState.CONNECTED, source="fake-provider", instrument=AAPL)
    gate.set_connection_state(ConnectionState.CONNECTED, source="fake-provider", instrument=AAPL)
    with pytest.raises(InvalidStateError):
        gate.recover_gap("fake-provider", AAPL, 10, UTC_NOW + timedelta(seconds=1))
    assert gate.connection_state_for("fake-provider", AAPL) is (
        MarketDataConnectionState.RECOVERY_REQUIRED
    )
    gate.begin_recovery("fake-provider", AAPL)
    with pytest.raises(ContractViolation):
        gate.recover_gap("fake-provider", AAPL, -1, UTC_NOW + timedelta(seconds=1))
    assert gate.connection_state_for("fake-provider", AAPL) is (
        MarketDataConnectionState.RECOVERING
    )
    gate.recover_gap("fake-provider", AAPL, 10, UTC_NOW + timedelta(seconds=1))
    with pytest.raises(InvalidStateError):
        gate.begin_recovery("fake-provider", AAPL)
    with pytest.raises(InvalidStateError):
        gate.recover_gap("fake-provider", AAPL, 9, UTC_NOW + timedelta(seconds=1))


def test_disconnect_during_recovery_requires_a_new_recovery_cycle() -> None:
    gate = MarketDataQualityGate()
    gate.set_connection_state(
        ConnectionState.DISCONNECTED,
        source="fake-provider",
        instrument=AAPL,
    )
    gate.set_connection_state(
        ConnectionState.CONNECTED,
        source="fake-provider",
        instrument=AAPL,
    )
    gate.begin_recovery("fake-provider", AAPL)
    gate.set_connection_state(
        ConnectionState.DISCONNECTED,
        source="fake-provider",
        instrument=AAPL,
    )
    with pytest.raises(InvalidStateError):
        gate.recover_gap("fake-provider", AAPL, 10, UTC_NOW + timedelta(seconds=1))
    assert gate.connection_state_for("fake-provider", AAPL) is (
        MarketDataConnectionState.DISCONNECTED
    )


def test_recovery_blocks_old_sequence_and_accepts_only_new_sequence() -> None:
    gate = MarketDataQualityGate()
    gate.set_initial_sequence("fake-provider", AAPL, 10000)
    first = gate.process(
        _quote(event_id="first-after-baseline", sequence=10001),
        processing_time=UTC_NOW + timedelta(seconds=1),
    )
    assert first.execution_eligible is True
    old = gate.process(
        _quote(event_id="old-after-baseline", sequence=10000),
        processing_time=UTC_NOW + timedelta(seconds=1),
    )
    assert old.status is MarketQualityStatus.REJECTED
    assert MarketQualityCode.OUT_OF_ORDER.value in _codes(old)
    with pytest.raises(InvalidStateError):
        gate.set_initial_sequence("fake-provider", AAPL, 9999)


@pytest.mark.parametrize("initial_sequence", [1, 10000])
def test_first_observation_establishes_any_sequence_baseline(initial_sequence: int) -> None:
    gate = MarketDataQualityGate()
    first = gate.process(
        _quote(event_id=f"initial-{initial_sequence}", sequence=initial_sequence),
        processing_time=UTC_NOW + timedelta(seconds=1),
    )
    following = gate.process(
        _quote(
            event_id=f"following-{initial_sequence}",
            sequence=initial_sequence + 1,
            bid="101",
            ask="101.10",
        ),
        processing_time=UTC_NOW + timedelta(seconds=1),
    )
    assert first.execution_eligible is True
    assert following.execution_eligible is True


def test_sequence_gap_and_repeated_recovery_are_not_silently_repaired() -> None:
    gate = MarketDataQualityGate()
    gate.process(
        _quote(event_id="one-hundred", sequence=100),
        processing_time=UTC_NOW + timedelta(seconds=1),
    )
    gap = gate.process(
        _quote(event_id="one-hundred-two", sequence=102),
        processing_time=UTC_NOW + timedelta(seconds=1),
    )
    assert gap.execution_eligible is False
    with pytest.raises(InvalidStateError):
        gate.recover_gap("fake-provider", AAPL, 101, UTC_NOW + timedelta(seconds=1))
    assert gate.gap_is_active("fake-provider", AAPL)
    gate.recover_gap("fake-provider", AAPL, 102, UTC_NOW + timedelta(seconds=1))
    next_event = gate.process(
        _quote(event_id="one-hundred-three", sequence=103),
        processing_time=UTC_NOW + timedelta(seconds=1),
    )
    assert next_event.execution_eligible is True


def test_deterministic_clock_never_releases_future_events_or_moves_backwards() -> None:
    clock = DeterministicPaperClock(UTC_NOW)
    future = _quote(event_id="future", available_at=UTC_NOW + timedelta(seconds=1)).event
    assert clock.release_available((future,)) == ()
    clock.advance(timedelta(seconds=1))
    assert clock.release_available((future,)) == (future,)
    with pytest.raises(ContractViolation):
        clock.set(UTC_NOW)

    first_gate = MarketDataQualityGate()
    second_gate = MarketDataQualityGate()
    event = _quote(event_id="deterministic")
    first_result = first_gate.process(event, processing_time=UTC_NOW + timedelta(seconds=1))
    second_result = second_gate.process(event, processing_time=UTC_NOW + timedelta(seconds=1))
    assert first_result == second_result


def test_session_calendar_requires_explicit_days_and_handles_dst_early_close_and_halt() -> None:
    calendar = _calendar()
    assert calendar.is_trading_day(date(2024, 1, 2)) is True
    assert calendar.is_trading_day(date(2024, 1, 1)) is False
    assert calendar.session_open(date(2024, 3, 8)) != calendar.session_open(date(2024, 3, 11))
    assert calendar.session_close(date(2024, 1, 3)) == datetime(2024, 1, 3, 13, 0, tzinfo=NEW_YORK)
    assert calendar.next_open(datetime(2024, 1, 2, 15, 0, tzinfo=UTC)) == datetime(
        2024,
        1,
        3,
        9,
        30,
        tzinfo=NEW_YORK,
    )

    in_session = assess_session(datetime(2024, 1, 2, 15, 0, tzinfo=UTC), calendar)
    holiday = assess_session(datetime(2024, 1, 1, 15, 0, tzinfo=UTC), calendar)
    early_close = assess_session(datetime(2024, 1, 3, 19, 0, tzinfo=UTC), calendar)
    halted = assess_session(
        datetime(2024, 1, 2, 15, 0, tzinfo=UTC),
        calendar,
        trading_status="HALTED",
    )
    assert in_session.status is SessionEventStatus.IN_SESSION
    assert in_session.execution_eligible is True
    assert holiday.status is SessionEventStatus.NON_TRADING_DAY
    assert early_close.status is SessionEventStatus.OUTSIDE_SESSION
    assert halted.status is SessionEventStatus.HALTED


def test_quality_gate_keeps_non_session_events_receivable_but_not_execution_eligible() -> None:
    gate = MarketDataQualityGate(calendar=_calendar())
    event = _quote(
        event_id="after-hours",
        event_time=datetime(2024, 1, 2, 22, 0, tzinfo=UTC),
        received_at=datetime(2024, 1, 2, 22, 0, 1, tzinfo=UTC),
        available_at=datetime(2024, 1, 2, 22, 0, 1, tzinfo=UTC),
    )
    assessment = gate.process(
        event,
        processing_time=datetime(2024, 1, 2, 22, 0, 2, tzinfo=UTC),
    )
    assert assessment.event_valid is True
    assert assessment.context_eligible is True
    assert assessment.execution_eligible is False
    assert MarketQualityCode.OUTSIDE_SESSION.value in _codes(assessment)


def test_provider_event_clock_skew_is_not_rejected_as_a_clock_order_error() -> None:
    event_time = UTC_NOW + timedelta(seconds=10)
    received_at = UTC_NOW
    quote = _quote(
        event_id="clock-skew",
        event_time=event_time,
        received_at=received_at,
        available_at=event_time,
    )
    result = MarketDataQualityGate().process(
        quote, processing_time=event_time + timedelta(seconds=1)
    )
    assert result.event_valid is True
