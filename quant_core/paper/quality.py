"""Deterministic market-event identity, ordering, and quality gate."""

from dataclasses import dataclass, replace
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


class MarketDataConnectionState(StrEnum):
    """Connection and recovery state for one source/instrument stream."""

    CONNECTED = "connected"
    DISCONNECTED = "disconnected"
    RECOVERY_REQUIRED = "recovery_required"
    RECOVERING = "recovering"
    ACTIVE = "active"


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
    source: str | None = None
    instrument: Instrument | None = None
    payload_identity: str | None = None
    quote_id: str | None = None


@dataclass(frozen=True, slots=True)
class GapRecoveryWatermark:
    """Explicit source watermark established after a verified recovery."""

    source: str
    instrument: Instrument
    source_sequence: int
    available_at: datetime


@dataclass(frozen=True, slots=True)
class _ProcessedEvent:
    """First-result record used to make duplicate processing lossless."""

    payload_identity: str
    assessment: MarketEventAssessment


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
    RECOVERY_REQUIRED = "recovery_required"
    RECOVERING = "recovering"
    INITIAL_SEQUENCE_CONFLICT = "initial_sequence_conflict"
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
        self._default_connection_state = MarketDataConnectionState.ACTIVE
        self._connection_states: dict[
            tuple[str, Instrument], MarketDataConnectionState
        ] = {}
        self._processed: dict[tuple[str, str], _ProcessedEvent] = {}
        self._last_sequences: dict[tuple[str, Instrument], int] = {}
        self._sequence_baselines: dict[tuple[str, Instrument], int] = {}
        self._gap_keys: set[tuple[str, Instrument]] = set()
        self._watermarks: dict[tuple[str, Instrument], GapRecoveryWatermark] = {}
        self._latest_context_quotes: dict[Instrument, PaperQuote] = {}

    @property
    def connection_state(self) -> MarketDataConnectionState:
        """Return the default state used for streams without an override."""

        return self._default_connection_state

    def connection_state_for(
        self,
        source: str,
        instrument: Instrument,
    ) -> MarketDataConnectionState:
        """Return the independent state for one source/instrument stream."""

        source = validate_identifier(source, "source")
        return self._connection_states.get(
            (source, instrument), self._default_connection_state
        )

    def set_connection_state(
        self,
        state: ConnectionState | MarketDataConnectionState,
        *,
        source: str | None = None,
        instrument: Instrument | None = None,
    ) -> None:
        """Set connection state without bypassing the recovery gate.

        A transition from disconnected to connected deliberately becomes
        ``RECOVERY_REQUIRED``.  Only ``recover_gap`` after ``begin_recovery``
        can establish ``ACTIVE``.
        """

        key = self._stream_key(source, instrument)
        requested = self._normalize_connection_state(state)
        if key is None:
            current = self._default_connection_state
            self._default_connection_state = self._transition_state(
                current, requested
            )
            if requested is MarketDataConnectionState.DISCONNECTED:
                for stream_key in self._connection_states:
                    self._connection_states[stream_key] = requested
            elif requested is MarketDataConnectionState.CONNECTED:
                for stream_key, stream_state in self._connection_states.items():
                    self._connection_states[stream_key] = self._transition_state(
                        stream_state, requested
                    )
            return

        current = self._connection_states.get(key, self._default_connection_state)
        self._connection_states[key] = self._transition_state(current, requested)

    def begin_recovery(self, source: str, instrument: Instrument) -> None:
        """Enter RECOVERING for a stream that requires verified recovery."""

        key = self._stream_key(source, instrument)
        assert key is not None
        current = self._state_for_key(key)
        if current is not MarketDataConnectionState.RECOVERY_REQUIRED:
            raise InvalidStateError(
                "stream must be RECOVERY_REQUIRED before recovery begins"
            )
        self._connection_states[key] = MarketDataConnectionState.RECOVERING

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

        previous = self._processed.get(identity_key)
        if previous is not None:
            if previous.payload_identity != event.payload_identity:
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
            return self._duplicate_assessment(
                event,
                processing_time,
                previous.assessment,
            )

        state = self._state_for_key(sequence_key)
        if state is MarketDataConnectionState.DISCONNECTED:
            return self._remember(
                identity_key,
                event,
                self._assessment(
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
                ),
                payload,
            )

        payload_diagnostics = self._payload_diagnostics(payload)
        if event.available_at > processing_time:
            payload_diagnostics.append(
                self._diagnostic(
                    MarketQualityCode.FUTURE_EVENT,
                    "event is not available yet",
                )
            )
        elif processing_time - event.available_at > self.max_age:
            payload_diagnostics.append(
                self._diagnostic(
                    MarketQualityCode.STALE_EVENT,
                    "event exceeded freshness window",
                )
            )

        event_valid = not payload_diagnostics
        sequence_diagnostics: list[Diagnostic] = []
        last_sequence = self._last_sequences.get(sequence_key)
        if last_sequence is not None:
            if event.source_sequence <= last_sequence:
                assessment = self._assessment(
                    event,
                    processing_time,
                    status=MarketQualityStatus.REJECTED,
                    event_valid=False,
                    context_eligible=False,
                    execution_eligible=False,
                    diagnostics=tuple(
                        [
                            *payload_diagnostics,
                            self._diagnostic(
                                MarketQualityCode.OUT_OF_ORDER,
                                "event sequence is not increasing",
                            ),
                        ]
                    ),
                )
                return self._remember(identity_key, event, assessment, payload)
            expected_sequence = last_sequence + 1
            if event.source_sequence > expected_sequence:
                self._gap_keys.add(sequence_key)
                sequence_diagnostics.append(
                    self._diagnostic(
                        MarketQualityCode.SEQUENCE_GAP,
                        (
                            f"expected source sequence {expected_sequence}, "
                            f"received {event.source_sequence}"
                        ),
                    )
                )
        elif event_valid:
            self._sequence_baselines[sequence_key] = event.source_sequence

        if event_valid:
            self._last_sequences[sequence_key] = event.source_sequence

        diagnostics = [*payload_diagnostics, *sequence_diagnostics]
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
        if state is MarketDataConnectionState.RECOVERY_REQUIRED:
            diagnostics.append(
                self._diagnostic(
                    MarketQualityCode.RECOVERY_REQUIRED,
                    "provider reconnect requires verified recovery",
                )
            )
        elif state is MarketDataConnectionState.RECOVERING:
            diagnostics.append(
                self._diagnostic(
                    MarketQualityCode.RECOVERING,
                    "provider recovery is not complete",
                )
            )

        context_eligible = (
            event_valid
            and sequence_key not in self._gap_keys
            and state is MarketDataConnectionState.ACTIVE
        )
        execution_eligible = context_eligible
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

        if isinstance(payload, PaperQuote) and context_eligible:
            self._latest_context_quotes[event.instrument] = payload

        assessment = self._assessment(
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
        return self._remember(identity_key, event, assessment, payload)

    def recover_gap(
        self,
        source: str,
        instrument: Instrument,
        source_sequence: int,
        available_at: datetime,
    ) -> GapRecoveryWatermark:
        """Install a verified watermark without replaying or fabricating events.

        A disconnected stream must first pass through ``begin_recovery``.
        Recovery is stream-local and only the verified watermark can return
        that stream to ``ACTIVE``.
        """

        source = validate_identifier(source, "source")
        validate_utc_datetime(available_at, "available_at")
        if isinstance(source_sequence, bool) or not isinstance(source_sequence, int):
            raise ContractViolation("source_sequence must be an integer")
        if source_sequence < 0:
            raise ContractViolation("source_sequence must be non-negative")
        key = (source, instrument)
        current_state = self._state_for_key(key)
        if current_state is MarketDataConnectionState.RECOVERY_REQUIRED:
            raise InvalidStateError("begin_recovery is required before validation")
        if current_state is MarketDataConnectionState.DISCONNECTED:
            raise InvalidStateError("disconnected stream cannot be recovered")
        if current_state is MarketDataConnectionState.ACTIVE and key not in self._gap_keys:
            raise InvalidStateError("no gap or recovery is pending for this stream")
        if source_sequence < self._last_sequences.get(key, -1):
            raise InvalidStateError("recovery watermark cannot move backwards")
        watermark = GapRecoveryWatermark(
            source=source,
            instrument=instrument,
            source_sequence=source_sequence,
            available_at=available_at,
        )
        self._sequence_baselines.setdefault(key, source_sequence)
        self._last_sequences[key] = source_sequence
        self._gap_keys.discard(key)
        self._watermarks[key] = watermark
        self._connection_states[key] = MarketDataConnectionState.ACTIVE
        return watermark

    def set_initial_sequence(
        self,
        source: str,
        instrument: Instrument,
        source_sequence: int,
    ) -> None:
        """Set a verified initial sequence watermark before first observation."""

        source = validate_identifier(source, "source")
        if isinstance(source_sequence, bool) or not isinstance(source_sequence, int):
            raise ContractViolation("source_sequence must be an integer")
        if source_sequence < 0:
            raise ContractViolation("source_sequence must be non-negative")
        key = (source, instrument)
        existing = self._sequence_baselines.get(key)
        if existing is not None and existing != source_sequence:
            raise InvalidStateError(
                "initial sequence baseline conflicts with the existing baseline"
            )
        if key in self._last_sequences and self._last_sequences[key] != source_sequence:
            raise InvalidStateError(
                "initial sequence baseline conflicts with observed sequence"
            )
        self._sequence_baselines[key] = source_sequence
        self._last_sequences[key] = source_sequence

    def gap_is_active(self, source: str, instrument: Instrument) -> bool:
        """Return whether a source/instrument gap still blocks qualification."""

        return (source, instrument) in self._gap_keys

    def latest_context_quote(self, instrument: Instrument) -> PaperQuote | None:
        """Return the latest quote admitted to strategy context."""

        return self._latest_context_quotes.get(instrument)

    def _remember(
        self,
        identity_key: tuple[str, str],
        event: MarketEvent,
        assessment: MarketEventAssessment,
        payload: MarketPayload | None = None,
    ) -> MarketEventAssessment:
        if isinstance(payload, PaperQuote):
            assessment = replace(assessment, quote_id=str(payload.quote_id))
        self._processed[identity_key] = _ProcessedEvent(
            payload_identity=event.payload_identity,
            assessment=assessment,
        )
        return assessment

    def _duplicate_assessment(
        self,
        event: MarketEvent,
        processing_time: datetime,
        original: MarketEventAssessment,
    ) -> MarketEventAssessment:
        """Return duplicate status while preserving the first result flags."""

        diagnostics = (
            self._diagnostic(
                MarketQualityCode.DUPLICATE_IDEMPOTENT,
                "duplicate event is an idempotent no-op",
                severity=DiagnosticSeverity.INFO,
            ),
            *original.diagnostics,
        )
        assessment = self._assessment(
            event,
            processing_time,
            status=MarketQualityStatus.DUPLICATE,
            event_valid=original.event_valid,
            context_eligible=original.context_eligible,
            execution_eligible=original.execution_eligible,
            diagnostics=diagnostics,
        )
        return replace(
            assessment,
            source=original.source,
            instrument=original.instrument,
            payload_identity=original.payload_identity,
            quote_id=original.quote_id,
        )

    @staticmethod
    def _normalize_connection_state(
        state: ConnectionState | MarketDataConnectionState,
    ) -> MarketDataConnectionState:
        if state is ConnectionState.DISCONNECTED:
            return MarketDataConnectionState.DISCONNECTED
        if state is ConnectionState.CONNECTED:
            return MarketDataConnectionState.CONNECTED
        if isinstance(state, MarketDataConnectionState):
            return state
        raise ContractViolation("unsupported market data connection state")

    @staticmethod
    def _transition_state(
        current: MarketDataConnectionState,
        requested: MarketDataConnectionState,
    ) -> MarketDataConnectionState:
        if requested is MarketDataConnectionState.DISCONNECTED:
            return requested
        if requested is MarketDataConnectionState.CONNECTED:
            if current is MarketDataConnectionState.DISCONNECTED:
                return MarketDataConnectionState.RECOVERY_REQUIRED
            if current in {
                MarketDataConnectionState.RECOVERY_REQUIRED,
                MarketDataConnectionState.RECOVERING,
            }:
                return current
            return MarketDataConnectionState.ACTIVE
        if requested is MarketDataConnectionState.ACTIVE:
            raise InvalidStateError("ACTIVE requires a verified recovery operation")
        if requested in {
            MarketDataConnectionState.RECOVERY_REQUIRED,
            MarketDataConnectionState.RECOVERING,
        }:
            raise InvalidStateError("use the explicit recovery operation")
        raise ContractViolation("unsupported market data connection transition")

    @staticmethod
    def _stream_key(
        source: str | None,
        instrument: Instrument | None,
    ) -> tuple[str, Instrument] | None:
        if (source is None) != (instrument is None):
            raise ContractViolation("source and instrument must be supplied together")
        if source is None or instrument is None:
            return None
        return validate_identifier(source, "source"), instrument

    def _state_for_key(
        self,
        key: tuple[str, Instrument],
    ) -> MarketDataConnectionState:
        return self._connection_states.get(key, self._default_connection_state)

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
            source=event.source,
            instrument=event.instrument,
            payload_identity=event.payload_identity,
        )
