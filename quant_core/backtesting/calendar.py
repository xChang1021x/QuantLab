"""Framework-independent exchange-calendar contracts."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Protocol
from zoneinfo import ZoneInfo

NEW_YORK = ZoneInfo("America/New_York")


@dataclass(frozen=True, slots=True)
class ExchangeSession:
    """One explicitly supplied exchange session, including early close state."""

    session_id: str
    trading_day: date
    open_at: datetime
    close_at: datetime
    early_close: bool = False
    timezone_name: str = "America/New_York"

    def __post_init__(self) -> None:
        """Validate local-zone-aware session boundaries."""

        if isinstance(self.trading_day, datetime) or not isinstance(self.trading_day, date):
            raise TypeError("trading_day must be a date")
        if not self.session_id.strip():
            raise ValueError("session_id must not be empty")
        if self.timezone_name != "America/New_York":
            raise ValueError("US exchange sessions must use America/New_York")
        _validate_aware(self.open_at, "open_at")
        _validate_aware(self.close_at, "close_at")
        if getattr(self.open_at.tzinfo, "key", None) != self.timezone_name:
            raise ValueError("open_at must use America/New_York")
        if getattr(self.close_at.tzinfo, "key", None) != self.timezone_name:
            raise ValueError("close_at must use America/New_York")
        if self.open_at >= self.close_at:
            raise ValueError("open_at must be before close_at")
        if not isinstance(self.early_close, bool):
            raise TypeError("early_close must be bool")


class ExchangeCalendar(Protocol):
    """Provider-neutral calendar interface; no concrete calendar is included."""

    @property
    def timezone(self) -> ZoneInfo:
        """Return the exchange timezone, fixed to America/New_York for US data."""

    def session_for(self, trading_day: date) -> ExchangeSession | None:
        """Return the explicit session or ``None`` for a non-trading day."""

    def is_trading_day(self, trading_day: date) -> bool:
        """Return whether the supplied date has a session."""

    def session_open(self, trading_day: date) -> datetime | None:
        """Return the aware session-open time when a session exists."""

    def session_close(self, trading_day: date) -> datetime | None:
        """Return the aware regular or early-close time when a session exists."""

    def next_open(self, after: datetime) -> datetime | None:
        """Return the next explicit executable session open after ``after``."""


def _validate_aware(value: datetime, field_name: str) -> None:
    """Require an aware comparable datetime without implementing a calendar."""

    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{field_name} must be timezone-aware")
