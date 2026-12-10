"""Database-independent Repository Protocols.

These protocols describe ownership and transaction participation only. They do
not prescribe SQL, ORM types, session creation, commit, rollback, or retry
behavior.
"""

from typing import Protocol

from backend.app.persistence.contracts.dtos import (
    PersistenceIdentity,
    PersistenceOperationResult,
    PersistenceRecord,
)


class RepositoryProtocol(Protocol):
    """Base contract for a repository bound to one active Unit of Work."""

    def assert_usable(self) -> None:
        """Raise when the owning Unit of Work is not active."""


class ReferenceRepository(RepositoryProtocol, Protocol):
    """Immutable Instrument, Strategy, TradingSession and MarketEvent facts."""

    def insert_reference(
        self, record: PersistenceRecord
    ) -> PersistenceOperationResult[PersistenceRecord]:
        """Stage one immutable reference or market-data fact."""

    def get_by_id(
        self, identity: PersistenceIdentity
    ) -> PersistenceOperationResult[PersistenceRecord]:
        """Load one global immutable reference by identity."""


class StrategyRunRepository(RepositoryProtocol, Protocol):
    """Strategy-run identity and controlled lifecycle evidence."""

    def insert_run(
        self, run: PersistenceRecord
    ) -> PersistenceOperationResult[PersistenceRecord]:
        """Stage one account-scoped strategy run."""

    def transition_with_expected_state(
        self,
        account_id: str,
        identity: PersistenceIdentity,
        expected_state: str,
        next_state: str,
    ) -> PersistenceOperationResult[PersistenceRecord]:
        """Stage a guarded transition without inventing a version column."""


class AccountRepository(RepositoryProtocol, Protocol):
    """Account aggregate and account-scoped sequence primitives."""

    def load_for_update(
        self, account_id: str
    ) -> PersistenceOperationResult[PersistenceRecord]:
        """Load an account under the application-defined account lock."""

    def update_gate_with_expected_version(
        self,
        account_id: str,
        expected_version: int,
        gate_state: str,
    ) -> PersistenceOperationResult[PersistenceRecord]:
        """Stage a guarded account gate mutation."""

    def allocate_accepted_sequence(
        self, account_id: str, expected_version: int
    ) -> PersistenceOperationResult[int]:
        """Stage allocation of an account-scoped accepted sequence."""


class OrderRepository(RepositoryProtocol, Protocol):
    """Account-scoped order identity and lifecycle primitives."""

    def get_by_account_and_id(
        self, account_id: str, order_id: str
    ) -> PersistenceOperationResult[PersistenceRecord]:
        """Load an order without leaking an ORM instance."""

    def list_pending_fifo(self, account_id: str) -> tuple[PersistenceRecord, ...]:
        """Return pending orders in account-assigned FIFO order."""

    def insert_intent(
        self, order: PersistenceRecord
    ) -> PersistenceOperationResult[PersistenceRecord]:
        """Stage an immutable order intent."""


class OrderStatusHistoryRepository(RepositoryProtocol, Protocol):
    """Append-only paper-order status history."""

    def append(
        self, event: PersistenceRecord
    ) -> PersistenceOperationResult[PersistenceRecord]:
        """Stage one immutable status event."""


class FillRepository(RepositoryProtocol, Protocol):
    """Immutable Paper/financial Fill fact primitives."""

    def insert_if_absent(
        self, fill: PersistenceRecord
    ) -> PersistenceOperationResult[PersistenceRecord]:
        """Stage a Fill or return a duplicate/conflict result."""

    def get_by_id(self, fill_id: str) -> PersistenceOperationResult[PersistenceRecord]:
        """Find one immutable Fill by identity."""


class LedgerRepository(RepositoryProtocol, Protocol):
    """Append-only financial ledger primitives."""

    def append_effect(
        self, entry: PersistenceRecord
    ) -> PersistenceOperationResult[PersistenceRecord]:
        """Stage one already-validated ledger effect."""

    def get_by_idempotency_key(
        self, account_id: str, key: PersistenceIdentity
    ) -> PersistenceOperationResult[PersistenceRecord]:
        """Find an existing financial effect by immutable identity."""


