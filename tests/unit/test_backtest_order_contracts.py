"""Tests for P4-06-02 signal, order, opening-event, and calendar contracts."""

from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest

from quant_core.backtesting import (
    NEW_YORK,
    BacktestConfig,
    BacktestRunIdentity,
    BacktestSignal,
    ExchangeSession,
    FixedQuantitySizing,
    MarketOrder,
    OpeningEvent,
    OrderIdConflictError,
    OrderResolutionStatus,
    OrderSide,
    OrderStatus,
    SignalMappingStatus,
    SignalRejectionReason,
    TargetPositionResolver,
    map_strategy_signal,
    validate_unique_order_ids,
)
from quant_core.data import DataSourceMetadata, Instrument, PriceAdjustment, Timeframe
from quant_core.strategies import SignalAction, StrategySignal
from tests.unit.test_backtesting_contracts import _config
from tests.unit.test_data_providers import make_bar, make_request


def _intent(action: SignalAction, *, minute: int = 1) -> StrategySignal:
    """Create one deterministic strategy intent."""

    request = make_request()
    return StrategySignal(
        instrument=request.instrument,
        action=action,
        as_of=request.start + timedelta(minutes=minute),
    )


def test_signal_mapping_uses_fixed_targets_and_rejects_short() -> None:
    """Long and flat map to targets while short is explicitly rejected."""

    request = make_request()
    sizing = FixedQuantitySizing.from_mapping({request.instrument: Decimal("10")})
    long_mapping = map_strategy_signal(
        _intent(SignalAction.TARGET_LONG),
        target_quantity=sizing.target_for(request.instrument),
    )
    flat_mapping = map_strategy_signal(
        _intent(SignalAction.TARGET_FLAT),
        target_quantity=None,
    )
    short_mapping = map_strategy_signal(
        _intent(SignalAction.TARGET_SHORT),
        target_quantity=Decimal("10"),
    )

    assert long_mapping.status is SignalMappingStatus.TARGET
    assert long_mapping.target_quantity == Decimal("10")
    assert flat_mapping.target_quantity == Decimal("0")
    assert short_mapping.status is SignalMappingStatus.REJECTED
    assert short_mapping.diagnostic is not None
    assert short_mapping.diagnostic.reason is SignalRejectionReason.UNSUPPORTED_SHORT


def test_signal_mapping_requires_configured_and_valid_target_quantity() -> None:
    """Missing and invalid target quantities are diagnostics, not defaults."""

    signal = _intent(SignalAction.TARGET_LONG)
    missing = map_strategy_signal(signal, target_quantity=None)
    invalid = map_strategy_signal(signal, target_quantity=Decimal("NaN"))

    assert missing.diagnostic is not None
    assert missing.diagnostic.reason is SignalRejectionReason.MISSING_TARGET_QUANTITY
    assert invalid.diagnostic is not None
    assert invalid.diagnostic.reason is SignalRejectionReason.INVALID_TARGET_QUANTITY
    with pytest.raises(ValueError, match="positive"):
        FixedQuantitySizing.from_mapping({signal.instrument: Decimal("0")})


def test_target_resolver_calculates_signed_deltas_and_deduplicates_signal_state() -> None:
    """Resolver covers increases, decreases, flats, and pending orders."""

    request = make_request()
    resolver = TargetPositionResolver(
        FixedQuantitySizing.from_mapping({request.instrument: Decimal("10")})
    )
    signal = _intent(SignalAction.TARGET_LONG)
    buy = resolver.resolve(
        signal,
        timeframe=request.timeframe,
        current_quantity=Decimal("0"),
    )
    assert buy.status is OrderResolutionStatus.ORDER_REQUIRED
    assert buy.required_quantity == Decimal("10")
    assert buy.order is not None
    assert buy.order.side is OrderSide.BUY
    assert buy.order.quantity == Decimal("10")
    assert buy.order.source_signal_id == buy.mapping.signal_id

    repeated = resolver.resolve(
        signal,
        timeframe=request.timeframe,
        current_quantity=Decimal("0"),
        pending_orders=(buy.order,),
    )
    assert repeated.status is OrderResolutionStatus.NO_ACTION
    assert repeated.order is None

    increase = resolver.resolve(
        signal,
        timeframe=request.timeframe,
        current_quantity=Decimal("5"),
    )
    decrease = resolver.resolve(
        signal,
        timeframe=request.timeframe,
        current_quantity=Decimal("15"),
    )
    flat = resolver.resolve(
        _intent(SignalAction.TARGET_FLAT),
        timeframe=request.timeframe,
        current_quantity=Decimal("10"),
    )
    assert increase.required_quantity == Decimal("5")
    assert increase.order is not None and increase.order.side is OrderSide.BUY
    assert decrease.required_quantity == Decimal("-5")
    assert decrease.order is not None and decrease.order.side is OrderSide.SELL
    assert flat.required_quantity == Decimal("-10")
    assert flat.order is not None and flat.order.side is OrderSide.SELL

    short = resolver.resolve(
        _intent(SignalAction.TARGET_SHORT),
        timeframe=request.timeframe,
        current_quantity=Decimal("0"),
    )
    assert short.status is OrderResolutionStatus.REJECTED
    assert short.order is None
    assert short.diagnostic is not None
    assert short.diagnostic.reason is SignalRejectionReason.UNSUPPORTED_SHORT


