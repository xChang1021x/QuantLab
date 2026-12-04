"""Tests for P4-06-04 point-in-time valuation and equity curves."""

from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest

from quant_core.backtesting import (
    NEW_YORK,
    DailySamplingPolicy,
    EquityCurveConflictError,
    EquityCurveRecorder,
    FutureValuationPriceError,
    MetricStatus,
    OrderSide,
    PointInTimeValuator,
    PortfolioLedger,
    SessionBoundaryPolicy,
    StalenessPolicy,
    ValuationCompleteness,
    ValuationConfig,
    ValuationDiagnosticReason,
    ValuationPrice,
)
from quant_core.backtesting.calendar import ExchangeSession
from quant_core.backtesting.identity import BacktestRunIdentity
from quant_core.data import Instrument, PriceAdjustment
from tests.unit.test_backtesting_contracts import _config
from tests.unit.test_portfolio_ledger import _fill

SPY = Instrument("SPY", "ARCA")
AAPL = Instrument("AAPL", "NASDAQ")
UTC_START = datetime(2026, 1, 2, 14, 30, tzinfo=UTC)


class FixtureCalendar:
    """Explicit session fixture covering DST and early-close boundaries."""

    timezone = NEW_YORK

    def __init__(self, sessions: tuple[ExchangeSession, ...]) -> None:
        self._sessions = {item.trading_day: item for item in sessions}

    def session_for(self, trading_day: date) -> ExchangeSession | None:
        return self._sessions.get(trading_day)

    def is_trading_day(self, trading_day: date) -> bool:
        return trading_day in self._sessions

    def session_open(self, trading_day: date) -> datetime | None:
        session = self.session_for(trading_day)
        return None if session is None else session.open_at

    def session_close(self, trading_day: date) -> datetime | None:
        session = self.session_for(trading_day)
        return None if session is None else session.close_at

    def next_open(self, after: datetime) -> datetime | None:
        return next(
            (
                session.open_at
                for session in sorted(self._sessions.values(), key=lambda item: item.open_at)
                if session.open_at > after
            ),
            None,
        )


def _session(day: date, close_hour: int, *, early_close: bool = False) -> ExchangeSession:
    """Create an explicit New York session from UTC boundaries."""

    open_hour = 13 if day.month == 3 else 14
    close_at = datetime(day.year, day.month, day.day, close_hour, tzinfo=UTC)
    return ExchangeSession(
        session_id=day.isoformat(),
        trading_day=day,
        open_at=datetime(day.year, day.month, day.day, open_hour, 30, tzinfo=UTC).astimezone(
            NEW_YORK
        ),
        close_at=close_at.astimezone(NEW_YORK),
        early_close=early_close,
    )


def _calendar() -> FixtureCalendar:
    """Return normal, early-close, and post-DST explicit sessions."""

    return FixtureCalendar(
        (
            _session(date(2026, 1, 2), 21),
            _session(date(2026, 1, 6), 18, early_close=True),
            _session(date(2026, 3, 9), 20),
        )
    )


def _price(
    instrument: Instrument,
    as_of: datetime,
    value: str,
    *,
    price_time: datetime | None = None,
    available_at: datetime | None = None,
) -> ValuationPrice:
    """Build an explicit raw price with independent time semantics."""

    timestamp = price_time or as_of
    return ValuationPrice(
        instrument=instrument,
        price=Decimal(value),
        price_time=timestamp,
        available_at=available_at or timestamp,
        data_identity="fixture-v1",
    )


def _ledger_with_position(*, instrument: Instrument = SPY) -> PortfolioLedger:
    """Create the independent 10-share, 8,998 USD-cash example state."""

    ledger = PortfolioLedger(Decimal("10000"))
    ledger.apply_fill(
        _fill(
            fill_id=f"buy-{instrument.symbol}",
            side=OrderSide.BUY,
            quantity="10",
            price="100",
            minute=5,
            commission="2",
            instrument=instrument,
        )
    )
    return ledger


