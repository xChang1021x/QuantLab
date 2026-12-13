"""Offline tests for Repository contracts and the Unit of Work lifecycle."""

from dataclasses import dataclass, field

import pytest

from backend.app.persistence.contracts import (
    AccountRepository,
    AccountSnapshotRepository,
    CommandEvidenceRepository,
    ExecutionAttemptRepository,
    FillRepository,
    LedgerRepository,
    OrderRepository,
    OrderStatusHistoryRepository,
    PersistenceIdentity,
    PersistenceOperationResult,
    PersistenceRecord,
    PositionProjectionRepository,
    RecoveryRepository,
    ReferenceRepository,
    RepositoryOperationStatus,
    ReservationRepository,
    RiskRepository,
    StrategyPositionProjectionRepository,
    StrategyRunRepository,
    SystemEventRepository,
)
from backend.app.persistence.errors import (
    CommitNotAppliedError,
    CommitUnknownError,
    ConcurrencyConflictError,
    InvalidLifecycleError,
    RepositoryClosedError,
    TransactionFailureError,
)
from backend.app.persistence.unit_of_work import (
    CommitReceiptOutcome,
    ResourceLifecycle,
    TransactionOutcome,
    UnitOfWork,
)


@dataclass
class FakeTransactionBackend:
    """Deterministic transaction port used instead of a database."""

    events: list[str] = field(default_factory=list)
    begin_error: BaseException | None = None
    flush_error: BaseException | None = None
    commit_error: BaseException | None = None
    rollback_error: BaseException | None = None
    close_error: BaseException | None = None

    def begin(self) -> None:
        self.events.append("begin")
        if self.begin_error is not None:
            raise self.begin_error

    def flush(self) -> None:
        self.events.append("flush")
        if self.flush_error is not None:
            raise self.flush_error

    def commit(self) -> None:
        self.events.append("commit")
        if self.commit_error is not None:
            raise self.commit_error

    def rollback(self) -> None:
        self.events.append("rollback")
        if self.rollback_error is not None:
            raise self.rollback_error

    def close(self) -> None:
        self.events.append("close")
        if self.close_error is not None:
            raise self.close_error


class BoundFakeRepository:
    """Small repository handle proving UoW ownership checks."""

    def __init__(self, unit_of_work: UnitOfWork) -> None:
        self._unit_of_work = unit_of_work

    def read(self) -> str:
        self._unit_of_work.assert_repository_usable()
        return "value"


def test_contract_dtos_are_immutable_and_deterministic() -> None:
    identity = PersistenceIdentity.from_pairs(order_id="order-1", account_id="account-1")
    already_sorted = PersistenceIdentity((("account_id", "account-1"), ("order_id", "order-1")))
    record = PersistenceRecord("order", identity, "digest", account_id="account-1")
    result = PersistenceOperationResult(
        status=RepositoryOperationStatus.STAGED,
        identity=identity,
    )

    assert identity.values == (("account_id", "account-1"), ("order_id", "order-1"))
    assert already_sorted.values == identity.values
    assert record.account_id == "account-1"
    assert result.status is RepositoryOperationStatus.STAGED
    with pytest.raises(AttributeError):
        identity.values = ()
    with pytest.raises(ValueError):
        PersistenceIdentity((("account_id", 1),))  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        PersistenceIdentity.from_pairs(account_id=" account-1")


def test_protocols_are_database_independent() -> None:
    assert all(
        (
            AccountRepository,
            AccountSnapshotRepository,
            CommandEvidenceRepository,
            ExecutionAttemptRepository,
            FillRepository,
            LedgerRepository,
            OrderRepository,
            OrderStatusHistoryRepository,
            PositionProjectionRepository,
            RecoveryRepository,
            ReferenceRepository,
            ReservationRepository,
            RiskRepository,
            StrategyPositionProjectionRepository,
            StrategyRunRepository,
            SystemEventRepository,
        )
    )


def test_begin_flush_commit_has_explicit_order_and_receipt() -> None:
    backend = FakeTransactionBackend()
    unit_of_work = UnitOfWork(backend)

    unit_of_work.begin()
    unit_of_work.flush()
    receipt = unit_of_work.commit()

    assert backend.events == ["begin", "flush", "commit"]
    assert unit_of_work.resource_lifecycle is ResourceLifecycle.ACTIVE
    assert unit_of_work.transaction_outcome is TransactionOutcome.COMMITTED
    assert receipt.outcome is CommitReceiptOutcome.COMMITTED
    unit_of_work.close()
    assert backend.events == ["begin", "flush", "commit", "close"]


