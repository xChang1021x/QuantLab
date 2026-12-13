"""Explicit scalar mapping primitives with no ORM or transaction behavior."""

from __future__ import annotations

from datetime import UTC, datetime

from backend.app.persistence.errors import PersistenceValidationError


def validate_text_identity(value: str, *, field_name: str = "identity") -> str:
    """Validate stable text without silently stripping or normalizing it."""

    if type(value) is not str or not value:
        raise PersistenceValidationError(f"{field_name} must be a non-empty string")
    if value != value.strip():
        raise PersistenceValidationError(f"{field_name} cannot contain surrounding whitespace")
    try:
        value.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise PersistenceValidationError(f"{field_name} must be valid UTF-8") from exc
    return value


def validate_utc_datetime(value: datetime, *, field_name: str = "timestamp") -> datetime:
    """Require an aware datetime and return it unchanged."""

    if not isinstance(value, datetime) or value.tzinfo is None:
        raise PersistenceValidationError(f"{field_name} must be timezone-aware")
    try:
        if value.utcoffset() is None:
            raise PersistenceValidationError(f"{field_name} must have a UTC offset")
    except (OverflowError, OSError, ValueError) as exc:
        raise PersistenceValidationError(f"{field_name} timezone is invalid") from exc
    return value


def normalize_utc_datetime(value: datetime, *, field_name: str = "timestamp") -> datetime:
    """Normalize an aware instant to UTC without guessing a local timezone."""

    validate_utc_datetime(value, field_name=field_name)
    try:
        return value.astimezone(UTC)
    except (OverflowError, OSError, ValueError) as exc:
        raise PersistenceValidationError(f"{field_name} UTC conversion failed") from exc


__all__ = ["normalize_utc_datetime", "validate_text_identity", "validate_utc_datetime"]
