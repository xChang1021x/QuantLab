"""Strategy-intent mapping and unified rejection diagnostics."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from enum import StrEnum

from quant_core.data.contracts import Instrument
from quant_core.strategies.interfaces import SignalAction, StrategySignal


class SignalMappingStatus(StrEnum):
    """Outcome of converting one strategy signal into a target position."""

    TARGET = "target"
    NO_ACTION = "no_action"
    REJECTED = "rejected"


class SignalRejectionReason(StrEnum):
    """Stable reasons shared by signal mapping and order resolution."""

    UNSUPPORTED_SHORT = "unsupported_short"
    MISSING_TARGET_QUANTITY = "missing_target_quantity"
    INVALID_TARGET_QUANTITY = "invalid_target_quantity"
    INVALID_CURRENT_POSITION = "invalid_current_position"
    PENDING_ORDER_CONFLICT = "pending_order_conflict"
    DUPLICATE_PENDING_ORDER_ID = "duplicate_pending_order_id"
    PENDING_ORDER_SCOPE_MISMATCH = "pending_order_scope_mismatch"
    NEGATIVE_TARGET_POSITION = "negative_target_position"


@dataclass(frozen=True, slots=True)
class SignalDiagnostic:
    """Machine-readable explanation for a rejected or non-actionable signal."""

    signal_id: str
    instrument: Instrument
    action: SignalAction
    reason: SignalRejectionReason
    message: str


@dataclass(frozen=True, slots=True)
class SignalMapping:
    """Immutable target-position interpretation of one strategy signal."""

    signal_id: str
    instrument: Instrument
    action: SignalAction
    decision_time: datetime
    target_quantity: Decimal | None
    status: SignalMappingStatus
    diagnostic: SignalDiagnostic | None = None


def map_strategy_signal(
    signal: StrategySignal,
    *,
    target_quantity: Decimal | None,
) -> SignalMapping:
    """Map a validated strategy intent without creating an order."""

    signal_id = strategy_signal_id(signal)
    action = SignalAction(signal.action)
    if action is SignalAction.HOLD:
        return SignalMapping(
            signal_id,
            signal.instrument,
            action,
            signal.as_of,
            None,
            SignalMappingStatus.NO_ACTION,
        )
    if action is SignalAction.TARGET_SHORT:
        return _rejected(
            signal,
            signal_id,
            SignalRejectionReason.UNSUPPORTED_SHORT,
            "TARGET_SHORT is unsupported by the long-only cash account",
        )
    if action is SignalAction.TARGET_FLAT:
        return SignalMapping(
            signal_id,
            signal.instrument,
            action,
            signal.as_of,
            Decimal("0"),
            SignalMappingStatus.TARGET,
        )
    if target_quantity is None:
        return _rejected(
            signal,
            signal_id,
            SignalRejectionReason.MISSING_TARGET_QUANTITY,
            "fixed target quantity is not configured for this instrument",
        )
    if not _is_valid_non_negative_decimal(target_quantity):
        return _rejected(
            signal,
            signal_id,
            SignalRejectionReason.INVALID_TARGET_QUANTITY,
            "target quantity must be a finite non-negative Decimal",
        )
    return SignalMapping(
        signal_id,
        signal.instrument,
        action,
        signal.as_of,
        target_quantity,
        SignalMappingStatus.TARGET,
    )


def strategy_signal_id(signal: StrategySignal) -> str:
    """Return a deterministic ID for an immutable strategy intent."""

    payload = {
        "action": signal.action.value,
        "as_of": signal.as_of.isoformat(),
        "exchange": signal.instrument.exchange,
        "reason": signal.reason,
        "symbol": signal.instrument.symbol,
    }
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return f"sig-{hashlib.sha256(canonical.encode('utf-8')).hexdigest()[:32]}"


def _rejected(
    signal: StrategySignal,
    signal_id: str,
    reason: SignalRejectionReason,
    message: str,
) -> SignalMapping:
    """Build a consistent rejected mapping."""

    return SignalMapping(
        signal_id,
        signal.instrument,
        SignalAction(signal.action),
        signal.as_of,
        None,
        SignalMappingStatus.REJECTED,
        SignalDiagnostic(
            signal_id,
            signal.instrument,
            SignalAction(signal.action),
            reason,
            message,
        ),
    )


def _is_valid_non_negative_decimal(value: Decimal | None) -> bool:
    """Check a target quantity without accepting floats or non-finite values."""

    return value is not None and value.is_finite() and value >= Decimal("0")