def test_begin_failure_is_not_unknown_commit() -> None:
    backend = FakeTransactionBackend(begin_error=RuntimeError("begin failed"))
    unit_of_work = UnitOfWork(backend)

    with pytest.raises(TransactionFailureError):
        unit_of_work.begin()

    assert unit_of_work.resource_lifecycle is ResourceLifecycle.NEW
    assert unit_of_work.transaction_outcome is TransactionOutcome.FAILED
    assert backend.events == ["begin"]
    unit_of_work.close()
    assert backend.events == ["begin", "close"]


def test_flush_failure_can_be_rolled_back() -> None:
    backend = FakeTransactionBackend(flush_error=RuntimeError("flush failed"))
    unit_of_work = UnitOfWork(backend)
    unit_of_work.begin()

    with pytest.raises(TransactionFailureError):
        unit_of_work.flush()
    unit_of_work.rollback()

    assert unit_of_work.transaction_outcome is TransactionOutcome.ROLLED_BACK
    assert backend.events == ["begin", "flush", "rollback"]
    unit_of_work.close()


def test_commit_definitely_not_applied_is_distinct_from_unknown() -> None:
    backend = FakeTransactionBackend(
        commit_error=CommitNotAppliedError("rejected", evidence_confirmed=True)
    )
    unit_of_work = UnitOfWork(backend)
    unit_of_work.begin()

    with pytest.raises(CommitNotAppliedError):
        unit_of_work.commit()

    assert unit_of_work.transaction_outcome is TransactionOutcome.FAILED
    assert unit_of_work.commit_receipt is not None
    assert unit_of_work.commit_receipt.outcome is CommitReceiptOutcome.DEFINITELY_NOT_COMMITTED
    unit_of_work.close()


def test_commit_unknown_is_preserved_through_rollback_and_close() -> None:
    backend = FakeTransactionBackend(commit_error=CommitUnknownError("lost"))
    identity = PersistenceIdentity.from_pairs(command_id="command-1")
    unit_of_work = UnitOfWork(backend, correlation_identity=identity)
    unit_of_work.begin()

    with pytest.raises(CommitUnknownError):
        unit_of_work.commit()
    unit_of_work.rollback()
    unit_of_work.close()

    assert backend.events == ["begin", "commit", "rollback", "close"]
    assert unit_of_work.resource_lifecycle is ResourceLifecycle.CLOSED
    assert unit_of_work.transaction_outcome is TransactionOutcome.UNKNOWN
    assert unit_of_work.commit_receipt is not None
    assert unit_of_work.commit_receipt.outcome is CommitReceiptOutcome.UNKNOWN
    assert unit_of_work.commit_receipt.reconciliation_required is True
    assert unit_of_work.commit_receipt.correlation_identity == identity


def test_unclassified_commit_exception_fails_closed_as_unknown() -> None:
    backend = FakeTransactionBackend(commit_error=RuntimeError("connection lost"))
    unit_of_work = UnitOfWork(backend)
    unit_of_work.begin()

    with pytest.raises(CommitUnknownError):
        unit_of_work.commit()

    assert unit_of_work.transaction_outcome is TransactionOutcome.UNKNOWN
    assert unit_of_work.commit_receipt is not None
    assert unit_of_work.commit_receipt.reconciliation_required is True


def test_flush_commit_unknown_preserves_unknown_outcome() -> None:
    identity = PersistenceIdentity.from_pairs(command_id="flush-unknown")
    backend = FakeTransactionBackend(flush_error=CommitUnknownError("ownership lost"))
    unit_of_work = UnitOfWork(backend, correlation_identity=identity)
    unit_of_work.begin()
    with pytest.raises(CommitUnknownError):
        unit_of_work.flush()
    assert unit_of_work.transaction_outcome is TransactionOutcome.UNKNOWN
    assert unit_of_work.commit_receipt is not None
    assert unit_of_work.commit_receipt.outcome is CommitReceiptOutcome.UNKNOWN
    assert unit_of_work.commit_receipt.reconciliation_required is True
    assert unit_of_work.commit_receipt.correlation_identity == identity
    unit_of_work.close()


