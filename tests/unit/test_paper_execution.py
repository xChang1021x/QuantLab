"""Deterministic tests for P5-03-03 quote execution policy contracts."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from quant_core.backtesting.costs import CostModelIdentity
from quant_core.data.contracts import Instrument
from quant_core.paper import (
    AccountId,
    BasisPointSlippageModel,
    ClientOrderId,
    CommandId,
    ConnectionState,
    ExecutionDecisionStatus,
    ExecutionDiagnosticCode,
    MarketDataConnectionState,
    MarketDataQualityGate,
    MarketEvent,
    MarketEventType,
    PaperOrderIntent,
    PaperOrderSide,
    PaperQuote,
    QuoteExecutionPolicy,
    QuoteId,
    StrategyRunId,
    ZeroCommissionModel,
)
from quant_core.paper.types import EventId

NOW = datetime(2026, 1, 2, 14, 30, tzinfo=UTC)
AAPL = Instrument(symbol="AAPL", exchange="NASDAQ")
MSFT = Instrument(symbol="MSFT", exchange="NASDAQ")


def _intent(
    *,
    side: PaperOrderSide = PaperOrderSide.BUY,
    instrument: Instrument = AAPL,
    command_id: CommandId | None = None,
) -> PaperOrderIntent:
    return PaperOrderIntent(
        order_id="order-1",
        client_order_id=ClientOrderId("client-1"),
        command_id=command_id or CommandId("command-1"),
        account_id=AccountId("paper-usd"),
        strategy_run_id=StrategyRunId("strategy-1"),
        instrument=instrument,
        side=side,
        quantity=Decimal("100"),
        created_at=NOW,
    )


def _quote(
    *,
    quote_id: str = "quote-1",
    event_id: str = "event-1",
    instrument: Instrument = AAPL,
    bid: str = "100.00",
    ask: str = "100.10",
    bid_size: str = "1",
    ask_size: str = "1",
    event_time: datetime = NOW,
    available_at: datetime | None = None,
    data_quality_status: str = "VALID",
) -> PaperQuote:
    available = available_at or event_time
    if available < event_time:
        event_time = available
    return PaperQuote(
        quote_id=quote_id,
        event=MarketEvent(
            event_id=EventId(event_id),
            instrument=instrument,
            event_type=MarketEventType.QUOTE,
            event_time=event_time,
            received_at=available,
            available_at=available,
            source="fake-provider",
            source_sequence=1,
            schema_version="1",
            payload_identity=f"payload-{event_id}",
            data_quality_status=data_quality_status,
        ),
        bid_price=Decimal(bid),
        ask_price=Decimal(ask),
        bid_size=Decimal(bid_size),
        ask_size=Decimal(ask_size),
    )


def _evaluate(
    quote: PaperQuote,
    *,
    side: PaperOrderSide = PaperOrderSide.BUY,
    **kwargs: object,
):
    return QuoteExecutionPolicy().evaluate(
        _intent(side=side), quote, NOW + timedelta(seconds=1), **kwargs
    )


def test_buy_and_sell_use_adverse_decimal_bps_pricing() -> None:
    buy = _evaluate(_quote(), side=PaperOrderSide.BUY)
    sell = _evaluate(_quote(), side=PaperOrderSide.SELL)

    assert buy.status is ExecutionDecisionStatus.ELIGIBLE
    assert buy.reference_price == Decimal("100.10")
    assert buy.execution_price == Decimal("100.20010")
    assert buy.commission == Decimal("0")
    assert buy.commission_currency == "USD"
    assert sell.status is ExecutionDecisionStatus.ELIGIBLE
    assert sell.reference_price == Decimal("100.00")
    assert sell.execution_price == Decimal("99.90000")


@pytest.mark.parametrize(
    ("bid", "ask", "code"),
    [
        ("100.10", "100.00", ExecutionDiagnosticCode.CROSSED_QUOTE),
        ("0", "100.00", ExecutionDiagnosticCode.MISSING_BID),
        ("100.00", "0", ExecutionDiagnosticCode.MISSING_ASK),
    ],
)
def test_invalid_bid_ask_quotes_are_rejected(
    bid: str,
    ask: str,
    code: ExecutionDiagnosticCode,
) -> None:
    result = _evaluate(_quote(bid=bid, ask=ask))

    assert result.status is ExecutionDecisionStatus.REJECTED
    assert result.diagnostic is not None
    assert result.diagnostic.code == code.value


def test_quote_identity_and_quality_are_required() -> None:
    mismatch = _evaluate(_quote(instrument=MSFT))
    invalid_quality = _evaluate(_quote(data_quality_status="STALE"))

    assert mismatch.diagnostic is not None
    assert mismatch.diagnostic.code == ExecutionDiagnosticCode.INSTRUMENT_MISMATCH.value
    assert invalid_quality.diagnostic is not None
    assert invalid_quality.diagnostic.code == ExecutionDiagnosticCode.INVALID_QUALITY.value


@pytest.mark.parametrize(
    "available_at",
    [NOW + timedelta(seconds=2), NOW - timedelta(seconds=3, milliseconds=1)],
)
def test_future_and_stale_quotes_are_rejected(available_at: datetime) -> None:
    result = _evaluate(_quote(available_at=available_at))

    assert result.status is ExecutionDecisionStatus.REJECTED
    assert result.diagnostic is not None
    expected = (
        ExecutionDiagnosticCode.FUTURE_QUOTE
        if available_at > NOW
        else ExecutionDiagnosticCode.STALE_QUOTE
    )
    assert result.diagnostic.code == expected.value


def test_three_second_freshness_boundary_is_inclusive() -> None:
    quote = _quote(available_at=NOW - timedelta(seconds=2))
    result = QuoteExecutionPolicy().evaluate(
        _intent(), quote, NOW + timedelta(seconds=1)
    )

    assert result.status is ExecutionDecisionStatus.ELIGIBLE


@pytest.mark.parametrize(
    "state",
    [
        MarketDataConnectionState.DISCONNECTED,
        MarketDataConnectionState.RECOVERY_REQUIRED,
        MarketDataConnectionState.RECOVERING,
        ConnectionState.CONNECTED,
    ],
)
def test_only_verified_active_provider_state_can_execute(
    state: MarketDataConnectionState | ConnectionState,
) -> None:
    result = _evaluate(_quote(), connection_state=state)

    assert result.status is ExecutionDecisionStatus.REJECTED
    assert result.diagnostic is not None
    assert result.diagnostic.code == ExecutionDiagnosticCode.PROVIDER_NOT_ACTIVE.value

    active = _evaluate(
        _quote(quote_id="quote-active"),
        connection_state=MarketDataConnectionState.ACTIVE,
    )
    assert active.status is ExecutionDecisionStatus.ELIGIBLE


def test_quality_gate_invalid_duplicate_cannot_be_promoted() -> None:
    quote = _quote(bid="100.10", ask="100.00")
    gate = MarketDataQualityGate()
    first = gate.process(quote, processing_time=NOW + timedelta(seconds=1))
    duplicate = gate.process(quote, processing_time=NOW + timedelta(seconds=2))
    result = _evaluate(quote, quality_assessment=duplicate)

    assert first.execution_eligible is False
    assert duplicate.execution_eligible is False
    assert result.status is ExecutionDecisionStatus.REJECTED
    assert result.diagnostic is not None
    assert result.diagnostic.code == ExecutionDiagnosticCode.CROSSED_QUOTE.value


def test_selection_uses_newest_valid_quote_and_does_not_consume_size() -> None:
    older = _quote(
        quote_id="quote-old",
        event_id="event-old",
        bid="99.90",
        ask="100.00",
        bid_size="1",
        ask_size="1",
        event_time=NOW,
    )
    newer = _quote(
        quote_id="quote-new",
        event_id="event-new",
        bid="100.00",
        ask="100.10",
        bid_size="1",
        ask_size="1",
        event_time=NOW + timedelta(milliseconds=1),
    )
    policy = QuoteExecutionPolicy()
    first = policy.select_quote(_intent(), (older, newer), NOW + timedelta(seconds=1))
    second = policy.evaluate(
        _intent(command_id=CommandId("command-2")),
        newer,
        NOW + timedelta(seconds=1),
    )

    assert first.status is ExecutionDecisionStatus.ELIGIBLE
    assert first.quote_id == QuoteId("quote-new")
    assert second.status is ExecutionDecisionStatus.ELIGIBLE
    assert newer.ask_size == Decimal("1")
    assert newer.bid_size == Decimal("1")


class _CountingCommission:
    def __init__(self) -> None:
        self.calls = 0

    @property
    def identity(self) -> CostModelIdentity:
        return ZeroCommissionModel().identity

    def calculate(self, *, side, quantity, execution_price):  # type: ignore[no-untyped-def]
        self.calls += 1
        return ZeroCommissionModel().calculate(
            side=side,
            quantity=quantity,
            execution_price=execution_price,
        )


def test_cost_models_are_versioned_and_commission_is_calculated_once() -> None:
    commission = _CountingCommission()
    policy = QuoteExecutionPolicy(
        commission_model=commission,
        slippage_model=BasisPointSlippageModel(Decimal("10")),
    )
    result = policy.select_quote(
        _intent(),
        (
            _quote(quote_id="quote-1"),
            _quote(
                quote_id="quote-2",
                event_id="event-2",
                event_time=NOW + timedelta(milliseconds=1),
            ),
        ),
        NOW + timedelta(seconds=1),
    )

    assert result.status is ExecutionDecisionStatus.ELIGIBLE
    assert commission.calls == 1
    assert result.commission_model is not None
    assert result.commission_model.name == "zero_commission"
    assert result.slippage_model is not None
    assert result.slippage_model.parameters == (("basis_points", "10"),)


class _InvalidCommission:
    identity = CostModelIdentity("invalid_commission", "1.0.0", currency="USD")

    def calculate(self, *, side, quantity, execution_price):  # type: ignore[no-untyped-def]
        del side, quantity, execution_price
        return Decimal("NaN")


class _ImprovingSlippage:
    identity = CostModelIdentity("improving_slippage", "1.0.0")

    def apply(self, *, side, reference_price):  # type: ignore[no-untyped-def]
        del side
        return reference_price - Decimal("1")


def test_invalid_cost_model_results_are_rejected() -> None:
    invalid_commission = QuoteExecutionPolicy(commission_model=_InvalidCommission())
    invalid_slippage = QuoteExecutionPolicy(slippage_model=_ImprovingSlippage())

    commission_result = invalid_commission.evaluate(
        _intent(), _quote(), NOW + timedelta(seconds=1)
    )
    slippage_result = invalid_slippage.evaluate(
        _intent(), _quote(), NOW + timedelta(seconds=1)
    )

    assert commission_result.status is ExecutionDecisionStatus.REJECTED
    assert commission_result.diagnostic is not None
    assert commission_result.diagnostic.code == ExecutionDiagnosticCode.INVALID_COMMISSION.value
    assert slippage_result.status is ExecutionDecisionStatus.REJECTED
    assert slippage_result.diagnostic is not None
    assert slippage_result.diagnostic.code == ExecutionDiagnosticCode.INVALID_SLIPPAGE.value
