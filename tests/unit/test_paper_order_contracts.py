"""Contract tests for immutable P5 paper-order domain records."""

from __future__ import annotations

from dataclasses import FrozenInstanceError, replace
from datetime import UTC, datetime, timedelta, timezone
from decimal import Decimal

import pytest

from quant_core.data.contracts import Instrument
from quant_core.paper import (
    AccountId,
    CancelPaperOrderCommand,
    ClientOrderId,
    CommandId,
    ContractViolation,
    Diagnostic,
    PaperOrder,
    PaperOrderDiagnosticCode,
    PaperOrderIntent,
    PaperOrderSide,
    PaperOrderStatus,
    PaperOrderStatusEvent,
    PaperOrderType,
    StatusEventId,
    StrategyRunId,
    is_valid_order_status_transition,
    order_identity_conflicts,
    status_event_identity_conflicts,
    status_event_is_duplicate,
)
from quant_core.paper.errors import ValidationError
from quant_core.paper.types import OrderId

NOW = datetime(2026, 1, 2, 15, 0, tzinfo=UTC)
INSTRUMENT = Instrument(symbol="AAPL", exchange="NASDAQ")


def _intent(**overrides: object) -> PaperOrderIntent:
    values: dict[str, object] = {
        "order_id": OrderId("order-1"),
        "client_order_id": ClientOrderId("client-1"),
        "command_id": CommandId("command-1"),
        "account_id": AccountId("paper-usd"),
        "strategy_run_id": StrategyRunId("strategy-1"),
        "instrument": INSTRUMENT,
        "side": PaperOrderSide.BUY,
        "quantity": Decimal("2"),
        "created_at": NOW,
        "order_type": PaperOrderType.MARKET,
    }
    values.update(overrides)
    return PaperOrderIntent(**values)  # type: ignore[arg-type]


def _accepted_order(
    *,
    status: PaperOrderStatus = PaperOrderStatus.PENDING,
    accepted_at: datetime = NOW + timedelta(seconds=1),
    accepted_sequence: int = 1,
    updated_at: datetime | None = None,
) -> PaperOrder:
    return PaperOrder(
        order_id=OrderId("order-1"),
        client_order_id=ClientOrderId("client-1"),
        command_id=CommandId("command-1"),
        account_id=AccountId("paper-usd"),
        strategy_run_id=StrategyRunId("strategy-1"),
        instrument=INSTRUMENT,
        side=PaperOrderSide.BUY,
        quantity=Decimal("2"),
        created_at=NOW,
        order_type=PaperOrderType.MARKET,
        status=status,
        accepted_at=accepted_at,
        accepted_sequence=accepted_sequence,
        updated_at=updated_at,
    )


def _status_event(
    *,
    event_id: str = "status-event-1",
    previous: PaperOrderStatus | None = PaperOrderStatus.PENDING,
    new: PaperOrderStatus = PaperOrderStatus.FILLED,
    occurred_at: datetime = NOW + timedelta(seconds=2),
    command_id: str = "command-2",
    reason_code: str = "execution_confirmed",
) -> PaperOrderStatusEvent:
    return PaperOrderStatusEvent(
        event_id=StatusEventId(event_id),
        order_id=OrderId("order-1"),
        previous_status=previous,
        new_status=new,
        occurred_at=occurred_at,
        command_id=CommandId(command_id),
        reason_code=reason_code,
    )


def test_buy_sell_market_intents_and_order_conversion_are_valid() -> None:
    buy = _intent(side=PaperOrderSide.BUY)
    sell = _intent(side=PaperOrderSide.SELL, order_id=OrderId("order-2"))
    order = PaperOrder.from_intent(buy)

    assert buy.side is PaperOrderSide.BUY
    assert sell.side is PaperOrderSide.SELL
    assert buy.order_type is PaperOrderType.MARKET
    assert order.status is PaperOrderStatus.CREATED
    assert order.updated_at == NOW
    assert order.accepted_sequence is None