def test_rollback_failure_is_reported() -> None:
    backend = FakeTransactionBackend(rollback_error=RuntimeError("rollback failed"))
    unit_of_work = UnitOfWork(backend)
    unit_of_work.begin()

    with pytest.raises(TransactionFailureError):
        unit_of_work.rollback()

    assert unit_of_work.transaction_outcome is TransactionOutcome.FAILED
    assert backend.events == ["begin", "rollback"]
    unit_of_work.close()


def test_unknown_rollback_failure_preserves_unknown() -> None:
    backend = FakeTransactionBackend(
        commit_error=CommitUnknownError("lost"),
        rollback_error=RuntimeError("cleanup failed"),
    )
    unit_of_work = UnitOfWork(backend)
    unit_of_work.begin()
    with pytest.raises(CommitUnknownError):
        unit_of_work.commit()

    with pytest.raises(TransactionFailureError):
        unit_of_work.rollback()

    assert unit_of_work.transaction_outcome is TransactionOutcome.UNKNOWN
    unit_of_work.close()


def test_illegal_transitions_and_repeated_operations_are_explicit() -> None:
    backend = FakeTransactionBackend()
    unit_of_work = UnitOfWork(backend)

    with pytest.raises(InvalidLifecycleError):
        unit_of_work.flush()
    with pytest.raises(InvalidLifecycleError):
        unit_of_work.commit()
    with pytest.raises(InvalidLifecycleError):
        unit_of_work.rollback()

    unit_of_work.begin()
    with pytest.raises(InvalidLifecycleError):
        unit_of_work.begin()
    unit_of_work.rollback()
    with pytest.raises(InvalidLifecycleError):
        unit_of_work.rollback()
    unit_of_work.close()
    unit_of_work.close()
    with pytest.raises(InvalidLifecycleError):
        unit_of_work.begin()


def test_context_manager_rolls_back_without_implicit_commit() -> None:
    backend = FakeTransactionBackend()
    with UnitOfWork(backend) as unit_of_work:
        unit_of_work.flush()

    assert backend.events == ["begin", "flush", "rollback", "close"]
    assert unit_of_work.transaction_outcome is TransactionOutcome.ROLLED_BACK


def test_context_manager_rolls_back_on_exception() -> None:
    backend = FakeTransactionBackend()

    with pytest.raises(ValueError):
        with UnitOfWork(backend):
            raise ValueError("business failure")

    assert backend.events == ["begin", "rollback", "close"]


def test_context_manager_preserves_explicit_commit() -> None:
    backend = FakeTransactionBackend()
    with UnitOfWork(backend) as unit_of_work:
        unit_of_work.commit()

    assert backend.events == ["begin", "commit", "close"]
    assert unit_of_work.transaction_outcome is TransactionOutcome.COMMITTED


def test_unknown_context_exit_closes_without_overwriting_result() -> None:
    backend = FakeTransactionBackend(commit_error=CommitUnknownError("lost"))

    with pytest.raises(CommitUnknownError):
        with UnitOfWork(backend) as unit_of_work:
            unit_of_work.commit()

    assert backend.events == ["begin", "commit", "close"]
    assert unit_of_work.resource_lifecycle is ResourceLifecycle.CLOSED
    assert unit_of_work.transaction_outcome is TransactionOutcome.UNKNOWN


def test_repository_cannot_be_used_after_uow_end() -> None:
    backend = FakeTransactionBackend()
    unit_of_work = UnitOfWork(backend)
    repository = BoundFakeRepository(unit_of_work)

    with pytest.raises(InvalidLifecycleError):
        repository.read()
    unit_of_work.begin()
    assert repository.read() == "value"
    unit_of_work.close()
    with pytest.raises(RepositoryClosedError):
        repository.read()


def test_multiple_uows_do_not_share_transaction_state() -> None:
    first_backend = FakeTransactionBackend()
    second_backend = FakeTransactionBackend()
    first = UnitOfWork(first_backend)
    second = UnitOfWork(second_backend)

    first.begin()
    second.begin()
    first.commit()
    second.rollback()
    first.close()
    second.close()

    assert first.transaction_outcome is TransactionOutcome.COMMITTED
    assert second.transaction_outcome is TransactionOutcome.ROLLED_BACK
    assert first_backend.events == ["begin", "commit", "close"]
    assert second_backend.events == ["begin", "rollback", "close"]


