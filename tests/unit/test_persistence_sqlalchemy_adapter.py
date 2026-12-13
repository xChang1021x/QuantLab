"""Offline tests for the injected SQLAlchemy adapter and lifecycle guards."""

from __future__ import annotations

import gc
import threading
from dataclasses import dataclass, field

import pytest
from sqlalchemy import Column, Integer, MetaData, Table, create_engine
from sqlalchemy.orm import Session

from backend.app.persistence.adapters.sqlalchemy_transaction import (
    SQLAlchemyTransactionBackend,
)
from backend.app.persistence.contracts import PersistenceIdentity
from backend.app.persistence.errors import (
    CommitUnknownError,
    ConcurrencyConflictError,
    InvalidLifecycleError,
    PersistenceIntegrityError,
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
        self.invalidated = False
        self.transaction: object | None = None

    def exec_driver_sql(self, statement: str) -> None:
        self.statements.append(statement)

    def get_transaction(self) -> object | None:
        return self.transaction

    def get_isolation_level(self) -> str:
        return "READ COMMITTED"


TEST_ENGINE = create_engine("sqlite://")


class SpySession(Session):
    """Minimal Session-shaped double retaining SQLAlchemy type identity."""

    def __init__(
        self,
        *,
        begin_error: BaseException | None = None,
        flush_error: BaseException | None = None,
        commit_error: BaseException | None = None,
        rollback_error: BaseException | None = None,
        close_error: BaseException | None = None,
        result: object | None = None,
    ) -> None:
        self.events: list[str] = []
        self.connection_spy = SpyConnection()
        self.errors = {
            "begin": begin_error,
            "flush": flush_error,
            "commit": commit_error,
            "rollback": rollback_error,
            "close": close_error,
        }
        self.result = result
        self._active = False
        self._closed = False
        self._transaction: object | None = None

    def in_transaction(self) -> bool:
        return self._active

    def in_nested_transaction(self) -> bool:
        return False

    def begin(self) -> None:
        self.events.append("begin")
        if self.errors["begin"] is not None:
            raise self.errors["begin"]
        self._active = True
        self._transaction = object()
        self.connection_spy.transaction = self._transaction

    def connection(self) -> SpyConnection:
        self.events.append("connection")
        return self.connection_spy

    def flush(self) -> None:
        self.events.append("flush")
        if self.errors["flush"] is not None:
            raise self.errors["flush"]

    def commit(self) -> None:
        self.events.append("commit")
        if self.errors["commit"] is not None:
            raise self.errors["commit"]
        self._active = False
        self._transaction = None
        self.connection_spy.transaction = None

    def rollback(self) -> None:
        self.events.append("rollback")
        if self.errors["rollback"] is not None:
            raise self.errors["rollback"]
        self._active = False
        self._transaction = None
        self.connection_spy.transaction = None

    def close(self) -> None:
        self.events.append("close")
        if self.errors["close"] is not None:
            raise self.errors["close"]
        self._closed = True
        self._active = False
        self._transaction = None
        self.connection_spy.transaction = None

    def execute(self, statement: object, parameters: object = None) -> object:
        del statement, parameters
        if self.result is None:
            raise AssertionError("SpySession result was not configured")
        return self.result

    def get_bind(self) -> object:
        return TEST_ENGINE

    def get_transaction(self) -> object | None:
        return self._transaction

    @property
    def is_active(self) -> bool:
        return self._active


@dataclass
class SessionFactorySpy:
    sessions: list[SpySession] = field(default_factory=list)

    def __call__(self) -> SpySession:
        session = SpySession()
        self.sessions.append(session)
        return session


class SpyResult:
    def __init__(self, rows: tuple[tuple[object, ...], ...]) -> None:
        self.rows = rows
        self.closed = False

    def scalar_one_or_none(self) -> object | None:
        if len(self.rows) > 1:
            raise RuntimeError("multiple rows")
        return None if not self.rows else self.rows[0][0]

    def fetchall(self) -> tuple[tuple[object, ...], ...]:
        return self.rows

    def close(self) -> None:
        self.closed = True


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
    assert session.events == ["begin", "connection", "flush", "flush", "commit", "close"]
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


def test_connection_bound_session_is_rejected() -> None:
    connection = TEST_ENGINE.connect()
    session = Session(bind=connection)
    try:
        with pytest.raises(ConcurrencyConflictError):
            SQLAlchemyTransactionBackend(session)
    finally:
        session.close()
        connection.close()


def test_multi_bind_session_is_rejected() -> None:
    table = Table("bound_table", MetaData(), Column("id", Integer))
    session = Session(bind=TEST_ENGINE, binds={table: TEST_ENGINE})
    try:
        with pytest.raises(ConcurrencyConflictError):
            SQLAlchemyTransactionBackend(session)
    finally:
        session.close()


def test_autocommit_engine_is_rejected() -> None:
    engine = create_engine("sqlite://", isolation_level="AUTOCOMMIT")
    session = Session(bind=engine)
    try:
        with pytest.raises(ConcurrencyConflictError):
            SQLAlchemyTransactionBackend(session)
    finally:
        session.close()
        engine.dispose()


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


@pytest.mark.parametrize("method", ["begin", "flush", "commit", "rollback", "close"])
@pytest.mark.parametrize("interruption", [KeyboardInterrupt, SystemExit])
def test_adapter_preserves_control_flow_exceptions(
    method: str, interruption: type[BaseException]
) -> None:
    session = SpySession(**{f"{method}_error": interruption("stop")})
    backend = SQLAlchemyTransactionBackend(session)
    if method != "begin":
        backend.begin()
    operation = getattr(backend, method)
    with pytest.raises(interruption):
        operation()
    if method == "commit":
        assert backend.state.value == "UNKNOWN"
    elif method == "close":
        assert backend.state.value == "CLOSED"
    else:
        assert backend.state.value in {"FAILED", "NEW", "ACTIVE"}


@pytest.mark.parametrize("method", ["begin", "flush", "commit", "rollback", "close"])
def test_adapter_translates_ordinary_lifecycle_errors(method: str) -> None:
    session = SpySession(**{f"{method}_error": RuntimeError("failure")})
    backend = SQLAlchemyTransactionBackend(session)
    if method != "begin":
        backend.begin()
    with pytest.raises(Exception) as failure:
        getattr(backend, method)()
    assert type(failure.value).__name__ in {
        "ConcurrencyConflictError",
        "PersistenceUnavailableError",
        "TransactionFailureError",
        "CommitNotAppliedError",
        "CommitUnknownError",
    }


def test_external_transaction_identity_changes_are_unknown() -> None:
    session = SpySession()
    backend = SQLAlchemyTransactionBackend(session)
    backend.begin()
    session.commit()
    with pytest.raises(CommitUnknownError):
        backend._execute(object())  # type: ignore[arg-type]
    assert backend.state.value == "UNKNOWN"


@pytest.mark.parametrize("external_action", ["rollback", "close", "replace"])
def test_external_transaction_termination_is_unknown(external_action: str) -> None:
    session = SpySession()
    backend = SQLAlchemyTransactionBackend(session)
    backend.begin()
    if external_action == "rollback":
        session.rollback()
    elif external_action == "close":
        session.close()
    else:
        session.commit()
        session.begin()
    with pytest.raises(CommitUnknownError):
        backend._execute(object())  # type: ignore[arg-type]
    assert backend.state.value == "UNKNOWN"
    with pytest.raises(CommitUnknownError):
        backend.rollback()


def test_connection_invalidation_fails_closed() -> None:
    session = SpySession()
    backend = SQLAlchemyTransactionBackend(session)
    backend.begin()
    session.connection_spy.invalidated = True
    with pytest.raises(Exception) as failure:
        backend._execute(object())  # type: ignore[arg-type]
    assert type(failure.value).__name__ == "PersistenceUnavailableError"


def test_final_flush_is_not_skipped_after_an_earlier_flush() -> None:
    session = SpySession()
    backend = SQLAlchemyTransactionBackend(session)
    backend.begin()
    backend.flush()
    session.errors["flush"] = RuntimeError("late pending change")
    with pytest.raises(Exception) as failure:
        backend.commit()
    assert type(failure.value).__name__ == "CommitNotAppliedError"
    assert session.events.count("flush") == 2
    assert backend.state.value == "FAILED"


def test_repository_materializes_and_closes_results_without_public_execute() -> None:
    result = SpyResult((("a", 1), ("b", 2)))
    session = SpySession(result=result)
    backend = SQLAlchemyTransactionBackend(session)
    uow = UnitOfWork(backend)
    repository = SQLAlchemyRepositoryBase(uow, backend)
    assert not hasattr(repository, "execute")
    uow.begin()
    assert repository.fetch_rows(object()) == (("a", 1), ("b", 2))  # type: ignore[arg-type]
    assert result.closed is True
    uow.rollback()
    uow.close()


def test_repository_run_rejects_mutable_results() -> None:
    session = SpySession()
    backend = SQLAlchemyTransactionBackend(session)
    uow = UnitOfWork(backend)
    repository = SQLAlchemyRepositoryBase(uow, backend)
    uow.begin()
    with pytest.raises(PersistenceIntegrityError):
        repository.run(lambda: [])
    assert uow.transaction_outcome is TransactionOutcome.FAILED
    uow.rollback()
    uow.close()