@pytest.mark.parametrize("invalid_side", ["hold", "BUY", None])
def test_invalid_order_side_is_rejected(invalid_side: object) -> None:
    with pytest.raises(ValidationError):
        _intent(side=invalid_side)


@pytest.mark.parametrize("invalid_type", ["limit", "stop", "stop_limit", None])
def test_limit_stop_and_other_order_types_are_rejected(invalid_type: object) -> None:
    with pytest.raises(ValidationError):
        _intent(order_type=invalid_type)


@pytest.mark.parametrize(
    "quantity",
    [Decimal("0"), Decimal("-1"), 1.0, Decimal("NaN"), Decimal("Infinity")],
)
def test_order_quantity_requires_positive_finite_decimal(quantity: object) -> None:
    with pytest.raises(ValidationError):
        _intent(quantity=quantity)


def test_order_identity_is_trimmed_and_object_is_frozen() -> None:
    intent = _intent(
        order_id=OrderId(" order-1 "),
        client_order_id=ClientOrderId(" client-1 "),
        command_id=CommandId(" command-1 "),
        account_id=AccountId(" paper-usd "),
        strategy_run_id=StrategyRunId(" strategy-1 "),
    )
    assert intent.order_id == "order-1"
    assert intent.client_order_id == "client-1"
    assert intent.command_id == "command-1"
    assert intent.account_id == "paper-usd"
    assert intent.strategy_run_id == "strategy-1"
    with pytest.raises(FrozenInstanceError):
        intent.quantity = Decimal("3")  # type: ignore[misc]


@pytest.mark.parametrize(
    "field_name",
    ("order_id", "client_order_id", "command_id", "account_id", "strategy_run_id"),
)
@pytest.mark.parametrize("value", ["", "   ", 123, None])
def test_empty_whitespace_and_non_string_identities_are_rejected(
    field_name: str,
    value: object,
) -> None:
    with pytest.raises(ValidationError, match=field_name):
        _intent(**{field_name: value})


@pytest.mark.parametrize(
    "timestamp_field",
    ("created_at",),
)
def test_intent_requires_aware_utc_time(timestamp_field: str) -> None:
    with pytest.raises(ValidationError, match="aware UTC"):
        _intent(**{timestamp_field: datetime(2026, 1, 2, 15, 0)})
    with pytest.raises(ValidationError, match="aware UTC"):
        _intent(
            **{
                timestamp_field: datetime(
                    2026,
                    1,
                    2,
                    23,
                    0,
                    tzinfo=timezone(timedelta(hours=8)),
                )
            }
        )


def test_accepted_order_requires_sequence_and_causal_timestamps() -> None:
    with pytest.raises(ContractViolation, match="accepted_at"):
        _accepted_order(accepted_sequence=None)  # type: ignore[arg-type]
    with pytest.raises(ContractViolation, match="accepted_at"):
        _accepted_order(accepted_at=None)  # type: ignore[arg-type]
    with pytest.raises(ContractViolation, match="positive integer"):
        _accepted_order(accepted_sequence=0)
    with pytest.raises(ContractViolation, match="positive integer"):
        _accepted_order(accepted_sequence=True)  # type: ignore[arg-type]
    with pytest.raises(ContractViolation, match="accepted_at"):
        _accepted_order(accepted_at=NOW - timedelta(seconds=1))
    with pytest.raises(ContractViolation, match="updated_at"):
        _accepted_order(updated_at=NOW - timedelta(seconds=1))
    with pytest.raises(ContractViolation, match="updated_at"):
        _accepted_order(updated_at=NOW)


def test_unaccepted_order_cannot_carry_acceptance_metadata() -> None:
    created = PaperOrder.from_intent(_intent())
    assert created.status is PaperOrderStatus.CREATED
    with pytest.raises(ContractViolation, match="unaccepted"):
        replace(
            created,
            accepted_at=NOW + timedelta(seconds=1),
            accepted_sequence=1,
        )