def test_begin_failure_is_terminal_and_begin_is_called_once() -> None:
    backend = FakeTransactionBackend(begin_error=RuntimeError("begin failed"))
    unit_of_work = UnitOfWork(backend)

    with pytest.raises(TransactionFailureError):
        unit_of_work.begin()
    with pytest.raises(InvalidLifecycleError):
        unit_of_work.begin()

    assert backend.events == ["begin"]
    assert unit_of_work.primary_error is not None
    unit_of_work.close()
    assert backend.events == ["begin", "close"]


def test_begin_failure_and_close_failure_are_both_queryable() -> None:
    backend = FakeTransactionBackend(
        begin_error=RuntimeError("begin failed"),
        close_error=RuntimeError("close failed"),
    )
    unit_of_work = UnitOfWork(backend)

    with pytest.raises(TransactionFailureError):
        unit_of_work.begin()
    unit_of_work.close()

    assert unit_of_work.resource_lifecycle is ResourceLifecycle.CLOSED
    assert unit_of_work.resource_release_confirmed is False
    assert unit_of_work.primary_error is not None
    assert unit_of_work.primary_error.phase == "BEGIN"
    assert len(unit_of_work.cleanup_diagnostics) == 1
    assert unit_of_work.cleanup_diagnostics[0].operation == "CLOSE"
    assert unit_of_work.cleanup_diagnostics[0].succeeded is False
    assert backend.events == ["begin", "close"]


@pytest.mark.parametrize("interruption", [KeyboardInterrupt, SystemExit])
def test_commit_control_flow_interruption_is_propagated_as_unknown(
    interruption: type[BaseException],
) -> None:
    backend = FakeTransactionBackend(commit_error=interruption("interrupted"))
    identity = PersistenceIdentity.from_pairs(command_id="command-interrupted")
    unit_of_work = UnitOfWork(backend, correlation_identity=identity)
    unit_of_work.begin()

    with pytest.raises(interruption):
        unit_of_work.commit()

    assert unit_of_work.transaction_outcome is TransactionOutcome.UNKNOWN
    assert unit_of_work.commit_receipt is not None
    assert unit_of_work.commit_receipt.outcome is CommitReceiptOutcome.UNKNOWN
    assert unit_of_work.commit_receipt.reconciliation_required is True
    assert unit_of_work.commit_receipt.correlation_identity == identity
    assert unit_of_work.commit_receipt.diagnostic is not None
    assert unit_of_work.commit_receipt.diagnostic.commit_uncertain is True
    with pytest.raises(InvalidLifecycleError):
        unit_of_work.flush()
    unit_of_work.close()
    assert backend.events == ["begin", "commit", "close"]


def test_unconfirmed_commit_not_applied_is_fail_closed_unknown() -> None:
    backend = FakeTransactionBackend(commit_error=CommitNotAppliedError("ambiguous"))
    unit_of_work = UnitOfWork(backend)
    unit_of_work.begin()

    with pytest.raises(CommitUnknownError):
        unit_of_work.commit()

    assert unit_of_work.transaction_outcome is TransactionOutcome.UNKNOWN
    assert unit_of_work.commit_receipt is not None
    assert unit_of_work.commit_receipt.outcome is CommitReceiptOutcome.UNKNOWN


def test_flush_failure_prevents_commit() -> None:
    backend = FakeTransactionBackend(flush_error=RuntimeError("flush failed"))
    unit_of_work = UnitOfWork(backend)
    unit_of_work.begin()

    with pytest.raises(TransactionFailureError):
        unit_of_work.flush()
    with pytest.raises(InvalidLifecycleError):
        unit_of_work.commit()

    assert backend.events == ["begin", "flush"]
    unit_of_work.close()


def test_business_rollback_and_close_errors_preserve_primary_and_cleanup_evidence() -> None:
    backend = FakeTransactionBackend(
        flush_error=RuntimeError("business failure"),
        rollback_error=RuntimeError("rollback failure"),
        close_error=RuntimeError("close failure"),
    )
    unit_of_work = UnitOfWork(backend)

    with pytest.raises(TransactionFailureError):
        with unit_of_work:
            unit_of_work.flush()

    assert unit_of_work.resource_lifecycle is ResourceLifecycle.CLOSED
    assert unit_of_work.transaction_outcome is TransactionOutcome.FAILED
    assert unit_of_work.primary_error is not None
    assert unit_of_work.primary_error.phase == "FLUSH"
    assert [item.operation for item in unit_of_work.cleanup_diagnostics] == [
        "ROLLBACK",
        "CLOSE",
    ]
    assert unit_of_work.resource_release_confirmed is False


