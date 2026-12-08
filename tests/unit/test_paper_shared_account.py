"""Tests for the pure-Python shared paper account and minimum risk boundary."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Coroutine
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from functools import wraps
from typing import Any, ParamSpec, TypeVar
from zoneinfo import ZoneInfo

import pytest

from quant_core.backtesting.calendar import ExchangeSession
from quant_core.data.contracts import Instrument
from quant_core.paper import (
    AccountCommandStatus,
    AccountExecutionStatus,
    AccountId,
    CancelPaperOrderCommand,
    CommandId,
    CommitOutcome,
    ConnectionState,
    EventId,
    ExecutionDecision,
    ExecutionResultStatus,
    ExplicitExchangeCalendar,
    KillSwitchState,
    MarketDataConnectionState,
    MarketDataQualityGate,
    MarketEvent,
    MarketEventType,
    MinimumRiskChecker,
    MinimumRiskLimits,
    PaperExecutionCoordinator,
    PaperFillCandidate,
    PaperOrderIntent,
    PaperOrderSide,
    PaperOrderStatus,
    PaperQuote,
    QuoteExecutionPolicy,
    QuoteId,
    QuoteSnapshot,
    ReconciliationPhase,
    RiskDecision,
    RiskDecisionStatus,
    RiskEvaluationContext,
    SharedPaperAccountWriter,
    StrategyRunId,
    paper_fill_candidate_from_execution,
)
from quant_core.paper.errors import ValidationError

NOW = datetime(2026, 1, 2, 15, 0, tzinfo=UTC)
ACCOUNT = AccountId("paper-usd")
AAPL = Instrument(symbol="AAPL", exchange="NASDAQ")
SESSION_CALENDAR = ExplicitExchangeCalendar(
    (
        ExchangeSession(
            session_id="session-2026-01-02",
            trading_day=date(2026, 1, 2),
            open_at=datetime(2026, 1, 2, 9, 30, tzinfo=ZoneInfo("America/New_York")),
            close_at=datetime(2026, 1, 2, 16, 0, tzinfo=ZoneInfo("America/New_York")),
        ),
    )
)
P = ParamSpec("P")
T = TypeVar("T")


def async_test[**P, T](
    function: Callable[P, Coroutine[Any, Any, T]],
) -> Callable[P, T]:
    """Run async tests without a pytest plugin dependency."""

    @wraps(function)
    def wrapped(*args: P.args, **kwargs: P.kwargs) -> T:
        return asyncio.run(function(*args, **kwargs))

    return wrapped


def _intent(
    *,
    order_id: str = "order-1",
    command_id: str | None = None,
    client_order_id: str | None = None,
    strategy_run_id: str = "strategy-1",
    side: PaperOrderSide = PaperOrderSide.BUY,
    quantity: Decimal = Decimal("10"),
) -> PaperOrderIntent:
    return PaperOrderIntent(
        order_id=order_id,
        client_order_id=client_order_id or f"client-{order_id}",
        command_id=command_id or f"command-{order_id}",
        account_id=ACCOUNT,
        strategy_run_id=StrategyRunId(strategy_run_id),
        instrument=AAPL,
        side=side,
        quantity=quantity,
        created_at=NOW,
    )


def _quote(quote_id: str = "quote-1") -> PaperQuote:
    event = MarketEvent(
        event_id=EventId(f"event-{quote_id}"),
        instrument=AAPL,
        event_type=MarketEventType.QUOTE,
        event_time=NOW,
        received_at=NOW,
        available_at=NOW,
        source="fake-provider",
        source_sequence=1,
        schema_version="1",
        payload_identity=f"payload-{quote_id}",
    )
    return PaperQuote(
        quote_id=QuoteId(quote_id),
        event=event,
        bid_price=Decimal("100"),
        ask_price=Decimal("100"),
        bid_size=Decimal("1"),
        ask_size=Decimal("1"),
    )


def _decision(intent: PaperOrderIntent, quote_id: str = "quote-1") -> ExecutionDecision:
    return QuoteExecutionPolicy().evaluate(intent, _quote(quote_id), NOW)


def _candidate(intent: PaperOrderIntent, quote_id: str = "quote-1") -> PaperFillCandidate:
    decision = _decision(intent, quote_id)
    return paper_fill_candidate_from_execution(
        intent,
        decision,
        accepted_at=NOW,
        executed_at=NOW + timedelta(seconds=1),
    )


class _OneQuoteSource:
    def __init__(self, snapshot: QuoteSnapshot) -> None:
        self.snapshot = snapshot

    def quotes_for(
        self,
        instrument: Instrument,
        processing_time: datetime,
    ) -> tuple[QuoteSnapshot, ...]:
        del instrument, processing_time
        return (self.snapshot,)


def _approved(intent: PaperOrderIntent) -> RiskDecision:
    return RiskDecision(
        status=RiskDecisionStatus.APPROVED,
        rule_id="test_approved",
        account_id=intent.account_id,
        strategy_run_id=intent.strategy_run_id,
        order_id=intent.order_id,
        input_snapshot_id=f"risk-{intent.order_id}",
        event_time=NOW,
    )


def _risk_context(
    intent: PaperOrderIntent,
    *,
    available_cash: Decimal = Decimal("10000"),
    available_position: Decimal = Decimal("100"),
    **overrides: object,
) -> RiskEvaluationContext:
    values: dict[str, object] = {
        "processing_time": NOW,
        "connection_state": ConnectionState.CONNECTED,
        "session_id": "session-1",
        "account_enabled": True,
        "account_halted": False,
        "strategy_active": True,
        "strategy_authorized": True,
        "session_allowed": True,
        "kill_switch_active": False,
        "quote_valid": True,
        "quote_fresh": True,
        "instrument_allowed": True,
        "side_allowed": True,
        "quantity": intent.quantity,
        "notional": intent.quantity * Decimal("100.1"),
        "available_cash": available_cash,
        "available_position": available_position,
        "input_snapshot_id": "snapshot-1",
        "account_id": intent.account_id,
        "strategy_run_id": intent.strategy_run_id,
        "order_id": intent.order_id,
    }
    values.update(overrides)
    return RiskEvaluationContext(**values)  # type: ignore[arg-type]


@async_test
async def test_shared_account_starts_as_usd_long_only_cash_account() -> None:
    writer = SharedPaperAccountWriter(ACCOUNT, initial_cash=Decimal("10000"))
    snapshot = writer.snapshot()

    assert snapshot.currency == "USD"
    assert snapshot.cash_balance == Decimal("10000")
    assert snapshot.reserved_cash == Decimal("0")
    assert snapshot.available_cash == Decimal("10000")
    assert snapshot.positions == ()

    with pytest.raises(ValidationError):
        SharedPaperAccountWriter(ACCOUNT, initial_cash=Decimal("-1"))
    with pytest.raises(ValidationError):
        SharedPaperAccountWriter(ACCOUNT, initial_cash=Decimal("0"))
    with pytest.raises(ValidationError):
        SharedPaperAccountWriter(
            ACCOUNT,
            initial_cash=Decimal("1"),
            maximum_commission=Decimal("-1"),
        )


@async_test
async def test_shared_account_disabled_or_halted_fails_closed() -> None:
    writer = SharedPaperAccountWriter(ACCOUNT, initial_cash=Decimal("10000"))
    intent = _intent()
    await writer.set_account_state(enabled=False)
    disabled = await writer.submit_order(
        intent,
        risk_decision=_approved(intent),
        execution_decision=_decision(intent),
    )
    assert disabled.diagnostic is not None
    assert disabled.diagnostic.code == "account_disabled"

    writer = SharedPaperAccountWriter(ACCOUNT, initial_cash=Decimal("10000"))
    await writer.set_account_state(halted=True)
    halted = await writer.submit_order(
        intent,
        risk_decision=_approved(intent),
        execution_decision=_decision(intent),
    )
    assert halted.diagnostic is not None
    assert halted.diagnostic.code == "account_halted"


@async_test
async def test_cash_reservation_competes_fifo_and_cancel_releases_it() -> None:
    writer = SharedPaperAccountWriter(ACCOUNT, initial_cash=Decimal("10000"))
    first = _intent(quantity=Decimal("80"))
    second = _intent(order_id="order-2", quantity=Decimal("80"))
    first_result = await writer.submit_order(
        first,
        risk_decision=_approved(first),
        execution_decision=_decision(first),
        accepted_at=NOW,
    )
    second_result = await writer.submit_order(
        second,
        risk_decision=_approved(second),
        execution_decision=_decision(second, "quote-2"),
        accepted_at=NOW + timedelta(seconds=1),
    )

    assert first_result.status is AccountCommandStatus.ACCEPTED
    assert second_result.status is AccountCommandStatus.REJECTED
    assert second_result.diagnostic is not None
    assert second_result.diagnostic.code == "insufficient_cash"
    assert writer.snapshot().reserved_cash == Decimal("8008.000")
    assert writer.snapshot().available_cash == Decimal("1992.000")

    repeated = await writer.submit_order(
        first,
        risk_decision=_approved(first),
        execution_decision=_decision(first),
    )
    assert repeated == first_result
    cancelled = await writer.cancel_order(
        CancelPaperOrderCommand(
            command_id=CommandId("cancel-1"),
            account_id=ACCOUNT,
            order_id=first.order_id,
            client_order_id=first.client_order_id,
            requested_at=NOW + timedelta(seconds=2),
        )
    )
    assert cancelled.status is AccountCommandStatus.ACCEPTED
    assert writer.snapshot().reserved_cash == Decimal("0")
    assert writer.snapshot().available_cash == Decimal("10000")


@async_test
async def test_acceptance_unknown_buy_keeps_cash_reservation_and_blocks_execution() -> None:
    writer = SharedPaperAccountWriter(ACCOUNT, initial_cash=Decimal("10000"))
    intent = _intent(order_id="unknown-buy", quantity=Decimal("80"))
    unknown = await writer.submit_order(
        intent,
        risk_decision=_approved(intent),
        execution_decision=_decision(intent),
        commit_outcome=CommitOutcome.UNKNOWN,
        reconciliation_phase=ReconciliationPhase.AFTER_ACCEPTANCE,
    )

    snapshot = writer.snapshot()
    assert unknown.status is AccountCommandStatus.RECONCILIATION_REQUIRED
    assert unknown.order is not None
    assert unknown.order.status is PaperOrderStatus.RECONCILIATION_REQUIRED
    assert unknown.order.accepted_at == NOW
    assert unknown.order.accepted_sequence == 1
    assert snapshot.reserved_cash == Decimal("8008.000")
    assert snapshot.available_cash == Decimal("1992.000")
    assert len(writer.reservations()) == 1

    duplicate = await writer.submit_order(
        intent,
        risk_decision=_approved(intent),
        execution_decision=_decision(intent),
        commit_outcome=CommitOutcome.UNKNOWN,
        reconciliation_phase=ReconciliationPhase.AFTER_ACCEPTANCE,
    )
    assert duplicate == unknown
    assert writer.snapshot() == snapshot

    blocked = await writer.submit_order(
        _intent(order_id="blocked-by-unknown", quantity=Decimal("20")),
        risk_decision=_approved(_intent(order_id="blocked-by-unknown", quantity=Decimal("20"))),
        execution_decision=_decision(
            _intent(order_id="blocked-by-unknown", quantity=Decimal("20"))
        ),
    )
    assert blocked.status is AccountCommandStatus.REJECTED
    assert blocked.diagnostic is not None
    assert blocked.diagnostic.code == "insufficient_cash"

    execution = await writer.submit_fill(_candidate(intent))
    assert execution.status is AccountExecutionStatus.NOT_COMMITTED
    assert writer.snapshot() == snapshot


@async_test
async def test_acceptance_unknown_sell_keeps_position_and_attribution_reservations() -> None:
    writer = SharedPaperAccountWriter(
        ACCOUNT,
        initial_cash=Decimal("10000"),
        initial_positions={AAPL: Decimal("100")},
        initial_strategy_positions={(StrategyRunId("strategy-a"), AAPL): Decimal("100")},
    )
    intent = _intent(
        order_id="unknown-sell",
        strategy_run_id="strategy-a",
        side=PaperOrderSide.SELL,
        quantity=Decimal("60"),
    )
    unknown = await writer.submit_order(
        intent,
        risk_decision=_approved(intent),
        execution_decision=_decision(intent),
        commit_outcome=CommitOutcome.UNKNOWN,
        reconciliation_phase=ReconciliationPhase.AFTER_ACCEPTANCE,
    )

    snapshot = writer.snapshot()
    strategy_position = snapshot.strategy_position_for(StrategyRunId("strategy-a"), AAPL)
    assert unknown.status is AccountCommandStatus.RECONCILIATION_REQUIRED
    assert unknown.order is not None
    assert unknown.order.status is PaperOrderStatus.RECONCILIATION_REQUIRED
    assert unknown.order.accepted_sequence == 1
    assert snapshot.position_for(AAPL).reserved_quantity == Decimal("60")
    assert snapshot.position_for(AAPL).available_quantity == Decimal("40")
    assert strategy_position.reserved_quantity == Decimal("60")
    assert strategy_position.available_quantity == Decimal("40")

    duplicate = await writer.submit_order(
        intent,
        risk_decision=_approved(intent),
        execution_decision=_decision(intent),
        commit_outcome=CommitOutcome.UNKNOWN,
        reconciliation_phase=ReconciliationPhase.AFTER_ACCEPTANCE,
    )
    assert duplicate == unknown
    assert writer.snapshot() == snapshot

    blocked = _intent(
        order_id="blocked-by-unknown-sell",
        strategy_run_id="strategy-a",
        side=PaperOrderSide.SELL,
        quantity=Decimal("50"),
    )
    blocked_result = await writer.submit_order(
        blocked,
        risk_decision=_approved(blocked),
        execution_decision=_decision(blocked),
    )
    assert blocked_result.status is AccountCommandStatus.REJECTED
    assert blocked_result.diagnostic is not None
    assert blocked_result.diagnostic.code == "insufficient_position"

    execution = await writer.submit_fill(_candidate(intent))
    assert execution.status is AccountExecutionStatus.NOT_COMMITTED
    assert writer.snapshot() == snapshot


@async_test
async def test_buy_fill_updates_cash_position_attribution_and_is_idempotent() -> None:
    writer = SharedPaperAccountWriter(ACCOUNT, initial_cash=Decimal("10000"))
    intent = _intent(quantity=Decimal("10"))
    await writer.submit_order(
        intent,
        risk_decision=_approved(intent),
        execution_decision=_decision(intent),
    )
    candidate = _candidate(intent)

    first = await writer.submit_fill(candidate)
    duplicate = await writer.submit_fill(candidate)
    snapshot = writer.snapshot()

    assert first.status is AccountExecutionStatus.COMMITTED
    assert duplicate.status is AccountExecutionStatus.DUPLICATE
    assert snapshot.cash_balance == Decimal("8999.000")
    assert snapshot.available_cash == Decimal("8999.000")
    assert snapshot.position_for(AAPL).quantity == Decimal("10")
    assert snapshot.strategy_position_for(StrategyRunId("strategy-1"), AAPL).quantity == Decimal(
        "10"
    )
    assert writer.fill(str(candidate.fill_id)) is not None


@async_test
async def test_position_reservation_and_strategy_attribution_prevent_cross_owner_sell() -> None:
    writer = SharedPaperAccountWriter(
        ACCOUNT,
        initial_cash=Decimal("10000"),
        initial_positions={AAPL: Decimal("100")},
        initial_strategy_positions={(StrategyRunId("strategy-a"), AAPL): Decimal("100")},
    )
    first = _intent(
        order_id="sell-a",
        strategy_run_id="strategy-a",
        side=PaperOrderSide.SELL,
        quantity=Decimal("60"),
    )
    result = await writer.submit_order(
        first,
        risk_decision=_approved(first),
        execution_decision=_decision(first, "quote-sell-a"),
    )
    assert result.status is AccountCommandStatus.ACCEPTED
    assert writer.snapshot().position_for(AAPL).available_quantity == Decimal("40")

    cross_owner = _intent(
        order_id="sell-b",
        strategy_run_id="strategy-b",
        side=PaperOrderSide.SELL,
        quantity=Decimal("1"),
    )
    rejected = await writer.submit_order(
        cross_owner,
        risk_decision=_approved(cross_owner),
        execution_decision=_decision(cross_owner, "quote-sell-b"),
    )
    assert rejected.status is AccountCommandStatus.REJECTED
    assert rejected.diagnostic is not None
    assert rejected.diagnostic.code == "strategy_position_conflict"

    await writer.cancel_order(
        CancelPaperOrderCommand(
            command_id=CommandId("cancel-sell-a"),
            account_id=ACCOUNT,
            order_id=first.order_id,
            client_order_id=first.client_order_id,
            requested_at=NOW + timedelta(seconds=1),
        )
    )
    assert writer.snapshot().position_for(AAPL).available_quantity == Decimal("100")


@async_test
async def test_concurrent_cash_reservations_are_serialized() -> None:
    writer = SharedPaperAccountWriter(ACCOUNT, initial_cash=Decimal("10000"))
    intents = (
        _intent(quantity=Decimal("80")),
        _intent(order_id="order-2", quantity=Decimal("80")),
    )

    async def submit(intent: PaperOrderIntent) -> AccountCommandStatus:
        result = await writer.submit_order(
            intent,
            risk_decision=_approved(intent),
            execution_decision=_decision(intent, f"quote-{intent.order_id}"),
        )
        return result.status

    results = await asyncio.gather(*(submit(intent) for intent in intents))
    assert sorted(results, key=str) == sorted(
        (AccountCommandStatus.ACCEPTED, AccountCommandStatus.REJECTED),
        key=str,
    )
    assert writer.snapshot().available_cash >= Decimal("0")


@async_test
async def test_kill_switch_cancels_pending_releases_reservations_and_requires_manual_recheck() -> (
    None
):
    writer = SharedPaperAccountWriter(ACCOUNT, initial_cash=Decimal("10000"))
    intent = _intent()
    accepted = await writer.submit_order(
        intent,
        risk_decision=_approved(intent),
        execution_decision=_decision(intent),
    )
    cancelled = await writer.activate_kill_switch(requested_at=NOW + timedelta(seconds=1))
    blocked = await writer.submit_order(
        _intent(order_id="blocked"),
        risk_decision=_approved(_intent(order_id="blocked")),
        execution_decision=_decision(_intent(order_id="blocked"), "quote-blocked"),
    )

    assert accepted.status is AccountCommandStatus.ACCEPTED
    assert len(cancelled) == 1
    assert cancelled[0].status is AccountCommandStatus.ACCEPTED
    assert blocked.status is AccountCommandStatus.REJECTED
    assert blocked.diagnostic is not None
    assert blocked.diagnostic.code == "kill_switch_active"
    assert writer.snapshot().kill_switch_state == KillSwitchState.ACTIVE.value
    assert writer.snapshot().reserved_cash == Decimal("0")
    assert (
        await writer.resume_kill_switch(
            manual_confirmation=False,
            state_recheck=lambda: True,
        )
        is False
    )
    assert (
        await writer.resume_kill_switch(
            manual_confirmation=True,
            state_recheck=lambda: True,
        )
        is True
    )


def test_minimum_risk_checker_requires_explicit_limits_and_audits_decision() -> None:
    intent = _intent()
    checker = MinimumRiskChecker(
        MinimumRiskLimits(max_quantity=Decimal("100"), max_notional=Decimal("10000"))
    )
    approved = checker.evaluate(intent, _risk_context(intent))
    rejected = checker.evaluate(
        intent,
        _risk_context(intent, quote_fresh=False),
    )

    assert approved.status is RiskDecisionStatus.APPROVED
    assert approved.rule_id == "minimum_risk_approved"
    assert approved.decision_id is not None
    assert approved.input_snapshot_id == "snapshot-1"
    assert rejected.status is RiskDecisionStatus.REJECTED
    assert rejected.diagnostic is not None
    assert rejected.diagnostic.code == "stale_quote"


@pytest.mark.parametrize(
    ("field", "expected"),
    [
        ("account_enabled", "account_disabled"),
        ("account_halted", "account_halted"),
        ("strategy_active", "strategy_inactive"),
        ("strategy_authorized", "strategy_unauthorized"),
        ("kill_switch_active", "kill_switch_active"),
        ("quote_valid", "invalid_quote"),
        ("instrument_allowed", "instrument_not_allowed"),
        ("side_allowed", "side_not_allowed"),
    ],
)
def test_minimum_risk_checker_fails_closed_for_required_flags(
    field: str,
    expected: str,
) -> None:
    intent = _intent()
    checker = MinimumRiskChecker(
        MinimumRiskLimits(max_quantity=Decimal("100"), max_notional=Decimal("10000"))
    )
    bad_value = field in {"account_halted", "kill_switch_active"}
    context = _risk_context(intent, **{field: bad_value})
    decision = checker.evaluate(intent, context)
    assert decision.status is RiskDecisionStatus.REJECTED
    assert decision.diagnostic is not None
    assert decision.diagnostic.code == expected


@pytest.mark.parametrize("identity_field", ["account_id", "strategy_run_id", "order_id"])
def test_minimum_risk_rejects_context_identity_mismatch(identity_field: str) -> None:
    intent = _intent()
    checker = MinimumRiskChecker(
        MinimumRiskLimits(max_quantity=Decimal("100"), max_notional=Decimal("10000"))
    )
    mismatched: object = {
        "account_id": AccountId("other-account"),
        "strategy_run_id": StrategyRunId("other-strategy"),
        "order_id": "other-order",
    }[identity_field]
    decision = checker.evaluate(intent, _risk_context(intent, **{identity_field: mismatched}))

    assert decision.status is RiskDecisionStatus.REJECTED
    assert decision.diagnostic is not None
    assert decision.diagnostic.code == "risk_identity_conflict"
    assert decision.account_id == intent.account_id
    assert decision.strategy_run_id == intent.strategy_run_id
    assert decision.order_id == intent.order_id


@async_test
@pytest.mark.parametrize("identity_field", ["account_id", "strategy_run_id", "order_id"])
async def test_shared_account_rejects_risk_decision_identity_mismatch(
    identity_field: str,
) -> None:
    writer = SharedPaperAccountWriter(ACCOUNT, initial_cash=Decimal("10000"))
    intent = _intent(order_id=f"risk-conflict-{identity_field}")
    values: dict[str, object] = {
        "account_id": AccountId("other-account"),
        "strategy_run_id": StrategyRunId("other-strategy"),
        "order_id": "other-order",
    }
    decision = replace(_approved(intent), **{identity_field: values[identity_field]})

    result = await writer.submit_order(
        intent,
        risk_decision=decision,
        execution_decision=_decision(intent),
    )

    assert result.status is AccountCommandStatus.REJECTED
    assert result.diagnostic is not None
    assert result.diagnostic.code == "risk_identity_conflict"
    assert writer.get_order(intent.order_id) is None
    assert writer.snapshot().reserved_cash == Decimal("0")


@async_test
async def test_shared_account_rejects_combined_risk_identity_mismatch() -> None:
    writer = SharedPaperAccountWriter(ACCOUNT, initial_cash=Decimal("10000"))
    intent = _intent(order_id="risk-conflict-combined")
    decision = replace(
        _approved(intent),
        account_id=AccountId("other-account"),
        strategy_run_id=StrategyRunId("other-strategy"),
        order_id="other-order",
    )

    result = await writer.submit_order(
        intent,
        risk_decision=decision,
        execution_decision=_decision(intent),
    )

    assert result.status is AccountCommandStatus.REJECTED
    assert result.diagnostic is not None
    assert result.diagnostic.code == "risk_identity_conflict"
    assert writer.get_order(intent.order_id) is None
    assert writer.snapshot().reserved_cash == Decimal("0")


@async_test
async def test_shared_account_requires_audited_approval_and_definite_commit() -> None:
    writer = SharedPaperAccountWriter(ACCOUNT, initial_cash=Decimal("10000"))
    intent = _intent()

    missing_audit = await writer.submit_order(
        intent,
        risk_decision=RiskDecision(status=RiskDecisionStatus.APPROVED),
        execution_decision=_decision(intent),
    )
    assert missing_audit.status is AccountCommandStatus.REJECTED
    assert missing_audit.diagnostic is not None
    assert missing_audit.diagnostic.code == "risk_audit_missing"

    not_committed = await writer.submit_order(
        _intent(order_id="not-committed"),
        risk_decision=_approved(_intent(order_id="not-committed")),
        execution_decision=_decision(_intent(order_id="not-committed")),
        commit_outcome=CommitOutcome.DEFINITELY_NOT_COMMITTED,
    )
    assert not_committed.status is AccountCommandStatus.REJECTED
    assert not_committed.diagnostic is not None
    assert not_committed.diagnostic.code == "not_committed"
    assert writer.snapshot().reserved_cash == Decimal("0")

    after_acceptance = _intent(order_id="unknown-after-acceptance")
    unknown = await writer.submit_order(
        after_acceptance,
        risk_decision=_approved(after_acceptance),
        execution_decision=_decision(after_acceptance),
        commit_outcome=CommitOutcome.UNKNOWN,
        reconciliation_phase=ReconciliationPhase.AFTER_ACCEPTANCE,
    )
    assert unknown.status is AccountCommandStatus.RECONCILIATION_REQUIRED
    assert unknown.order is not None
    assert unknown.order.accepted_at == NOW
    assert unknown.order.accepted_sequence == 1
    assert writer.snapshot().reserved_cash == Decimal("1001.000")


@async_test
async def test_fill_failure_does_not_publish_partial_account_state() -> None:
    calls = 0

    def fail_on_fill() -> None:
        nonlocal calls
        calls += 1
        if calls == 2:
            raise RuntimeError("injected fill failure")

    writer = SharedPaperAccountWriter(
        ACCOUNT,
        initial_cash=Decimal("10000"),
        failure_injector=fail_on_fill,
    )
    intent = _intent()
    accepted = await writer.submit_order(
        intent,
        risk_decision=_approved(intent),
        execution_decision=_decision(intent),
    )
    before = writer.snapshot()
    result = await writer.submit_fill(_candidate(intent))

    assert accepted.status is AccountCommandStatus.ACCEPTED
    assert result.status is AccountExecutionStatus.UNKNOWN
    assert writer.snapshot() == before
    assert writer.fill(str(_candidate(intent).fill_id)) is None
    assert len(writer.reservations()) == 1


@async_test
async def test_shared_writer_can_serve_as_account_execution_port_without_filling_order() -> None:
    writer = SharedPaperAccountWriter(ACCOUNT, initial_cash=Decimal("10000"))
    intent = _intent()
    await writer.submit_order(
        intent,
        risk_decision=_approved(intent),
        execution_decision=_decision(intent),
    )
    candidate = _candidate(intent)
    result = await writer.submit_fill(candidate)
    order = writer._order_writer.get_order(intent.order_id)  # noqa: SLF001

    assert result.status is AccountExecutionStatus.COMMITTED
    assert order is not None
    assert order.status is PaperOrderStatus.PENDING


@async_test
async def test_coordinator_uses_shared_writer_as_the_account_execution_boundary() -> None:
    writer = SharedPaperAccountWriter(ACCOUNT, initial_cash=Decimal("10000"))
    intent = _intent(quantity=Decimal("1"))
    accepted = await writer.submit_order(
        intent,
        risk_decision=_approved(intent),
        execution_decision=_decision(intent),
    )
    quote = _quote()
    assessment = MarketDataQualityGate(calendar=SESSION_CALENDAR).process(
        quote,
        processing_time=NOW + timedelta(seconds=1),
    )
    coordinator = PaperExecutionCoordinator(
        account_id=ACCOUNT,
        order_source=writer,
        quote_source=_OneQuoteSource(
            QuoteSnapshot(
                quote=quote,
                assessment=assessment,
                connection_state=MarketDataConnectionState.ACTIVE,
            )
        ),
        account_execution_port=writer,
        session_calendar=SESSION_CALENDAR,
    )

    result = await coordinator.execute_order(
        intent.order_id,
        processing_time=NOW + timedelta(seconds=1),
    )

    assert accepted.status is AccountCommandStatus.ACCEPTED
    assert result.status is ExecutionResultStatus.ACCOUNT_PORT_ACCEPTED
    assert writer.snapshot().cash_balance == Decimal("9899.90000")
    assert writer.snapshot().position_for(AAPL).quantity == Decimal("1")
    order = writer.get_order(intent.order_id)
    assert order is not None
    assert order.status is PaperOrderStatus.PENDING
