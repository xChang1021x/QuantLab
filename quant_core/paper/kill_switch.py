"""Fail-closed account-level Kill Switch state contracts."""

from enum import StrEnum

from quant_core.paper.errors import ContractViolation


class KillSwitchState(StrEnum):
    """Account execution gate state."""

    INACTIVE = "inactive"
    ACTIVE = "active"
    UNKNOWN = "unknown"


class KillSwitchController:
    """Small synchronous state machine requiring explicit manual recovery."""

    def __init__(self) -> None:
        self._state = KillSwitchState.INACTIVE

    @property
    def state(self) -> KillSwitchState:
        """Return the current fail-closed state."""

        return self._state

    @property
    def blocks_new_orders(self) -> bool:
        """Return whether new orders must be stopped."""

        return self._state is not KillSwitchState.INACTIVE

    def activate(self) -> KillSwitchState:
        """Activate the switch idempotently."""

        self._state = KillSwitchState.ACTIVE
        return self._state

    def mark_unknown(self) -> KillSwitchState:
        """Stop execution when switch state cannot be trusted."""

        self._state = KillSwitchState.UNKNOWN
        return self._state

    def resume(self, *, manual_confirmation: bool) -> KillSwitchState:
        """Resume only after an explicit human confirmation."""

        if not manual_confirmation:
            raise ContractViolation("Kill Switch resume requires manual confirmation")
        if self._state is KillSwitchState.UNKNOWN:
            raise ContractViolation("unknown Kill Switch state requires reconciliation")
        self._state = KillSwitchState.INACTIVE
        return self._state