class ReservationRepository(RepositoryProtocol, Protocol):
    """Cash and position reservation lifecycle primitives."""

    def get_for_order(
        self, account_id: str, order_id: str
    ) -> PersistenceOperationResult[PersistenceRecord]:
        """Load the reservation owned by one account/order."""

    def consume_with_expected_version(
        self, account_id: str, reservation_id: str, expected_version: int
    ) -> PersistenceOperationResult[PersistenceRecord]:
        """Stage a guarded reservation consumption."""

    def release_with_expected_version(
        self, account_id: str, reservation_id: str, expected_version: int
    ) -> PersistenceOperationResult[PersistenceRecord]:
        """Stage a guarded reservation release."""


class CommandEvidenceRepository(RepositoryProtocol, Protocol):
    """Command identity and first-result evidence primitives."""

    def insert_or_load(
        self, command: PersistenceRecord
    ) -> PersistenceOperationResult[PersistenceRecord]:
        """Stage a command record or return its immutable existing result."""

    def get_by_identity(
        self, account_id: str, command_id: str
    ) -> PersistenceOperationResult[PersistenceRecord]:
        """Load command evidence by account-scoped identity."""


class ExecutionAttemptRepository(RepositoryProtocol, Protocol):
    """Append-only execution attempt evidence primitives."""

    def append_event(
        self, event: PersistenceRecord
    ) -> PersistenceOperationResult[PersistenceRecord]:
        """Stage one ordered attempt event."""

    def get_latest_for_command(
        self, account_id: str, command_id: str
    ) -> PersistenceOperationResult[PersistenceRecord]:
        """Load the latest attempt evidence for a command."""


class RiskRepository(RepositoryProtocol, Protocol):
    """Immutable risk decision and risk event evidence primitives."""

    def append_decision(
        self, decision: PersistenceRecord
    ) -> PersistenceOperationResult[PersistenceRecord]:
        """Stage one risk decision."""

    def append_event(
        self, event: PersistenceRecord
    ) -> PersistenceOperationResult[PersistenceRecord]:
        """Stage one risk event."""


class RecoveryRepository(RepositoryProtocol, Protocol):
    """Recovery checkpoint and projection-rebuild evidence primitives."""

    def append_checkpoint(
        self, checkpoint: PersistenceRecord
    ) -> PersistenceOperationResult[PersistenceRecord]:
        """Stage one immutable recovery checkpoint."""

    def latest_for_account(
        self, account_id: str
    ) -> PersistenceOperationResult[PersistenceRecord]:
        """Load the latest recovery evidence for an account."""

    def append_runtime_checkpoint(
        self, checkpoint: PersistenceRecord
    ) -> PersistenceOperationResult[PersistenceRecord]:
        """Stage one monotonic strategy runtime checkpoint."""


class AccountSnapshotRepository(RepositoryProtocol, Protocol):
    """Append-only verified account projection snapshots."""

    def append(
        self, snapshot: PersistenceRecord
    ) -> PersistenceOperationResult[PersistenceRecord]:
        """Stage one immutable snapshot."""


class PositionProjectionRepository(RepositoryProtocol, Protocol):
    """Account position projection, never the financial authority."""

    def load_for_update(
        self, account_id: str, instrument_id: str
    ) -> PersistenceOperationResult[PersistenceRecord]:
        """Load one projection under the owning account transaction."""

    def apply_expected_state(
        self,
        account_id: str,
        instrument_id: str,
        expected_state: str,
        projection: PersistenceRecord,
    ) -> PersistenceOperationResult[PersistenceRecord]:
        """Stage a guarded projection update."""


class StrategyPositionProjectionRepository(RepositoryProtocol, Protocol):
    """Strategy-attributed position projection."""

    def load_for_update(
        self, account_id: str, strategy_run_id: str, instrument_id: str
    ) -> PersistenceOperationResult[PersistenceRecord]:
        """Load one attributed projection."""

    def apply_expected_state(
        self,
        account_id: str,
        strategy_run_id: str,
        instrument_id: str,
        expected_state: str,
        projection: PersistenceRecord,
    ) -> PersistenceOperationResult[PersistenceRecord]:
        """Stage a guarded attribution projection update."""


class SystemEventRepository(RepositoryProtocol, Protocol):
    """Append-only system/provider evidence."""

    def append(
        self, event: PersistenceRecord
    ) -> PersistenceOperationResult[PersistenceRecord]:
        """Stage one immutable system event."""