def test_independent_valuation_example_and_missing_price() -> None:
    """T1/T2/T3/T4 match hand calculations without inventing T3 equity."""

    ledger = _ledger_with_position()
    valuator = PointInTimeValuator(
        ValuationConfig(max_price_age=timedelta(minutes=5))
    )
    snapshot = ledger.snapshot()
    t1 = UTC_START + timedelta(minutes=10)
    t2 = t1 + timedelta(minutes=1)
    t3 = t2 + timedelta(minutes=1)
    t4 = t3 + timedelta(minutes=1)

    first = valuator.valuate(snapshot, {SPY: _price(SPY, t1, "100")}, as_of=t1)
    second = valuator.valuate(snapshot, {SPY: _price(SPY, t2, "105")}, as_of=t2)
    missing = valuator.valuate(snapshot, {}, as_of=t3)
    fourth = valuator.valuate(snapshot, {SPY: _price(SPY, t4, "110")}, as_of=t4)

    assert first.equity == Decimal("9998")
    assert second.equity == Decimal("10048")
    assert missing.status is ValuationCompleteness.INCOMPLETE
    assert missing.equity is None
    assert missing.partial_equity == Decimal("8998")
    assert missing.diagnostics[0].reason is ValuationDiagnosticReason.MISSING_PRICE
    assert fourth.equity == Decimal("10098")
    assert first.cash == snapshot.cash == Decimal("8998")
    assert first.realized_pnl == snapshot.realized_pnl == Decimal("0")


def test_multi_asset_valuation_is_incomplete_until_all_marks_exist() -> None:
    """Known marks remain auditable while complete equity stays unavailable."""

    ledger = _ledger_with_position()
    ledger.apply_fill(
        _fill(
            fill_id="buy-AAPL",
            side=OrderSide.BUY,
            quantity="2",
            price="200",
            minute=10,
            commission="0",
            instrument=AAPL,
        )
    )
    as_of = UTC_START + timedelta(minutes=20)
    valuation = PointInTimeValuator(
        ValuationConfig(max_price_age=timedelta(minutes=5))
    ).valuate(
        ledger.snapshot(),
        {SPY: _price(SPY, as_of, "105")},
        as_of=as_of,
    )
    assert valuation.status is ValuationCompleteness.INCOMPLETE
    assert valuation.market_value is None
    assert valuation.partial_market_value == Decimal("1050")
    assert valuation.marks[1].price is None


def test_future_unavailable_and_adjusted_prices_are_rejected() -> None:
    """Availability and price-state violations never become valid marks."""

    ledger = _ledger_with_position()
    as_of = UTC_START + timedelta(minutes=10)
    with pytest.raises(FutureValuationPriceError):
        PointInTimeValuator().valuate(
            ledger.snapshot(),
            {SPY: _price(SPY, as_of, "100", price_time=as_of + timedelta(seconds=1))},
            as_of=as_of,
        )
    with pytest.raises(FutureValuationPriceError):
        PointInTimeValuator().valuate(
            ledger.snapshot(),
            {
                SPY: _price(
                    SPY,
                    as_of,
                    "100",
                    available_at=as_of + timedelta(seconds=1),
                )
            },
            as_of=as_of,
        )
    with pytest.raises(ValueError, match="adjusted"):
        ValuationPrice(
            SPY,
            Decimal("100"),
            as_of,
            as_of,
            price_adjustment=PriceAdjustment.ADJUSTED,
        )


def test_stale_price_is_incomplete_and_policy_is_explicit() -> None:
    """The default zero-age policy rejects stale marks without carrying forward."""

    ledger = _ledger_with_position()
    as_of = UTC_START + timedelta(minutes=10)
    valuation = PointInTimeValuator().valuate(
        ledger.snapshot(),
        {SPY: _price(SPY, as_of, "100", price_time=as_of - timedelta(seconds=1))},
        as_of=as_of,
    )
    assert valuation.status is ValuationCompleteness.INCOMPLETE
    assert valuation.diagnostics[0].reason is ValuationDiagnosticReason.STALE_PRICE
    assert valuation.equity is None
    assert StalenessPolicy.REJECT.value in PointInTimeValuator().config.canonical_mapping.values()


def test_snapshot_identity_and_valuation_do_not_mutate_ledger() -> None:
    """Valuation is repeatable and leaves accepted fills and snapshot unchanged."""

    ledger = _ledger_with_position()
    before = ledger.snapshot()
    as_of = UTC_START + timedelta(minutes=10)
    valuator = PointInTimeValuator(ValuationConfig(max_price_age=timedelta(minutes=1)))
    first = valuator.valuate(before, {SPY: _price(SPY, as_of, "105")}, as_of=as_of)
    second = valuator.valuate(before, {SPY: _price(SPY, as_of, "105")}, as_of=as_of)
    assert before == ledger.snapshot()
    assert first.snapshot_id == before.snapshot_id
    assert first.canonical_mapping() == second.canonical_mapping()


