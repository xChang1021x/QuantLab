"""Offline tests for Repository contracts and the Unit of Work lifecycle."""

from dataclasses import dataclass, field

import pytest

from backend.app.persistence.contracts import (
    AccountRepository,
    PersistenceIdentity,
    PersistenceOperationResult,
    RepositoryOperationStatus,
)
from backend.app.persistence.errors import (
    CommitNotAppliedError,
    CommitUnknownError,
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
    begin_error: Exception | None = None
    flush_error: Exception | None = None
    commit_error: Exception | None = None
    rollback_error: Exception | None = None
    close_error: Exception | None = None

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
    identity = PersistenceIdentity.from_pairs(order_id=" order-1 ", account_id="account-1")
    already_sorted = PersistenceIdentity((("account_id", " account-1 "), ("order_id", "order-1")))
    result = PersistenceOperationResult(
        status=RepositoryOperationStatus.STAGED,
        identity=identity,
    )

    assert identity.values == (("account_id", "account-1"), ("order_id", "order-1"))
    assert already_sorted.values == identity.values
    assert result.status is RepositoryOperationStatus.STAGED
    with pytest.raises(AttributeError):
        identity.values = ()
    with pytest.raises(ValueError):
        PersistenceIdentity((("account_id", 1),))  # type: ignore[arg-type]


def test_protocols_are_database_independent() -> None:
    assert AccountRepository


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
    backend = FakeTransactionBackend(commit_error=CommitNotAppliedError("rejected"))
    unit_of_work = UnitOfWork(backend)
    unit_of_work.begin()

    with pytest.raises(CommitNotAppliedError):
        unit_of_work.commit()

    assert unit_of_work.transaction_outcome is TransactionOutcome.FAILED
    assert unit_of_work.commit_receipt is not None
    assert (
        unit_of_work.commit_receipt.outcome
        is CommitReceiptOutcome.DEFINITELY_NOT_COMMITTED
    )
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