def test_failed_rollback_is_not_retried_by_context_exit() -> None:
    backend = FakeTransactionBackend(rollback_error=RuntimeError("rollback failure"))
    unit_of_work = UnitOfWork(backend)
    unit_of_work.begin()
    with pytest.raises(TransactionFailureError):
        unit_of_work.rollback()
    unit_of_work.__exit__(None, None, None)
    assert backend.events == ["begin", "rollback", "close"]


def test_unknown_close_failure_does_not_replace_unknown_receipt() -> None:
    backend = FakeTransactionBackend(
        commit_error=RuntimeError("commit response lost"),
        close_error=RuntimeError("close failure"),
    )
    unit_of_work = UnitOfWork(backend)
    unit_of_work.begin()
    with pytest.raises(CommitUnknownError):
        unit_of_work.commit()

    unit_of_work.close()

    assert unit_of_work.transaction_outcome is TransactionOutcome.UNKNOWN
    assert unit_of_work.commit_receipt is not None
    assert unit_of_work.commit_receipt.outcome is CommitReceiptOutcome.UNKNOWN
    assert unit_of_work.cleanup_diagnostics[-1].operation == "CLOSE"
    assert unit_of_work.cleanup_diagnostics[-1].succeeded is False
    assert unit_of_work.resource_release_confirmed is False


def test_committed_close_failure_preserves_committed_receipt() -> None:
    backend = FakeTransactionBackend(close_error=RuntimeError("close failure"))
    unit_of_work = UnitOfWork(backend)
    unit_of_work.begin()
    unit_of_work.commit()

    with pytest.raises(TransactionFailureError):
        unit_of_work.close()

    assert unit_of_work.transaction_outcome is TransactionOutcome.COMMITTED
    assert unit_of_work.commit_receipt is not None
    assert unit_of_work.commit_receipt.outcome is CommitReceiptOutcome.COMMITTED
    assert unit_of_work.resource_lifecycle is ResourceLifecycle.CLOSED
    assert unit_of_work.resource_release_confirmed is False


def test_close_after_failure_is_idempotent_and_does_not_retry_backend() -> None:
    backend = FakeTransactionBackend(
        begin_error=RuntimeError("begin failure"),
        close_error=RuntimeError("close failure"),
    )
    unit_of_work = UnitOfWork(backend)
    with pytest.raises(TransactionFailureError):
        unit_of_work.begin()
    unit_of_work.close()
    unit_of_work.close()

    assert backend.events == ["begin", "close"]
    assert len(unit_of_work.cleanup_diagnostics) == 1


def test_backend_is_exclusively_owned_before_first_begin_and_after_close() -> None:
    backend = FakeTransactionBackend()
    first = UnitOfWork(backend)
    with pytest.raises(ConcurrencyConflictError):
        UnitOfWork(backend)
    first.close()
    with pytest.raises(ConcurrencyConflictError):
        UnitOfWork(backend)


def test_operation_failure_does_not_overwrite_terminal_outcomes() -> None:
    committed = UnitOfWork(FakeTransactionBackend())
    committed.begin()
    committed.commit()
    committed.record_operation_failure(RuntimeError("late"))
    assert committed.transaction_outcome is TransactionOutcome.COMMITTED
    committed.close()

    rolled_back = UnitOfWork(FakeTransactionBackend())
    rolled_back.begin()
    rolled_back.rollback()
    rolled_back.record_operation_failure(RuntimeError("late"))
    assert rolled_back.transaction_outcome is TransactionOutcome.ROLLED_BACK
    rolled_back.close()


def test_operation_failure_is_rejected_before_a_transaction_begins() -> None:
    unit_of_work = UnitOfWork(FakeTransactionBackend())
    with pytest.raises(InvalidLifecycleError):
        unit_of_work.record_operation_failure(RuntimeError("before begin"))
    assert unit_of_work.transaction_outcome is TransactionOutcome.NOT_STARTED
    unit_of_work.close()


def test_cleanup_control_flow_is_propagated_with_primary_evidence() -> None:
    backend = FakeTransactionBackend(
        flush_error=RuntimeError("primary"),
        close_error=KeyboardInterrupt("cleanup interruption"),
    )
    unit_of_work = UnitOfWork(backend)
    with pytest.raises(KeyboardInterrupt):
        with unit_of_work:
            unit_of_work.flush()
    assert unit_of_work.primary_error is not None
    assert unit_of_work.primary_error.phase == "FLUSH"
    assert unit_of_work.resource_release_confirmed is False