def test_event_curve_is_idempotent_and_detects_conflicting_content() -> None:
    """The same snapshot/time is idempotent but cannot change its valuation."""

    ledger = _ledger_with_position()
    recorder = EquityCurveRecorder(
        PointInTimeValuator(ValuationConfig(max_price_age=timedelta(minutes=1)))
    )
    as_of = UTC_START + timedelta(minutes=10)
    snapshot = ledger.snapshot()
    first = recorder.record_event(snapshot, {SPY: _price(SPY, as_of, "100")}, as_of=as_of)
    duplicate = recorder.record_event(
        snapshot, {SPY: _price(SPY, as_of, "100")}, as_of=as_of
    )
    assert duplicate == first
    with pytest.raises(EquityCurveConflictError):
        recorder.record_event(snapshot, {SPY: _price(SPY, as_of, "101")}, as_of=as_of)
    assert len(recorder.recording.event_points) == 1


def test_event_and_daily_curves_use_same_formula_and_explicit_session_close() -> None:
    """Event and daily points preserve status, snapshot identity, DST, and early close."""

    ledger = _ledger_with_position()
    recorder = EquityCurveRecorder(
        PointInTimeValuator(ValuationConfig(max_price_age=timedelta(minutes=5)))
    )
    calendar = _calendar()
    event_time = UTC_START + timedelta(minutes=10)
    event = recorder.record_event(
        ledger.snapshot(), {SPY: _price(SPY, event_time, "100")}, as_of=event_time
    )
    day_one = calendar.session_for(date(2026, 1, 2))
    day_two = calendar.session_for(date(2026, 1, 6))
    assert day_one is not None and day_two is not None
    daily_one = recorder.record_daily(
        calendar,
        day_one.trading_day,
        ledger.snapshot(),
        {SPY: _price(SPY, day_one.close_at.astimezone(UTC), "100")},
    )
    daily_two = recorder.record_daily(
        calendar,
        day_two.trading_day,
        ledger.snapshot(),
        {SPY: _price(SPY, day_two.close_at.astimezone(UTC), "110")},
    )
    assert event.equity == daily_one.equity == Decimal("9998")
    assert daily_two.equity == Decimal("10098")
    assert daily_one.as_of == day_one.close_at.astimezone(UTC)
    assert daily_two.as_of == day_two.close_at.astimezone(UTC)
    assert daily_two.as_of.utcoffset() == timedelta(0)
    assert event.snapshot_id == daily_one.snapshot_id
    assert daily_one.valuation_status is MetricStatus.VALID
    dst_session = calendar.session_for(date(2026, 3, 9))
    assert dst_session is not None
    assert day_one.open_at.utcoffset() != dst_session.open_at.utcoffset()
    assert calendar.session_for(date(2026, 1, 5)) is None


def test_daily_curve_rejects_missing_session_and_missing_end_price() -> None:
    """No weekday synthesis or missing end-of-day price is allowed."""

    ledger = _ledger_with_position()
    recorder = EquityCurveRecorder(
        PointInTimeValuator(ValuationConfig(max_price_age=timedelta(minutes=5)))
    )
    calendar = _calendar()
    with pytest.raises(ValueError, match="no explicit exchange session"):
        recorder.record_daily(
            calendar,
            date(2026, 1, 5),
            ledger.snapshot(),
            {},
        )
    session = calendar.session_for(date(2026, 1, 2))
    assert session is not None
    point = recorder.record_daily(calendar, session.trading_day, ledger.snapshot(), {})
    assert point.complete is False
    assert point.valuation_status is MetricStatus.INCOMPLETE
    assert point.equity == Decimal("8998")


def test_snapshot_time_order_and_valuation_rules_change_run_identity() -> None:
    """Snapshots cannot be valued in the past and valuation rules fingerprint."""

    ledger = _ledger_with_position()
    snapshot = ledger.snapshot()
    with pytest.raises(FutureValuationPriceError, match="snapshot event"):
        PointInTimeValuator().valuate(
            snapshot,
            {SPY: _price(SPY, UTC_START, "100")},
            as_of=UTC_START,
        )
    base = _config()
    changed = replace(
        base,
        valuation_config=ValuationConfig(
            max_price_age=timedelta(minutes=5),
            daily_sampling_policy=DailySamplingPolicy.SESSION_CLOSE,
            session_boundary_policy=SessionBoundaryPolicy.EXPLICIT_CALENDAR_SESSION,
        ),
    )
    assert BacktestRunIdentity(base).run_fingerprint != BacktestRunIdentity(changed).run_fingerprint
