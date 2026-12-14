"""Exact column mappings. Result mappings never escape the transaction."""

from collections.abc import Mapping
from datetime import date, datetime
from typing import cast

from backend.app.persistence.contracts.reference import (
    InstrumentRecord,
    StrategyRecord,
    TradingSessionRecord,
)
from backend.app.persistence.errors import PersistenceIntegrityError, PersistenceValidationError
from backend.app.persistence.mappers.primitives import normalize_utc_datetime


class InstrumentMapper:
    """Explicit Instrument column contract."""

    columns = (
        "instrument_id",
        "exchange",
        "symbol",
        "asset_class",
        "currency",
        "identity_version",
        "created_at",
    )

    @staticmethod
    def bind(record: InstrumentRecord) -> dict[str, object]:
        """Validate before constructing the exact parameter set."""
        if type(record) is not InstrumentRecord:
            raise PersistenceValidationError("expected InstrumentRecord")
        record.__post_init__()
        return {
            "instrument_id": record.instrument_id,
            "exchange": record.exchange,
            "symbol": record.symbol,
            "asset_class": record.asset_class,
            "currency": record.currency,
            "identity_version": record.identity_version,
            "created_at": record.created_at,
        }

    @classmethod
    def read(cls, row: Mapping[str, object]) -> InstrumentRecord:
        """Reject corrupt or incomplete database evidence."""
        if set(row) != set(cls.columns):
            raise PersistenceIntegrityError("unexpected Instrument projection")
        try:
            return InstrumentRecord(
                instrument_id=cast(str, row["instrument_id"]),
                exchange=cast(str, row["exchange"]),
                symbol=cast(str, row["symbol"]),
                asset_class=cast(str, row["asset_class"]),
                currency=cast(str, row["currency"]),
                identity_version=cast(str, row["identity_version"]),
                created_at=normalize_utc_datetime(cast(datetime, row["created_at"])),
            )
        except (PersistenceValidationError, ValueError, TypeError, OverflowError):
            raise PersistenceIntegrityError("invalid stored Instrument") from None


class StrategyMapper:
    """Explicit Strategy column contract."""

    columns = (
        "strategy_id",
        "strategy_name",
        "strategy_version",
        "parameter_fingerprint",
        "data_version",
        "created_at",
    )

    @staticmethod
    def bind(record: StrategyRecord) -> dict[str, object]:
        """Validate before constructing the exact parameter set."""
        if type(record) is not StrategyRecord:
            raise PersistenceValidationError("expected StrategyRecord")
        record.__post_init__()
        return {
            "strategy_id": record.strategy_id,
            "strategy_name": record.strategy_name,
            "strategy_version": record.strategy_version,
            "parameter_fingerprint": record.parameter_fingerprint,
            "data_version": record.data_version,
            "created_at": record.created_at,
        }

    @classmethod
    def read(cls, row: Mapping[str, object]) -> StrategyRecord:
        """Reject corrupt or incomplete database evidence."""
        if set(row) != set(cls.columns):
            raise PersistenceIntegrityError("unexpected Strategy projection")
        try:
            return StrategyRecord(
                strategy_id=cast(str, row["strategy_id"]),
                strategy_name=cast(str, row["strategy_name"]),
                strategy_version=cast(str, row["strategy_version"]),
                parameter_fingerprint=cast(str, row["parameter_fingerprint"]),
                data_version=cast(str, row["data_version"]),
                created_at=normalize_utc_datetime(cast(datetime, row["created_at"])),
            )
        except (PersistenceValidationError, ValueError, TypeError, OverflowError):
            raise PersistenceIntegrityError("invalid stored Strategy") from None


class TradingSessionMapper:
    """Explicit TradingSession column contract."""

    columns = (
        "session_id",
        "exchange",
        "trading_day",
        "timezone",
        "opened_at",
        "closed_at",
        "session_state",
        "policy_version",
        "created_at",
    )

    @staticmethod
    def bind(record: TradingSessionRecord) -> dict[str, object]:
        """Validate before constructing the exact parameter set."""
        if type(record) is not TradingSessionRecord:
            raise PersistenceValidationError("expected TradingSessionRecord")
        record.__post_init__()
        return {
            "session_id": record.session_id,
            "exchange": record.exchange,
            "trading_day": record.trading_day,
            "timezone": record.timezone,
            "opened_at": record.opened_at,
            "closed_at": record.closed_at,
            "session_state": record.session_state,
            "policy_version": record.policy_version,
            "created_at": record.created_at,
        }

    @classmethod
    def read(cls, row: Mapping[str, object]) -> TradingSessionRecord:
        """Reject corrupt or incomplete database evidence."""
        if set(row) != set(cls.columns):
            raise PersistenceIntegrityError("unexpected TradingSession projection")
        try:
            return TradingSessionRecord(
                session_id=cast(str, row["session_id"]),
                exchange=cast(str, row["exchange"]),
                trading_day=cast(date, row["trading_day"]),
                timezone=cast(str, row["timezone"]),
                opened_at=normalize_utc_datetime(cast(datetime, row["opened_at"])),
                closed_at=normalize_utc_datetime(cast(datetime, row["closed_at"])),
                session_state=cast(str, row["session_state"]),
                policy_version=cast(str, row["policy_version"]),
                created_at=normalize_utc_datetime(cast(datetime, row["created_at"])),
            )
        except (PersistenceValidationError, ValueError, TypeError, OverflowError):
            raise PersistenceIntegrityError("invalid stored TradingSession") from None
