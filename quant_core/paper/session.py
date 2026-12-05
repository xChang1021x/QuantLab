"""Explicit US session implementation for paper market-data qualification."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime
from enum import StrEnum
from zoneinfo import ZoneInfo

from quant_core.backtesting.calendar import NEW_YORK, ExchangeCalendar, ExchangeSession
from quant_core.paper.types import Diagnostic, DiagnosticSeverity, validate_utc_datetime


class SessionEventStatus(StrEnum):
    """Qualification of an event against an explicit exchange session."""

    IN_SESSION = "in_session"
    NON_TRADING_DAY = "non_trading_day"
    OUTSIDE_SESSION = "outside_session"
    HALTED = "halted"


@dataclass(frozen=True, slots=True)
class SessionEventAssessment:
    """Session result separate from event validity and order execution."""

    status: SessionEventStatus
    execution_eligible: bool
    diagnostic: Diagnostic | None = None


class ExplicitExchangeCalendar(ExchangeCalendar):
    """Deterministic calendar backed only by explicitly supplied sessions.

    Missing dates are non-trading dates.  No weekday or holiday inference is
    performed, so normal, holiday, DST, and early-close behavior is entirely
    controlled by the supplied ``ExchangeSession`` records.
    """

    def __init__(self, sessions: Iterable[ExchangeSession]) -> None:
        """Create an immutable-by-convention calendar from explicit sessions."""

        session_values = tuple(sessions)
        by_day: dict[date, ExchangeSession] = {}
        for session in session_values:
            if session.trading_day in by_day:
                raise ValueError(f"duplicate exchange session: {session.trading_day.isoformat()}")
            by_day[session.trading_day] = session
        self._sessions = by_day

    @property
    def timezone(self) -> ZoneInfo:
        """Return the fixed US exchange timezone."""

        return NEW_YORK

    def session_for(self, trading_day: date) -> ExchangeSession | None:
        """Return the explicit session for a date, if one exists."""

        return self._sessions.get(trading_day)

    def is_trading_day(self, trading_day: date) -> bool:
        """Return whether an explicit session exists for the date."""

        return trading_day in self._sessions

    def session_open(self, trading_day: date) -> datetime | None:
        """Return the explicit local session open."""

        session = self.session_for(trading_day)
        return None if session is None else session.open_at

    def session_close(self, trading_day: date) -> datetime | None:
        """Return the explicit local session close."""

        session = self.session_for(trading_day)
        return None if session is None else session.close_at

    def next_open(self, after: datetime) -> datetime | None:
        """Return the next explicit session open after an aware instant."""

        validate_utc_datetime(after, "after")
        opens = sorted(session.open_at for session in self._sessions.values())
        return next((opening for opening in opens if opening > after), None)


def assess_session(
    event_time: datetime,
    calendar: ExchangeCalendar,
    *,
    trading_status: str = "UNKNOWN",
) -> SessionEventAssessment:
    """Classify an event without rejecting receipt or creating execution."""

    validate_utc_datetime(event_time, "event_time")
    local_time = event_time.astimezone(calendar.timezone)
    session = calendar.session_for(local_time.date())
    if session is None:
        return SessionEventAssessment(
            status=SessionEventStatus.NON_TRADING_DAY,
            execution_eligible=False,
            diagnostic=_diagnostic(
                "non_trading_day",
                "event date has no explicit exchange session",
            ),
        )
    if trading_status.casefold() == "halted":
        return SessionEventAssessment(
            status=SessionEventStatus.HALTED,
            execution_eligible=False,
            diagnostic=_diagnostic("halted", "instrument trading status is halted"),
        )
    if not session.open_at <= local_time < session.close_at:
        return SessionEventAssessment(
            status=SessionEventStatus.OUTSIDE_SESSION,
            execution_eligible=False,
            diagnostic=_diagnostic(
                "outside_session",
                "event is outside the explicit regular session",
            ),
        )
    return SessionEventAssessment(status=SessionEventStatus.IN_SESSION, execution_eligible=True)


def _diagnostic(code: str, message: str) -> Diagnostic:
    return Diagnostic(code=code, message=message, severity=DiagnosticSeverity.WARNING)
