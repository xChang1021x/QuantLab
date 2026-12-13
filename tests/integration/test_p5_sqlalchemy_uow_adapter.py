"""Real PostgreSQL verification for the production SQLAlchemy adapter."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker

from backend.app.db.models.account import PaperAccount
from backend.app.persistence.contracts import PersistenceIdentity
from backend.app.persistence.errors import (
    CommitUnknownError,
    ConcurrencyConflictError,
    ConstraintViolationError,
    InvalidLifecycleError,
    PersistenceUnavailableError,
)
from backend.app.persistence.factory import SQLAlchemyUnitOfWorkFactory
from backend.app.persistence.repositories import SQLAlchemyRepositoryBase
from backend.app.persistence.unit_of_work import TransactionOutcome
from tests.integration.p5_repository_postgresql_support import (
    RuntimeConfig,
    verified_connection,
)

pytestmark = [pytest.mark.integration, pytest.mark.p5_repository_runtime]
NOW = datetime(2026, 1, 2, 14, 30, tzinfo=UTC)


@pytest.fixture
def adapter_account(
    repository_runtime_engine, repository_runtime_config: RuntimeConfig
) -> Iterator[str]:
    account_id = f"adapter-{uuid4().hex}"
    connection = verified_connection(repository_runtime_engine, repository_runtime_config)
    try:
        connection.execute(
            text(
                "INSERT INTO paper_accounts (account_id,currency,cash_balance,"
                "total_reserved_cash,enabled,halted,kill_switch_state,"
                "execution_gate_state,gate_diagnostic,account_version,"
                "accepted_sequence,ledger_sequence,created_at,updated_at) VALUES "
                "(:id,'USD',100,0,true,false,'inactive','normal','{}',0,0,0,:now,:now)"
            ),
            {"id": account_id, "now": NOW},
        )
        connection.commit()
    finally:
        connection.close()
    try:
        yield account_id
    finally:
        cleanup = verified_connection(repository_runtime_engine, repository_runtime_config)
        try:
            cleanup.execute(
                text("DELETE FROM paper_accounts WHERE account_id=:id"),
                {"id": account_id},
            )
            cleanup.commit()
        finally:
            cleanup.close()


@pytest.fixture
def adapter_factory(repository_runtime_engine):
    sessions = sessionmaker(
        bind=repository_runtime_engine,
        autoflush=False,
        expire_on_commit=False,
        class_=Session,
    )
    return SQLAlchemyUnitOfWorkFactory(session_factory=sessions)


class ResponseLossSession(Session):
    """Commit real PostgreSQL work, then simulate losing only the confirmation."""

    def commit(self) -> None:
        super().commit()
        raise KeyboardInterrupt("simulated commit response loss")


def test_sqlalchemy_uow_commit_rollback_and_context_exit(
    adapter_factory, adapter_account, repository_runtime_engine, repository_runtime_config
) -> None:
    uow = adapter_factory.create(
        correlation_identity=PersistenceIdentity.from_pairs(account_id=adapter_account)
    )
    repository = SQLAlchemyRepositoryBase(uow, uow.backend)
    uow.begin()
    repository.execute_write(
        text("UPDATE paper_accounts SET cash_balance=90 WHERE account_id=:id"),
        {"id": adapter_account},
    )
    uow.flush()
    receipt = uow.commit()
    uow.close()
    assert receipt.outcome.value == "COMMITTED"

    observer = verified_connection(repository_runtime_engine, repository_runtime_config)
    try:
        assert (
            observer.execute(
                text("SELECT cash_balance FROM paper_accounts WHERE account_id=:id"),
                {"id": adapter_account},
            ).scalar_one()
            == 90
        )
    finally:
        observer.close()

    rollback_uow = adapter_factory.create()
    rollback_repo = SQLAlchemyRepositoryBase(rollback_uow, rollback_uow.backend)
    rollback_uow.begin()
    rollback_repo.execute_write(
        text("UPDATE paper_accounts SET cash_balance=80 WHERE account_id=:id"),
        {"id": adapter_account},
    )
    rollback_uow.rollback()
    rollback_uow.close()

    with adapter_factory.create() as context_uow:
        context_repo = SQLAlchemyRepositoryBase(context_uow, context_uow.backend)
        context_repo.execute_write(
            text("UPDATE paper_accounts SET cash_balance=70 WHERE account_id=:id"),
            {"id": adapter_account},
        )
    observer = verified_connection(repository_runtime_engine, repository_runtime_config)
    try:
        assert (
            observer.execute(
                text("SELECT cash_balance FROM paper_accounts WHERE account_id=:id"),
                {"id": adapter_account},
            ).scalar_one()
            == 90
        )
    finally:
        observer.close()


def test_sqlalchemy_flush_failure_preserves_typed_error_and_poisoning(
    adapter_factory, adapter_account
) -> None:
    uow = adapter_factory.create()
    uow.begin()
    uow.backend._session.add(
        PaperAccount(
            account_id=adapter_account,
            currency="USD",
            cash_balance=Decimal("1"),
            total_reserved_cash=Decimal("0"),
            enabled=True,
            halted=False,
            kill_switch_state="inactive",
            execution_gate_state="normal",
            gate_diagnostic={},
            account_version=0,
            accepted_sequence=0,
            ledger_sequence=0,
            created_at=NOW,
            updated_at=NOW,
        )
    )
    with pytest.raises(ConstraintViolationError) as failure:
        uow.flush()
    assert failure.value.diagnostic is not None
    assert failure.value.diagnostic.sqlstate == "23505"
    assert uow.transaction_outcome is TransactionOutcome.FAILED
    with pytest.raises(InvalidLifecycleError):
        uow.commit()
    uow.rollback()
    uow.close()


def test_sqlalchemy_repository_operation_failure_blocks_followup_sql(
    adapter_factory, adapter_account
) -> None:
    uow = adapter_factory.create()
    repository = SQLAlchemyRepositoryBase(uow, uow.backend)
    uow.begin()
    with pytest.raises(ConstraintViolationError):
        repository.execute_write(
            text("UPDATE paper_accounts SET cash_balance=-1 WHERE account_id=:id"),
            {"id": adapter_account},
        )
    with pytest.raises(InvalidLifecycleError):
        repository.assert_usable()
    uow.rollback()
    uow.close()


def test_sqlalchemy_transaction_settings_and_independent_resources(adapter_factory) -> None:
    first = adapter_factory.create()
    second = adapter_factory.create()
    assert first.backend is not second.backend
    first.begin()
    second.begin()
    first_repo = SQLAlchemyRepositoryBase(first, first.backend)
    result = first_repo.fetch_rows(
        text(
            "SELECT current_setting('transaction_isolation'), "
            "current_setting('lock_timeout'), current_setting('statement_timeout'), "
            "pg_backend_pid()"
        )
    )
    assert result[0][0] == "read committed"
    assert result[0][1] == "2s"
    assert result[0][2] == "10s"
    second_repo = SQLAlchemyRepositoryBase(second, second.backend)
    second_pid = second_repo.fetch_scalar(text("SELECT pg_backend_pid()"))
    assert result[0][3] != second_pid
    first.rollback()
    second.rollback()
    first.close()
    second.close()


def test_sqlalchemy_final_flush_persists_changes_after_earlier_flush(
    adapter_factory, adapter_account, repository_runtime_engine, repository_runtime_config
) -> None:
    uow = adapter_factory.create()
    uow.begin()
    account = uow.backend._session.get(PaperAccount, adapter_account)
    assert account is not None
    uow.flush()
    account.cash_balance = Decimal("77")
    uow.commit()
    uow.close()
    observer = verified_connection(repository_runtime_engine, repository_runtime_config)
    try:
        assert observer.execute(
            text("SELECT cash_balance FROM paper_accounts WHERE account_id=:id"),
            {"id": adapter_account},
        ).scalar_one() == Decimal("77.0000000000")
    finally:
        observer.close()


def test_sqlalchemy_transaction_identity_change_fails_closed(adapter_factory) -> None:
    uow = adapter_factory.create()
    repository = SQLAlchemyRepositoryBase(uow, uow.backend)
    uow.begin()
    uow.backend._session.rollback()
    with pytest.raises(CommitUnknownError):
        repository.fetch_scalar(text("SELECT 1"))
    assert uow.transaction_outcome is TransactionOutcome.UNKNOWN
    with pytest.raises(CommitUnknownError):
        uow.rollback()
    uow.close()


def test_sqlalchemy_external_commit_is_unknown_and_persisted(
    adapter_factory, adapter_account, repository_runtime_engine, repository_runtime_config
) -> None:
    uow = adapter_factory.create(
        correlation_identity=PersistenceIdentity.from_pairs(
            account_id=adapter_account,
            command_id="external-commit",
        )
    )
    repository = SQLAlchemyRepositoryBase(uow, uow.backend)
    uow.begin()
    repository.execute_write(
        text("UPDATE paper_accounts SET cash_balance=64 WHERE account_id=:id"),
        {"id": adapter_account},
    )
    uow.backend._session.commit()
    with pytest.raises(CommitUnknownError):
        uow.rollback()
    assert uow.transaction_outcome is TransactionOutcome.UNKNOWN
    with pytest.raises(InvalidLifecycleError):
        repository.fetch_scalar(text("SELECT 1"))
    uow.close()

    observer = verified_connection(repository_runtime_engine, repository_runtime_config)
    try:
        assert observer.execute(
            text("SELECT cash_balance FROM paper_accounts WHERE account_id=:id"),
            {"id": adapter_account},
        ).scalar_one() == Decimal("64.0000000000")
    finally:
        observer.close()


def test_sqlalchemy_external_rollback_close_and_replacement_are_unknown(
    adapter_factory,
) -> None:
    for action in ("rollback", "close", "replace"):
        uow = adapter_factory.create()
        repository = SQLAlchemyRepositoryBase(uow, uow.backend)
        uow.begin()
        session = uow.backend._session
        if action == "rollback":
            session.rollback()
        elif action == "close":
            session.close()
        else:
            session.commit()
            session.begin()
        with pytest.raises(CommitUnknownError):
            uow.rollback()
        assert uow.transaction_outcome is TransactionOutcome.UNKNOWN
        with pytest.raises(InvalidLifecycleError):
            repository.fetch_scalar(text("SELECT 1"))
        uow.close()


def test_sqlalchemy_connection_invalidation_fails_closed(adapter_factory) -> None:
    uow = adapter_factory.create()
    repository = SQLAlchemyRepositoryBase(uow, uow.backend)
    uow.begin()
    assert uow.backend._connection is not None
    uow.backend._connection.invalidate()
    with pytest.raises(PersistenceUnavailableError):
        repository.fetch_scalar(text("SELECT 1"))
    uow.close()


def test_sqlalchemy_session_ownership_and_terminal_state_are_one_shot(
    repository_runtime_engine,
) -> None:
    session = Session(repository_runtime_engine)
    factory = SQLAlchemyUnitOfWorkFactory(session_factory=lambda: session)
    first = factory.create()
    with pytest.raises(ConcurrencyConflictError):
        factory.create()
    first.close()
    with pytest.raises(ConcurrencyConflictError):
        factory.create()


def test_sqlalchemy_simulated_commit_response_loss_is_unknown(
    adapter_account, repository_runtime_engine, repository_runtime_config
) -> None:
    sessions = sessionmaker(
        bind=repository_runtime_engine,
        autoflush=False,
        expire_on_commit=False,
        class_=ResponseLossSession,
    )
    identity = PersistenceIdentity.from_pairs(
        account_id=adapter_account,
        command_id="response-loss",
    )
    uow = SQLAlchemyUnitOfWorkFactory(session_factory=sessions).create(
        correlation_identity=identity
    )
    repository = SQLAlchemyRepositoryBase(uow, uow.backend)
    uow.begin()
    repository.execute_write(
        text("UPDATE paper_accounts SET cash_balance=66 WHERE account_id=:id"),
        {"id": adapter_account},
    )
    with pytest.raises(KeyboardInterrupt):
        uow.commit()
    assert uow.transaction_outcome.value == "UNKNOWN"
    assert uow.commit_receipt is not None
    assert uow.commit_receipt.outcome.value == "UNKNOWN"
    assert uow.commit_receipt.correlation_identity == identity
    with pytest.raises(InvalidLifecycleError):
        repository.fetch_scalar(text("SELECT 1"))
    with pytest.raises(InvalidLifecycleError):
        uow.commit()
    uow.close()
    observer = verified_connection(repository_runtime_engine, repository_runtime_config)
    try:
        assert observer.execute(
            text("SELECT cash_balance FROM paper_accounts WHERE account_id=:id"),
            {"id": adapter_account},
        ).scalar_one() == Decimal("66.0000000000")
    finally:
        observer.close()