def test_target_resolver_handles_pending_sell_and_conflicting_pending_state() -> None:
    """Signed pending quantities are honored and opposite directions reject."""

    request = make_request()
    resolver = TargetPositionResolver(
        FixedQuantitySizing.from_mapping({request.instrument: Decimal("10")})
    )
    sell_pending = MarketOrder.from_strategy_signal(
        client_order_id="pending-sell",
        signal=_intent(SignalAction.TARGET_FLAT),
        timeframe=request.timeframe,
        side=OrderSide.SELL,
        quantity=Decimal("10"),
    )
    no_action = resolver.resolve(
        _intent(SignalAction.TARGET_FLAT),
        timeframe=request.timeframe,
        current_quantity=Decimal("10"),
        pending_orders=(sell_pending,),
    )
    assert no_action.status is OrderResolutionStatus.NO_ACTION

    buy_pending = MarketOrder.from_strategy_signal(
        client_order_id="pending-buy",
        signal=_intent(SignalAction.TARGET_LONG),
        timeframe=request.timeframe,
        side=OrderSide.BUY,
        quantity=Decimal("5"),
    )
    conflict = resolver.resolve(
        _intent(SignalAction.TARGET_LONG),
        timeframe=request.timeframe,
        current_quantity=Decimal("10"),
        pending_orders=(sell_pending, buy_pending),
    )
    assert conflict.status is OrderResolutionStatus.REJECTED
    assert conflict.diagnostic is not None
    assert conflict.diagnostic.reason is SignalRejectionReason.PENDING_ORDER_CONFLICT


def test_market_order_exposes_compatible_lifecycle_fields() -> None:
    """Legacy bar-bound orders and strategy-intent orders share one contract."""

    request = make_request()
    source = make_bar(request.start)
    backtest_signal = BacktestSignal(source, request.start + timedelta(seconds=1))
    legacy = MarketOrder.from_signal(
        client_order_id="legacy-order",
        signal=backtest_signal,
        side=OrderSide.BUY,
        quantity=Decimal("1"),
    )
    intent_order = MarketOrder.from_strategy_signal(
        client_order_id="intent-order",
        signal=_intent(SignalAction.TARGET_LONG),
        timeframe=request.timeframe,
        side=OrderSide.BUY,
        quantity=Decimal("2"),
    )

    assert legacy.order_id == "legacy-order"
    assert legacy.created_at == backtest_signal.decision_time
    assert legacy.eligible_after == backtest_signal.signal_available_at
    assert legacy.status is OrderStatus.PENDING
    assert intent_order.signal is None
    assert intent_order.source_signal_id.startswith("sig-")
    assert intent_order.created_at == intent_order.eligible_after

    with pytest.raises(ValueError, match="positive"):
        MarketOrder.from_strategy_signal(
            client_order_id="invalid",
            signal=_intent(SignalAction.TARGET_LONG),
            timeframe=request.timeframe,
            side=OrderSide.BUY,
            quantity=Decimal("0"),
        )


def test_order_id_conflict_is_detectable_without_a_queue() -> None:
    """The contract rejects the same ID when immutable content differs."""

    first = MarketOrder.from_strategy_signal(
        client_order_id="same-id",
        signal=_intent(SignalAction.TARGET_LONG),
        timeframe=Timeframe.DAY_1,
        side=OrderSide.BUY,
        quantity=Decimal("1"),
    )
    same = replace(first)
    different = replace(first, quantity=Decimal("2"))
    validate_unique_order_ids((first, same))
    with pytest.raises(OrderIdConflictError):
        validate_unique_order_ids((first, different))


def test_opening_event_never_acts_as_a_complete_bar() -> None:
    """Opening events expose raw open timing but require open-time availability."""

    source = DataSourceMetadata("fixture", "v1", PriceAdjustment.RAW)
    start = datetime(2024, 1, 2, 14, 30, tzinfo=UTC)
    event = OpeningEvent(
        instrument=Instrument("SPY", "NYSE"),
        open_event_at=start,
        open_price=Decimal("100"),
        bar_start_at=start,
        bar_end_at=start + timedelta(minutes=5),
        available_at=start,
        session_id="2024-01-02-regular",
        source_bar_id="bar-1",
        source=source,
    )
    assert event.open_price == Decimal("100")
    assert event.bar_end_at > event.open_event_at

    with pytest.raises(ValueError, match="available"):
        replace(event, available_at=start + timedelta(seconds=1))
    with pytest.raises(ValueError, match="raw"):
        replace(event, source=DataSourceMetadata("fixture", "v1", PriceAdjustment.ADJUSTED))
    with pytest.raises(ValueError, match="positive"):
        replace(event, open_price=Decimal("0"))


def test_exchange_session_contract_preserves_new_york_dst_and_early_close() -> None:
    """Calendar types express timezone, DST, normal days, and early closes."""

    before_dst = ExchangeSession(
        session_id="2024-03-08",
        trading_day=date(2024, 3, 8),
        open_at=datetime(2024, 3, 8, 9, 30, tzinfo=NEW_YORK),
        close_at=datetime(2024, 3, 8, 16, tzinfo=NEW_YORK),
    )
    after_dst = ExchangeSession(
        session_id="2024-03-11-early",
        trading_day=date(2024, 3, 11),
        open_at=datetime(2024, 3, 11, 9, 30, tzinfo=NEW_YORK),
        close_at=datetime(2024, 3, 11, 13, tzinfo=NEW_YORK),
        early_close=True,
    )

    assert before_dst.open_at.utcoffset() != after_dst.open_at.utcoffset()
    assert after_dst.early_close is True
    with pytest.raises(ValueError, match="America/New_York"):
        replace(before_dst, timezone_name="UTC")


def test_position_sizing_is_part_of_run_identity() -> None:
    """Changing fixed targets changes the canonical backtest fingerprint."""

    base: BacktestConfig = _config()
    changed = replace(
        base,
        position_sizing=FixedQuantitySizing.from_mapping(
            {base.instruments[0]: Decimal("10")}
        ),
    )
    assert BacktestRunIdentity(changed).run_fingerprint != BacktestRunIdentity(
        base
    ).run_fingerprint
