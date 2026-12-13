"""Real PostgreSQL primitives for the isolated P5 Repository runtime fixture."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from threading import Barrier
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import Connection, event, text
from sqlalchemy.exc import DBAPIError, IntegrityError, OperationalError
from sqlalchemy.orm import Session, sessionmaker

from backend.app.persistence.errors import PersistenceIntegrityError, PersistenceValidationError
from backend.app.persistence.factory import SQLAlchemyUnitOfWorkFactory
from backend.app.persistence.identity import compute_persistence_digest
from backend.app.persistence.mappers import prepare_financial_bind
from backend.app.persistence.repositories import SQLAlchemyRepositoryBase
from backend.app.persistence.serialization import canonical_payload
from backend.app.persistence.validation import (
    FINANCIAL_FIELD_POLICIES,
    validate_decimal_readback,
    validate_financial_field,
)
from tests.integration.p5_repository_postgresql_support import (
    EXPECTED_HEAD,
    RuntimeConfig,
    current_revision,
    verified_connection,
    verify_connection_identity,
)

pytestmark = [pytest.mark.integration, pytest.mark.p5_repository_runtime]

NOW = datetime(2026, 1, 2, 14, 30, tzinfo=UTC)
SEED_ACCOUNT = "rt-fixture-account"


def _seed_runtime_graph(connection: Connection) -> None:
    """Insert a small valid graph covering all financial table families."""

    connection.execute(
        text(
            "INSERT INTO paper_accounts (account_id,currency,cash_balance,total_reserved_cash,"
            "enabled,halted,kill_switch_state,execution_gate_state,gate_diagnostic,account_version,"
            "accepted_sequence,ledger_sequence,created_at,updated_at) VALUES (:id,'USD',100000,0,"
            "true,false,'inactive','normal','{}'::jsonb,0,1,1,:now,:now)"
        ),
        {"id": SEED_ACCOUNT, "now": NOW},
    )
    connection.execute(
        text(
            "INSERT INTO instruments VALUES ("
            "'rt-fixture-instrument','NYSE','QRT','equity','USD','v1',:now)"
        ),
        {"now": NOW},
    )
    connection.execute(
        text(
            "INSERT INTO strategies VALUES ("
            "'rt-fixture-strategy','runtime','v1','fp','data-v1',:now)"
        ),
        {"now": NOW},
    )
    connection.execute(
        text(
            "INSERT INTO trading_sessions VALUES ('rt-fixture-session','NYSE','2026-01-02',"
            "'America/New_York',:opened,:closed,'closed','session-v1',:now)"
        ),
        {"opened": NOW, "closed": NOW + timedelta(hours=7), "now": NOW},
    )
    connection.execute(
        text(
            "INSERT INTO strategy_runs VALUES ('rt-fixture-run',:account,'rt-fixture-strategy',"
            "'config','running',:now,NULL,:now)"
        ),
        {"account": SEED_ACCOUNT, "now": NOW},
    )
    connection.execute(
        text(
            "INSERT INTO market_data_events VALUES ('rt-fixture-event','runtime','rt-source-event',"
            "'rt-fixture-instrument','quote',:event_time,:received,:available,1,'rt-payload',"
            "'rt-quote','unadjusted','{}'::jsonb)"
        ),
        {"event_time": NOW, "received": NOW, "available": NOW + timedelta(seconds=1)},
    )
    connection.execute(
        text(
            "INSERT INTO paper_orders VALUES ('rt-fixture-order',:account,'rt-fixture-command',"
            "'rt-client-order','rt-fixture-run','rt-fixture-instrument','buy','market',10,:created,"
            ":accepted,1,'pending',1,:accepted)"
        ),
        {"account": SEED_ACCOUNT, "created": NOW, "accepted": NOW + timedelta(seconds=2)},
    )
    connection.execute(
        text(
            "INSERT INTO paper_command_records VALUES (:account,'rt-fixture-command','rt-digest',"
            "'submit_order','rt-fixture-order',NULL,'accepted','none',:now,NULL,0)"
        ),
        {"account": SEED_ACCOUNT, "now": NOW},
    )
    connection.execute(
        text(
            "INSERT INTO paper_order_status_history VALUES ('rt-fixture-status',:account,"
            "'rt-fixture-order','rt-fixture-command',NULL,'created',:now,:now,'seed','{}'::jsonb)"
        ),
        {"account": SEED_ACCOUNT, "now": NOW},
    )
    connection.execute(
        text(
            "INSERT INTO paper_cash_reservations VALUES ('rt-fixture-cash-res',:account,"
            "'rt-fixture-order','rt-fixture-run',10,10,'active',:now,NULL,0)"
        ),
        {"account": SEED_ACCOUNT, "now": NOW},
    )
    connection.execute(
        text(
            "INSERT INTO paper_position_reservations VALUES ('rt-fixture-position-res',:account,"
            "'rt-fixture-order','rt-fixture-run','rt-fixture-instrument',10,10,'active',:now,NULL,0)"
        ),
        {"account": SEED_ACCOUNT, "now": NOW},
    )
    connection.execute(
        text(
            "INSERT INTO paper_fills VALUES ('rt-fixture-fill',:account,'rt-fixture-order',"
            "'rt-fixture-run','rt-fixture-instrument','rt-fixture-event','runtime','rt-payload',"
            "'rt-quote',:quote_time,:available,100,100.1,10,'buy',0,'USD','{}'::jsonb,"
            "'{}'::jsonb,'paper-execution-v1','decimal-v1',:accepted,:executed,'rt-candidate')"
        ),
        {
            "account": SEED_ACCOUNT,
            "quote_time": NOW,
            "available": NOW + timedelta(seconds=1),
            "accepted": NOW + timedelta(seconds=2),
            "executed": NOW + timedelta(seconds=2),
        },
    )
    connection.execute(
        text(
            "INSERT INTO paper_ledger_entries VALUES ('rt-fixture-ledger',:account,'buy',"
            "'rt-fixture-fill','rt-fixture-order','rt-fixture-run','rt-fixture-instrument',"
            "10,-1000,0,0,100,NULL,'decimal-v1',:now,:now,1,1,'rt-idempotency')"
        ),
        {"account": SEED_ACCOUNT, "now": NOW},
    )
    connection.execute(
        text(
            "INSERT INTO paper_account_snapshots VALUES ('rt-fixture-snapshot',:account,1,1,"
            "100000,0,'rt-position-digest','rt-attribution-digest','rt-snapshot-hash',:now)"
        ),
        {"account": SEED_ACCOUNT, "now": NOW},
    )
    connection.execute(
        text(
            "INSERT INTO paper_positions VALUES (:account,'rt-fixture-instrument',10,0,100,1,:now)"
        ),
        {"account": SEED_ACCOUNT, "now": NOW},
    )
    connection.execute(
        text(
            "INSERT INTO paper_strategy_positions VALUES (:account,'rt-fixture-run',"
            "'rt-fixture-instrument',10,0,100,1,:now)"
        ),
        {"account": SEED_ACCOUNT, "now": NOW},
    )
    connection.execute(
        text(
            "INSERT INTO risk_decisions VALUES ('rt-fixture-risk',:account,'rt-fixture-command',"
            "'{}'::jsonb,'rt-fixture-order','rt-fixture-run',1,'rt-fixture-session','minimum-risk',"
            "'approved','accepted',NULL,'{}'::jsonb,'rt-fixture-event',10,100,1000,'rt-quote',"
            "'rt-risk-digest','risk-v1',:now,:now,:now)"
        ),
        {"account": SEED_ACCOUNT, "now": NOW},
    )
    connection.execute(
        text(
            "INSERT INTO risk_events VALUES ('rt-fixture-risk-event',:account,'rt-fixture-order',"
            "'rt-fixture-run','seed','allowed',:now,'runtime','{}'::jsonb)"
        ),
        {"account": SEED_ACCOUNT, "now": NOW},
    )
    connection.execute(
        text(
            "INSERT INTO system_events VALUES ('rt-fixture-system-event','runtime','seed',:account,"
            "'rt-fixture-order','rt-fixture-instrument','rt-fixture-run',:now,1,'rt-system-payload',"
            "'{}'::jsonb,'{}'::jsonb)"
        ),
        {"account": SEED_ACCOUNT, "now": NOW},
    )


@pytest.fixture(scope="module")
def seeded_runtime(
    repository_runtime_engine, repository_runtime_config: RuntimeConfig
) -> Iterator[None]:
    """Seed and remove only the deterministic graph owned by this test module."""

    connection = verified_connection(repository_runtime_engine, repository_runtime_config)
    try:
        with connection.begin():
            _seed_runtime_graph(connection)
        yield
    finally:
        with connection.begin():
            for statement in (
                "DELETE FROM paper_ledger_entries WHERE account_id=:id",
                "DELETE FROM paper_fills WHERE account_id=:id",
                "DELETE FROM risk_events WHERE account_id=:id",
                "DELETE FROM system_events WHERE account_id=:id",
                "DELETE FROM risk_decisions WHERE account_id=:id",
                "DELETE FROM paper_cash_reservations WHERE account_id=:id",
                "DELETE FROM paper_position_reservations WHERE account_id=:id",
                "DELETE FROM paper_account_snapshots WHERE account_id=:id",
                "DELETE FROM paper_positions WHERE account_id=:id",
                "DELETE FROM paper_strategy_positions WHERE account_id=:id",
                "DELETE FROM paper_order_status_history WHERE account_id=:id",
                "DELETE FROM paper_command_records WHERE account_id=:id",
                "DELETE FROM paper_orders WHERE account_id=:id",
                "DELETE FROM strategy_runs WHERE account_id=:id",
                "DELETE FROM market_data_events WHERE market_event_id='rt-fixture-event'",
                "DELETE FROM strategies WHERE strategy_id='rt-fixture-strategy'",
                "DELETE FROM trading_sessions WHERE session_id='rt-fixture-session'",
                "DELETE FROM instruments WHERE instrument_id='rt-fixture-instrument'",
                "DELETE FROM paper_accounts WHERE account_id=:id",
            ):
                connection.execute(text(statement), {"id": SEED_ACCOUNT})
        connection.close()


def _unique_account(prefix: str) -> str:
    return f"{prefix}-{uuid4().hex}"


def _insert_account(connection: Connection, account_id: str) -> None:
    connection.execute(
        text(
            "INSERT INTO paper_accounts (account_id,currency,cash_balance,total_reserved_cash,"
            "enabled,halted,kill_switch_state,execution_gate_state,gate_diagnostic,account_version,"
            "accepted_sequence,ledger_sequence,created_at,updated_at) VALUES (:id,'USD',100,0,true,"
            "false,'inactive','normal','{}'::jsonb,0,0,0,:now,:now)"
        ),
        {"id": account_id, "now": NOW},
    )


def _write_and_read_financial_field(
    connection: Connection,
    *,
    identity: str,
    table: str,
    column: str,
    where: str,
    value: Decimal | None,
) -> dict[str, object]:
    """Validate, bind, and read one registered field in a real transaction."""

    policy = FINANCIAL_FIELD_POLICIES[identity]
    validate_financial_field(table, column, value)
    bind = {"value": value, "id": SEED_ACCOUNT}
    if table == "paper_cash_reservations" and column in {
        "original_amount",
        "remaining_amount",
    }:
        update = (
            "UPDATE paper_cash_reservations SET original_amount=:value, "
            f"remaining_amount=:value WHERE {where}"
        )
    elif table == "paper_position_reservations" and column in {
        "original_quantity",
        "remaining_quantity",
    }:
        update = (
            "UPDATE paper_position_reservations SET original_quantity=:value, "
            f"remaining_quantity=:value WHERE {where}"
        )
    else:
        update = f"UPDATE {table} SET {column}=:value WHERE {where}"
        if table == "risk_decisions" and value is None:
            update = f"UPDATE {table} SET status='unknown', {column}=:value WHERE {where}"
    result = connection.execute(text(update), bind)
    assert result.rowcount == 1
    actual = connection.execute(
        text(f"SELECT {column} FROM {table} WHERE {where}"), bind
    ).scalar_one()
    validate_decimal_readback(actual, policy, expected_value=value)
    metadata = connection.execute(
        text(
            "SELECT data_type, numeric_precision, numeric_scale, is_nullable "
            "FROM information_schema.columns "
            "WHERE table_schema='public' AND table_name=:table AND column_name=:column"
        ),
        {"table": table, "column": column},
    ).one()
    assert metadata[0] == "numeric"
    assert metadata[1] == policy.precision
    assert metadata[2] == policy.scale
    assert (metadata[3] == "YES") is policy.nullable
    return {
        "identity": identity,
        "table": table,
        "column": column,
        "actual_type": str(metadata[0]),
        "nullable": str(metadata[3]),
        "expected": value,
        "actual": actual,
        "affected_rows": int(result.rowcount),
    }


def test_runtime_schema_and_identity(
    repository_runtime_connection: Connection, repository_runtime_config: RuntimeConfig
) -> None:
    identity = verify_connection_identity(repository_runtime_connection, repository_runtime_config)
    assert identity.server_version_num // 10_000 == 17
    assert current_revision(repository_runtime_connection) == EXPECTED_HEAD


def test_direct_engine_connection_is_identity_guarded(
    repository_runtime_engine, repository_runtime_config
) -> None:
    connection = repository_runtime_engine.connect()
    try:
        identity = verify_connection_identity(connection, repository_runtime_config)
        assert identity.database_name == repository_runtime_config.database_name
    finally:
        connection.close()


def test_commit_visibility_and_rollback(
    repository_runtime_engine, repository_runtime_config
) -> None:
    committed_id = _unique_account("rt-commit")
    rolled_back_id = _unique_account("rt-rollback")
    first = verified_connection(repository_runtime_engine, repository_runtime_config)
    second = verified_connection(repository_runtime_engine, repository_runtime_config)
    try:
        first_tx = first.begin()
        _insert_account(first, committed_id)
        assert (
            second.execute(
                text("SELECT 1 FROM paper_accounts WHERE account_id=:id"), {"id": committed_id}
            ).first()
            is None
        )
        first_tx.commit()
        assert (
            second.execute(
                text("SELECT 1 FROM paper_accounts WHERE account_id=:id"), {"id": committed_id}
            ).first()
            is not None
        )
        assert (
            verify_connection_identity(first, repository_runtime_config).backend_pid
            != verify_connection_identity(second, repository_runtime_config).backend_pid
        )
        first.rollback()
        second.rollback()
        rollback_tx = first.begin()
        _insert_account(first, rolled_back_id)
        assert (
            first.execute(
                text("SELECT 1 FROM paper_accounts WHERE account_id=:id"), {"id": rolled_back_id}
            ).first()
            is not None
        )
        rollback_tx.rollback()
        assert (
            second.execute(
                text("SELECT 1 FROM paper_accounts WHERE account_id=:id"), {"id": rolled_back_id}
            ).first()
            is None
        )
        second.execute(
            text("DELETE FROM paper_accounts WHERE account_id=:id"), {"id": committed_id}
        )
        second.commit()
    finally:
        first.close()
        second.close()


def test_atomic_rollback_and_savepoint(
    repository_runtime_engine, repository_runtime_config
) -> None:
    first_id = _unique_account("rt-atomic")
    second_id = _unique_account("rt-savepoint")
    observer = verified_connection(repository_runtime_engine, repository_runtime_config)
    connection = verified_connection(repository_runtime_engine, repository_runtime_config)
    try:
        transaction = connection.begin()
        _insert_account(connection, first_id)
        _insert_account(connection, second_id)
        with pytest.raises(IntegrityError):
            _insert_account(connection, first_id)
        transaction.rollback()
        assert (
            observer.execute(
                text("SELECT 1 FROM paper_accounts WHERE account_id=:id"), {"id": first_id}
            ).first()
            is None
        )
        assert (
            observer.execute(
                text("SELECT 1 FROM paper_accounts WHERE account_id=:id"), {"id": second_id}
            ).first()
            is None
        )
        observer.rollback()
        transaction = connection.begin()
        _insert_account(connection, first_id)
        savepoint = connection.begin_nested()
        with pytest.raises(IntegrityError):
            _insert_account(connection, first_id)
        savepoint.rollback()
        _insert_account(connection, second_id)
        transaction.commit()
        assert (
            observer.execute(
                text("SELECT 1 FROM paper_accounts WHERE account_id=:id"), {"id": first_id}
            ).first()
            is not None
        )
        assert (
            observer.execute(
                text("SELECT 1 FROM paper_accounts WHERE account_id=:id"), {"id": second_id}
            ).first()
            is not None
        )
        observer.rollback()
        observer.execute(
            text("DELETE FROM paper_accounts WHERE account_id IN (:a,:b)"),
            {"a": first_id, "b": second_id},
        )
        observer.commit()
    finally:
        connection.close()
        observer.close()


def test_read_committed_row_lock_and_statement_timeout(
    repository_runtime_engine, repository_runtime_config
) -> None:
    """Verify PostgreSQL isolation, row locking and bounded statement failure."""

    first = verified_connection(repository_runtime_engine, repository_runtime_config)
    second = verified_connection(repository_runtime_engine, repository_runtime_config)
    lock_account = _unique_account("rt-lock")
    other_account = _unique_account("rt-lock-independent")
    try:
        _insert_account(first, lock_account)
        _insert_account(first, other_account)
        first.commit()
        assert first.execute(text("SHOW transaction_isolation")).scalar_one() == "read committed"
        first.rollback()
        first.execute(text("SET lock_timeout = '2000ms'"))
        assert first.execute(text("SHOW lock_timeout")).scalar_one() == "2s"
        first.execute(text("SET statement_timeout = '10000ms'"))
        assert first.execute(text("SHOW statement_timeout")).scalar_one() == "10s"
        first.rollback()
        first_tx = first.begin()
        first.execute(
            text("SELECT account_id FROM paper_accounts WHERE account_id=:id FOR UPDATE"),
            {"id": lock_account},
        )
        second.execute(text("SET lock_timeout = '100ms'"))
        with pytest.raises(OperationalError) as lock_error:
            second.execute(
                text(
                    "UPDATE paper_accounts SET account_version=account_version+1 "
                    "WHERE account_id=:id"
                ),
                {"id": lock_account},
            )
        assert getattr(lock_error.value.orig, "sqlstate", None) == "55P03"
        second.rollback()
        independent_tx = second.begin()
        second.execute(
            text("SELECT account_id FROM paper_accounts WHERE account_id=:id FOR UPDATE"),
            {"id": other_account},
        )
        independent_tx.commit()
        first_tx.rollback()
        second.execute(text("SET lock_timeout = '2000ms'"))
        second.execute(
            text("SELECT account_id FROM paper_accounts WHERE account_id=:id FOR UPDATE"),
            {"id": lock_account},
        )
        second.commit()
        second.execute(text("SET statement_timeout = '100ms'"))
        with pytest.raises(OperationalError) as timeout_error:
            second.execute(text("SELECT pg_sleep(0.25)"))
        assert getattr(timeout_error.value.orig, "sqlstate", None) == "57014"
        second.rollback()
        second.execute(
            text("DELETE FROM paper_accounts WHERE account_id IN (:a,:b)"),
            {"a": lock_account, "b": other_account},
        )
        second.commit()
    finally:
        first.close()
        second.close()


def test_unique_constraint_sqlstate_and_diagnostic(
    repository_runtime_engine, repository_runtime_config
) -> None:
    """Classify a real duplicate primary key without leaking SQL parameters."""

    account_id = _unique_account("rt-unique")
    connection = verified_connection(repository_runtime_engine, repository_runtime_config)
    try:
        _insert_account(connection, account_id)
        connection.commit()
        with pytest.raises(IntegrityError) as failure:
            _insert_account(connection, account_id)
        assert getattr(failure.value.orig, "sqlstate", None) == "23505"
        assert getattr(failure.value.orig.diag, "constraint_name", None) == "paper_accounts_pkey"
        connection.rollback()
        connection.execute(
            text("DELETE FROM paper_accounts WHERE account_id=:id"), {"id": account_id}
        )
        connection.commit()
    finally:
        connection.close()


def test_session_close_rolls_back_uncommitted_write(
    repository_runtime_engine, repository_runtime_config
) -> None:
    account_id = _unique_account("rt-session-close")
    session = Session(repository_runtime_engine)
    try:
        _insert_account(session.connection(), account_id)
        session.flush()
    finally:
        session.close()
    connection = verified_connection(repository_runtime_engine, repository_runtime_config)
    try:
        assert (
            connection.execute(
                text("SELECT 1 FROM paper_accounts WHERE account_id=:id"), {"id": account_id}
            ).first()
            is None
        )
    finally:
        connection.close()


def test_concurrent_unique_insert_has_one_winner(
    repository_runtime_engine, repository_runtime_config
) -> None:
    account_id = _unique_account("rt-concurrent")
    barrier = Barrier(2)

    def attempt() -> str:
        connection = verified_connection(repository_runtime_engine, repository_runtime_config)
        try:
            barrier.wait(timeout=10)
            _insert_account(connection, account_id)
            connection.commit()
            return "committed"
        except IntegrityError as exc:
            assert getattr(exc.orig, "sqlstate", None) == "23505"
            connection.rollback()
            return "conflicted"
        finally:
            connection.close()

    with ThreadPoolExecutor(max_workers=2) as executor:
        outcomes = list(executor.map(lambda _index: attempt(), (1, 2)))
    assert sorted(outcomes) == ["committed", "conflicted"]
    observer = verified_connection(repository_runtime_engine, repository_runtime_config)
    try:
        assert (
            observer.execute(
                text("SELECT count(*) FROM paper_accounts WHERE account_id=:id"),
                {"id": account_id},
            ).scalar_one()
            == 1
        )
        observer.execute(
            text("DELETE FROM paper_accounts WHERE account_id=:id"), {"id": account_id}
        )
        observer.commit()
    finally:
        observer.close()


def test_sqlstate_matrix_and_negative_database_probes(
    seeded_runtime, repository_runtime_engine, repository_runtime_config
) -> None:
    """Exercise approved PostgreSQL diagnostics without changing the schema."""

    connection = verified_connection(repository_runtime_engine, repository_runtime_config)

    def probe(statement: str, parameters: dict[str, object], sqlstate: str) -> None:
        try:
            connection.execute(text(statement), parameters)
        except DBAPIError as exc:
            assert getattr(exc.orig, "sqlstate", None) == sqlstate
            connection.rollback()
        else:
            raise AssertionError(f"probe did not produce SQLSTATE {sqlstate}")

    try:
        probe(
            "INSERT INTO paper_accounts (account_id,currency,cash_balance,total_reserved_cash,"
            "enabled,halted,kill_switch_state,execution_gate_state,account_version,"
            "accepted_sequence,ledger_sequence,created_at,updated_at) VALUES "
            "(NULL,'USD',1,0,true,false,'inactive','normal',0,0,0,:now,:now)",
            {"now": NOW},
            "23502",
        )
        probe(
            "INSERT INTO paper_positions (account_id,instrument_id,quantity,reserved_quantity,"
            "cost_basis,account_version,updated_at) VALUES ("
            "'missing','rt-fixture-instrument',1,0,1,0,:now)",
            {"now": NOW},
            "23503",
        )
        probe(
            "INSERT INTO paper_accounts (account_id,currency,cash_balance,total_reserved_cash,"
            "enabled,halted,kill_switch_state,execution_gate_state,account_version,"
            "gate_diagnostic,accepted_sequence,ledger_sequence,created_at,updated_at) VALUES "
            "('rt-fixture-account','USD',1,0,true,false,'inactive','normal',0,'{}',"
            "0,0,:now,:now)",
            {"now": NOW},
            "23505",
        )
        probe(
            "UPDATE paper_accounts SET cash_balance=-1 WHERE account_id='rt-fixture-account'",
            {},
            "23514",
        )
        connection.execute(
            text("CREATE TEMP TABLE runtime_varchar_probe(value varchar(5)) ON COMMIT DROP")
        )
        probe(
            "INSERT INTO runtime_varchar_probe(value) VALUES (repeat('x', 10))",
            {},
            "22001",
        )
        probe("SELECT CAST('1e100' AS numeric(38,10))", {}, "22003")
    finally:
        connection.close()


def test_decimal_roundtrip_matrix_and_reject_before_bind(
    seeded_runtime, repository_runtime_engine, repository_runtime_config
) -> None:
    """Round-trip every registered financial column through real PostgreSQL."""

    targets = {
        "paper_account_snapshots.cash_balance": (
            "paper_account_snapshots",
            "cash_balance",
            "snapshot_id='rt-fixture-snapshot'",
        ),
        "paper_account_snapshots.total_reserved_cash": (
            "paper_account_snapshots",
            "total_reserved_cash",
            "snapshot_id='rt-fixture-snapshot'",
        ),
        "paper_accounts.cash_balance": ("paper_accounts", "cash_balance", "account_id=:id"),
        "paper_accounts.total_reserved_cash": (
            "paper_accounts",
            "total_reserved_cash",
            "account_id=:id",
        ),
        "paper_cash_reservations.original_amount": (
            "paper_cash_reservations",
            "original_amount",
            "reservation_id='rt-fixture-cash-res'",
        ),
        "paper_cash_reservations.remaining_amount": (
            "paper_cash_reservations",
            "remaining_amount",
            "reservation_id='rt-fixture-cash-res'",
        ),
        "paper_fills.reference_price": (
            "paper_fills",
            "reference_price",
            "fill_id='rt-fixture-fill'",
        ),
        "paper_fills.execution_price": (
            "paper_fills",
            "execution_price",
            "fill_id='rt-fixture-fill'",
        ),
        "paper_fills.quantity": ("paper_fills", "quantity", "fill_id='rt-fixture-fill'"),
        "paper_fills.commission": ("paper_fills", "commission", "fill_id='rt-fixture-fill'"),
        "paper_ledger_entries.quantity_delta": (
            "paper_ledger_entries",
            "quantity_delta",
            "ledger_entry_id='rt-fixture-ledger'",
        ),
        "paper_ledger_entries.cash_delta": (
            "paper_ledger_entries",
            "cash_delta",
            "ledger_entry_id='rt-fixture-ledger'",
        ),
        "paper_ledger_entries.fee_delta": (
            "paper_ledger_entries",
            "fee_delta",
            "ledger_entry_id='rt-fixture-ledger'",
        ),
        "paper_ledger_entries.realized_pnl_delta": (
            "paper_ledger_entries",
            "realized_pnl_delta",
            "ledger_entry_id='rt-fixture-ledger'",
        ),
        "paper_ledger_entries.cost_basis_delta": (
            "paper_ledger_entries",
            "cost_basis_delta",
            "ledger_entry_id='rt-fixture-ledger'",
        ),
        "paper_ledger_entries.sold_cost_basis": (
            "paper_ledger_entries",
            "sold_cost_basis",
            "ledger_entry_id='rt-fixture-ledger'",
        ),
        "paper_orders.quantity": ("paper_orders", "quantity", "order_id='rt-fixture-order'"),
        "paper_position_reservations.original_quantity": (
            "paper_position_reservations",
            "original_quantity",
            "reservation_id='rt-fixture-position-res'",
        ),
        "paper_position_reservations.remaining_quantity": (
            "paper_position_reservations",
            "remaining_quantity",
            "reservation_id='rt-fixture-position-res'",
        ),
        "paper_positions.quantity": ("paper_positions", "quantity", "account_id=:id"),
        "paper_positions.reserved_quantity": (
            "paper_positions",
            "reserved_quantity",
            "account_id=:id",
        ),
        "paper_positions.cost_basis": ("paper_positions", "cost_basis", "account_id=:id"),
        "paper_strategy_positions.quantity": (
            "paper_strategy_positions",
            "quantity",
            "account_id=:id",
        ),
        "paper_strategy_positions.reserved_quantity": (
            "paper_strategy_positions",
            "reserved_quantity",
            "account_id=:id",
        ),
        "paper_strategy_positions.cost_basis": (
            "paper_strategy_positions",
            "cost_basis",
            "account_id=:id",
        ),
        "risk_decisions.quantity": ("risk_decisions", "quantity", "decision_id='rt-fixture-risk'"),
        "risk_decisions.execution_price": (
            "risk_decisions",
            "execution_price",
            "decision_id='rt-fixture-risk'",
        ),
        "risk_decisions.notional": ("risk_decisions", "notional", "decision_id='rt-fixture-risk'"),
    }
    assert set(targets) == set(FINANCIAL_FIELD_POLICIES)
    connection = verified_connection(repository_runtime_engine, repository_runtime_config)
    try:
        evidence = []
        nullable_fields = {
            "paper_ledger_entries.sold_cost_basis",
            "risk_decisions.quantity",
            "risk_decisions.execution_price",
            "risk_decisions.notional",
        }
        for identity, (table, column, where) in targets.items():
            value = None if identity in nullable_fields else Decimal("1.2300000000")
            evidence.append(
                _write_and_read_financial_field(
                    connection,
                    identity=identity,
                    table=table,
                    column=column,
                    where=where,
                    value=value,
                )
            )
        assert len(evidence) == 28
        assert {item["identity"] for item in evidence} == set(FINANCIAL_FIELD_POLICIES)
        assert all(item["affected_rows"] == 1 for item in evidence)
        assert sum(item["expected"] is None for item in evidence) == 4

        for value in (
            Decimal("1"),
            Decimal("1.0"),
            Decimal("1.0000000000"),
            Decimal("0.0000000001"),
            Decimal("1E+27"),
            Decimal("9999999999999999999999999999.9999999999"),
            Decimal("-0"),
        ):
            validate_financial_field("paper_accounts", "cash_balance", value)
            connection.execute(
                text(
                    "UPDATE paper_accounts SET cash_balance=:value, "
                    "total_reserved_cash=:value WHERE account_id=:id"
                ),
                {"value": value, "id": SEED_ACCOUNT},
            )
            actual = connection.execute(
                text("SELECT cash_balance FROM paper_accounts WHERE account_id=:id"),
                {"id": SEED_ACCOUNT},
            ).scalar_one()
            assert actual == value

        calls = 0

        def count_execute(*_args: object) -> None:
            nonlocal calls
            calls += 1

        event.listen(connection, "before_cursor_execute", count_execute)
        try:
            with pytest.raises(PersistenceValidationError):
                validate_financial_field("paper_accounts", "cash_balance", Decimal("NaN"))
            assert calls == 0
        finally:
            event.remove(connection, "before_cursor_execute", count_execute)
        connection.rollback()
    finally:
        connection.close()


def test_sqlalchemy_adapter_exact_bind_matrix_immediate_readback(
    seeded_runtime, repository_runtime_engine, repository_runtime_config
) -> None:
    """Route all registered financial fields through the production adapter boundary."""

    targets = {
        "paper_account_snapshots.cash_balance": (
            "paper_account_snapshots",
            "cash_balance",
            "snapshot_id='rt-fixture-snapshot'",
        ),
        "paper_account_snapshots.total_reserved_cash": (
            "paper_account_snapshots",
            "total_reserved_cash",
            "snapshot_id='rt-fixture-snapshot'",
        ),
        "paper_accounts.cash_balance": ("paper_accounts", "cash_balance", "account_id=:id"),
        "paper_accounts.total_reserved_cash": (
            "paper_accounts",
            "total_reserved_cash",
            "account_id=:id",
        ),
        "paper_cash_reservations.original_amount": (
            "paper_cash_reservations",
            "original_amount",
            "reservation_id='rt-fixture-cash-res'",
        ),
        "paper_cash_reservations.remaining_amount": (
            "paper_cash_reservations",
            "remaining_amount",
            "reservation_id='rt-fixture-cash-res'",
        ),
        "paper_fills.reference_price": (
            "paper_fills",
            "reference_price",
            "fill_id='rt-fixture-fill'",
        ),
        "paper_fills.execution_price": (
            "paper_fills",
            "execution_price",
            "fill_id='rt-fixture-fill'",
        ),
        "paper_fills.quantity": ("paper_fills", "quantity", "fill_id='rt-fixture-fill'"),
        "paper_fills.commission": ("paper_fills", "commission", "fill_id='rt-fixture-fill'"),
        "paper_ledger_entries.quantity_delta": (
            "paper_ledger_entries",
            "quantity_delta",
            "ledger_entry_id='rt-fixture-ledger'",
        ),
        "paper_ledger_entries.cash_delta": (
            "paper_ledger_entries",
            "cash_delta",
            "ledger_entry_id='rt-fixture-ledger'",
        ),
        "paper_ledger_entries.fee_delta": (
            "paper_ledger_entries",
            "fee_delta",
            "ledger_entry_id='rt-fixture-ledger'",
        ),
        "paper_ledger_entries.realized_pnl_delta": (
            "paper_ledger_entries",
            "realized_pnl_delta",
            "ledger_entry_id='rt-fixture-ledger'",
        ),
        "paper_ledger_entries.cost_basis_delta": (
            "paper_ledger_entries",
            "cost_basis_delta",
            "ledger_entry_id='rt-fixture-ledger'",
        ),
        "paper_ledger_entries.sold_cost_basis": (
            "paper_ledger_entries",
            "sold_cost_basis",
            "ledger_entry_id='rt-fixture-ledger'",
        ),
        "paper_orders.quantity": ("paper_orders", "quantity", "order_id='rt-fixture-order'"),
        "paper_position_reservations.original_quantity": (
            "paper_position_reservations",
            "original_quantity",
            "reservation_id='rt-fixture-position-res'",
        ),
        "paper_position_reservations.remaining_quantity": (
            "paper_position_reservations",
            "remaining_quantity",
            "reservation_id='rt-fixture-position-res'",
        ),
        "paper_positions.quantity": ("paper_positions", "quantity", "account_id=:id"),
        "paper_positions.reserved_quantity": (
            "paper_positions",
            "reserved_quantity",
            "account_id=:id",
        ),
        "paper_positions.cost_basis": ("paper_positions", "cost_basis", "account_id=:id"),
        "paper_strategy_positions.quantity": (
            "paper_strategy_positions",
            "quantity",
            "account_id=:id",
        ),
        "paper_strategy_positions.reserved_quantity": (
            "paper_strategy_positions",
            "reserved_quantity",
            "account_id=:id",
        ),
        "paper_strategy_positions.cost_basis": (
            "paper_strategy_positions",
            "cost_basis",
            "account_id=:id",
        ),
        "risk_decisions.quantity": ("risk_decisions", "quantity", "decision_id='rt-fixture-risk'"),
        "risk_decisions.execution_price": (
            "risk_decisions",
            "execution_price",
            "decision_id='rt-fixture-risk'",
        ),
        "risk_decisions.notional": ("risk_decisions", "notional", "decision_id='rt-fixture-risk'"),
    }
    nullable = {
        "paper_ledger_entries.sold_cost_basis",
        "risk_decisions.quantity",
        "risk_decisions.execution_price",
        "risk_decisions.notional",
    }
    assert set(targets) == set(FINANCIAL_FIELD_POLICIES)
    sessions = sessionmaker(
        bind=repository_runtime_engine,
        autoflush=False,
        expire_on_commit=False,
        class_=Session,
    )
    uow = SQLAlchemyUnitOfWorkFactory(session_factory=sessions).create(correlation_identity=None)
    repository = SQLAlchemyRepositoryBase(uow, uow.backend)
    uow.begin()
    try:
        for identity, (table, column, where) in targets.items():
            policy = FINANCIAL_FIELD_POLICIES[identity]
            values = (
                (None, Decimal("1.2300000000"))
                if identity in nullable
                else (Decimal("1.2300000000"),)
            )
            for value in values:
                prepared = prepare_financial_bind(table, column, value)
                parameters: dict[str, object] = {"value": prepared, "id": SEED_ACCOUNT}
                if table == "paper_cash_reservations" and column in {
                    "original_amount",
                    "remaining_amount",
                }:
                    statement = text(
                        f"UPDATE {table} SET original_amount=:value, "
                        f"remaining_amount=:value WHERE {where}"
                    )
                elif table == "paper_position_reservations" and column in {
                    "original_quantity",
                    "remaining_quantity",
                }:
                    statement = text(
                        f"UPDATE {table} SET original_quantity=:value, "
                        f"remaining_quantity=:value WHERE {where}"
                    )
                elif table == "risk_decisions" and value is None:
                    statement = text(
                        f"UPDATE {table} SET status='unknown', {column}=:value WHERE {where}"
                    )
                else:
                    statement = text(f"UPDATE {table} SET {column}=:value WHERE {where}")
                assert repository.execute_write(statement, parameters) == 1
                actual = repository.fetch_scalar(
                    text(f"SELECT {column} FROM {table} WHERE {where}"), parameters
                )
                validate_decimal_readback(actual, policy, expected_value=value)
                if identity in nullable:
                    mismatch = Decimal("1.2300000000") if value is None else None
                    with pytest.raises(PersistenceIntegrityError):
                        validate_decimal_readback(actual, policy, expected_value=mismatch)
        uow.commit()
    finally:
        uow.close()


def test_sqlalchemy_adapter_reject_before_bind_does_not_execute_sql(
    repository_runtime_engine,
) -> None:
    sessions = sessionmaker(bind=repository_runtime_engine, autoflush=False, class_=Session)
    uow = SQLAlchemyUnitOfWorkFactory(session_factory=sessions).create()
    repository = SQLAlchemyRepositoryBase(uow, uow.backend)
    uow.begin()
    calls = 0

    def count_execute(*_args: object) -> None:
        nonlocal calls
        calls += 1

    event.listen(repository_runtime_engine, "before_cursor_execute", count_execute)
    try:
        with pytest.raises(PersistenceValidationError):
            bound = prepare_financial_bind("paper_accounts", "cash_balance", Decimal("NaN"))
            repository.execute_write(
                text("UPDATE paper_accounts SET cash_balance=:value WHERE false"),
                {"value": bound},
            )
        assert calls == 0
    finally:
        event.remove(repository_runtime_engine, "before_cursor_execute", count_execute)
        uow.rollback()
        uow.close()


def test_timestamp_and_canonical_jsonb_roundtrip(
    seeded_runtime, repository_runtime_engine, repository_runtime_config
) -> None:
    """Verify UTC timestamp and typed JSONB semantics without using JSON bytes as a digest."""

    connection = verified_connection(repository_runtime_engine, repository_runtime_config)
    try:
        expected = datetime(2026, 7, 1, 13, 30, 0, 123456, tzinfo=UTC)
        same_instant_new_york = datetime(
            2026, 7, 1, 9, 30, 0, 123456, tzinfo=ZoneInfo("America/New_York")
        )
        connection.execute(text("SET TIME ZONE 'America/New_York'"))
        connection.execute(
            text(
                "UPDATE market_data_events SET event_time=:value, received_at=:value, "
                "available_at=:available WHERE market_event_id='rt-fixture-event'"
            ),
            {"value": same_instant_new_york, "available": expected + timedelta(seconds=1)},
        )
        actual = connection.execute(
            text(
                "SELECT event_time FROM market_data_events WHERE market_event_id='rt-fixture-event'"
            )
        ).scalar_one()
        assert actual == expected
        fields = {"amount": Decimal("1.00"), "text": "量化"}
        payload = canonical_payload(fields)
        connection.execute(
            text(
                "UPDATE system_events SET payload=CAST(:payload AS jsonb) "
                "WHERE system_event_id='rt-fixture-system-event'"
            ),
            {"payload": json.dumps(payload, ensure_ascii=True, separators=(",", ":"))},
        )
        row = connection.execute(
            text(
                "SELECT payload FROM system_events WHERE system_event_id='rt-fixture-system-event'"
            )
        ).scalar_one()
        assert row == payload
        assert compute_persistence_digest(
            fields, domain="runtime-roundtrip"
        ).canonical_bytes == json.dumps(
            row, ensure_ascii=True, separators=(",", ":"), sort_keys=True
        ).encode("utf-8")
        connection.rollback()
    finally:
        connection.close()


def test_decimal_boundaries_and_driver_behavior(
    seeded_runtime, repository_runtime_engine, repository_runtime_config
) -> None:
    connection = verified_connection(repository_runtime_engine, repository_runtime_config)
    try:
        account_values = (
            Decimal("1.00000000000"),
            Decimal("1.230000000000"),
            Decimal("0.0000000001"),
            Decimal("0"),
            Decimal("-0.00"),
            Decimal("1E+27"),
            Decimal("9999999999999999999999999999.9999999999"),
        )
        for value in account_values:
            validate_financial_field("paper_accounts", "cash_balance", value)
            validate_financial_field("paper_accounts", "total_reserved_cash", value)
            result = connection.execute(
                text(
                    "UPDATE paper_accounts SET cash_balance=:value, "
                    "total_reserved_cash=:value WHERE account_id=:id"
                ),
                {"value": value, "id": SEED_ACCOUNT},
            )
            assert result.rowcount == 1
            actual = connection.execute(
                text("SELECT cash_balance FROM paper_accounts WHERE account_id=:id"),
                {"id": SEED_ACCOUNT},
            ).scalar_one()
            assert actual == value

        for value in (
            Decimal("-0.0000000001"),
            Decimal("-9999999999999999999999999999.9999999999"),
        ):
            _write_and_read_financial_field(
                connection,
                identity="paper_ledger_entries.cash_delta",
                table="paper_ledger_entries",
                column="cash_delta",
                where="ledger_entry_id='rt-fixture-ledger'",
                value=value,
            )

        calls = 0

        def count_execute(*_args: object) -> None:
            nonlocal calls
            calls += 1

        event.listen(connection, "before_cursor_execute", count_execute)
        try:
            for invalid in (Decimal("0.00000000001"), Decimal("1E+28")):
                with pytest.raises(PersistenceValidationError):
                    validate_financial_field("paper_accounts", "cash_balance", invalid)
            assert calls == 0
        finally:
            event.remove(connection, "before_cursor_execute", count_execute)

        for extreme_zero in (Decimal("0E-100000"), Decimal("0E+100000")):
            validate_financial_field("paper_accounts", "cash_balance", extreme_zero)
            try:
                result = connection.execute(
                    text(
                        "UPDATE paper_accounts SET cash_balance=:value, "
                        "total_reserved_cash=0 WHERE account_id=:id"
                    ),
                    {"value": extreme_zero, "id": SEED_ACCOUNT},
                )
            except DBAPIError as bind_error:
                assert getattr(bind_error.orig, "sqlstate", None) == "22003"
                connection.rollback()
            else:
                assert result.rowcount == 1
                actual = connection.execute(
                    text("SELECT cash_balance FROM paper_accounts WHERE account_id=:id"),
                    {"id": SEED_ACCOUNT},
                ).scalar_one()
                assert actual == Decimal("0")
                connection.rollback()
        connection.rollback()
    finally:
        connection.close()


def _run_worker(record_id: str) -> dict[str, object]:
    child = subprocess.run(
        [
            sys.executable,
            "-m",
            "tests.integration.p5_repository_postgresql_support",
            "--worker",
            record_id,
        ],
        cwd=str(Path(__file__).parents[2]),
        env=os.environ.copy(),
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert child.returncode == 0, child.stderr or child.stdout
    return json.loads(child.stdout)


def test_cross_process_commit_visibility(
    repository_runtime_engine, repository_runtime_config
) -> None:
    """Independent workers prove uncommitted invisibility and committed visibility."""

    uncommitted_id = _unique_account("rt-worker-uncommitted")
    committed_id = _unique_account("rt-worker-committed")
    parent = verified_connection(repository_runtime_engine, repository_runtime_config)
    try:
        _insert_account(parent, uncommitted_id)
        child = _run_worker(uncommitted_id)
        assert child["record_id"] == uncommitted_id
        assert child["exists"] is False
        parent.rollback()

        _insert_account(parent, committed_id)
        parent.commit()
        result = _run_worker(committed_id)
        assert result["database"] == repository_runtime_config.database_name
        assert result["record_id"] == committed_id
        assert result["exists"] is True
        assert result["account_id"] == committed_id
        assert result["currency"] == "USD"
        assert result["cash_balance"] == "100.0000000000"
        assert int(result["child_pid"]) != os.getpid()
        assert (
            int(result["backend_pid"])
            != verify_connection_identity(parent, repository_runtime_config).backend_pid
        )
        parent.rollback()
        parent.execute(
            text("DELETE FROM paper_accounts WHERE account_id=:id"), {"id": committed_id}
        )
        parent.commit()
    finally:
        parent.close()