def test_status_lifecycle_and_terminal_semantics_are_explicit() -> None:
    transitions = (
        (None, PaperOrderStatus.CREATED),
        (PaperOrderStatus.CREATED, PaperOrderStatus.RISK_CHECK),
        (PaperOrderStatus.RISK_CHECK, PaperOrderStatus.ACCEPTED),
        (PaperOrderStatus.ACCEPTED, PaperOrderStatus.PENDING),
        (PaperOrderStatus.PENDING, PaperOrderStatus.FILLED),
    )
    assert all(is_valid_order_status_transition(*transition) for transition in transitions)
    assert not is_valid_order_status_transition(
        PaperOrderStatus.FILLED, PaperOrderStatus.PENDING
    )
    pre_acceptance_rejection = replace(
        PaperOrder.from_intent(_intent()),
        status=PaperOrderStatus.REJECTED,
    )
    assert pre_acceptance_rejection.accepted_sequence is None
    assert all(
        _accepted_order(status=status).is_terminal
        for status in (
            PaperOrderStatus.FILLED,
            PaperOrderStatus.CANCELLED,
            PaperOrderStatus.REJECTED,
            PaperOrderStatus.EXPIRED,
            PaperOrderStatus.RECONCILIATION_REQUIRED,
        )
    )
    assert not hasattr(PaperOrderStatus, "PARTIALLY_FILLED")


def test_reconciliation_required_is_not_success_or_rejection() -> None:
    before_acceptance = replace(
        PaperOrder.from_intent(_intent()),
        status=PaperOrderStatus.RECONCILIATION_REQUIRED,
    )
    after_acceptance = _accepted_order(status=PaperOrderStatus.RECONCILIATION_REQUIRED)

    assert before_acceptance.accepted_at is None
    assert before_acceptance.accepted_sequence is None
    assert after_acceptance.accepted_at == NOW + timedelta(seconds=1)
    assert after_acceptance.accepted_sequence == 1
    for order in (before_acceptance, after_acceptance):
        assert order.status is PaperOrderStatus.RECONCILIATION_REQUIRED
        assert order.status is not PaperOrderStatus.FILLED
        assert order.status is not PaperOrderStatus.REJECTED
    assert (
        PaperOrderDiagnosticCode.RECONCILIATION_REQUIRED.value
        == "reconciliation_required"
    )


def test_reconciliation_metadata_is_optional_before_acceptance_but_never_partial() -> None:
    created = PaperOrder.from_intent(_intent())
    with pytest.raises(ContractViolation, match="supplied together"):
        replace(
            created,
            status=PaperOrderStatus.RECONCILIATION_REQUIRED,
            accepted_at=NOW + timedelta(seconds=1),
        )
    with pytest.raises(ContractViolation, match="supplied together"):
        replace(
            created,
            status=PaperOrderStatus.RECONCILIATION_REQUIRED,
            accepted_sequence=1,
        )


def test_reconciliation_status_events_cover_both_boundaries_and_do_not_auto_resume() -> None:
    before_acceptance = _status_event(
        event_id="reconcile-before",
        previous=PaperOrderStatus.RISK_CHECK,
        new=PaperOrderStatus.RECONCILIATION_REQUIRED,
        reason_code="unknown_acceptance_result",
    )
    after_acceptance = _status_event(
        event_id="reconcile-after",
        previous=PaperOrderStatus.PENDING,
        new=PaperOrderStatus.RECONCILIATION_REQUIRED,
        reason_code="unknown_commit_result",
    )
    assert before_acceptance.new_status is PaperOrderStatus.RECONCILIATION_REQUIRED
    assert after_acceptance.new_status is PaperOrderStatus.RECONCILIATION_REQUIRED
    assert not is_valid_order_status_transition(
        PaperOrderStatus.RECONCILIATION_REQUIRED,
        PaperOrderStatus.PENDING,
    )
    assert not is_valid_order_status_transition(
        PaperOrderStatus.RECONCILIATION_REQUIRED,
        PaperOrderStatus.FILLED,
    )


