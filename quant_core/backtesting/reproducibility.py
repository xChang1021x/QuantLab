"""Canonical result summaries for reproducibility and audit verification."""

from __future__ import annotations

import json
import math
from collections.abc import Mapping
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from enum import Enum
from typing import TYPE_CHECKING

from quant_core.backtesting.analytics import DailyEquityPoint, EventEquityPoint
from quant_core.backtesting.execution_events import OpeningEvent
from quant_core.backtesting.order_queue import OrderLifecycleEvent, QueuedOrder
from quant_core.data.contracts import Instrument, MarketBar

if TYPE_CHECKING:
    from quant_core.backtesting.fills import MarketOrderFill
    from quant_core.backtesting.runner import BacktestRun

type CanonicalValue = (
    None
    | bool
    | int
    | float
    | str
    | list["CanonicalValue"]
    | dict[str, "CanonicalValue"]
)

COMPARISON_FIELDS = (
    "run_fingerprint",
    "result_digest",
    "engine_version",
    "strategy_run_identity",
    "orders",
    "fills",
    "order_status_history",
    "ledger_entries",
    "portfolio_snapshots",
    "valuation_audits",
    "event_equity_curve",
    "daily_equity_curve",
    "performance_metrics",
    "trade_statistics",
    "cost_statistics",
    "commission",
    "slippage",
    "diagnostics",
    "limitations",
)


def canonicalize(value: object) -> CanonicalValue:
    """Normalize supported identity values without using object identity."""

    if isinstance(value, Enum):
        return canonicalize(value.value)
    if value is None or isinstance(value, (bool, int, str)):
        return value
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise ValueError("Decimal values must be finite")
        return format(value, "f")
    if isinstance(value, datetime):
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("datetime values must be timezone-aware")
        return value.astimezone(UTC).isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, timedelta):
        total_microseconds = (
            value.days * 86_400_000_000
            + value.seconds * 1_000_000
            + value.microseconds
        )
        return str(total_microseconds)
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError("float values must be finite")
        return value
    if isinstance(value, Mapping):
        normalized: dict[str, CanonicalValue] = {}
        for key, item in value.items():
            if not isinstance(key, str):
                raise TypeError("canonical mapping keys must be strings")
            normalized[key] = canonicalize(item)
        return dict(sorted(normalized.items()))
    if isinstance(value, (list, tuple)):
        return [canonicalize(item) for item in value]
    if isinstance(value, (set, frozenset)):
        raise TypeError("unordered collections are not valid canonical values")
    raise TypeError(f"unsupported canonical value type: {type(value).__name__}")


def canonical_json(value: object) -> str:
    """Return deterministic UTF-8 JSON for a supported value tree."""

    return json.dumps(
        canonicalize(value),
        ensure_ascii=True,
        separators=(",", ":"),
        sort_keys=True,
        allow_nan=False,
    )


def build_result_summary(run: BacktestRun) -> dict[str, object]:
    """Build an auditable summary without changing ``BacktestResult``."""

    result = run.result
    records: dict[str, QueuedOrder] = {}
    order_ids: list[str] = []
    for outcome in run.execution_outcomes:
        order_id = outcome.queued_order.order.order_id
        if order_id not in records:
            order_ids.append(order_id)
        records[order_id] = outcome.queued_order
    for record in run.cancelled_orders:
        order_id = record.order.order_id
        if order_id not in records:
            order_ids.append(order_id)
        records[order_id] = record
    orders = tuple(_order_mapping(records[order_id]) for order_id in order_ids)
    fills = tuple(
        _fill_mapping(outcome.fill)
        for outcome in run.execution_outcomes
        if outcome.fill is not None
    )
    lifecycle = tuple(
        event
        for order_id in order_ids
        for event in records[order_id].events
    )
    audits = run.curve_recording.event_audits + run.curve_recording.daily_audits
    snapshots: list[dict[str, object]] = []
    seen_snapshots: set[str] = set()
    for audit in audits:
        if audit.snapshot_id in seen_snapshots:
            continue
        seen_snapshots.add(audit.snapshot_id)
        snapshots.append(
            {
                "snapshot_id": audit.snapshot_id,
                "snapshot": audit.snapshot.canonical_mapping(),
            }
        )
    return {
        "run_fingerprint": result.run_fingerprint,
        "result_digest": result.result_digest,
        "result_id": result.result_id.value,
        "engine_version": result.engine_version,
        "strategy_run_identity": json.loads(result.strategy_run_identity.canonical_json),
        "orders": orders,
        "fills": fills,
        "order_status_history": tuple(_lifecycle_mapping(event) for event in lifecycle),
        "ledger_entries": tuple(entry.canonical_mapping() for entry in run.ledger_entries),
        "portfolio_snapshots": tuple(snapshots),
        "valuation_audits": tuple(audit.canonical_mapping() for audit in audits),
        "event_equity_curve": tuple(
            _event_point_mapping(point) for point in result.event_equity_curve
        ),
        "daily_equity_curve": tuple(
            _daily_point_mapping(point) for point in result.daily_equity_curve
        ),
        "performance_metrics": result.performance.canonical_mapping(),
        "trade_statistics": result.trade_statistics.canonical_mapping(),
        "cost_statistics": result.cost_statistics.canonical_mapping(),
        "commission": result.cost_statistics.total_commission.canonical_mapping(),
        "slippage": result.cost_statistics.total_slippage_cost.canonical_mapping(),
        "diagnostics": result.diagnostics,
        "limitations": result.limitations,
    }


