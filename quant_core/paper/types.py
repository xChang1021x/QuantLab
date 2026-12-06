"""Shared immutable types and runtime validation helpers for paper contracts."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from enum import StrEnum
from typing import NewType

from quant_core.paper.errors import ValidationError

AccountId = NewType("AccountId", str)
StrategyRunId = NewType("StrategyRunId", str)
OrderId = NewType("OrderId", str)
ClientOrderId = NewType("ClientOrderId", str)
CommandId = NewType("CommandId", str)
StatusEventId = NewType("StatusEventId", str)
EventId = NewType("EventId", str)
QuoteId = NewType("QuoteId", str)
FillId = NewType("FillId", str)


class ConnectionState(StrEnum):
    """Provider connection states visible to the paper boundary."""

    DISCONNECTED = "disconnected"
    CONNECTING = "connecting"
    CONNECTED = "connected"
    PAUSED = "paused"


class DiagnosticSeverity(StrEnum):
    """Severity of an immutable diagnostic emitted by a boundary."""

    INFO = "info"
    WARNING = "warning"
    ERROR = "error"


@dataclass(frozen=True, slots=True)
class Diagnostic:
    """Immutable, non-secret diagnostic shared by paper boundary ports."""

    code: str
    message: str
    severity: DiagnosticSeverity = DiagnosticSeverity.ERROR
    event_id: EventId | None = None
    details: tuple[tuple[str, str], ...] = ()

    def __post_init__(self) -> None:
        """Require stable diagnostic identity and explanatory text."""

        object.__setattr__(self, "code", validate_identifier(self.code, "code"))
        object.__setattr__(self, "message", validate_identifier(self.message, "message"))
        if self.event_id is not None:
            object.__setattr__(
                self,
                "event_id",
                EventId(validate_identifier(self.event_id, "event_id")),
            )


def validate_identifier(value: str, field_name: str) -> str:
    """Return a normalized non-empty identifier or raise ``ValidationError``."""

    if not isinstance(value, str):
        raise ValidationError(f"{field_name} must be a string")
    normalized = value.strip()
    if not normalized:
        raise ValidationError(f"{field_name} must not be empty")
    return normalized


def validate_utc_datetime(value: datetime, field_name: str) -> datetime:
    """Require an aware datetime whose UTC offset is zero."""

    if not isinstance(value, datetime):
        raise ValidationError(f"{field_name} must be a datetime")
    if value.tzinfo is None or value.utcoffset() != timedelta(0):
        raise ValidationError(f"{field_name} must be an aware UTC datetime")
    return value


def validate_decimal(
    value: Decimal,
    field_name: str,
    *,
    allow_zero: bool = False,
) -> Decimal:
    """Require a finite Decimal, optionally allowing zero.

    Floats and non-finite Decimal values are rejected so financial boundaries
    cannot silently acquire binary-floating-point or NaN semantics.
    """

    if not isinstance(value, Decimal):
        raise ValidationError(f"{field_name} must be a Decimal")
    if not value.is_finite():
        raise ValidationError(f"{field_name} must be finite")
    if value < Decimal("0") or (not allow_zero and value == Decimal("0")):
        qualifier = "non-negative" if allow_zero else "positive"
        raise ValidationError(f"{field_name} must be {qualifier}")
    return value
