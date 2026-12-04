"""Deterministic event and session-close equity-curve recording."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime

from quant_core.backtesting.analytics import DailyEquityPoint, EventEquityPoint, MetricStatus
from quant_core.backtesting.calendar import ExchangeCalendar
from quant_core.backtesting.ledger import (
    PortfolioSnapshot,
    ValuationCompleteness,
    ValuationPrice,
)
from quant_core.backtesting.valuation import PointInTimeValuator, ValuationAudit
from quant_core.data.contracts import Instrument


class EquityCurveError(ValueError):
    """Base error for invalid curve recording operations."""


class EquityCurveConflictError(EquityCurveError):
    """Raised when one curve identity is recorded with different content."""


class EquityCurveOrderError(EquityCurveError):
    """Raised when a curve would move backwards or reuse a timestamp."""


class MissingSessionError(EquityCurveError):
    """Raised when a daily sample has no explicit exchange session."""


@dataclass(frozen=True, slots=True)
class EquityCurveRecording:
    """Immutable view of recorded audits and analytics-compatible points."""

    event_points: tuple[EventEquityPoint, ...]
    daily_points: tuple[DailyEquityPoint, ...]
    event_audits: tuple[ValuationAudit, ...]
    daily_audits: tuple[ValuationAudit, ...]


class EquityCurveRecorder:
    """Record point-in-time values without mutating ledger or fill history."""

    def __init__(self, valuator: PointInTimeValuator | None = None) -> None:
        """Create an empty recorder with explicit valuation rules."""

        self._valuator = valuator or PointInTimeValuator()
        self._event_points: list[EventEquityPoint] = []
        self._daily_points: list[DailyEquityPoint] = []
        self._event_audits: list[ValuationAudit] = []
        self._daily_audits: list[ValuationAudit] = []
        self._event_by_key: dict[tuple[datetime, str], ValuationAudit] = {}
        self._daily_by_key: dict[tuple[date, str], ValuationAudit] = {}

    @property
    def valuator(self) -> PointInTimeValuator:
        """Return the recorder's immutable valuation-rule service."""

        return self._valuator

    @property
    def recording(self) -> EquityCurveRecording:
        """Return immutable copies of all recorded points and audits."""

        return EquityCurveRecording(
            tuple(self._event_points),
            tuple(self._daily_points),
            tuple(self._event_audits),
            tuple(self._daily_audits),
        )

    def record_event(
        self,
        snapshot: PortfolioSnapshot,
        prices: Mapping[Instrument, ValuationPrice],
        *,
        as_of: datetime,
    ) -> EventEquityPoint:
        """Record one valuation after a ledger event."""

        audit = self._valuator.valuate(snapshot, prices, as_of=as_of)
        key = audit.identity
        existing = self._event_by_key.get(key)
        if existing is not None:
            if existing.canonical_mapping() != audit.canonical_mapping():
                raise EquityCurveConflictError("event valuation identity has conflicting content")
            return self._event_points[self._event_audits.index(existing)]
        if self._event_points and as_of <= self._event_points[-1].timestamp:
            raise EquityCurveOrderError("event valuation timestamps must be strictly increasing")
        point = _event_point(audit)
        self._event_by_key[key] = audit
        self._event_audits.append(audit)
        self._event_points.append(point)
        return point

    def record_daily(
        self,
        calendar: ExchangeCalendar,
        trading_day: date,
        snapshot: PortfolioSnapshot,
        prices: Mapping[Instrument, ValuationPrice],
    ) -> DailyEquityPoint:
        """Record one explicit exchange-session close sample."""

        session = calendar.session_for(trading_day)
        if session is None:
            raise MissingSessionError(f"no explicit exchange session for {trading_day.isoformat()}")
        as_of = session.close_at.astimezone(UTC)
        audit = self._valuator.valuate(snapshot, prices, as_of=as_of)
        key = (trading_day, audit.snapshot_id)
        existing = self._daily_by_key.get(key)
        if existing is not None:
            if existing.canonical_mapping() != audit.canonical_mapping():
                raise EquityCurveConflictError("daily valuation identity has conflicting content")
            return self._daily_points[self._daily_audits.index(existing)]
        if self._daily_points:
            previous = self._daily_points[-1]
            if trading_day <= previous.trading_day or as_of <= previous.as_of:
                raise EquityCurveOrderError("daily valuation samples must be strictly increasing")
        point = _daily_point(audit, trading_day)
        self._daily_by_key[key] = audit
        self._daily_audits.append(audit)
        self._daily_points.append(point)
        return point


def _event_point(audit: ValuationAudit) -> EventEquityPoint:
    """Convert an audit to an existing analytics event-point contract."""

    return EventEquityPoint(
        timestamp=audit.valuation_timestamp,
        equity=audit.equity if audit.equity is not None else audit.partial_equity,
        complete=audit.status is ValuationCompleteness.COMPLETE,
        valuation_status=(
            MetricStatus.VALID
            if audit.status is ValuationCompleteness.COMPLETE
            else MetricStatus.INCOMPLETE
        ),
        snapshot_id=audit.snapshot_id,
        diagnostics=tuple(item.message for item in audit.diagnostics),
    )


def _daily_point(audit: ValuationAudit, trading_day: date) -> DailyEquityPoint:
    """Convert an audit to an existing analytics daily-point contract."""

    return DailyEquityPoint(
        trading_day=trading_day,
        as_of=audit.valuation_timestamp,
        equity=audit.equity if audit.equity is not None else audit.partial_equity,
        complete=audit.status is ValuationCompleteness.COMPLETE,
        valuation_status=(
            MetricStatus.VALID
            if audit.status is ValuationCompleteness.COMPLETE
            else MetricStatus.INCOMPLETE
        ),
        snapshot_id=audit.snapshot_id,
        diagnostics=tuple(item.message for item in audit.diagnostics),
    )
