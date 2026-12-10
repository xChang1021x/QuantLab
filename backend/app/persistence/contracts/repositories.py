"""Database-independent Repository Protocols.

These protocols describe ownership and transaction participation only. They do
not prescribe SQL, ORM types, session creation, commit, rollback, or retry
behavior.
"""

from collections.abc import Sequence
from typing import Protocol

from backend.app.persistence.contracts.dtos import (
    PersistenceIdentity,
    PersistenceOperationResult,
)


class RepositoryProtocol(Protocol):
    """Base contract for a repository bound to one active Unit of Work."""

    def assert_usable(self) -> None:
        """Raise when the owning Unit of Work is not active."""


class AccountRepository(RepositoryProtocol, Protocol):
    """Account aggregate and account-scoped sequence primitives."""

    def load_for_update(self, account_id: str) -> PersistenceOperationResult[object]:
        """Load an account under the application-defined account lock."""

    def update_gate_with_expected_version(
        self,
        account_id: str,
        expected_version: int,
        gate_state: str,
    ) -> PersistenceOperationResult[object]:
        """Stage a guarded account gate mutation."""

    def allocate_accepted_sequence(
        self, account_id: str, expected_version: int
    ) -> PersistenceOperationResult[int]:
        """Stage allocation of an account-scoped accepted sequence."""


class OrderRepository(RepositoryProtocol, Protocol):
    """Account-scoped order identity and lifecycle primitives."""

    def get_by_account_and_id(
        self, account_id: str, order_id: str
    ) -> PersistenceOperationResult[object]:
        """Load an order without leaking an ORM instance."""

    def list_pending_fifo(self, account_id: str) -> Sequence[object]:
        """Return pending orders in account-assigned FIFO order."""

    def insert_intent(self, order: object) -> PersistenceOperationResult[object]:
        """Stage an immutable order intent."""


class FillRepository(RepositoryProtocol, Protocol):
    """Immutable Paper/financial Fill fact primitives."""

    def insert_if_absent(self, fill: object) -> PersistenceOperationResult[object]:
        """Stage a Fill or return a duplicate/conflict result."""

    def get_by_id(self, fill_id: str) -> PersistenceOperationResult[object]:
        """Find one immutable Fill by identity."""


class LedgerRepository(RepositoryProtocol, Protocol):
    """Append-only financial ledger primitives."""

    def append_effect(self, entry: object) -> PersistenceOperationResult[object]:
        """Stage one already-validated ledger effect."""

    def get_by_idempotency_key(
        self, account_id: str, key: PersistenceIdentity
    ) -> PersistenceOperationResult[object]:
        """Find an existing financial effect by immutable identity."""


class ReservationRepository(RepositoryProtocol, Protocol):
    """Cash and position reservation lifecycle primitives."""

    def get_for_order(
        self, account_id: str, order_id: str
    ) -> PersistenceOperationResult[object]:
        """Load the reservation owned by one account/order."""

    def consume_with_expected_version(
        self, account_id: str, reservation_id: str, expected_version: int
    ) -> PersistenceOperationResult[object]:
        """Stage a guarded reservation consumption."""

    def release_with_expected_version(
        self, account_id: str, reservation_id: str, expected_version: int
    ) -> PersistenceOperationResult[object]:
        """Stage a guarded reservation release."""


class CommandEvidenceRepository(RepositoryProtocol, Protocol):
    """Command identity and first-result evidence primitives."""

    def insert_or_load(self, command: object) -> PersistenceOperationResult[object]:
        """Stage a command record or return its immutable existing result."""

    def get_by_identity(
        self, account_id: str, command_id: str
    ) -> PersistenceOperationResult[object]:
        """Load command evidence by account-scoped identity."""


class ExecutionAttemptRepository(RepositoryProtocol, Protocol):
    """Append-only execution attempt evidence primitives."""

    def append_event(self, event: object) -> PersistenceOperationResult[object]:
        """Stage one ordered attempt event."""

    def get_latest_for_command(
        self, account_id: str, command_id: str
    ) -> PersistenceOperationResult[object]:
        """Load the latest attempt evidence for a command."""


class RiskRepository(RepositoryProtocol, Protocol):
    """Immutable risk decision and risk event evidence primitives."""

    def append_decision(self, decision: object) -> PersistenceOperationResult[object]:
        """Stage one risk decision."""

    def append_event(self, event: object) -> PersistenceOperationResult[object]:
        """Stage one risk event."""


class RecoveryRepository(RepositoryProtocol, Protocol):
    """Recovery checkpoint and projection-rebuild evidence primitives."""

    def append_checkpoint(self, checkpoint: object) -> PersistenceOperationResult[object]:
        """Stage one immutable recovery checkpoint."""

    def latest_for_account(
        self, account_id: str
    ) -> PersistenceOperationResult[object]:
        """Load the latest recovery evidence for an account."""
