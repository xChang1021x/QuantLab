"""Pure-Python minimum paper-risk contracts and deterministic decisions."""

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from enum import StrEnum

from quant_core.paper.orders import PaperOrderIntent, PaperOrderSide
from quant_core.paper.types import (
    AccountId,
    ConnectionState,
    Diagnostic,
    OrderId,
    StrategyRunId,
    validate_decimal,
    validate_identifier,
    validate_utc_datetime,
)


class RiskDecisionStatus(StrEnum):
    """Result categories for an independent pre-trade risk check."""

    APPROVED = "approved"
    REJECTED = "rejected"
    UNKNOWN = "unknown"


@dataclass(frozen=True, slots=True)
class RiskEvaluationContext:
    """Minimal immutable context supplied to a risk-check adapter."""

    processing_time: datetime
    connection_state: ConnectionState
    session_id: str
    account_enabled: bool | None = None
    account_halted: bool | None = None
    strategy_active: bool | None = None
    strategy_authorized: bool | None = None
    session_allowed: bool | None = None
    kill_switch_active: bool | None = None
    quote_valid: bool | None = None
    quote_fresh: bool | None = None
    instrument_allowed: bool | None = None
    side_allowed: bool | None = None
    quantity: Decimal | None = None
    notional: Decimal | None = None
    available_cash: Decimal | None = None
    available_position: Decimal | None = None
    duplicate_command: bool = False
    duplicate_client_order: bool = False
    input_snapshot_id: str | None = None
    account_id: AccountId | None = None
    strategy_run_id: StrategyRunId | None = None
    order_id: OrderId | None = None

    def __post_init__(self) -> None:
        """Validate the context boundary."""

        validate_utc_datetime(self.processing_time, "processing_time")
        object.__setattr__(self, "session_id", validate_identifier(self.session_id, "session_id"))
        if not isinstance(self.connection_state, ConnectionState):
            raise ValueError("connection_state must be a ConnectionState")
        if self.input_snapshot_id is not None:
            object.__setattr__(
                self,
                "input_snapshot_id",
                validate_identifier(self.input_snapshot_id, "input_snapshot_id"),
            )
        for field_name in ("quantity", "notional", "available_cash", "available_position"):
            value = getattr(self, field_name)
            if value is not None:
                validate_decimal(value, field_name, allow_zero=True)


@dataclass(frozen=True, slots=True)
class RiskDecision:
    """Immutable, auditable risk result; it does not reserve resources."""

    status: RiskDecisionStatus
    diagnostic: Diagnostic | None = None
    rule_id: str | None = None
    account_id: AccountId | None = None
    strategy_run_id: StrategyRunId | None = None
    order_id: OrderId | None = None
    input_snapshot_id: str | None = None
    event_time: datetime | None = None
    decision_id: str | None = None

    def __post_init__(self) -> None:
        """Validate audit metadata and derive a stable decision identity."""

        if not isinstance(self.status, RiskDecisionStatus):
            raise ValueError("status must be a RiskDecisionStatus")
        metadata = (
            self.rule_id,
            self.account_id,
            self.strategy_run_id,
            self.order_id,
            self.input_snapshot_id,
            self.event_time,
        )
        if any(value is not None for value in metadata):
            if any(value is None for value in metadata):
                raise ValueError("risk audit metadata must be complete")
            assert self.rule_id is not None
            assert self.account_id is not None
            assert self.strategy_run_id is not None
            assert self.order_id is not None
            assert self.input_snapshot_id is not None
            assert self.event_time is not None
            object.__setattr__(self, "rule_id", validate_identifier(self.rule_id, "rule_id"))
            object.__setattr__(
                self,
                "account_id",
                AccountId(validate_identifier(self.account_id, "account_id")),
            )
            object.__setattr__(
                self,
                "strategy_run_id",
                StrategyRunId(validate_identifier(self.strategy_run_id, "strategy_run_id")),
            )
            object.__setattr__(
                self,
                "order_id",
                OrderId(validate_identifier(self.order_id, "order_id")),
            )
            object.__setattr__(
                self,
                "input_snapshot_id",
                validate_identifier(self.input_snapshot_id, "input_snapshot_id"),
            )
            validate_utc_datetime(self.event_time, "event_time")
            if self.decision_id is None:
                payload = {
                    "account_id": str(self.account_id),
                    "event_time": self.event_time.isoformat(),
                    "input_snapshot_id": self.input_snapshot_id,
                    "order_id": str(self.order_id),
                    "rule_id": self.rule_id,
                    "status": self.status.value,
                    "strategy_run_id": str(self.strategy_run_id),
                }
                digest = hashlib.sha256(
                    json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
                ).hexdigest()
                object.__setattr__(self, "decision_id", f"risk-{digest}")
            else:
                object.__setattr__(
                    self,
                    "decision_id",
                    validate_identifier(self.decision_id, "decision_id"),
                )


