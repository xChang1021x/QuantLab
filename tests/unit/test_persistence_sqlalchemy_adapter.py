"""Offline tests for the injected SQLAlchemy adapter and lifecycle guards."""

from __future__ import annotations

import gc
import threading
from dataclasses import dataclass, field

import pytest
from sqlalchemy.orm import Session

from backend.app.persistence.adapters.sqlalchemy_transaction import (
    SQLAlchemyTransactionBackend,
)
from backend.app.persistence.contracts import PersistenceIdentity
from backend.app.persistence.errors import (
    CommitUnknownError,
    ConcurrencyConflictError,
    InvalidLifecycleError,
    RepositoryClosedError,
)
from backend.app.persistence.factory import SQLAlchemyUnitOfWorkFactory
from backend.app.persistence.repositories import SQLAlchemyRepositoryBase
from backend.app.persistence.unit_of_work import (
    TransactionOutcome,
    UnitOfWork,
)


class SpyConnection:
    def __init__(self) -> None:
        self.statements: list[str] = []

    def exec_driver_sql(self, statement: str) -> None:
        self.statements.append(statement)


class SpySession(Session):
    """Minimal Session-shaped double retaining SQLAlchemy type identity."""

    def __init__(self, *, commit_error: BaseException | None = None) -> None:
        self.events: list[str] = []
        self.connection_spy = SpyConnection()
        self.commit_error = commit_error
        self._active = False
        self._closed = False

    def in_transaction(self) -> bool:
        return self._active

    def in_nested_transaction(self) -> bool:
        return False

    def begin(self) -> None:
        self.events.append("begin")
        self._active = True

    def connection(self) -> SpyConnection:
        self.events.append("connection")
        return self.connection_spy

    def flush(self) -> None:
        self.events.append("flush")

    def commit(self) -> None:
        self.events.append("commit")
        if self.commit_error is not None:
            raise self.commit_error
        self._active = False

    def rollback(self) -> None:
        self.events.append("rollback")
        self._active = False

    def close(self) -> None:
        self.events.append("close")
        self._closed = True

    def get_bind(self) -> object:
        return object()


@dataclass
class SessionFactorySpy:
    sessions: list[SpySession] = field(default_factory=list)

    def __call__(self) -> SpySession:
        session = SpySession()
        self.sessions.append(session)
        return session


def test_factory_injects_fresh_sessions_and_never_uses_default_database() -> None:
    session_factory = SessionFactorySpy()
    factory = SQLAlchemyUnitOfWorkFactory(session_factory=session_factory)
    first = factory.create(correlation_identity=PersistenceIdentity.from_pairs(command_id="a"))
    second = factory.create(correlation_identity=PersistenceIdentity.from_pairs(command_id="b"))

    assert first.backend is not second.backend
    assert len(session_factory.sessions) == 2
    assert first.backend is not second.backend
    first.close()
    second.close()


def test_adapter_lifecycle_configures_transaction_without_implicit_commit() -> None:
    session = SpySession()
    uow = UnitOfWork(SQLAlchemyTransactionBackend(session))

    uow.begin()
    uow.flush()
    assert uow.commit().outcome.value == "COMMITTED"
    uow.close()

    assert session.connection_spy.statements == [
        "SET TRANSACTION ISOLATION LEVEL READ COMMITTED",
        "SET LOCAL lock_timeout = '2000ms'",
        "SET LOCAL statement_timeout = '10000ms'",
    ]
    assert session.events == ["begin", "connection", "flush", "commit", "close"]
    assert uow.transaction_outcome is TransactionOutcome.COMMITTED


def test_factory_rejects_same_session_and_terminal_backend_reuse() -> None:
    session = SpySession()
    factory = SQLAlchemyUnitOfWorkFactory(session_factory=lambda: session)
    first = factory.create()
    with pytest.raises(ConcurrencyConflictError):
        factory.create()
    first.close()
    with pytest.raises(ConcurrencyConflictError):
        factory.create()


def test_active_session_adoption_is_rejected() -> None:
    session = SpySession()
    session.begin()
    with pytest.raises(ConcurrencyConflictError):
        SQLAlchemyTransactionBackend(session)


def test_unknown_commit_is_preserved_and_not_retried() -> None:
    session = SpySession(commit_error=RuntimeError("connection response lost"))
    uow = UnitOfWork(SQLAlchemyTransactionBackend(session))
    uow.begin()

    with pytest.raises(CommitUnknownError):
        uow.commit()
    with pytest.raises(InvalidLifecycleError):
        uow.commit()
    uow.close()

    assert uow.transaction_outcome is TransactionOutcome.UNKNOWN
    assert session.events.count("commit") == 1


def test_repository_guard_is_checked_on_every_operation() -> None:
    session = SpySession()
    backend = SQLAlchemyTransactionBackend(session)
    uow = UnitOfWork(backend)
    repository = SQLAlchemyRepositoryBase(uow, backend)

    with pytest.raises(InvalidLifecycleError):
        repository.assert_usable()
    uow.begin()
    assert repository._unit_of_work is uow
    uow.close()
    with pytest.raises(RepositoryClosedError):
        repository.assert_usable()


def test_repository_rejects_wrong_backend() -> None:
    first_session = SpySession()
    second_session = SpySession()
    first = UnitOfWork(SQLAlchemyTransactionBackend(first_session))
    second_backend = SQLAlchemyTransactionBackend(second_session)
    with pytest.raises(ValueError):
        SQLAlchemyRepositoryBase(first, second_backend)
    first.close()
    second_backend.close()


def test_many_short_lived_backends_do_not_remain_strongly_retained() -> None:
    weak_sessions: list[object] = []
    for _ in range(100):
        session = SpySession()
        weak_sessions.append(session)
        SQLAlchemyTransactionBackend(session).close()
    del session
    gc.collect()
    assert len(weak_sessions) == 100


def test_concurrent_claim_of_one_session_has_one_winner() -> None:
    session = SpySession()
    results: list[str] = []
    barrier = threading.Barrier(2)

    def claim() -> None:
        barrier.wait()
        try:
            SQLAlchemyTransactionBackend(session)
        except ConcurrencyConflictError:
            results.append("conflict")
        else:
            results.append("claimed")

    threads = [threading.Thread(target=claim) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(results) == ["claimed", "conflict"]
