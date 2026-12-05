"""Deterministic market-event identity, ordering, and quality gate."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum

from quant_core.backtesting.calendar import ExchangeCalendar
from quant_core.data.contracts import Instrument
from quant_core.paper.errors import ContractViolation, InvalidStateError
from quant_core.paper.market_events import MarketEvent, PaperQuote, PaperTrade
from quant_core.paper.session import assess_session
from quant_core.paper.types import (
    ConnectionState,
    Diagnostic,
    DiagnosticSeverity,
    validate_identifier,
    validate_utc_datetime,
)

MarketPayload = PaperQuote | PaperTrade


class MarketQualityStatus(StrEnum):
    """High-level result of one quality-gate operation."""

    ACCEPTED = "accepted"
    DUPLICATE = "duplicate"
    REJECTED = "rejected"
    BLOCKED = "blocked"


@dataclass(frozen=True, slots=True)
class MarketEventAssessment:
    """Separate event validity, context visibility, and execution qualification."""

    event_id: str
    status: MarketQualityStatus
    processing_time: datetime
    event_valid: bool
    context_eligible: bool
    execution_eligible: bool
    diagnostics: tuple[Diagnostic, ...] = ()


@dataclass(frozen=True, slots=True)
class GapRecoveryWatermark:
    """Explicit source watermark established after a verified recovery."""

    source: str
    instrument: Instrument
    source_sequence: int
    available_at: datetime


class MarketQualityCode(StrEnum):
    """Stable diagnostic codes emitted by the quality gate."""

    DUPLICATE_IDEMPOTENT = "duplicate_idempotent"
    IDENTITY_CONFLICT = "identity_conflict"
    SEQUENCE_GAP = "sequence_gap"
    GAP_UNVERIFIED = "gap_unverified"
    OUT_OF_ORDER = "out_of_order"
    STALE_EVENT = "stale_event"
    FUTURE_EVENT = "future_event"
    INVALID_QUALITY = "invalid_quality"
    MISSING_BID = "missing_bid"
    MISSING_ASK = "missing_ask"
    CROSSED_MARKET = "crossed_market"
    TRADE_CONTEXT_ONLY = "trade_context_only"
    PROVIDER_DISCONNECTED = "provider_disconnected"
    NON_TRADING_DAY = "non_trading_day"
    OUTSIDE_SESSION = "outside_session"
    HALTED = "halted"


class MarketDataQualityGate:
    """Pure in-memory gate for deterministic normalized-event processing.

    The gate never sorts input, waits for data, creates orders, or creates
    fills.  A valid event may be visible to context while execution
    qualification remains false because of a gap, session state, halt, or
    Trade-vs-Quote distinction.
    """

    def __init__(
        self,
        *,
        max_age: timedelta = timedelta(seconds=3),
        calendar: ExchangeCalendar | None = None,
    ) -> None:
        """Create a gate with the approved version-one freshness boundary."""

        if max_age < timedelta(0):
            raise ValueError("max_age must be non-negative")
        self.max_age = max_age
        self.calendar = calendar
        self.connection_state = ConnectionState.CONNECTED
        self._identities: dict[tuple[str, str], str] = {}
        self._last_sequences: dict[tuple[str, Instrument], int] = {}
        self._gap_keys: set[tuple[str, Instrument]] = set()
        self._watermarks: dict[tuple[str, Instrument], GapRecoveryWatermark] = {}
        self._latest_context_quotes: dict[Instrument, PaperQuote] = {}

    def set_connection_state(self, state: ConnectionState) -> None:
        """Set the provider state used to gate new event qualification."""

        self.connection_state = state

    def process(
        self,
        payload: MarketPayload,
        *,
        processing_time: datetime,
    ) -> MarketEventAssessment:
        """Assess one event without creating execution or mutating P4 state."""

        validate_utc_datetime(processing_time, "processing_time")
        event = payload.event
        identity_key = (event.source, str(event.event_id))
        sequence_key = (event.source, event.instrument)

        if self.connection_state is not ConnectionState.CONNECTED:
            return self._assessment(
                event,
                processing_time,
                status=MarketQualityStatus.BLOCKED,
                event_valid=False,
                context_eligible=False,
                execution_eligible=False,
                diagnostics=(
                    self._diagnostic(
                        MarketQualityCode.PROVIDER_DISCONNECTED,
                        "provider is not connected",
                    ),
                ),
            )

        known_payload = self._identities.get(identity_key)
        if known_payload is not None:
            if known_payload == event.payload_identity:
                return self._assessment(
                    event,
                    processing_time,
                    status=MarketQualityStatus.DUPLICATE,
                    event_valid=True,
                    context_eligible=True,
                    execution_eligible=False,
                    diagnostics=(
                        self._diagnostic(
                            MarketQualityCode.DUPLICATE_IDEMPOTENT,
                            "duplicate event is an idempotent no-op",
                            severity=DiagnosticSeverity.INFO,
                        ),
                    ),
                )
            return self._assessment(
                event,
                processing_time,
                status=MarketQualityStatus.REJECTED,
                event_valid=False,
                context_eligible=False,
                execution_eligible=False,
                diagnostics=(
                    self._diagnostic(
                        MarketQualityCode.IDENTITY_CONFLICT,
                        "event identity was reused with a different payload",
                    ),
                ),
            )

        if event.available_at > processing_time:
            return self._assessment(
                event,
                processing_time,
                status=MarketQualityStatus.REJECTED,
                event_valid=False,
                context_eligible=False,
                execution_eligible=False,
                diagnostics=(
                    self._diagnostic(
                        MarketQualityCode.FUTURE_EVENT,
                        "event is not available yet",
                    ),
                ),
            )
        if processing_time - event.available_at > self.max_age:
            return self._assessment(
                event,
                processing_time,
                status=MarketQualityStatus.REJECTED,
                event_valid=False,
                context_eligible=False,
                execution_eligible=False,
                diagnostics=(
                    self._diagnostic(
                        MarketQualityCode.STALE_EVENT,
                        "event exceeded freshness window",
                    ),
                ),
            )

        payload_diagnostics = self._payload_diagnostics(payload)
        last_sequence = self._last_sequences.get(sequence_key)
        if last_sequence is not None and event.source_sequence <= last_sequence:
            return self._assessment(
                event,
                processing_time,
                status=MarketQualityStatus.REJECTED,
                event_valid=False,
                context_eligible=False,
                execution_eligible=False,
                diagnostics=(
                    self._diagnostic(
                        MarketQualityCode.OUT_OF_ORDER,
                        "event sequence is not increasing",
                    ),
                ),
            )

        gap_diagnostics: list[Diagnostic] = []
        expected_sequence = 1 if last_sequence is None else last_sequence + 1
        if event.source_sequence > expected_sequence:
            self._gap_keys.add(sequence_key)
            gap_diagnostics.append(
                self._diagnostic(
                    MarketQualityCode.SEQUENCE_GAP,
                    (
                        f"expected source sequence {expected_sequence}, "
                        f"received {event.source_sequence}"
                    ),
                )
            )

        self._identities[identity_key] = event.payload_identity
        self._last_sequences[sequence_key] = event.source_sequence
        diagnostics = [*payload_diagnostics, *gap_diagnostics]
        if sequence_key in self._gap_keys:
            diagnostics.append(
                self._diagnostic(
                    MarketQualityCode.GAP_UNVERIFIED,
                    (
                        "execution qualification remains closed until a recovery "
                        "watermark is established"
                    ),
                )
            )

        event_valid = not payload_diagnostics
        context_eligible = event_valid and sequence_key not in self._gap_keys
        execution_eligible = context_eligible
        if isinstance(payload, PaperQuote) and context_eligible:
            self._latest_context_quotes[event.instrument] = payload
        if isinstance(payload, PaperTrade):
            diagnostics.append(
                self._diagnostic(
                    MarketQualityCode.TRADE_CONTEXT_ONLY,
                    "Trade data cannot qualify Bid/Ask execution",
                    severity=DiagnosticSeverity.INFO,
                )
            )
            execution_eligible = False

        if self.calendar is not None and event_valid:
            session = assess_session(
                event.event_time,
                self.calendar,
                trading_status=event.trading_status,
            )
            if session.diagnostic is not None:
                diagnostics.append(session.diagnostic)
            execution_eligible = execution_eligible and session.execution_eligible

        return self._assessment(
            event,
            processing_time,
            status=MarketQualityStatus.BLOCKED
            if not context_eligible
            else MarketQualityStatus.ACCEPTED,
            event_valid=event_valid,
            context_eligible=context_eligible,
            execution_eligible=execution_eligible,
            diagnostics=tuple(diagnostics),
        )

    def recover_gap(
        self,
        source: str,
        instrument: Instrument,
        source_sequence: int,
        available_at: datetime,
    ) -> GapRecoveryWatermark:
        """Install a verified watermark without replaying or fabricating events."""

        source = validate_identifier(source, "source")
        validate_utc_datetime(available_at, "available_at")
        if isinstance(source_sequence, bool) or not isinstance(source_sequence, int):
            raise ContractViolation("source_sequence must be an integer")
        if source_sequence < self._last_sequences.get((source, instrument), -1):
            raise InvalidStateError("recovery watermark cannot move backwards")
        key = (source, instrument)
        watermark = GapRecoveryWatermark(
            source=source,
            instrument=instrument,
            source_sequence=source_sequence,
            available_at=available_at,
        )
        self._last_sequences[key] = source_sequence
        self._gap_keys.discard(key)
        self._watermarks[key] = watermark
        return watermark

    def gap_is_active(self, source: str, instrument: Instrument) -> bool:
        """Return whether a source/instrument gap still blocks qualification."""

        return (source, instrument) in self._gap_keys

    def latest_context_quote(self, instrument: Instrument) -> PaperQuote | None:
        """Return the latest quote admitted to strategy context."""

        return self._latest_context_quotes.get(instrument)

    def _payload_diagnostics(self, payload: MarketPayload) -> list[Diagnostic]:
        diagnostics: list[Diagnostic] = []
        if payload.event.data_quality_status.casefold() != "valid":
            diagnostics.append(
                self._diagnostic(
                    MarketQualityCode.INVALID_QUALITY,
                    "event quality status is not VALID",
                )
            )
        if isinstance(payload, PaperQuote):
            if payload.bid_price <= 0:
                diagnostics.append(
                    self._diagnostic(
                        MarketQualityCode.MISSING_BID,
                        "Bid is missing or non-positive",
                    )
                )
            if payload.ask_price <= 0:
                diagnostics.append(
                    self._diagnostic(
                        MarketQualityCode.MISSING_ASK,
                        "Ask is missing or non-positive",
                    )
                )
            if payload.bid_price > payload.ask_price:
                diagnostics.append(
                    self._diagnostic(
                        MarketQualityCode.CROSSED_MARKET,
                        "Bid is above Ask",
                    )
                )
        return diagnostics

    @staticmethod
    def _diagnostic(
        code: MarketQualityCode,
        message: str,
        *,
        severity: DiagnosticSeverity = DiagnosticSeverity.ERROR,
    ) -> Diagnostic:
        return Diagnostic(code=code.value, message=message, severity=severity)

    @staticmethod
    def _assessment(
        event: MarketEvent,
        processing_time: datetime,
        *,
        status: MarketQualityStatus,
        event_valid: bool,
        context_eligible: bool,
        execution_eligible: bool,
        diagnostics: tuple[Diagnostic, ...],
    ) -> MarketEventAssessment:
        return MarketEventAssessment(
            event_id=str(event.event_id),
            status=status,
            processing_time=processing_time,
            event_valid=event_valid,
            context_eligible=context_eligible,
            execution_eligible=execution_eligible,
            diagnostics=diagnostics,
        )
