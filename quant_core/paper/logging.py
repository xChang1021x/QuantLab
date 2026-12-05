"""Logging boundary with conservative field redaction.

This module returns standard-library loggers but never configures handlers or
global logging state. Financial facts belong to the append-only ledger, not to
ordinary application logs.
"""

import logging as std_logging
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime

from quant_core.paper.types import validate_identifier, validate_utc_datetime

_SENSITIVE_KEY_PARTS = (
    "api_key",
    "apikey",
    "authorization",
    "credential",
    "database_url",
    "password",
    "secret",
    "token",
)
_REDACTED = "[REDACTED]"


@dataclass(frozen=True, slots=True)
class AuditLogRecord:
    """Non-financial operational log record with immutable redacted fields."""

    event_name: str
    occurred_at: datetime
    fields: tuple[tuple[str, object], ...] = ()

    def __post_init__(self) -> None:
        """Validate the log boundary without configuring logging."""

        object.__setattr__(self, "event_name", validate_identifier(self.event_name, "event_name"))
        validate_utc_datetime(self.occurred_at, "occurred_at")
        safe_fields = redact_fields(dict(self.fields))
        object.__setattr__(self, "fields", tuple(sorted(safe_fields.items())))


def get_logger(name: str) -> std_logging.Logger:
    """Return a module logger without adding handlers or changing global state."""

    return std_logging.getLogger(validate_identifier(name, "name"))


def redact_fields(fields: Mapping[str, object]) -> dict[str, object]:
    """Return a recursively redacted copy suitable for ordinary logging."""

    return {key: _redact_value(value, key) for key, value in fields.items()}


def build_audit_record(
    event_name: str,
    occurred_at: datetime,
    fields: Mapping[str, object] | None = None,
) -> AuditLogRecord:
    """Build an immutable operational record with sensitive fields redacted."""

    safe_fields = redact_fields(fields or {})
    return AuditLogRecord(
        event_name=event_name,
        occurred_at=occurred_at,
        fields=tuple(sorted(safe_fields.items())),
    )


def log_audit_record(logger: std_logging.Logger, record: AuditLogRecord) -> None:
    """Emit a redacted operational record using the caller's logger policy."""

    safe_fields = redact_fields(dict(record.fields))
    logger.info("paper_event=%s fields=%r", record.event_name, safe_fields)


def _redact_value(value: object, key: str | None = None) -> object:
    if key is not None and _is_sensitive_key(key):
        return _REDACTED
    if isinstance(value, Mapping):
        return {
            nested_key: _redact_value(nested_value, nested_key)
            for nested_key, nested_value in value.items()
        }
    if isinstance(value, list):
        return [_redact_value(item) for item in value]
    if isinstance(value, tuple):
        return tuple(_redact_value(item) for item in value)
    return value


def _is_sensitive_key(key: str) -> bool:
    normalized = key.casefold().replace("-", "_")
    return any(part in normalized for part in _SENSITIVE_KEY_PARTS)