def test_status_event_is_immutable_and_requires_valid_transition() -> None:
    event = _status_event()
    assert event.event_id == "status-event-1"
    with pytest.raises(FrozenInstanceError):
        event.new_status = PaperOrderStatus.CANCELLED  # type: ignore[misc]
    with pytest.raises(ContractViolation, match="invalid"):
        _status_event(previous=PaperOrderStatus.FILLED, new=PaperOrderStatus.PENDING)
    with pytest.raises(ContractViolation, match="invalid"):
        _status_event(previous=None, new=PaperOrderStatus.ACCEPTED)


def test_status_event_duplicate_and_identity_conflict_are_distinct() -> None:
    original = _status_event()
    duplicate = _status_event()
    conflict = _status_event(reason_code="different_reason")

    assert status_event_is_duplicate(original, duplicate)
    assert not status_event_identity_conflicts(original, duplicate)
    assert status_event_identity_conflicts(original, conflict)
    assert not status_event_is_duplicate(original, conflict)


def test_status_event_requires_utc_time_and_reason() -> None:
    with pytest.raises(ValidationError, match="aware UTC"):
        _status_event(occurred_at=datetime(2026, 1, 2, 15, 0))
    with pytest.raises(ValidationError, match="reason_code"):
        _status_event(reason_code="   ")
    event = PaperOrderStatusEvent(
        event_id=StatusEventId("status-event-2"),
        order_id=OrderId("order-1"),
        previous_status=PaperOrderStatus.PENDING,
        new_status=PaperOrderStatus.REJECTED,
        occurred_at=NOW,
        command_id=CommandId("command-2"),
        reason_code="risk_rejected",
        diagnostic=Diagnostic(code="risk_rejected", message="risk check rejected"),
    )
    assert event.diagnostic is not None


def test_cancel_command_normalizes_identity_and_does_not_change_order() -> None:
    order = _accepted_order()
    cancel = CancelPaperOrderCommand(
        command_id=CommandId(" cancel-1 "),
        account_id=AccountId(" paper-usd "),
        order_id=OrderId(" order-1 "),
        client_order_id=ClientOrderId(" client-1 "),
        requested_at=NOW + timedelta(seconds=3),
    )
    assert cancel.command_id == "cancel-1"
    assert cancel.order_id == order.order_id
    assert order.status is PaperOrderStatus.PENDING
    with pytest.raises(FrozenInstanceError):
        cancel.requested_at = NOW  # type: ignore[misc]


def test_cancel_command_rejects_empty_identity_and_non_utc_time() -> None:
    with pytest.raises(ValidationError, match="order_id"):
        CancelPaperOrderCommand(
            command_id=CommandId("cancel-1"),
            account_id=AccountId("paper-usd"),
            order_id=OrderId("   "),
            client_order_id=ClientOrderId("client-1"),
            requested_at=NOW,
        )
    with pytest.raises(ValidationError, match="aware UTC"):
        CancelPaperOrderCommand(
            command_id=CommandId("cancel-1"),
            account_id=AccountId("paper-usd"),
            order_id=OrderId("order-1"),
            client_order_id=ClientOrderId("client-1"),
            requested_at=datetime(2026, 1, 2, 15, 0),
        )


def test_order_identity_rules_distinguish_order_client_and_command_ids() -> None:
    same = _intent()
    assert not order_identity_conflicts(same, replace(same))
    assert order_identity_conflicts(same, replace(same, side=PaperOrderSide.SELL))
    assert order_identity_conflicts(
        same,
        replace(same, order_id=OrderId("order-2")),
    )
    assert order_identity_conflicts(
        same,
        replace(same, client_order_id=ClientOrderId("client-2")),
    )
    assert order_identity_conflicts(
        same,
        replace(same, command_id=CommandId("command-2")),
    )
    independent = replace(
        same,
        order_id=OrderId("order-2"),
        client_order_id=ClientOrderId("client-2"),
        command_id=CommandId("command-2"),
    )
    assert not order_identity_conflicts(same, independent)
