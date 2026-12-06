"""Immutable Paper Fill facts, candidate conversion, and in-memory idempotency."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from enum import StrEnum

from quant_core.backtesting.costs import CostModelIdentity
from quant_core.data.contracts import Instrument
from quant_core.paper.errors import ContractViolation, IdentityConflictError
from quant_core.paper.execution import ExecutionDecision, ExecutionDecisionStatus
from quant_core.paper.orders import PaperOrderIntent, PaperOrderSide
from quant_core.paper.types import (
    AccountId,
    Diagnostic,
    DiagnosticSeverity,
    FillId,
    OrderId,
    QuoteId,
    StrategyRunId,
    validate_decimal,
    validate_identifier,
    validate_utc_datetime,
)

_MAX_QUOTE_AGE = timedelta(seconds=3)


@dataclass(frozen=True, slots=True)
class PaperFillCandidate:
    """Immutable candidate derived from one accepted execution decision.

    A candidate is not a submitted PaperFill. It has no registry or account
    side effect until explicitly materialized and registered.
    """

    fill_id: FillId
    order_id: OrderId
    account_id: AccountId
    strategy_run_id: StrategyRunId
    instrument: Instrument
    side: PaperOrderSide
    quantity: Decimal
    reference_price: Decimal
    execution_price: Decimal
    commission: Decimal
    commission_currency: str
    quote_id: QuoteId
    quote_event_time: datetime
    quote_available_at: datetime
    accepted_at: datetime
    executed_at: datetime
    slippage_model_identity: CostModelIdentity
    commission_model_identity: CostModelIdentity
    execution_policy_version: str

    def __post_init__(self) -> None:
        """Validate all immutable candidate identity, cost and time fields."""

        _validate_fill_fields(
            fill_id=self.fill_id,
            order_id=self.order_id,
            account_id=self.account_id,
            strategy_run_id=self.strategy_run_id,
            instrument=self.instrument,
            side=self.side,
            quantity=self.quantity,
            reference_price=self.reference_price,
            execution_price=self.execution_price,
            commission=self.commission,
            commission_currency=self.commission_currency,
            quote_id=self.quote_id,
            quote_event_time=self.quote_event_time,
            quote_available_at=self.quote_available_at,
            accepted_at=self.accepted_at,
            executed_at=self.executed_at,
            slippage_model_identity=self.slippage_model_identity,
            commission_model_identity=self.commission_model_identity,
            execution_policy_version=self.execution_policy_version,
        )
        _normalize_fill_identity_fields(self)

    def materialize(self) -> PaperFill:
        """Create a PaperFill value without registering or changing any state."""

        return PaperFill(
            fill_id=self.fill_id,
            order_id=self.order_id,
            account_id=self.account_id,
            strategy_run_id=self.strategy_run_id,
            instrument=self.instrument,
            side=self.side,
            quantity=self.quantity,
            reference_price=self.reference_price,
            execution_price=self.execution_price,
            commission=self.commission,
            commission_currency=self.commission_currency,
            quote_id=self.quote_id,
            quote_event_time=self.quote_event_time,
            quote_available_at=self.quote_available_at,
            accepted_at=self.accepted_at,
            executed_at=self.executed_at,
            slippage_model_identity=self.slippage_model_identity,
            commission_model_identity=self.commission_model_identity,
            execution_policy_version=self.execution_policy_version,
        )


@dataclass(frozen=True, slots=True)
class PaperFill:
    """Immutable Paper Fill fact; it does not mutate an order or account."""

    fill_id: FillId
    order_id: OrderId
    account_id: AccountId
    strategy_run_id: StrategyRunId
    instrument: Instrument
    side: PaperOrderSide
    quantity: Decimal
    reference_price: Decimal
    execution_price: Decimal
    commission: Decimal
    commission_currency: str
    quote_id: QuoteId
    quote_event_time: datetime
    quote_available_at: datetime
    accepted_at: datetime
    executed_at: datetime
    slippage_model_identity: CostModelIdentity
    commission_model_identity: CostModelIdentity
    execution_policy_version: str

    def __post_init__(self) -> None:
        """Validate the submitted immutable fact independently of its source."""

        _validate_fill_fields(
            fill_id=self.fill_id,
            order_id=self.order_id,
            account_id=self.account_id,
            strategy_run_id=self.strategy_run_id,
            instrument=self.instrument,
            side=self.side,
            quantity=self.quantity,
            reference_price=self.reference_price,
            execution_price=self.execution_price,
            commission=self.commission,
            commission_currency=self.commission_currency,
            quote_id=self.quote_id,
            quote_event_time=self.quote_event_time,
            quote_available_at=self.quote_available_at,
            accepted_at=self.accepted_at,
            executed_at=self.executed_at,
            slippage_model_identity=self.slippage_model_identity,
            commission_model_identity=self.commission_model_identity,
            execution_policy_version=self.execution_policy_version,
        )
        _normalize_fill_identity_fields(self)


class FillRegistryStatus(StrEnum):
    """Outcome of registering an immutable fill fact in memory."""

    ACCEPTED = "accepted"
    DUPLICATE = "duplicate"


@dataclass(frozen=True, slots=True)
class FillRegistryResult:
    """Immutable registration outcome; no outcome implies account settlement."""

    status: FillRegistryStatus
    fill: PaperFill
    diagnostic: Diagnostic | None = None


class InMemoryFillRegistry:
    """Process-local fill identity registry with no persistence guarantees."""

    def __init__(self) -> None:
        """Create an empty registry for pure contract and idempotency tests."""

        self._fills_by_id: dict[FillId, PaperFill] = {}
        self._fills_by_order: dict[OrderId, FillId] = {}

    def register(self, fill: PaperFill) -> FillRegistryResult:
        """Register one fill or return a duplicate without changing state."""

        if not isinstance(fill, PaperFill):
            raise ContractViolation("fill registry requires PaperFill")
        existing = self._fills_by_id.get(fill.fill_id)
        if existing is not None:
            if existing != fill:
                raise IdentityConflictError("fill_id was reused with different content")
            return FillRegistryResult(
                status=FillRegistryStatus.DUPLICATE,
                fill=existing,
                diagnostic=_diagnostic("duplicate_fill", "fill was already registered"),
            )
        existing_fill_id = self._fills_by_order.get(fill.order_id)
        if existing_fill_id is not None:
            raise IdentityConflictError(
                "one order cannot have two different successful PaperFill facts"
            )
        self._fills_by_id[fill.fill_id] = fill
        self._fills_by_order[fill.order_id] = fill.fill_id
        return FillRegistryResult(status=FillRegistryStatus.ACCEPTED, fill=fill)

    def register_candidate(self, candidate: PaperFillCandidate) -> FillRegistryResult:
        """Explicitly materialize and register a candidate as a fill fact."""

        if not isinstance(candidate, PaperFillCandidate):
            raise ContractViolation("fill registry requires PaperFillCandidate")
        return self.register(candidate.materialize())

    def get(self, fill_id: FillId) -> PaperFill | None:
        """Return one immutable fill snapshot, if registered."""

        return self._fills_by_id.get(fill_id)

    def fills(self) -> tuple[PaperFill, ...]:
        """Return deterministic immutable fill snapshots."""

        return tuple(self._fills_by_id[key] for key in sorted(self._fills_by_id, key=str))


def paper_fill_candidate_from_execution(
    intent: PaperOrderIntent,
    decision: ExecutionDecision,
    *,
    accepted_at: datetime,
    executed_at: datetime,
    fill_id: FillId | None = None,
) -> PaperFillCandidate:
    """Convert one eligible decision to a candidate without reapplying costs."""

    if not isinstance(intent, PaperOrderIntent):
        raise ContractViolation("fill conversion requires PaperOrderIntent")
    if decision.status is not ExecutionDecisionStatus.ELIGIBLE:
        raise ContractViolation("rejected execution decisions cannot create fills")
    validate_utc_datetime(accepted_at, "accepted_at")
    validate_utc_datetime(executed_at, "executed_at")
    fields = (
        decision.quote_id,
        decision.instrument,
        decision.side,
        decision.quantity,
        decision.reference_price,
        decision.execution_price,
        decision.commission,
        decision.commission_currency,
        decision.commission_model,
        decision.slippage_model,
        decision.quote_event_time,
        decision.quote_available_at,
        decision.processing_time,
        decision.execution_policy_version,
    )
    if any(value is None for value in fields):
        raise ContractViolation("eligible execution decision lacks fill metadata")
    assert decision.quote_id is not None
    assert decision.instrument is not None
    assert decision.side is not None
    assert decision.quantity is not None
    assert decision.reference_price is not None
    assert decision.execution_price is not None
    assert decision.commission is not None
    assert decision.commission_currency is not None
    assert decision.commission_model is not None
    assert decision.slippage_model is not None
    assert decision.quote_event_time is not None
    assert decision.quote_available_at is not None
    assert decision.processing_time is not None
    assert decision.execution_policy_version is not None
    if decision.instrument != intent.instrument:
        raise ContractViolation("execution instrument does not match order instrument")
    if decision.side is not intent.side:
        raise ContractViolation("execution side does not match order side")
    if decision.quantity != intent.quantity:
        raise ContractViolation("execution quantity does not match order quantity")
    if executed_at < accepted_at or executed_at < decision.processing_time:
        raise ContractViolation("executed_at must not precede order acceptance")
    if decision.quote_event_time > decision.quote_available_at:
        raise ContractViolation("quote event time must not follow quote availability")
    if decision.quote_available_at > executed_at:
        raise ContractViolation("quote was not available at execution time")
    if executed_at - decision.quote_available_at > _MAX_QUOTE_AGE:
        raise ContractViolation("quote exceeded the three-second freshness boundary")
    if intent.side is PaperOrderSide.BUY and decision.execution_price < decision.reference_price:
        raise ContractViolation("BUY execution price cannot be below Ask reference")
    if intent.side is PaperOrderSide.SELL and decision.execution_price > decision.reference_price:
        raise ContractViolation("SELL execution price cannot exceed Bid reference")
    generated_fill_id = fill_id or generate_paper_fill_id(
        order_id=intent.order_id,
        account_id=intent.account_id,
        strategy_run_id=intent.strategy_run_id,
        instrument=intent.instrument,
        side=intent.side,
        quantity=decision.quantity,
        reference_price=decision.reference_price,
        execution_price=decision.execution_price,
        commission=decision.commission,
        commission_currency=decision.commission_currency,
        quote_id=decision.quote_id,
        quote_event_time=decision.quote_event_time,
        quote_available_at=decision.quote_available_at,
        accepted_at=accepted_at,
        executed_at=executed_at,
        slippage_model_identity=decision.slippage_model,
        commission_model_identity=decision.commission_model,
        execution_policy_version=decision.execution_policy_version,
    )
    return PaperFillCandidate(
        fill_id=generated_fill_id,
        order_id=intent.order_id,
        account_id=intent.account_id,
        strategy_run_id=intent.strategy_run_id,
        instrument=intent.instrument,
        side=intent.side,
        quantity=decision.quantity,
        reference_price=decision.reference_price,
        execution_price=decision.execution_price,
        commission=decision.commission,
        commission_currency=decision.commission_currency,
        quote_id=decision.quote_id,
        quote_event_time=decision.quote_event_time,
        quote_available_at=decision.quote_available_at,
        accepted_at=accepted_at,
        executed_at=executed_at,
        slippage_model_identity=decision.slippage_model,
        commission_model_identity=decision.commission_model,
        execution_policy_version=decision.execution_policy_version,
    )


def generate_paper_fill_id(
    *,
    order_id: OrderId,
    account_id: AccountId,
    strategy_run_id: StrategyRunId,
    instrument: Instrument,
    side: PaperOrderSide,
    quantity: Decimal,
    reference_price: Decimal,
    execution_price: Decimal,
    commission: Decimal,
    commission_currency: str,
    quote_id: QuoteId,
    quote_event_time: datetime,
    quote_available_at: datetime,
    accepted_at: datetime,
    executed_at: datetime,
    slippage_model_identity: CostModelIdentity,
    commission_model_identity: CostModelIdentity,
    execution_policy_version: str,
) -> FillId:
    """Generate a deterministic SHA-256 Fill ID from complete fill context."""

    _validate_fill_fields(
        fill_id=FillId("generated-placeholder"),
        order_id=order_id,
        account_id=account_id,
        strategy_run_id=strategy_run_id,
        instrument=instrument,
        side=side,
        quantity=quantity,
        reference_price=reference_price,
        execution_price=execution_price,
        commission=commission,
        commission_currency=commission_currency,
        quote_id=quote_id,
        quote_event_time=quote_event_time,
        quote_available_at=quote_available_at,
        accepted_at=accepted_at,
        executed_at=executed_at,
        slippage_model_identity=slippage_model_identity,
        commission_model_identity=commission_model_identity,
        execution_policy_version=execution_policy_version,
    )
    payload = {
        "accepted_at": accepted_at.isoformat(),
        "account_id": validate_identifier(account_id, "account_id"),
        "commission": format(commission, "f"),
        "commission_currency": commission_currency.upper(),
        "commission_model": commission_model_identity.canonical_mapping,
        "executed_at": executed_at.isoformat(),
        "execution_policy_version": validate_identifier(
            execution_policy_version, "execution_policy_version"
        ),
        "execution_price": format(execution_price, "f"),
        "instrument": {"exchange": instrument.exchange, "symbol": instrument.symbol},
        "order_id": validate_identifier(order_id, "order_id"),
        "quantity": format(quantity, "f"),
        "quote_available_at": quote_available_at.isoformat(),
        "quote_event_time": quote_event_time.isoformat(),
        "quote_id": validate_identifier(quote_id, "quote_id"),
        "reference_price": format(reference_price, "f"),
        "side": side.value,
        "slippage_model": slippage_model_identity.canonical_mapping,
        "strategy_run_id": validate_identifier(strategy_run_id, "strategy_run_id"),
    }
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return FillId(f"pfill-{hashlib.sha256(canonical.encode('utf-8')).hexdigest()}")


def _validate_fill_fields(
    *,
    fill_id: FillId,
    order_id: OrderId,
    account_id: AccountId,
    strategy_run_id: StrategyRunId,
    instrument: Instrument,
    side: PaperOrderSide,
    quantity: Decimal,
    reference_price: Decimal,
    execution_price: Decimal,
    commission: Decimal,
    commission_currency: str,
    quote_id: QuoteId,
    quote_event_time: datetime,
    quote_available_at: datetime,
    accepted_at: datetime,
    executed_at: datetime,
    slippage_model_identity: CostModelIdentity,
    commission_model_identity: CostModelIdentity,
    execution_policy_version: str,
) -> None:
    """Validate shared PaperFill and candidate invariants."""

    normalized = {
        "fill_id": validate_identifier(fill_id, "fill_id"),
        "order_id": validate_identifier(order_id, "order_id"),
        "account_id": validate_identifier(account_id, "account_id"),
        "strategy_run_id": validate_identifier(strategy_run_id, "strategy_run_id"),
        "quote_id": validate_identifier(quote_id, "quote_id"),
        "execution_policy_version": validate_identifier(
            execution_policy_version, "execution_policy_version"
        ),
    }
    del normalized
    if not isinstance(instrument, Instrument):
        raise ContractViolation("instrument must be an Instrument")
    if not isinstance(side, PaperOrderSide):
        raise ContractViolation("side must be a PaperOrderSide")
    validate_decimal(quantity, "quantity")
    validate_decimal(reference_price, "reference_price")
    validate_decimal(execution_price, "execution_price")
    validate_decimal(commission, "commission", allow_zero=True)
    validate_utc_datetime(quote_event_time, "quote_event_time")
    validate_utc_datetime(quote_available_at, "quote_available_at")
    validate_utc_datetime(accepted_at, "accepted_at")
    validate_utc_datetime(executed_at, "executed_at")
    if quote_event_time > quote_available_at:
        raise ContractViolation("quote event time must not follow quote availability")
    if executed_at < accepted_at:
        raise ContractViolation("executed_at must not precede accepted_at")
    if quote_available_at > executed_at:
        raise ContractViolation("quote was not available at executed_at")
    if executed_at - quote_available_at > _MAX_QUOTE_AGE:
        raise ContractViolation("quote exceeded the three-second freshness boundary")
    if side is PaperOrderSide.BUY and execution_price < reference_price:
        raise ContractViolation("BUY execution price cannot be below reference price")
    if side is PaperOrderSide.SELL and execution_price > reference_price:
        raise ContractViolation("SELL execution price cannot exceed reference price")
    currency = validate_identifier(commission_currency, "commission_currency").upper()
    if len(currency) != 3 or not currency.isalpha():
        raise ContractViolation("commission_currency must be a three-letter code")
    if commission_model_identity.currency != currency.upper():
        raise ContractViolation("commission currency must match model identity")


def _normalize_fill_identity_fields(value: PaperFillCandidate | PaperFill) -> None:
    """Normalize frozen identity values after shared validation."""

    object.__setattr__(value, "fill_id", FillId(validate_identifier(value.fill_id, "fill_id")))
    object.__setattr__(value, "order_id", OrderId(validate_identifier(value.order_id, "order_id")))
    object.__setattr__(
        value,
        "account_id",
        AccountId(validate_identifier(value.account_id, "account_id")),
    )
    object.__setattr__(
        value,
        "strategy_run_id",
        StrategyRunId(validate_identifier(value.strategy_run_id, "strategy_run_id")),
    )
    object.__setattr__(value, "quote_id", QuoteId(validate_identifier(value.quote_id, "quote_id")))
    object.__setattr__(
        value,
        "commission_currency",
        validate_identifier(value.commission_currency, "commission_currency").upper(),
    )
    object.__setattr__(
        value,
        "execution_policy_version",
        validate_identifier(value.execution_policy_version, "execution_policy_version"),
    )


def _diagnostic(code: str, message: str) -> Diagnostic:
    return Diagnostic(code=code, message=message, severity=DiagnosticSeverity.INFO)