@dataclass(frozen=True, slots=True)
class MinimumRiskLimits:
    """Explicit v1 limits; no implicit quantity or notional defaults."""

    max_quantity: Decimal
    max_notional: Decimal

    def __post_init__(self) -> None:
        """Require finite positive configured limits."""

        validate_decimal(self.max_quantity, "max_quantity")
        validate_decimal(self.max_notional, "max_notional")


class MinimumRiskChecker:
    """Evaluate only the approved minimum pre-trade paper-risk rules."""

    def __init__(self, limits: MinimumRiskLimits) -> None:
        self.limits = limits

    def evaluate(
        self,
        intent: PaperOrderIntent,
        context: RiskEvaluationContext,
    ) -> RiskDecision:
        """Return one immutable decision from a complete input snapshot."""

        if (
            (context.account_id is not None and context.account_id != intent.account_id)
            or (
                context.strategy_run_id is not None
                and context.strategy_run_id != intent.strategy_run_id
            )
            or (context.order_id is not None and context.order_id != intent.order_id)
        ):
            return self._reject(
                intent,
                context,
                "risk_identity_conflict",
                "risk evaluation identity does not match the order intent",
            )
        if not context.input_snapshot_id:
            return self._reject(intent, context, "risk_input_missing", "input snapshot is required")
        required_flags = (
            (context.account_enabled, "account_disabled", "account is not enabled"),
            (context.account_halted is False, "account_halted", "account is halted"),
            (context.strategy_active, "strategy_inactive", "strategy run is not active"),
            (
                context.strategy_authorized,
                "strategy_unauthorized",
                "strategy is not authorized for the account",
            ),
            (context.session_allowed, "session_not_allowed", "session does not allow trading"),
            (
                context.kill_switch_active is False,
                "kill_switch_active",
                "account Kill Switch is active",
            ),
            (context.quote_valid, "invalid_quote", "quote is not valid"),
            (context.quote_fresh, "stale_quote", "quote is stale"),
            (context.instrument_allowed, "instrument_not_allowed", "instrument is not allowed"),
            (context.side_allowed, "side_not_allowed", "order side is not allowed"),
        )
        for condition, rule_id, message in required_flags:
            if condition is not True:
                return self._reject(intent, context, rule_id, message)
        if context.connection_state is not ConnectionState.CONNECTED:
            return self._reject(
                intent,
                context,
                "provider_not_connected",
                "provider connection is not execution-eligible",
            )
        if context.duplicate_command:
            return self._reject(
                intent, context, "duplicate_command", "command was already processed"
            )
        if context.duplicate_client_order:
            return self._reject(
                intent,
                context,
                "duplicate_client_order",
                "client order identity was already processed",
            )
        if context.quantity is None or context.notional is None:
            return self._reject(
                intent,
                context,
                "risk_input_missing",
                "quantity and notional are required",
            )
        if context.quantity <= Decimal("0"):
            return self._reject(intent, context, "invalid_quantity", "quantity must be positive")
        if context.notional <= Decimal("0"):
            return self._reject(intent, context, "invalid_notional", "notional must be positive")
        if context.quantity > self.limits.max_quantity:
            return self._reject(
                intent, context, "quantity_limit", "quantity exceeds configured limit"
            )
        if context.notional > self.limits.max_notional:
            return self._reject(
                intent, context, "notional_limit", "notional exceeds configured limit"
            )
        if intent.side is PaperOrderSide.BUY:
            if context.available_cash is None:
                return self._reject(
                    intent, context, "cash_input_missing", "available cash is required"
                )
            if context.notional > context.available_cash:
                return self._reject(
                    intent, context, "insufficient_cash", "available cash is insufficient"
                )
        else:
            if context.available_position is None:
                return self._reject(
                    intent,
                    context,
                    "position_input_missing",
                    "available position is required",
                )
            if context.quantity > context.available_position:
                return self._reject(
                    intent,
                    context,
                    "insufficient_position",
                    "available position is insufficient",
                )
        return self._decision(
            intent,
            context,
            RiskDecisionStatus.APPROVED,
            "minimum_risk_approved",
            "minimum paper-risk checks passed",
        )

    def _reject(
        self,
        intent: PaperOrderIntent,
        context: RiskEvaluationContext,
        rule_id: str,
        message: str,
    ) -> RiskDecision:
        return self._decision(intent, context, RiskDecisionStatus.REJECTED, rule_id, message)

    @staticmethod
    def _decision(
        intent: PaperOrderIntent,
        context: RiskEvaluationContext,
        status: RiskDecisionStatus,
        rule_id: str,
        message: str,
    ) -> RiskDecision:
        return RiskDecision(
            status=status,
            diagnostic=Diagnostic(code=rule_id, message=message),
            rule_id=rule_id,
            account_id=intent.account_id,
            strategy_run_id=intent.strategy_run_id,
            order_id=intent.order_id,
            input_snapshot_id=context.input_snapshot_id or "missing",
            event_time=context.processing_time,
        )
