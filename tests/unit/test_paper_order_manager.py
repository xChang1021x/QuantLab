"""Deterministic tests for the P5-03-02 submission boundary."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from functools import wraps

import pytest

from quant_core.data.contracts import Instrument
from quant_core.paper import (
    AccountCommandStatus,
    AccountId,
    CancelPaperOrderCommand,
    ClientOrderId,
    CommandId,
    CommitOutcome,
    Diagnostic,
    IdentityConflictError,
    InMemoryAccountWriter,
    PaperOrderIntent,
    PaperOrderManager,
    PaperOrderSide,
    PaperOrderStatus,
    ReconciliationPhase,
    RiskDecision,
    RiskDecisionStatus,
    RiskEvaluationContext,
    StrategyRunId,
)
from quant_core.paper.types import OrderId

NOW = datetime(2026, 1, 2, 15, 0, tzinfo=UTC)
ACCOUNT = AccountId("paper-usd")
AAPL = Instrument(symbol="AAPL", exchange="NASDAQ")


def async_test(function):
    """Run one async test without adding a pytest plugin dependency."""

    @wraps(function)
    def wrapped():
        return asyncio.run(function())

    return wrapped


class FixedRiskCheck:
    def __init__(self, decision: RiskDecision) -> None:
        self.decision = decision
        self.contexts: list[RiskEvaluationContext] = []

    def evaluate(
        self,
        intent: PaperOrderIntent,
        context: RiskEvaluationContext,
    ) -> RiskDecision:
        self.contexts.append(context)
        return self.decision


def _intent(
    *,
    order_id: str = "order-1",
    client_order_id: str = "client-1",
    command_id: str = "command-1",
    strategy_run_id: str = "strategy-1",
    side: PaperOrderSide = PaperOrderSide.BUY,
    quantity: Decimal = Decimal("2"),
    created_at: datetime = NOW,
) -> PaperOrderIntent:
    return PaperOrderIntent(
        order_id=OrderId(order_id),
        client_order_id=ClientOrderId(client_order_id),
        command_id=CommandId(command_id),
        account_id=ACCOUNT,
        strategy_run_id=StrategyRunId(strategy_run_id),
        instrument=AAPL,
        side=side,
        quantity=quantity,
        created_at=created_at,
    )


def _manager(
    writer: InMemoryAccountWriter,
    decision: RiskDecision | None = None,
) -> tuple[PaperOrderManager, FixedRiskCheck | None]:
    risk = None if decision is None else FixedRiskCheck(decision)
    return (
        PaperOrderManager(
            writer,
            risk,
            account_id=ACCOUNT,
            session_id="regular-session-1",
        ),
        risk,
    )


def _approved() -> RiskDecision:
    return RiskDecision(status=RiskDecisionStatus.APPROVED)


def _rejected() -> RiskDecision:
    return RiskDecision(
        status=RiskDecisionStatus.REJECTED,
        diagnostic=Diagnostic(code="risk_rejected", message="test risk rejection"),
    )


def _unknown() -> RiskDecision:
    return RiskDecision(
        status=RiskDecisionStatus.UNKNOWN,
        diagnostic=Diagnostic(code="risk_unknown", message="test risk uncertainty"),
    )


@async_test
async def test_buy_sell_submission_assigns_sequence_and_complete_history() -> None:
    writer = InMemoryAccountWriter(ACCOUNT)
    manager, risk = _manager(writer, _approved())
    buy = await manager.submit_order(_intent(), processing_time=NOW + timedelta(seconds=1))
    sell = await manager.submit_order(
        _intent(
            order_id="order-2",
            client_order_id="client-2",
            command_id="command-2",
            side=PaperOrderSide.SELL,
        ),
        processing_time=NOW + timedelta(seconds=2),
    )

    assert buy.status is AccountCommandStatus.ACCEPTED
    assert sell.status is AccountCommandStatus.ACCEPTED
    assert buy.order is not None and buy.order.status is PaperOrderStatus.PENDING
    assert sell.order is not None and sell.order.status is PaperOrderStatus.PENDING
    assert buy.order.accepted_sequence == 1
    assert sell.order.accepted_sequence == 2
    assert buy.order.accepted_at == NOW + timedelta(seconds=1)
    assert buy.order.updated_at == buy.order.accepted_at
    assert risk is not None and len(risk.contexts) == 2
    assert [order.order_id for order in writer.accepted_orders_fifo()] == [
        OrderId("order-1"),
        OrderId("order-2"),
    ]
    history = writer.status_history(OrderId("order-1"))
    assert [event.new_status for event in history] == [
        PaperOrderStatus.CREATED,
        PaperOrderStatus.RISK_CHECK,
        PaperOrderStatus.ACCEPTED,
        PaperOrderStatus.PENDING,
    ]
    assert history[-1].new_status is buy.order.status
    assert all(event.order_id == buy.order.order_id for event in history)
    assert len({event.event_id for event in history}) == len(history)


@async_test
async def test_missing_risk_decision_fails_closed_before_acceptance() -> None:
    writer = InMemoryAccountWriter(ACCOUNT)
    manager, _ = _manager(writer)
    result = await manager.submit_order(_intent(), processing_time=NOW)

    assert result.status is AccountCommandStatus.RECONCILIATION_REQUIRED
    assert result.order is not None
    assert result.order.accepted_at is None
    assert result.order.accepted_sequence is None
    assert result.order.status is PaperOrderStatus.RECONCILIATION_REQUIRED
    assert result.diagnostic is not None
    assert [event.new_status for event in writer.status_history(OrderId("order-1"))] == [
        PaperOrderStatus.CREATED,
        PaperOrderStatus.RISK_CHECK,
        PaperOrderStatus.RECONCILIATION_REQUIRED,
    ]


@async_test
async def test_risk_rejection_does_not_consume_sequence() -> None:
    writer = InMemoryAccountWriter(ACCOUNT)
    rejected_manager, _ = _manager(writer, _rejected())
    rejected = await rejected_manager.submit_order(
        _intent(), processing_time=NOW
    )
    accepted_manager, _ = _manager(writer, _approved())
    accepted = await accepted_manager.submit_order(
        _intent(
            order_id="order-2",
            client_order_id="client-2",
            command_id="command-2",
        ),
        processing_time=NOW + timedelta(seconds=1),
    )

    assert rejected.status is AccountCommandStatus.REJECTED
    assert rejected.order is not None and rejected.order.accepted_sequence is None
    assert accepted.order is not None and accepted.order.accepted_sequence == 1


@async_test
async def test_unknown_commit_before_and_after_acceptance_is_fail_closed() -> None:
    before_writer = InMemoryAccountWriter(ACCOUNT)
    before_manager, _ = _manager(before_writer, _approved())
    before = await before_manager.submit_order(
        _intent(),
        processing_time=NOW,
        commit_outcome=CommitOutcome.UNKNOWN,
        reconciliation_phase=ReconciliationPhase.BEFORE_ACCEPTANCE,
    )

    after_writer = InMemoryAccountWriter(ACCOUNT)
    after_manager, _ = _manager(after_writer, _approved())
    after = await after_manager.submit_order(
        _intent(),
        processing_time=NOW + timedelta(seconds=1),
        commit_outcome=CommitOutcome.UNKNOWN,
        reconciliation_phase=ReconciliationPhase.AFTER_ACCEPTANCE,
    )

    assert before.status is AccountCommandStatus.RECONCILIATION_REQUIRED
    assert before.order is not None
    assert before.order.accepted_at is None
    assert before.order.accepted_sequence is None
    assert after.status is AccountCommandStatus.RECONCILIATION_REQUIRED
    assert after.order is not None
    assert after.order.accepted_at == NOW + timedelta(seconds=1)
    assert after.order.accepted_sequence == 1
    for result in (before, after):
        assert result.order is not None
        assert result.order.status is PaperOrderStatus.RECONCILIATION_REQUIRED
        assert result.order.status is not PaperOrderStatus.FILLED
        assert result.order.status is not PaperOrderStatus.REJECTED
    assert [event.new_status for event in after_writer.status_history(OrderId("order-1"))] == [
        PaperOrderStatus.CREATED,
        PaperOrderStatus.RISK_CHECK,
        PaperOrderStatus.ACCEPTED,
        PaperOrderStatus.PENDING,
        PaperOrderStatus.RECONCILIATION_REQUIRED,
    ]


@async_test
async def test_definitely_not_committed_does_not_report_success_or_allocate_sequence() -> None:
    writer = InMemoryAccountWriter(ACCOUNT)
    manager, _ = _manager(writer, _approved())
    result = await manager.submit_order(
        _intent(),
        processing_time=NOW,
        commit_outcome=CommitOutcome.DEFINITELY_NOT_COMMITTED,
    )

    assert result.status is AccountCommandStatus.REJECTED
    assert result.order is not None
    assert result.order.status is PaperOrderStatus.REJECTED
    assert result.order.accepted_sequence is None
    assert result.diagnostic is not None
    assert result.diagnostic.code == "not_committed"


@async_test
async def test_command_idempotency_does_not_duplicate_order_history_or_sequence() -> None:
    writer = InMemoryAccountWriter(ACCOUNT)
    manager, _ = _manager(writer, _approved())
    intent = _intent()
    first = await manager.submit_order(intent, processing_time=NOW)
    repeated = await manager.submit_order(intent, processing_time=NOW + timedelta(seconds=5))

    assert repeated == first
    assert len(writer.orders()) == 1
    assert len(writer.status_history(OrderId("order-1"))) == 4
    assert writer.orders()[0].accepted_sequence == 1

    with pytest.raises(IdentityConflictError):
        await manager.submit_order(
            _intent(quantity=Decimal("3")),
            processing_time=NOW,
        )


@async_test
async def test_cancelled_order_replay_and_duplicate_submission_stay_terminal() -> None:
    writer = InMemoryAccountWriter(ACCOUNT)
    manager, risk = _manager(writer, _approved())
    intent = _intent()
    accepted = await manager.submit_order(intent, processing_time=NOW)
    cancel = CancelPaperOrderCommand(
        command_id=CommandId("cancel-1"),
        account_id=ACCOUNT,
        order_id=OrderId("order-1"),
        client_order_id=ClientOrderId("client-1"),
        requested_at=NOW + timedelta(seconds=1),
    )
    cancelled = await manager.cancel_order(cancel)
    history_before_replays = writer.status_history(OrderId("order-1"))
    sequence = writer.get_order(OrderId("order-1")).accepted_sequence

    original_replay = await manager.submit_order(intent, processing_time=NOW + timedelta(seconds=2))
    duplicate = await manager.submit_order(
        _intent(command_id="command-2"),
        processing_time=NOW + timedelta(seconds=3),
    )
    duplicate_replay = await manager.submit_order(
        _intent(command_id="command-2"),
        processing_time=NOW + timedelta(seconds=4),
    )

    assert accepted.status is AccountCommandStatus.ACCEPTED
    assert cancelled.status is AccountCommandStatus.ACCEPTED
    assert original_replay == accepted
    assert duplicate.status is AccountCommandStatus.REJECTED
    assert duplicate_replay == duplicate
    assert duplicate.order is not None
    assert duplicate.order.status is PaperOrderStatus.CANCELLED
    assert duplicate.order.accepted_at == accepted.order.accepted_at
    assert duplicate.order.accepted_sequence == sequence
    assert duplicate.diagnostic is not None
    assert duplicate.diagnostic.code == "order_terminal"
    assert writer.status_history(OrderId("order-1")) == history_before_replays
    assert writer.get_order(OrderId("order-1")).accepted_sequence == sequence
    assert risk is not None and len(risk.contexts) == 1


@async_test
async def test_command_conflict_is_detected_before_second_risk_check() -> None:
    writer = InMemoryAccountWriter(ACCOUNT)
    manager, risk = _manager(writer, _approved())
    await manager.submit_order(_intent(), processing_time=NOW)

    with pytest.raises(IdentityConflictError):
        await manager.submit_order(
            _intent(quantity=Decimal("3")),
            processing_time=NOW + timedelta(seconds=1),
        )

    assert risk is not None and len(risk.contexts) == 1


@async_test
async def test_order_and_client_idempotency_ignore_new_command_id_for_same_content() -> None:
    writer = InMemoryAccountWriter(ACCOUNT)
    manager, _ = _manager(writer, _approved())
    first = await manager.submit_order(_intent(), processing_time=NOW)
    same_order = await manager.submit_order(
        _intent(command_id="command-2"), processing_time=NOW
    )
    second = await manager.submit_order(
        _intent(
            order_id="order-2",
            client_order_id="client-2",
            command_id="command-3",
        ),
        processing_time=NOW,
    )
    same_client = await manager.submit_order(
        _intent(
            order_id="order-2",
            client_order_id="client-2",
            command_id="command-4",
        ),
        processing_time=NOW,
    )

    assert same_order.order_id == first.order_id
    assert same_order.order is not None and same_order.order.accepted_sequence == 1
    assert second.order is not None and second.order.accepted_sequence == 2
    assert same_client.order_id == second.order_id
    assert len(writer.orders()) == 2
    assert len(writer.status_history(OrderId("order-1"))) == 4
    assert len(writer.status_history(OrderId("order-2"))) == 4


@async_test
async def test_order_and_client_identity_conflicts_are_rejected() -> None:
    writer = InMemoryAccountWriter(ACCOUNT)
    manager, _ = _manager(writer, _approved())
    await manager.submit_order(_intent(), processing_time=NOW)

    with pytest.raises(IdentityConflictError):
        await manager.submit_order(
            _intent(command_id="command-2", side=PaperOrderSide.SELL),
            processing_time=NOW,
        )
    with pytest.raises(IdentityConflictError):
        await manager.submit_order(
            _intent(
                order_id="order-2",
                command_id="command-3",
            ),
            processing_time=NOW,
        )


@async_test
async def test_concurrent_unique_submissions_have_strict_fifo_sequences() -> None:
    writer = InMemoryAccountWriter(ACCOUNT)
    manager, _ = _manager(writer, _approved())
    intents = tuple(
        _intent(
            order_id=f"order-{index}",
            client_order_id=f"client-{index}",
            command_id=f"command-{index}",
            strategy_run_id=f"strategy-{index % 2}",
        )
        for index in range(1, 11)
    )
    results = await asyncio.gather(
        *(manager.submit_order(intent, processing_time=NOW) for intent in intents)
    )
    sequences = sorted(result.order.accepted_sequence for result in results if result.order)

    assert sequences == list(range(1, 11))
    assert len(writer.orders()) == 10
    assert len({order.accepted_sequence for order in writer.orders()}) == 10


@async_test
async def test_concurrent_same_command_and_client_are_idempotent() -> None:
    writer = InMemoryAccountWriter(ACCOUNT)
    manager, risk = _manager(writer, _approved())
    intent = _intent()
    results = await asyncio.gather(
        *(manager.submit_order(intent, processing_time=NOW) for _ in range(10))
    )

    assert all(result == results[0] for result in results)
    assert len(writer.orders()) == 1
    assert len(writer.status_history(OrderId("order-1"))) == 4
    assert risk is not None and len(risk.contexts) == 1


@async_test
async def test_wrong_account_is_explicitly_rejected() -> None:
    writer = InMemoryAccountWriter(ACCOUNT)
    manager, _ = _manager(writer, _approved())
    result = await manager.submit_order(
        _intent(),
        processing_time=NOW,
    )
    assert result.status is AccountCommandStatus.ACCEPTED

    wrong_intent = PaperOrderIntent(
        order_id=OrderId("order-wrong-account"),
        client_order_id=ClientOrderId("client-wrong-account"),
        command_id=CommandId("command-wrong-account"),
        account_id=AccountId("other-account"),
        strategy_run_id=StrategyRunId("strategy-1"),
        instrument=AAPL,
        side=PaperOrderSide.BUY,
        quantity=Decimal("1"),
        created_at=NOW,
    )
    wrong = await manager.submit_order(wrong_intent, processing_time=NOW)
    assert wrong.status is AccountCommandStatus.REJECTED
    assert wrong.order is None


@async_test
async def test_cancel_unknown_pending_duplicate_and_terminal_orders() -> None:
    writer = InMemoryAccountWriter(ACCOUNT)
    manager, _ = _manager(writer, _approved())
    unknown_command = CancelPaperOrderCommand(
        command_id=CommandId("cancel-unknown"),
        account_id=ACCOUNT,
        order_id=OrderId("missing"),
        client_order_id=ClientOrderId("missing-client"),
        requested_at=NOW,
    )
    unknown = await manager.cancel_order(unknown_command)
    assert unknown.status is AccountCommandStatus.REJECTED
    assert unknown.diagnostic is not None
    assert unknown.diagnostic.code == "unknown_order"

    await manager.submit_order(_intent(), processing_time=NOW)
    cancel = CancelPaperOrderCommand(
        command_id=CommandId("cancel-1"),
        account_id=ACCOUNT,
        order_id=OrderId("order-1"),
        client_order_id=ClientOrderId("client-1"),
        requested_at=NOW + timedelta(seconds=1),
    )
    cancelled = await manager.cancel_order(cancel)
    repeated = await manager.cancel_order(cancel)
    assert cancelled.status is AccountCommandStatus.ACCEPTED
    assert cancelled.order is not None
    assert cancelled.order.status is PaperOrderStatus.CANCELLED
    assert repeated == cancelled
    assert len(writer.status_history(OrderId("order-1"))) == 5

    terminal_cancel = CancelPaperOrderCommand(
        command_id=CommandId("cancel-2"),
        account_id=ACCOUNT,
        order_id=OrderId("order-1"),
        client_order_id=ClientOrderId("client-1"),
        requested_at=NOW + timedelta(seconds=2),
    )
    terminal = await manager.cancel_order(terminal_cancel)
    assert terminal.status is AccountCommandStatus.REJECTED
    assert len(writer.status_history(OrderId("order-1"))) == 5


@async_test
async def test_account_writer_keeps_state_and_history_consistent() -> None:
    writer = InMemoryAccountWriter(ACCOUNT)
    manager, _ = _manager(writer, _approved())
    await manager.submit_order(_intent(), processing_time=NOW)
    await manager.cancel_order(
        CancelPaperOrderCommand(
            command_id=CommandId("cancel-1"),
            account_id=ACCOUNT,
            order_id=OrderId("order-1"),
            client_order_id=ClientOrderId("client-1"),
            requested_at=NOW + timedelta(seconds=1),
        )
    )

    for order in writer.orders():
        history = writer.status_history(order.order_id)
        assert history
        assert history[-1].new_status is order.status
        assert all(event.order_id == order.order_id for event in history)
        assert len({event.event_id for event in history}) == len(history)
