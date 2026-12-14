"""Typed immutable evidence for the three global reference tables."""

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Protocol

from backend.app.persistence.contracts.dtos import PersistenceOperationResult
from backend.app.persistence.errors import PersistenceValidationError
from backend.app.persistence.mappers.primitives import validate_text_identity, validate_utc_datetime
from quant_core.backtesting.calendar import NEW_YORK, ExchangeSession
from quant_core.data.contracts import Instrument


def check_text(value: str) -> str:
    """Reject lossy PostgreSQL text representations."""
    validate_text_identity(value)
    if "\x00" in value:
        raise PersistenceValidationError("NUL in reference")
    return value


def check_day(value: date) -> date:
    """Reject implicit timestamp truncation."""
    if type(value) is not date:
        raise PersistenceValidationError("expected trading date")
    return value


def _instant(value: datetime) -> None:
    if validate_utc_datetime(value).utcoffset() != timedelta(0):
        raise PersistenceValidationError("UTC required")


def check_market(exchange: str, symbol: str) -> None:
    """Require an already canonical domain pair, without rewriting it."""
    canonical = Instrument(check_text(symbol), check_text(exchange))
    if (canonical.exchange, canonical.symbol) != (exchange, symbol):
        raise PersistenceValidationError("noncanonical instrument pair")


@dataclass(frozen=True, slots=True)
class InstrumentRecord:
    """Complete Instrument insertion evidence."""

    instrument_id: str
    exchange: str
    symbol: str
    asset_class: str
    currency: str
    identity_version: str
    created_at: datetime

    def __post_init__(self) -> None:
        check_text(self.instrument_id)
        check_text(self.exchange)
        check_text(self.symbol)
        check_text(self.asset_class)
        check_text(self.currency)
        check_text(self.identity_version)
        _instant(self.created_at)
        check_market(self.exchange, self.symbol)
        if len(self.currency) != 3:
            raise PersistenceValidationError("expected three-character currency")


class InstrumentRepository(Protocol):
    """Insert-only global Instrument reference port."""

    def insert_if_absent(
        self, instrument: InstrumentRecord
    ) -> PersistenceOperationResult[InstrumentRecord]:
        """Stage immutable evidence or report a collision."""
        ...

    def get_by_id(self, instrument_id: str) -> InstrumentRecord | None:
        """Read by primary identity."""
        ...

    def get_by_exchange_symbol(self, exchange: str, symbol: str) -> InstrumentRecord | None:
        """Read unambiguous evidence only."""
        ...


@dataclass(frozen=True, slots=True)
class StrategyRecord:
    """Complete Strategy insertion evidence."""

    strategy_id: str
    strategy_name: str
    strategy_version: str
    parameter_fingerprint: str
    data_version: str
    created_at: datetime

    def __post_init__(self) -> None:
        check_text(self.strategy_id)
        check_text(self.strategy_name)
        check_text(self.strategy_version)
        check_text(self.parameter_fingerprint)
        check_text(self.data_version)
        _instant(self.created_at)


class StrategyRepository(Protocol):
    """Insert-only global Strategy reference port."""

    def insert_version(
        self, strategy: StrategyRecord
    ) -> PersistenceOperationResult[StrategyRecord]:
        """Stage immutable evidence or report a collision."""
        ...

    def get_by_id(self, strategy_id: str) -> StrategyRecord | None:
        """Read by primary identity."""
        ...

    def get_by_version(self, name: str, version: str, fingerprint: str) -> StrategyRecord | None:
        """Read unambiguous evidence only."""
        ...


@dataclass(frozen=True, slots=True)
class TradingSessionRecord:
    """Complete TradingSession insertion evidence."""

    session_id: str
    exchange: str
    trading_day: date
    timezone: str
    opened_at: datetime
    closed_at: datetime
    session_state: str
    policy_version: str
    created_at: datetime

    def __post_init__(self) -> None:
        check_text(self.session_id)
        check_text(self.exchange)
        check_day(self.trading_day)
        check_text(self.timezone)
        _instant(self.opened_at)
        _instant(self.closed_at)
        check_text(self.session_state)
        check_text(self.policy_version)
        _instant(self.created_at)
        try:
            start = self.opened_at.astimezone(NEW_YORK)
            end = self.closed_at.astimezone(NEW_YORK)
            ExchangeSession(
                self.session_id, self.trading_day, start, end, timezone_name=self.timezone
            )
        except (ValueError, OverflowError, TypeError):
            raise PersistenceValidationError("invalid US session") from None
        if start.date() != self.trading_day or self.closed_at <= self.opened_at:
            raise PersistenceValidationError("invalid session interval")
        if self.session_state not in {"scheduled", "open", "closed", "halted"}:
            raise PersistenceValidationError("invalid session state")


class TradingSessionRepository(Protocol):
    """Insert-only global TradingSession reference port."""

    def insert_if_absent(
        self, session: TradingSessionRecord
    ) -> PersistenceOperationResult[TradingSessionRecord]:
        """Stage immutable evidence or report a collision."""
        ...

    def get_by_id(self, session_id: str) -> TradingSessionRecord | None:
        """Read by primary identity."""
        ...

    def get_for_exchange_day(self, exchange: str, day: date) -> TradingSessionRecord | None:
        """Read unambiguous evidence only."""
        ...
