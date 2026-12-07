"""Tests for the pure-Python paper execution coordinator boundary."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Coroutine
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from functools import wraps
from typing import Any, ParamSpec, TypeVar

import pytest

from quant_core.backtesting.calendar import ExchangeCalendar
from quant_core.data.contracts import Instrument
from quant_core.paper import (
    AccountExecutionResult,
    AccountExecutionStatus,
    AccountId,
    ClientOrderId,
    CommandId,
    ExecutionResultStatus,
    FillId,
    InMemoryFillRegistry,
    MarketDataConnectionState,
    MarketDataQualityGate,
    MarketEvent,
    MarketEventAssessment,
    MarketEventType,
    OrderId,
    PaperExecutionCoordinator,
    PaperFillCandidate,
    PaperOrder,
    PaperOrderIntent,
    PaperOrderSide,
    PaperOrderStatus,
    PaperQuote,
    QuoteId,
    QuoteSnapshot,
    StrategyRunId,
)
from quant_core.paper.types import Diagnostic, EventId

NOW = datetime(2026, 1, 2, 14, 30, tzinfo=UTC)
AAPL = Instrument(symbol="AAPL", exchange="NASDAQ")
MSFT = Instrument(symbol="MSFT", exchange="NASDAQ")
P = ParamSpec("P")
T = TypeVar("T")


def async_test[**P, T](
    function: Callable[P, Coroutine[Any, Any, T]],
) -> Callable[P, T]:
    """Run async tests without adding a pytest plugin dependency."""

    @wraps(function)
    def wrapped(*args: P.args, **kwargs: P.kwargs) -> T:
        return asyncio.run(function(*args, **kwargs))

    return wrapped


class _QuoteSource:
    def __init__(self, snapshots: tuple[QuoteSnapshot, ...]) -> None:
        self.snapshots = snapshots
        self.calls = 0

    def quotes_for(
        self,
        instrument: Instrument,
        processing_time: datetime,
    ) -> tuple[QuoteSnapshot, ...]:
        del instrument, processing_time
        self.calls += 1
        return self.snapshots


class _AccountPort:
    def __init__(self, status: AccountExecutionStatus) -> None:
        self.status = status
        self.calls = 0
        self.candidates: list[PaperFillCandidate] = []
        self.raise_error = False

    async def submit_fill(
        self,
        candidate: PaperFillCandidate,
    ) -> AccountExecutionResult:
        self.calls += 1
        self.candidates.append(candidate)
        if self.raise_error:
            raise RuntimeError("simulated unknown account result")
        return AccountExecutionResult(
            status=self.status,
            order_id=candidate.order_id,
            fill_id=candidate.fill_id,
            diagnostic=(
                Diagnostic(code="not_committed", message="not committed")
                if self.status is AccountExecutionStatus.NOT_COMMITTED
                else None
            ),
        )


def _intent(
    *,
    order_id: str = "order-1",
    side: PaperOrderSide = PaperOrderSide.BUY,
    instrument: Instrument = AAPL,
    quantity: Decimal = Decimal("100"),
) -> PaperOrderIntent:
    return PaperOrderIntent(
        order_id=OrderId(order_id),
        client_order_id=ClientOrderId(f"client-{order_id}"),
        command_id=CommandId(f"command-{order_id}"),
        account_id=AccountId("paper-usd"),
        strategy_run_id=StrategyRunId("strategy-1"),
        instrument=instrument,
        side=side,
        quantity=quantity,
        created_at=NOW - timedelta(seconds=1),
    )


def _pending_order(
    intent: PaperOrderIntent | None = None,
    *,
    status: PaperOrderStatus = PaperOrderStatus.PENDING,
) -> PaperOrder:
    source = intent or _intent()
    return PaperOrder(
        order_id=source.order_id,
        client_order_id=source.client_order_id,
        command_id=source.command_id,
        account_id=source.account_id,
        strategy_run_id=source.strategy_run_id,
        instrument=source.instrument,
        side=source.side,
        quantity=source.quantity,
        created_at=source.created_at,
        order_type=source.order_type,
        status=status,
        accepted_at=NOW,
        accepted_sequence=1,
        updated_at=NOW,
    )


def _quote(
    *,
    quote_id: str = "quote-1",
    event_id: str = "event-1",
    instrument: Instrument = AAPL,
    bid: str = "100.00",
    ask: str = "100.10",
    event_time: datetime = NOW,
    available_at: datetime | None = None,
    quality: str = "VALID",
    sequence: int = 1,
) -> PaperQuote:
    available = available_at or event_time
    return PaperQuote(
        quote_id=QuoteId(quote_id),
        event=MarketEvent(
            event_id=EventId(event_id),
            instrument=instrument,
            event_type=MarketEventType.QUOTE,
            event_time=event_time,
            received_at=min(event_time, available),
            available_at=available,
            source="fake-provider",
            source_sequence=sequence,
            schema_version="1",
            payload_identity=f"payload-{event_id}",
            data_quality_status=quality,
        ),
        bid_price=Decimal(bid),
        ask_price=Decimal(ask),
        bid_size=Decimal("1"),
        ask_size=Decimal("1"),
    )


def _snapshot(
    quote: PaperQuote,
    *,
    connection_state: MarketDataConnectionState = MarketDataConnectionState.ACTIVE,
    calendar: ExchangeCalendar | None = None,
    assessment: MarketEventAssessment | None = None,
) -> QuoteSnapshot:
    gate = MarketDataQualityGate(calendar=calendar)
    assessed = assessment or gate.process(quote, processing_time=NOW + timedelta(seconds=1))
    return QuoteSnapshot(
        quote=quote,
        assessment=assessed,
        connection_state=connection_state,
    )


def _coordinator(
    order: PaperOrder,
    source: _QuoteSource,
    port: _AccountPort,
) -> PaperExecutionCoordinator:
    return PaperExecutionCoordinator(
        account_id=AccountId("paper-usd"),
        order_source=_Orders(order),
        quote_source=source,
        account_execution_port=port,
    )


class _Orders:
    def __init__(self, *orders: PaperOrder) -> None:
        self.orders = orders

    def accepted_orders_fifo(self) -> tuple[PaperOrder, ...]:
        return self.orders


@async_test
async def test_buy_and_sell_create_complete_candidate_and_preserve_identity() -> None:
    buy_order = _pending_order(_intent())
    buy_source = _QuoteSource((_snapshot(_quote()),))
    buy_port = _AccountPort(AccountExecutionStatus.COMMITTED)
    buy_result = await _coordinator(buy_order, buy_source, buy_port).execute_order(
        buy_order.order_id,
        processing_time=NOW + timedelta(seconds=1),
    )

    assert buy_result.status is ExecutionResultStatus.ACCOUNT_PORT_ACCEPTED
    assert buy_result.candidate is not None
    assert buy_result.paper_fill is not None
    assert buy_result.candidate.reference_price == Decimal("100.10")
    assert buy_result.candidate.execution_price == Decimal("100.20010")
    assert buy_result.candidate.commission == Decimal("0")
    assert buy_result.candidate.quote_id == "quote-1"
    assert buy_result.candidate.account_id == buy_order.account_id
    assert buy_result.candidate.strategy_run_id == buy_order.strategy_run_id
    assert buy_port.candidates[0] == buy_result.candidate

    sell_order = _pending_order(
        _intent(order_id="order-2", side=PaperOrderSide.SELL)
    )
    sell_port = _AccountPort(AccountExecutionStatus.COMMITTED)
    sell_result = await _coordinator(
        sell_order,
        _QuoteSource((_snapshot(_quote()),)),
        sell_port,
    ).execute_order(sell_order.order_id, processing_time=NOW + timedelta(seconds=1))
    assert sell_result.status is ExecutionResultStatus.ACCOUNT_PORT_ACCEPTED
    assert sell_result.candidate is not None
    assert sell_result.candidate.reference_price == Decimal("100.00")
    assert sell_result.candidate.execution_price == Decimal("99.90000")


@async_test
async def test_candidate_or_port_acceptance_never_marks_order_filled() -> None:
    order = _pending_order()
    result = await _coordinator(
        order,
        _QuoteSource((_snapshot(_quote()),)),
        _AccountPort(AccountExecutionStatus.COMMITTED),
    ).execute_order(order.order_id, processing_time=NOW + timedelta(seconds=1))

    assert result.status is ExecutionResultStatus.ACCOUNT_PORT_ACCEPTED
    assert order.status is PaperOrderStatus.PENDING


@async_test
async def test_duplicate_execution_does_not_recalculate_or_resubmit() -> None:
    order = _pending_order()
    source = _QuoteSource((_snapshot(_quote()),))
    port = _AccountPort(AccountExecutionStatus.COMMITTED)
    coordinator = _coordinator(order, source, port)

    first = await coordinator.execute_order(
        order.order_id,
        processing_time=NOW + timedelta(seconds=1),
    )
    second = await coordinator.execute_order(
        order.order_id,
        processing_time=NOW + timedelta(seconds=2),
    )

    assert first.fill_id == second.fill_id
    assert second.status is ExecutionResultStatus.DUPLICATE
    assert source.calls == 1
    assert port.calls == 1


@async_test
async def test_two_orders_can_reuse_one_quote_and_concurrent_execution_is_serialized() -> None:
    first_order = _pending_order(_intent())
    second_order = _pending_order(_intent(order_id="order-2"))
    source = _QuoteSource((_snapshot(_quote()),))
    port = _AccountPort(AccountExecutionStatus.COMMITTED)
    coordinator = PaperExecutionCoordinator(
        account_id=AccountId("paper-usd"),
        order_source=_Orders(first_order, second_order),
        quote_source=source,
        account_execution_port=port,
    )

    results = await asyncio.gather(
        coordinator.execute_order(
            first_order.order_id,
            processing_time=NOW + timedelta(seconds=1),
        ),
        coordinator.execute_order(
            second_order.order_id,
            processing_time=NOW + timedelta(seconds=1),
        ),
    )

    assert all(result.status is ExecutionResultStatus.ACCOUNT_PORT_ACCEPTED for result in results)
    assert results[0].candidate is not None
    assert results[1].candidate is not None
    assert results[0].candidate.quote_id == results[1].candidate.quote_id
    assert len({result.fill_id for result in results}) == 2
    assert port.calls == 2


@async_test
@pytest.mark.parametrize(
    "status",
    [PaperOrderStatus.CANCELLED, PaperOrderStatus.FILLED, PaperOrderStatus.EXPIRED],
)
async def test_terminal_orders_are_not_executed(status: PaperOrderStatus) -> None:
    order = _pending_order(status=status)
    port = _AccountPort(AccountExecutionStatus.COMMITTED)
    result = await _coordinator(
        order,
        _QuoteSource((_snapshot(_quote()),)),
        port,
    ).execute_order(order.order_id, processing_time=NOW + timedelta(seconds=1))

    assert result.status is ExecutionResultStatus.REJECTED
    assert result.diagnostic is not None
    assert result.diagnostic.code == "invalid_order_state"
    assert port.calls == 0


@async_test
async def test_reconciliation_required_order_is_not_executed() -> None:
    order = _pending_order(status=PaperOrderStatus.RECONCILIATION_REQUIRED)
    port = _AccountPort(AccountExecutionStatus.COMMITTED)
    result = await _coordinator(
        order,
        _QuoteSource((_snapshot(_quote()),)),
        port,
    ).execute_order(order.order_id, processing_time=NOW + timedelta(seconds=1))

    assert result.status is ExecutionResultStatus.RECONCILIATION_REQUIRED
    assert port.calls == 0


@async_test
@pytest.mark.parametrize(
    ("snapshot", "code"),
    [
        (_snapshot(_quote(bid="0")), "missing_bid"),
        (_snapshot(_quote(ask="0")), "missing_ask"),
        (_snapshot(_quote(bid="100.10", ask="100.00")), "crossed_quote"),
        (
            _snapshot(
                _quote(
                    event_time=NOW - timedelta(seconds=5),
                    available_at=NOW - timedelta(seconds=5),
                )
            ),
                "stale_quote",
        ),
            (_snapshot(_quote(available_at=NOW + timedelta(seconds=2))), "future_quote"),
    ],
)
async def test_quality_failures_are_rejected_without_account_submission(
    snapshot: QuoteSnapshot,
    code: str,
) -> None:
    order = _pending_order()
    port = _AccountPort(AccountExecutionStatus.COMMITTED)
    result = await _coordinator(order, _QuoteSource((snapshot,)), port).execute_order(
        order.order_id,
        processing_time=NOW + timedelta(seconds=1),
    )

    assert result.status is ExecutionResultStatus.REJECTED
    assert result.diagnostic is not None
    assert result.diagnostic.code == code
    assert port.calls == 0


@async_test
async def test_provider_recovery_gap_wrong_instrument_and_last_only_fail_closed() -> None:
    order = _pending_order()
    port = _AccountPort(AccountExecutionStatus.COMMITTED)

    disconnected = await _coordinator(
        order,
        _QuoteSource(
            (_snapshot(_quote(), connection_state=MarketDataConnectionState.DISCONNECTED),)
        ),
        port,
    ).execute_order(order.order_id, processing_time=NOW + timedelta(seconds=1))
    assert disconnected.diagnostic is not None
    assert disconnected.diagnostic.code == "provider_not_active"

    gate = MarketDataQualityGate()
    gate.process(_quote(event_id="event-base"), processing_time=NOW + timedelta(seconds=1))
    gap_quote = _quote(quote_id="quote-gap", event_id="event-gap", sequence=3)
    gap_assessment = gate.process(gap_quote, processing_time=NOW + timedelta(seconds=1))
    gap = await _coordinator(
        order,
        _QuoteSource((_snapshot(gap_quote, assessment=gap_assessment),)),
        port,
    ).execute_order(order.order_id, processing_time=NOW + timedelta(seconds=1))
    assert gap.status is ExecutionResultStatus.REJECTED
    assert gap.diagnostic is not None
    assert gap.diagnostic.code == "sequence_gap"

    wrong_instrument = await _coordinator(
        order,
        _QuoteSource((_snapshot(_quote(instrument=MSFT)),)),
        port,
    ).execute_order(order.order_id, processing_time=NOW + timedelta(seconds=1))
    assert wrong_instrument.diagnostic is not None
    assert wrong_instrument.diagnostic.code == "quote_instrument_mismatch"

    last_only = await _coordinator(
        order,
        _QuoteSource(()),
        port,
    ).execute_order(order.order_id, processing_time=NOW + timedelta(seconds=1))
    assert last_only.diagnostic is not None
    assert last_only.diagnostic.code == "quality_gate_blocked"
    assert port.calls == 0


@async_test
async def test_account_port_outcomes_are_explicit_and_unknown_is_not_retried() -> None:
    for port_status, expected in (
        (
            AccountExecutionStatus.NOT_COMMITTED,
            ExecutionResultStatus.ACCOUNT_PORT_NOT_COMMITTED,
        ),
        (
            AccountExecutionStatus.UNKNOWN,
            ExecutionResultStatus.RECONCILIATION_REQUIRED,
        ),
        (
            AccountExecutionStatus.IDENTITY_CONFLICT,
            ExecutionResultStatus.IDENTITY_CONFLICT,
        ),
    ):
        order = _pending_order(_intent(order_id=f"order-{port_status.value}"))
        port = _AccountPort(port_status)
        coordinator = _coordinator(order, _QuoteSource((_snapshot(_quote()),)), port)
        first = await coordinator.execute_order(
            order.order_id,
            processing_time=NOW + timedelta(seconds=1),
        )
        second = await coordinator.execute_order(
            order.order_id,
            processing_time=NOW + timedelta(seconds=2),
        )
        assert first.status is expected
        assert second.status is expected
        assert port.calls == 1


@async_test
async def test_account_port_exception_becomes_reconciliation_required() -> None:
    order = _pending_order()
    port = _AccountPort(AccountExecutionStatus.COMMITTED)
    port.raise_error = True
    result = await _coordinator(
        order,
        _QuoteSource((_snapshot(_quote()),)),
        port,
    ).execute_order(order.order_id, processing_time=NOW + timedelta(seconds=1))

    assert result.status is ExecutionResultStatus.RECONCILIATION_REQUIRED
    assert result.fill_id is not None
    assert port.calls == 1


@async_test
async def test_account_port_identity_mismatch_fails_closed() -> None:
    order = _pending_order()

    class _MismatchedPort(_AccountPort):
        async def submit_fill(
            self,
            candidate: PaperFillCandidate,
        ) -> AccountExecutionResult:
            result = await super().submit_fill(candidate)
            return replace(result, fill_id=FillId("other-fill"))

    result = await _coordinator(
        order,
        _QuoteSource((_snapshot(_quote()),)),
        _MismatchedPort(AccountExecutionStatus.COMMITTED),
    ).execute_order(order.order_id, processing_time=NOW + timedelta(seconds=1))

    assert result.status is ExecutionResultStatus.IDENTITY_CONFLICT


@async_test
async def test_same_order_different_fill_identity_is_rejected_by_registry() -> None:
    order = _pending_order()
    first_snapshot = _snapshot(_quote(quote_id="quote-1", event_id="event-1"))
    second_snapshot = _snapshot(
        _quote(
            quote_id="quote-2",
            event_id="event-2",
            event_time=NOW + timedelta(milliseconds=1),
        )
    )
    source = _QuoteSource((first_snapshot,))
    port = _AccountPort(AccountExecutionStatus.COMMITTED)
    registry = InMemoryFillRegistry()

    first_coordinator = PaperExecutionCoordinator(
        account_id=AccountId("paper-usd"),
        order_source=_Orders(order),
        quote_source=source,
        account_execution_port=port,
        fill_registry=registry,
    )
    first = await first_coordinator.execute_order(
        order.order_id,
        processing_time=NOW + timedelta(seconds=1),
    )
    second_coordinator = PaperExecutionCoordinator(
        account_id=AccountId("paper-usd"),
        order_source=_Orders(order),
        quote_source=source,
        account_execution_port=port,
        fill_registry=registry,
    )
    assert first.fill_id is not None
    source.snapshots = (second_snapshot,)
    second = await second_coordinator.execute_order(
        order.order_id,
        processing_time=NOW + timedelta(seconds=2),
    )
    assert second.status is ExecutionResultStatus.IDENTITY_CONFLICT


@async_test
async def test_execute_pending_uses_accepted_fifo_and_skips_non_pending() -> None:
    first = _pending_order(_intent(order_id="order-1"))
    second = _pending_order(
        _intent(order_id="order-2"),
        status=PaperOrderStatus.CANCELLED,
    )
    source = _QuoteSource((_snapshot(_quote()),))
    port = _AccountPort(AccountExecutionStatus.COMMITTED)
    coordinator = PaperExecutionCoordinator(
        account_id=AccountId("paper-usd"),
        order_source=_Orders(first, second),
        quote_source=source,
        account_execution_port=port,
    )

    results = await coordinator.execute_pending(processing_time=NOW + timedelta(seconds=1))

    assert len(results) == 1
    assert results[0].order_id == first.order_id
    assert port.calls == 1