def compare_result_summaries(
    first: Mapping[str, object], second: Mapping[str, object]
) -> dict[str, bool]:
    """Compare deterministic result fields while excluding the random ID."""

    return {
        field: canonical_json(first.get(field)) == canonical_json(second.get(field))
        for field in COMPARISON_FIELDS
    }


def _order_mapping(record: QueuedOrder) -> dict[str, object]:
    """Serialize one order and its immutable lifecycle history."""

    order = record.order
    return {
        "order_id": order.order_id,
        "instrument": _instrument_mapping(order.instrument),
        "timeframe": order.timeframe.value,
        "side": order.side.value,
        "quantity": format(order.quantity, "f"),
        "source_signal_id": order.source_signal_id,
        "created_at": _timestamp(order.created_at),
        "eligible_after": _timestamp(order.eligible_after),
        "source_bar_id": order.source_bar_id,
        "source_bar_end_at": _timestamp(order.source_bar_end_at),
        "status": record.status.value,
        "events": tuple(_lifecycle_mapping(event) for event in record.events),
    }


def _lifecycle_mapping(event: OrderLifecycleEvent) -> dict[str, object]:
    """Serialize one lifecycle event without repr-based fields."""

    return {
        "order_id": event.order_id,
        "status": event.status.value,
        "at": event.at.isoformat(),
        "reason": event.reason.value,
        "message": event.message,
        "fill_id": event.fill_id,
    }


def _fill_mapping(fill: MarketOrderFill) -> dict[str, object]:
    """Serialize a fill, its opening reference, and cost identities."""

    event = fill.execution.bar
    if isinstance(event, OpeningEvent):
        event_mapping: dict[str, object] = {
            "kind": "opening_event",
            "open_event_at": event.open_event_at.isoformat(),
            "open_price": format(event.open_price, "f"),
            "bar_start_at": event.bar_start_at.isoformat(),
            "bar_end_at": event.bar_end_at.isoformat(),
            "available_at": event.available_at.isoformat(),
            "session_id": event.session_id,
            "source_bar_id": event.source_bar_id,
            "timeframe": None if event.timeframe is None else event.timeframe.value,
        }
    else:
        assert isinstance(event, MarketBar)
        event_mapping = {
            "kind": "market_bar",
            "timestamp": event.timestamp.isoformat(),
            "available_at": event.available_at.isoformat(),
            "timeframe": event.timeframe.value,
        }
    return {
        "fill_id": fill.fill_id,
        "order_id": fill.order.order_id,
        "instrument": _instrument_mapping(fill.order.instrument),
        "timeframe": fill.order.timeframe.value,
        "side": fill.order.side.value,
        "quantity": format(fill.order.quantity, "f"),
        "execution_time": fill.execution.execution_time.isoformat(),
        "reference_price": format(fill.execution.reference_price, "f"),
        "event": event_mapping,
        "execution_price": format(fill.execution_price, "f"),
        "gross_notional": format(fill.gross_notional, "f"),
        "commission": format(fill.commission, "f"),
        "commission_currency": fill.commission_currency,
        "slippage_notional": format(fill.slippage_notional, "f"),
        "commission_model": fill.commission_model.canonical_mapping,
        "slippage_model": fill.slippage_model.canonical_mapping,
    }


def _event_point_mapping(point: EventEquityPoint) -> dict[str, object]:
    """Serialize an event curve point."""

    return {
        "timestamp": point.timestamp.isoformat(),
        "equity": format(point.equity, "f"),
        "complete": point.complete,
        "valuation_status": point.valuation_status.value,
        "snapshot_id": point.snapshot_id,
        "diagnostics": point.diagnostics,
    }


def _daily_point_mapping(point: DailyEquityPoint) -> dict[str, object]:
    """Serialize a daily curve point."""

    return {
        "trading_day": point.trading_day.isoformat(),
        "as_of": point.as_of.isoformat(),
        "equity": format(point.equity, "f"),
        "complete": point.complete,
        "valuation_status": point.valuation_status.value,
        "snapshot_id": point.snapshot_id,
        "diagnostics": point.diagnostics,
    }


def _instrument_mapping(instrument: Instrument) -> dict[str, str]:
    """Serialize an instrument identity."""

    return {"exchange": instrument.exchange, "symbol": instrument.symbol}


def _timestamp(value: datetime | None) -> str | None:
    """Serialize an optional UTC lifecycle timestamp."""

    return None if value is None else value.isoformat()
