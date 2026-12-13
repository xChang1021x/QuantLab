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
from backend.app.persistence.errors import ConstraintViolationError, InvalidLifecycleError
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


def test_sqlalchemy_uow_commit_rollback_and_context_exit(
    adapter_factory, adapter_account, repository_runtime_engine, repository_runtime_config
) -> None:
    uow = adapter_factory.create(
        correlation_identity=PersistenceIdentity.from_pairs(account_id=adapter_account)
    )
    repository = SQLAlchemyRepositoryBase(uow, uow.backend)
    uow.begin()
    repository.execute(
        text("UPDATE paper_accounts SET cash_balance=90 WHERE account_id=:id"),
        {"id": adapter_account},
    )
    uow.flush()
    receipt = uow.commit()
    uow.close()
    assert receipt.outcome.value == "COMMITTED"

    observer = verified_connection(repository_runtime_engine, repository_runtime_config)
    try:
        assert observer.execute(
            text("SELECT cash_balance FROM paper_accounts WHERE account_id=:id"),
            {"id": adapter_account},
        ).scalar_one() == 90
    finally:
        observer.close()

    rollback_uow = adapter_factory.create()
    rollback_repo = SQLAlchemyRepositoryBase(rollback_uow, rollback_uow.backend)
    rollback_uow.begin()
    rollback_repo.execute(
        text("UPDATE paper_accounts SET cash_balance=80 WHERE account_id=:id"),
        {"id": adapter_account},
    )
    rollback_uow.rollback()
    rollback_uow.close()

    with adapter_factory.create() as context_uow:
        context_repo = SQLAlchemyRepositoryBase(context_uow, context_uow.backend)
        context_repo.execute(
            text("UPDATE paper_accounts SET cash_balance=70 WHERE account_id=:id"),
            {"id": adapter_account},
        )
    observer = verified_connection(repository_runtime_engine, repository_runtime_config)
    try:
        assert observer.execute(
            text("SELECT cash_balance FROM paper_accounts WHERE account_id=:id"),
            {"id": adapter_account},
        ).scalar_one() == 90
    finally:
        observer.close()


def test_sqlalchemy_flush_failure_preserves_typed_error_and_poisoning(
    adapter_factory, adapter_account
) -> None:
    uow = adapter_factory.create()
    uow.begin()
    uow.backend.session.add(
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
        repository.execute(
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
    result = first_repo.execute(
        text(
            "SELECT current_setting('transaction_isolation'), "
            "current_setting('lock_timeout'), current_setting('statement_timeout'), "
            "pg_backend_pid()"
        )
    ).one()
    assert result[0] == "read committed"
    assert result[1] == "2s"
    assert result[2] == "10s"
    second_repo = SQLAlchemyRepositoryBase(second, second.backend)
    second_pid = second_repo.execute(text("SELECT pg_backend_pid()")).scalar_one()
    assert result[3] != second_pid
    first.rollback()
    second.rollback()
    first.close()
    second.close()
