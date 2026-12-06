"""Deterministic PaperFill conversion and identity tests."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from quant_core.data.contracts import Instrument
from quant_core.paper import (
    AccountId,
    ClientOrderId,
    CommandId,
    ExecutionDecisionStatus,
    FillId,
    FillRegistryStatus,
    IdentityConflictError,
    InMemoryFillRegistry,
    PaperFill,
    PaperOrderIntent,
    PaperOrderSide,
    QuoteExecutionPolicy,
    StrategyRunId,
    paper_fill_candidate_from_execution,
)
from quant_core.paper.errors import ContractViolation, ValidationError

NOW = datetime(2026, 1, 2, 14, 30, tzinfo=UTC)
AAPL = Instrument(symbol="AAPL", exchange="NASDAQ")
MSFT = Instrument(symbol="MSFT", exchange="NASDAQ")


def _intent(
    *,
    order_id: str = "order-1",
    client_order_id: str = "client-1",
    command_id: str = "command-1",
    side: PaperOrderSide = PaperOrderSide.BUY,
    quantity: Decimal = Decimal("100"),
    instrument: Instrument = AAPL,
) -> PaperOrderIntent:
    return PaperOrderIntent(
        order_id=order_id,
        client_order_id=ClientOrderId(client_order_id),
        command_id=CommandId(command_id),
        account_id=AccountId("paper-usd"),
        strategy_run_id=StrategyRunId("strategy-1"),
        instrument=instrument,
        side=side,
        quantity=quantity,
        created_at=NOW,
    )


def _quote_policy_decision(intent: PaperOrderIntent | None = None):
    order = intent or _intent()
    from tests.unit.test_paper_execution import _quote

    return QuoteExecutionPolicy().evaluate(
        order,
        _quote(),
        NOW + timedelta(seconds=1),
    )


def _candidate(
    intent: PaperOrderIntent | None = None,
    *,
    accepted_at: datetime = NOW + timedelta(seconds=1),
    executed_at: datetime = NOW + timedelta(seconds=1),
):
    order = intent or _intent()
    decision = _quote_policy_decision(order)
    return paper_fill_candidate_from_execution(
        order,
        decision,
        accepted_at=accepted_at,
        executed_at=executed_at,
    )


def test_buy_and_sell_paper_fill_preserve_decision_prices_and_costs() -> None:
    buy = _candidate()
    sell_intent = _intent(
        order_id="order-2",
        client_order_id="client-2",
        command_id="command-2",
        side=PaperOrderSide.SELL,
    )
    sell = _candidate(sell_intent)

    assert buy.reference_price == Decimal("100.10")
    assert buy.execution_price == Decimal("100.20010")
    assert sell.reference_price == Decimal("100.00")
    assert sell.execution_price == Decimal("99.90000")
    assert buy.commission == Decimal("0")
    assert buy.commission_currency == "USD"
    assert buy.quote_id == sell.quote_id
    assert buy.slippage_model_identity == sell.slippage_model_identity


def test_candidate_materialization_is_explicit_and_does_not_change_order_state() -> None:
    candidate = _candidate()
    fill = candidate.materialize()

    assert isinstance(fill, PaperFill)
    assert fill == candidate.materialize()
    assert fill.order_id == candidate.order_id


def test_fill_id_is_deterministic_and_contains_full_context() -> None:
    first = _candidate()
    repeated = _candidate()
    changed_time = _candidate(executed_at=NOW + timedelta(seconds=2))

    assert first.fill_id == repeated.fill_id
    assert str(first.fill_id).startswith("pfill-")
    assert first.fill_id != changed_time.fill_id


def test_registry_is_idempotent_and_detects_fill_and_order_conflicts() -> None:
    registry = InMemoryFillRegistry()
    first = registry.register(_candidate().materialize())
    duplicate = registry.register(_candidate().materialize())

    assert first.status is FillRegistryStatus.ACCEPTED
    assert duplicate.status is FillRegistryStatus.DUPLICATE
    assert len(registry.fills()) == 1

    with pytest.raises(IdentityConflictError):
        registry.register(
            replace(
                first.fill,
                fill_id=FillId("different-fill"),
                execution_price=Decimal("100.30000"),
            )
        )

    with pytest.raises(IdentityConflictError):
        registry.register(
            replace(first.fill, fill_id=FillId("another-fill"))
        )


def test_different_orders_may_reference_the_same_quote() -> None:
    registry = InMemoryFillRegistry()
    first = _candidate(_intent()).materialize()
    second = _candidate(
        _intent(
            order_id="order-2",
            client_order_id="client-2",
            command_id="command-2",
        )
    ).materialize()

    assert first.quote_id == second.quote_id
    assert registry.register(first).status is FillRegistryStatus.ACCEPTED
    assert registry.register(second).status is FillRegistryStatus.ACCEPTED
    assert len(registry.fills()) == 2


def test_rejected_decision_cannot_become_a_fill() -> None:
    from tests.unit.test_paper_execution import _quote

    intent = _intent()
    decision = QuoteExecutionPolicy().evaluate(
        intent,
        _quote(bid="100.10", ask="100.00"),
        NOW + timedelta(seconds=1),
    )

    assert decision.status is ExecutionDecisionStatus.REJECTED
    with pytest.raises(ContractViolation):
        paper_fill_candidate_from_execution(
            intent,
            decision,
            accepted_at=NOW + timedelta(seconds=1),
            executed_at=NOW + timedelta(seconds=1),
        )


@pytest.mark.parametrize(
    "bad_intent",
    [
        _intent(instrument=MSFT),
        _intent(side=PaperOrderSide.SELL),
        _intent(quantity=Decimal("99")),
    ],
)
def test_order_and_decision_identity_or_quantity_must_match(
    bad_intent: PaperOrderIntent,
) -> None:
    decision = _quote_policy_decision(_intent())
    with pytest.raises(ContractViolation):
        paper_fill_candidate_from_execution(
            bad_intent,
            decision,
            accepted_at=NOW + timedelta(seconds=1),
            executed_at=NOW + timedelta(seconds=1),
        )


def test_fill_conversion_rejects_time_causality_and_stale_quote() -> None:
    with pytest.raises(ContractViolation, match="acceptance"):
        _candidate(
            accepted_at=NOW + timedelta(seconds=2),
            executed_at=NOW + timedelta(seconds=1),
        )
    with pytest.raises(ContractViolation, match="three-second"):
        _candidate(
            accepted_at=NOW + timedelta(seconds=1),
            executed_at=NOW + timedelta(seconds=4),
        )


def test_invalid_fill_numbers_and_times_are_rejected() -> None:
    fill = _candidate().materialize()
    with pytest.raises(ValidationError):
        replace(fill, quantity=Decimal("0"))
    with pytest.raises(ValidationError):
        replace(fill, execution_price=Decimal("0"))
    with pytest.raises(ValidationError):
        replace(fill, commission=Decimal("-1"))
    with pytest.raises(ValidationError):
        replace(fill, executed_at=datetime(2026, 1, 2, 14, 30))


def test_conversion_does_not_reapply_commission_or_slippage() -> None:
    decision = _quote_policy_decision()
    candidate = paper_fill_candidate_from_execution(
        _intent(),
        decision,
        accepted_at=NOW + timedelta(seconds=1),
        executed_at=NOW + timedelta(seconds=1),
    )

    assert candidate.execution_price == decision.execution_price
    assert candidate.commission == decision.commission
    assert candidate.slippage_model_identity == decision.slippage_model
    assert candidate.commission_model_identity == decision.commission_model


def test_registry_candidate_submission_is_explicit_and_repeatable() -> None:
    registry = InMemoryFillRegistry()
    candidate = _candidate()

    assert registry.fills() == ()
    first = registry.register_candidate(candidate)
    repeated = registry.register_candidate(candidate)

    assert first.status is FillRegistryStatus.ACCEPTED
    assert repeated.status is FillRegistryStatus.DUPLICATE
    assert len(registry.fills()) == 1
