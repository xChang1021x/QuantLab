"""Provider-neutral market-event boundary types.

These records describe normalized input.  They do not implement a provider,
event queue, gap recovery, or quote-driven execution policy.
"""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from enum import StrEnum

from quant_core.data.contracts import Instrument
from quant_core.paper.errors import ContractViolation
from quant_core.paper.types import (
    EventId,
    QuoteId,
    validate_decimal,
    validate_identifier,
    validate_utc_datetime,
)


class MarketEventType(StrEnum):
    """Normalized event payload categories."""

    QUOTE = "quote"
    TRADE = "trade"
    BAR = "bar"


@dataclass(frozen=True, slots=True)
class MarketEvent:
    """Immutable event envelope with explicit causal timestamps."""

    event_id: EventId
    instrument: Instrument
    event_type: MarketEventType
    event_time: datetime
    received_at: datetime
    available_at: datetime
    source: str
    source_sequence: int
    schema_version: str
    payload_identity: str
    data_quality_status: str = "VALID"
    trading_status: str = "UNKNOWN"

    def __post_init__(self) -> None:
        """Validate identity, timestamp, and sequence invariants."""

        object.__setattr__(
            self,
            "event_id",
            EventId(validate_identifier(self.event_id, "event_id")),
        )
        object.__setattr__(self, "source", validate_identifier(self.source, "source"))
        object.__setattr__(
            self,
            "schema_version",
            validate_identifier(self.schema_version, "schema_version"),
        )
        object.__setattr__(
            self,
            "payload_identity",
            validate_identifier(self.payload_identity, "payload_identity"),
        )
        validate_utc_datetime(self.event_time, "event_time")
        validate_utc_datetime(self.received_at, "received_at")
        validate_utc_datetime(self.available_at, "available_at")
        if self.available_at < self.event_time:
            raise ContractViolation("available_at must not precede event_time")
        if self.available_at < self.received_at:
            raise ContractViolation("available_at must not precede received_at")
        if not isinstance(self.source_sequence, int):
            raise ContractViolation("source_sequence must be an integer")
        if isinstance(self.source_sequence, bool) or self.source_sequence < 0:
            raise ContractViolation("source_sequence must be a non-negative integer")


@dataclass(frozen=True, slots=True)
class PaperQuote:
    """Immutable quote payload; freshness and execution remain separate policies."""

    quote_id: QuoteId
    event: MarketEvent
    bid_price: Decimal
    ask_price: Decimal
    bid_size: Decimal
    ask_size: Decimal

    def __post_init__(self) -> None:
        """Validate quote numeric types without deciding execution eligibility."""

        object.__setattr__(
            self,
            "quote_id",
            QuoteId(validate_identifier(self.quote_id, "quote_id")),
        )
        if self.event.event_type is not MarketEventType.QUOTE:
            raise ContractViolation("PaperQuote event must have type QUOTE")
        validate_decimal(self.bid_price, "bid_price", allow_zero=True)
        validate_decimal(self.ask_price, "ask_price", allow_zero=True)
        validate_decimal(self.bid_size, "bid_size", allow_zero=True)
        validate_decimal(self.ask_size, "ask_size", allow_zero=True)


@dataclass(frozen=True, slots=True)
class PaperTrade:
    """Immutable trade payload for context and analytics, never execution."""

    event: MarketEvent
    trade_price: Decimal
    trade_size: Decimal

    def __post_init__(self) -> None:
        """Validate trade payload types and positive values."""

        if self.event.event_type is not MarketEventType.TRADE:
            raise ContractViolation("PaperTrade event must have type TRADE")
        validate_decimal(self.trade_price, "trade_price")
        validate_decimal(self.trade_size, "trade_size")
