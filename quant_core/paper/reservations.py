"""Atomic-by-caller reservation value objects for the shared paper account."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum

from quant_core.data.contracts import Instrument
from quant_core.paper.errors import ContractViolation, IdentityConflictError
from quant_core.paper.types import (
    AccountId,
    OrderId,
    StrategyRunId,
    validate_decimal,
    validate_identifier,
)


class ReservationKind(StrEnum):
    """Resource type held for one accepted full-fill order."""

    CASH = "cash"
    POSITION = "position"


class ReservationStatus(StrEnum):
    """Lifecycle of an in-memory reservation record."""

    ACTIVE = "active"
    RELEASED = "released"
    CONSUMED = "consumed"


@dataclass(frozen=True, slots=True)
class Reservation:
    """Immutable reservation record retained for audit and idempotency."""

    reservation_id: str
    account_id: AccountId
    order_id: OrderId
    strategy_run_id: StrategyRunId
    kind: ReservationKind
    amount: Decimal
    instrument: Instrument | None = None
    status: ReservationStatus = ReservationStatus.ACTIVE

    def __post_init__(self) -> None:
        """Validate resource identity and positive reservation amount."""

        object.__setattr__(
            self,
            "reservation_id",
            validate_identifier(self.reservation_id, "reservation_id"),
        )
        object.__setattr__(
            self,
            "account_id",
            AccountId(validate_identifier(self.account_id, "account_id")),
        )
        object.__setattr__(
            self,
            "order_id",
            OrderId(validate_identifier(self.order_id, "order_id")),
        )
        object.__setattr__(
            self,
            "strategy_run_id",
            StrategyRunId(validate_identifier(self.strategy_run_id, "strategy_run_id")),
        )
        if not isinstance(self.kind, ReservationKind):
            raise ContractViolation("reservation kind is invalid")
        if not isinstance(self.status, ReservationStatus):
            raise ContractViolation("reservation status is invalid")
        validate_decimal(self.amount, "reservation amount")
        if self.kind is ReservationKind.POSITION and self.instrument is None:
            raise ContractViolation("position reservation requires an instrument")
        if self.kind is ReservationKind.CASH and self.instrument is not None:
            raise ContractViolation("cash reservation must not carry an instrument")


class ReservationBook:
    """Synchronous reservation book used only inside the account writer lock.

    This class does not provide cross-thread or cross-process locking. Its
    caller must hold the shared account writer's serialized boundary.
    """

    def __init__(self, account_id: AccountId) -> None:
        self.account_id = AccountId(validate_identifier(account_id, "account_id"))
        self._reservations: dict[str, Reservation] = {}

    def active(self) -> tuple[Reservation, ...]:
        """Return active reservations in deterministic identity order."""

        return tuple(
            self._reservations[key]
            for key in sorted(self._reservations)
            if self._reservations[key].status is ReservationStatus.ACTIVE
        )

    def get(self, reservation_id: str) -> Reservation | None:
        """Return a reservation by identity."""

        return self._reservations.get(reservation_id)

    def reserve(self, reservation: Reservation) -> Reservation:
        """Add one reservation idempotently without partial mutation."""

        if reservation.account_id != self.account_id:
            raise ContractViolation("reservation account does not match book")
        existing = self._reservations.get(reservation.reservation_id)
        if existing is not None:
            if existing != reservation:
                raise IdentityConflictError(
                    "reservation identity was reused with different content"
                )
            return existing
        self._reservations[reservation.reservation_id] = reservation
        return reservation

    def transition(
        self,
        reservation_id: str,
        status: ReservationStatus,
    ) -> Reservation:
        """Move one active reservation to released or consumed exactly once."""

        existing = self._reservations.get(reservation_id)
        if existing is None:
            raise ContractViolation("reservation does not exist")
        if status not in {ReservationStatus.RELEASED, ReservationStatus.CONSUMED}:
            raise ContractViolation("reservation transition must be terminal")
        if existing.status is status:
            return existing
        if existing.status is not ReservationStatus.ACTIVE:
            raise ContractViolation("terminal reservation cannot be transitioned")
        updated = Reservation(
            reservation_id=existing.reservation_id,
            account_id=existing.account_id,
            order_id=existing.order_id,
            strategy_run_id=existing.strategy_run_id,
            kind=existing.kind,
            amount=existing.amount,
            instrument=existing.instrument,
            status=status,
        )
        self._reservations[reservation_id] = updated
        return updated
