"""Deterministic quote qualification and paper execution pricing.

This module produces an immutable execution decision only. It does not create
fills, reserve account resources, mutate orders, or persist any result.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from enum import StrEnum
from typing import Protocol

from quant_core.backtesting.costs import CostModelIdentity
from quant_core.data.contracts import Instrument
from quant_core.paper.market_events import PaperQuote
from quant_core.paper.orders import PaperOrderIntent, PaperOrderSide
from quant_core.paper.quality import MarketDataConnectionState, MarketEventAssessment
from quant_core.paper.types import (
    ConnectionState,
    Diagnostic,
    DiagnosticSeverity,
    QuoteId,
    validate_decimal,
    validate_utc_datetime,
)


class ExecutionDecisionStatus(StrEnum):
    """Decision categories for a quote-driven paper execution policy."""

    ELIGIBLE = "eligible"
    REJECTED = "rejected"


class ExecutionDiagnosticCode(StrEnum):
    """Stable diagnostics emitted by quote validation and pricing."""

    INSTRUMENT_MISMATCH = "quote_instrument_mismatch"
    PROVIDER_NOT_ACTIVE = "provider_not_active"
    QUALITY_GATE_BLOCKED = "quality_gate_blocked"
    INVALID_QUALITY = "invalid_quality"
    MISSING_BID = "missing_bid"
    MISSING_ASK = "missing_ask"
    CROSSED_QUOTE = "crossed_quote"
    FUTURE_QUOTE = "future_quote"
    STALE_QUOTE = "stale_quote"
    INVALID_COMMISSION = "invalid_commission"
    INVALID_SLIPPAGE = "invalid_slippage"


class CommissionModel(Protocol):
    """Structural commission model contract for paper execution."""

    @property
    def identity(self) -> CostModelIdentity:
        """Return the versioned model identity used for audit."""

        ...

    def calculate(
        self,
        *,
        side: PaperOrderSide,
        quantity: Decimal,
        execution_price: Decimal,
    ) -> Decimal:
        """Return one commission amount in the identity currency."""

        ...


class SlippageModel(Protocol):
    """Structural adverse-slippage model contract for paper execution."""

    @property
    def identity(self) -> CostModelIdentity:
        """Return the versioned model identity used for audit."""

        ...

    def apply(self, *, side: PaperOrderSide, reference_price: Decimal) -> Decimal:
        """Return one adverse execution price."""

        ...


@dataclass(frozen=True, slots=True)
class ZeroCommissionModel(CommissionModel):
    """Approved zero-USD commission model for the first paper version."""

    currency: str = "USD"
    model_version: str = "1.0.0"

    def __post_init__(self) -> None:
        """Validate the explicit commission identity."""

        currency = self.currency.strip().upper()
        if len(currency) != 3 or not currency.isalpha():
            raise ValueError("commission currency must be a three-letter code")
        if not self.model_version.strip():
            raise ValueError("commission model version must not be empty")
        object.__setattr__(self, "currency", currency)

    @property
    def identity(self) -> CostModelIdentity:
        """Return the versioned zero-commission identity."""

        return CostModelIdentity(
            name="zero_commission",
            version=self.model_version,
            currency=self.currency,
        )

    def calculate(
        self,
        *,
        side: PaperOrderSide,
        quantity: Decimal,
        execution_price: Decimal,
    ) -> Decimal:
        """Return zero after validating the candidate trade inputs."""

        del side
        validate_decimal(quantity, "quantity")
        validate_decimal(execution_price, "execution_price")
        return Decimal("0")


@dataclass(frozen=True, slots=True)
class BasisPointSlippageModel(SlippageModel):
    """Adverse Decimal slippage with the approved 10 bps default."""

    basis_points: Decimal = Decimal("10")
    model_version: str = "1.0.0"

    def __post_init__(self) -> None:
        """Require finite non-negative bps below 100 percent."""

        if not isinstance(self.basis_points, Decimal):
            raise TypeError("basis_points must use Decimal")
        if not self.basis_points.is_finite() or self.basis_points < Decimal("0"):
            raise ValueError("basis_points must be finite and non-negative")
        if self.basis_points >= Decimal("10000"):
            raise ValueError("basis_points must be less than 10000")
        if not self.model_version.strip():
            raise ValueError("slippage model version must not be empty")

    @property
    def identity(self) -> CostModelIdentity:
        """Return the versioned bps-slippage identity."""

        return CostModelIdentity(
            name="paper_basis_point_slippage",
            version=self.model_version,
            parameters=(("basis_points", format(self.basis_points, "f")),),
        )

    def apply(self, *, side: PaperOrderSide, reference_price: Decimal) -> Decimal:
        """Apply adverse slippage once without binary floating point."""

        validate_decimal(reference_price, "reference_price")
        rate = self.basis_points / Decimal("10000")
        if side is PaperOrderSide.BUY:
            return reference_price * (Decimal("1") + rate)
        if side is PaperOrderSide.SELL:
            return reference_price * (Decimal("1") - rate)
        raise ValueError("unsupported order side")


@dataclass(frozen=True, slots=True)
class ExecutionDecision:
    """Immutable quote qualification and candidate pricing result."""

    status: ExecutionDecisionStatus
    quote_id: QuoteId | None = None
    diagnostic: Diagnostic | None = None
    instrument: Instrument | None = None
    side: PaperOrderSide | None = None
    quantity: Decimal | None = None
    reference_price: Decimal | None = None
    execution_price: Decimal | None = None
    commission: Decimal | None = None
    commission_currency: str | None = None
    commission_model: CostModelIdentity | None = None
    slippage_model: CostModelIdentity | None = None
    quote_event_time: datetime | None = None
    quote_available_at: datetime | None = None
    processing_time: datetime | None = None
    execution_policy_version: str | None = None
    unlimited_simulated_liquidity: bool = True

    def __post_init__(self) -> None:
        """Validate the distinction between rejected and eligible decisions."""

        if self.status is ExecutionDecisionStatus.ELIGIBLE:
            metadata = (
                self.instrument,
                self.side,
                self.quantity,
                self.reference_price,
                self.execution_price,
                self.commission,
                self.commission_currency,
                self.commission_model,
                self.slippage_model,
                self.quote_event_time,
                self.quote_available_at,
                self.processing_time,
                self.execution_policy_version,
            )
            if all(value is None for value in metadata):
                return
            if any(value is None for value in metadata):
                raise ValueError("eligible decision is missing execution metadata")
            assert self.instrument is not None
            assert self.side is not None
            assert self.quantity is not None
            assert self.reference_price is not None
            assert self.execution_price is not None
            assert self.commission is not None
            assert self.quote_event_time is not None
            assert self.quote_available_at is not None
            assert self.processing_time is not None
            validate_decimal(self.reference_price, "reference_price")
            validate_decimal(self.execution_price, "execution_price")
            validate_decimal(self.quantity, "quantity")
            validate_decimal(self.commission, "commission", allow_zero=True)
            validate_utc_datetime(self.quote_event_time, "quote_event_time")
            validate_utc_datetime(self.quote_available_at, "quote_available_at")
            validate_utc_datetime(self.processing_time, "processing_time")
            if self.commission_currency is None:
                raise ValueError("commission_currency must be a three-letter code")
            currency = self.commission_currency.strip().upper()
            if len(currency) != 3 or not currency.isalpha():
                raise ValueError("commission_currency must be a three-letter code")
            assert self.commission_model is not None
            if self.commission_model.currency != currency:
                raise ValueError("commission currency must match model identity")
            object.__setattr__(self, "commission_currency", currency)
            if self.execution_policy_version is None or not self.execution_policy_version.strip():
                raise ValueError("execution_policy_version must not be empty")
            object.__setattr__(
                self,
                "execution_policy_version",
                self.execution_policy_version.strip(),
            )
        elif self.status is not ExecutionDecisionStatus.REJECTED:
            raise ValueError("unsupported execution decision status")


class QuoteExecutionPolicy:
    """Validate quotes, choose the newest eligible quote, and price a candidate."""

    def __init__(
        self,
        *,
        commission_model: CommissionModel | None = None,
        slippage_model: SlippageModel | None = None,
        max_age: timedelta = timedelta(seconds=3),
        connection_state: MarketDataConnectionState = MarketDataConnectionState.ACTIVE,
        execution_policy_version: str = "1.0.0",
    ) -> None:
        """Create a deterministic policy with approved version-one defaults."""

        if max_age != timedelta(seconds=3):
            raise ValueError("P5-03-03 quote freshness is fixed at three seconds")
        if not execution_policy_version.strip():
            raise ValueError("execution_policy_version must not be empty")
        self.commission_model = commission_model or ZeroCommissionModel()
        self.slippage_model = slippage_model or BasisPointSlippageModel()
        self.max_age = max_age
        self.connection_state = connection_state
        self.execution_policy_version = execution_policy_version.strip()

    def evaluate(
        self,
        intent: PaperOrderIntent,
        quote: PaperQuote,
        processing_time: datetime,
        *,
        connection_state: MarketDataConnectionState | ConnectionState | None = None,
        quality_assessment: MarketEventAssessment | None = None,
    ) -> ExecutionDecision:
        """Return one immutable candidate decision without creating a Fill."""

        state = connection_state or self.connection_state
        diagnostic = self._validate_quote(
            intent,
            quote,
            processing_time,
            state,
            quality_assessment,
        )
        if diagnostic is not None:
            return _rejected(quote.quote_id, diagnostic)

        reference_price = (
            quote.ask_price if intent.side is PaperOrderSide.BUY else quote.bid_price
        )
        try:
            execution_price = self.slippage_model.apply(
                side=intent.side,
                reference_price=reference_price,
            )
        except (TypeError, ValueError):
            return _rejected(
                quote.quote_id,
                _diagnostic(
                    ExecutionDiagnosticCode.INVALID_SLIPPAGE,
                    "slippage model rejected the Decimal reference price",
                ),
            )
        if (
            not isinstance(execution_price, Decimal)
            or not execution_price.is_finite()
            or execution_price <= Decimal("0")
            or (intent.side is PaperOrderSide.BUY and execution_price < reference_price)
            or (intent.side is PaperOrderSide.SELL and execution_price > reference_price)
        ):
            return _rejected(
                quote.quote_id,
                _diagnostic(
                    ExecutionDiagnosticCode.INVALID_SLIPPAGE,
                    "slippage must produce a finite adverse Decimal price",
                ),
            )
        try:
            commission = self.commission_model.calculate(
                side=intent.side,
                quantity=intent.quantity,
                execution_price=execution_price,
            )
            commission_identity = self.commission_model.identity
        except (TypeError, ValueError):
            return _rejected(
                quote.quote_id,
                _diagnostic(
                    ExecutionDiagnosticCode.INVALID_COMMISSION,
                    "commission model rejected the candidate trade",
                ),
            )
        if (
            not isinstance(commission, Decimal)
            or not commission.is_finite()
            or commission < Decimal("0")
            or commission_identity.currency is None
        ):
            return _rejected(
                quote.quote_id,
                _diagnostic(
                    ExecutionDiagnosticCode.INVALID_COMMISSION,
                    "commission must be finite, non-negative Decimal in a currency",
                ),
            )
        return ExecutionDecision(
            status=ExecutionDecisionStatus.ELIGIBLE,
            quote_id=quote.quote_id,
            instrument=intent.instrument,
            side=intent.side,
            quantity=intent.quantity,
            reference_price=reference_price,
            execution_price=execution_price,
            commission=commission,
            commission_currency=commission_identity.currency,
            commission_model=commission_identity,
            slippage_model=self.slippage_model.identity,
            quote_event_time=quote.event.event_time,
            quote_available_at=quote.event.available_at,
            processing_time=processing_time,
            execution_policy_version=self.execution_policy_version,
        )

    def select_quote(
        self,
        intent: PaperOrderIntent,
        quotes: Iterable[PaperQuote],
        processing_time: datetime,
        *,
        connection_state: MarketDataConnectionState | ConnectionState | None = None,
        quality_assessments: dict[QuoteId, MarketEventAssessment] | None = None,
    ) -> ExecutionDecision:
        """Select the newest valid quote and calculate costs once for it."""

        candidates: list[PaperQuote] = []
        rejections: list[tuple[PaperQuote, Diagnostic]] = []
        state = connection_state or self.connection_state
        for quote in quotes:
            assessment = (
                None
                if quality_assessments is None
                else quality_assessments.get(quote.quote_id)
            )
            diagnostic = self._validate_quote(
                intent, quote, processing_time, state, assessment
            )
            if diagnostic is None:
                candidates.append(quote)
            else:
                rejections.append((quote, diagnostic))
        if not candidates:
            if rejections:
                rejected_quote, diagnostic = max(
                    rejections,
                    key=lambda item: (
                        item[0].event.event_time,
                        item[0].event.available_at,
                        str(item[0].quote_id),
                    ),
                )
                return _rejected(rejected_quote.quote_id, diagnostic)
            return _rejected(
                None,
                _diagnostic(
                    ExecutionDiagnosticCode.QUALITY_GATE_BLOCKED,
                    "no quote satisfied the execution eligibility policy",
                ),
            )
        selected = max(
            candidates,
            key=lambda quote: (
                quote.event.event_time,
                quote.event.available_at,
                str(quote.quote_id),
            ),
        )
        assessment = (
            None
            if quality_assessments is None
            else quality_assessments.get(selected.quote_id)
        )
        return self.evaluate(
            intent,
            selected,
            processing_time,
            connection_state=state,
            quality_assessment=assessment,
        )

    def validate_quote(
        self,
        intent: PaperOrderIntent,
        quote: PaperQuote,
        processing_time: datetime,
        *,
        connection_state: MarketDataConnectionState | ConnectionState | None = None,
        quality_assessment: MarketEventAssessment | None = None,
    ) -> Diagnostic | None:
        """Validate one quote without calculating commission or slippage.

        Coordinators use this second, cost-free check when execution is
        delayed after the acceptance-time decision.  It preserves the same
        freshness and point-in-time rules without repricing the candidate.
        """

        return self._validate_quote(
            intent,
            quote,
            processing_time,
            connection_state or self.connection_state,
            quality_assessment,
        )

    def _validate_quote(
        self,
        intent: PaperOrderIntent,
        quote: PaperQuote,
        processing_time: datetime,
        connection_state: MarketDataConnectionState | ConnectionState,
        quality_assessment: MarketEventAssessment | None,
    ) -> Diagnostic | None:
        validate_utc_datetime(processing_time, "processing_time")
        if quote.event.instrument != intent.instrument:
            return _diagnostic(
                ExecutionDiagnosticCode.INSTRUMENT_MISMATCH,
                "quote instrument does not match order instrument",
            )
        if not _is_active(connection_state):
            return _diagnostic(
                ExecutionDiagnosticCode.PROVIDER_NOT_ACTIVE,
                "provider stream is not in ACTIVE state",
            )
        if quality_assessment is not None:
            if quality_assessment.event_id != str(quote.event.event_id):
                return _diagnostic(
                    ExecutionDiagnosticCode.QUALITY_GATE_BLOCKED,
                    "quality assessment does not belong to the quote event",
                )
            if not (
                quality_assessment.event_valid
                and quality_assessment.context_eligible
                and quality_assessment.execution_eligible
            ):
                return _assessment_diagnostic(quality_assessment)
        if quote.event.data_quality_status.upper() != "VALID":
            return _diagnostic(
                ExecutionDiagnosticCode.INVALID_QUALITY,
                "quote data quality status is not VALID",
            )
        if quote.bid_price <= Decimal("0"):
            return _diagnostic(
                ExecutionDiagnosticCode.MISSING_BID,
                "quote Bid is missing or not positive",
            )
        if quote.ask_price <= Decimal("0"):
            return _diagnostic(
                ExecutionDiagnosticCode.MISSING_ASK,
                "quote Ask is missing or not positive",
            )
        if quote.bid_price > quote.ask_price:
            return _diagnostic(
                ExecutionDiagnosticCode.CROSSED_QUOTE,
                "quote Bid must not exceed Ask",
            )
        if quote.event.event_time > processing_time or quote.event.available_at > processing_time:
            return _diagnostic(
                ExecutionDiagnosticCode.FUTURE_QUOTE,
                "quote event or availability is in the future",
            )
        if processing_time - quote.event.available_at > self.max_age:
            return _diagnostic(
                ExecutionDiagnosticCode.STALE_QUOTE,
                "quote exceeded the maximum freshness window",
            )
        return None


def _is_active(state: MarketDataConnectionState | ConnectionState) -> bool:
    """Require the verified stream-local ACTIVE state."""

    return state is MarketDataConnectionState.ACTIVE


def _rejected(quote_id: QuoteId | None, diagnostic: Diagnostic) -> ExecutionDecision:
    return ExecutionDecision(
        status=ExecutionDecisionStatus.REJECTED,
        quote_id=quote_id,
        diagnostic=diagnostic,
        unlimited_simulated_liquidity=True,
    )


def _assessment_diagnostic(assessment: MarketEventAssessment) -> Diagnostic:
    for diagnostic in assessment.diagnostics:
        if diagnostic.severity is not DiagnosticSeverity.INFO:
            mapped_code = {
                "crossed_market": ExecutionDiagnosticCode.CROSSED_QUOTE.value,
                "future_event": ExecutionDiagnosticCode.FUTURE_QUOTE.value,
                "stale_event": ExecutionDiagnosticCode.STALE_QUOTE.value,
                "provider_disconnected": ExecutionDiagnosticCode.PROVIDER_NOT_ACTIVE.value,
                "recovery_required": ExecutionDiagnosticCode.PROVIDER_NOT_ACTIVE.value,
                "recovering": ExecutionDiagnosticCode.PROVIDER_NOT_ACTIVE.value,
            }.get(diagnostic.code, diagnostic.code)
            if mapped_code != diagnostic.code:
                return Diagnostic(
                    code=mapped_code,
                    message=diagnostic.message,
                    severity=diagnostic.severity,
                    event_id=diagnostic.event_id,
                    details=diagnostic.details,
                )
            return diagnostic
    return _diagnostic(
        ExecutionDiagnosticCode.QUALITY_GATE_BLOCKED,
        "quality gate did not qualify the quote for execution",
    )


def _diagnostic(code: str | ExecutionDiagnosticCode, message: str) -> Diagnostic:
    return Diagnostic(code=str(code), message=message, severity=DiagnosticSeverity.ERROR)


QuoteEligibilityPolicy = QuoteExecutionPolicy
