"""Real PostgreSQL checks for the exact Decimal bind boundary."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker

from backend.app.persistence.factory import SQLAlchemyUnitOfWorkFactory
from backend.app.persistence.mappers import prepare_financial_bind
from backend.app.persistence.repositories import SQLAlchemyRepositoryBase
from tests.integration.p5_repository_postgresql_support import (
    RuntimeConfig,
    verified_connection,
)

pytestmark = [pytest.mark.integration, pytest.mark.p5_repository_runtime]


def test_exact_decimal_bind_roundtrip_for_zero_and_trailing_zero_values(
    repository_runtime_engine, repository_runtime_config: RuntimeConfig
) -> None:
    account_id = f"decimal-{uuid4().hex}"
    setup = verified_connection(repository_runtime_engine, repository_runtime_config)
    try:
        setup.execute(
            text(
                "INSERT INTO paper_accounts (account_id,currency,cash_balance,"
                "total_reserved_cash,enabled,halted,kill_switch_state,"
                "execution_gate_state,gate_diagnostic,account_version,accepted_sequence,"
                "ledger_sequence,created_at,updated_at) VALUES "
                "(:id,'USD',1,0,true,false,'inactive','normal','{}',0,0,0,:now,:now)"
            ),
            {"id": account_id, "now": datetime(2026, 1, 2, tzinfo=UTC)},
        )
        setup.commit()
    finally:
        setup.close()
    try:
        sessions = sessionmaker(
            bind=repository_runtime_engine,
            autoflush=False,
            expire_on_commit=False,
            class_=Session,
        )
        factory = SQLAlchemyUnitOfWorkFactory(session_factory=sessions)
        uow = factory.create()
        repository = SQLAlchemyRepositoryBase(uow, uow.backend)
        uow.begin()
        for value in (Decimal("0E-100000"), Decimal("0E+100000"), Decimal("1.230000000000")):
            bound = prepare_financial_bind("paper_accounts", "cash_balance", value)
            repository.execute_write(
                text("UPDATE paper_accounts SET cash_balance=:value WHERE account_id=:id"),
                {"value": bound, "id": account_id},
            )
        uow.flush()
        uow.commit()
        uow.close()
        observer = verified_connection(repository_runtime_engine, repository_runtime_config)
        try:
            assert observer.execute(
                text("SELECT cash_balance FROM paper_accounts WHERE account_id=:id"),
                {"id": account_id},
            ).scalar_one() == Decimal("1.23")
        finally:
            observer.close()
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
