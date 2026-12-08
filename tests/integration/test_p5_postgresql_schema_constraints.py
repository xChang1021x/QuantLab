"""Online PostgreSQL schema, constraint, numeric and rollback checks."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

import pytest
from sqlalchemy import Numeric, inspect, text
from sqlalchemy.exc import SQLAlchemyError

from backend.app.db.base import Base
from backend.app.db.models.migration_plan import MIGRATION_INDEXES
from tests.integration.p5_postgresql_support import (
    MUST_TABLES,
    assert_integrity_failure,
    current_revision,
)

pytestmark = [pytest.mark.integration, pytest.mark.p5_schema]

NOW = datetime(2026, 1, 2, 14, 30, tzinfo=UTC)


def _require_head(connection) -> None:
    if current_revision(connection) != "0010_operational_indexes":
        pytest.skip("The PostgreSQL migration test must run before schema checks")


def _insert_account(connection, account_id: str = "acct-1", **overrides: object) -> None:
    values: dict[str, object] = {
        "account_id": account_id,
        "currency": "USD",
        "cash_balance": Decimal("100000.0000000000"),
        "total_reserved_cash": Decimal("0.0000000000"),
        "enabled": True,
        "halted": False,
        "kill_switch_state": "inactive",
        "execution_gate_state": "normal",
        "gate_owner_execution_attempt_id": None,
        "gate_owner_command_id": None,
        "gate_diagnostic": {},
        "account_version": 0,
        "accepted_sequence": 0,
        "ledger_sequence": 0,
        "created_at": NOW,
        "updated_at": NOW,
    }
    values.update(overrides)
    connection.execute(
        text(
            "INSERT INTO paper_accounts ("
            "account_id, currency, cash_balance, total_reserved_cash, enabled, halted, "
            "kill_switch_state, execution_gate_state, gate_owner_execution_attempt_id, "
            "gate_owner_command_id, gate_diagnostic, account_version, accepted_sequence, "
            "ledger_sequence, created_at, updated_at) VALUES ("
            ":account_id, :currency, :cash_balance, :total_reserved_cash, :enabled, :halted, "
            ":kill_switch_state, :execution_gate_state, :gate_owner_execution_attempt_id, "
            ":gate_owner_command_id, CAST(:gate_diagnostic AS jsonb), :account_version, "
            ":accepted_sequence, :ledger_sequence, :created_at, :updated_at)"
        ),
        {**values, "gate_diagnostic": "{}"},
    )


def _seed_core(connection) -> None:
    """Insert one deterministic identity graph for constraint-only tests."""

    _insert_account(connection)
    connection.execute(
        text(
            "INSERT INTO instruments VALUES "
            "('inst-1', 'NYSE', 'QLAB', 'equity', 'USD', 'v1', :now)"
        ),
        {"now": NOW},
    )
    connection.execute(
        text(
            "INSERT INTO strategies VALUES "
            "('strategy-1', 'demo', 'v1', 'params', 'data-v1', :now)"
        ),
        {"now": NOW},
    )
    connection.execute(
        text(
            "INSERT INTO trading_sessions VALUES "
            "('session-1', 'NYSE', '2026-01-02', 'America/New_York', :opened, :closed, "
            "'closed', 'session-v1', :created)"
        ),
        {"opened": NOW, "closed": NOW.replace(hour=21), "created": NOW},
    )
    connection.execute(
        text(
            "INSERT INTO strategy_runs VALUES "
            "('run-1', 'acct-1', 'strategy-1', 'config', 'running', :now, NULL, :now)"
        ),
        {"now": NOW},
    )
    connection.execute(
        text(
            "INSERT INTO market_data_events VALUES "
            "('event-1', 'provider', 'source-event-1', 'inst-1', 'quote', :event_time, "
            ":received_at, :available_at, 1, 'payload-1', 'quote-1', 'unadjusted', '{}'::jsonb)"
        ),
        {"event_time": NOW, "received_at": NOW, "available_at": NOW},
    )
    connection.execute(
        text(
            "INSERT INTO paper_orders VALUES "
            "('order-1', 'acct-1', 'cmd-1', 'client-1', 'run-1', 'inst-1', 'buy', 'market', "
            "10, :created, :accepted, 1, 'pending', 1, :accepted)"
        ),
        {"created": NOW, "accepted": NOW},
    )
    connection.execute(
        text(
            "INSERT INTO paper_command_records VALUES "
            "('acct-1', 'cmd-1', 'digest-1', 'submit_order', 'order-1', NULL, 'accepted', "
            "'none', :created, NULL, 0)"
        ),
        {"created": NOW},
    )


def test_schema_parity_tables_columns_and_numeric_precision(p5_connection) -> None:
    """Compare the live table inventory and frozen financial NUMERIC shape."""

    _require_head(p5_connection)
    inspector = inspect(p5_connection)
    assert set(inspector.get_table_names(schema="public")) == MUST_TABLES | {"alembic_version"}
    for table_name in MUST_TABLES:
        actual_columns = {column["name"] for column in inspector.get_columns(table_name)}
        expected_columns = set(Base.metadata.tables[table_name].columns.keys())
        assert actual_columns == expected_columns
        for column in inspector.get_columns(table_name):
            if isinstance(column["type"], Numeric):
                assert column["type"].precision == 38
                assert column["type"].scale == 10


def test_schema_parity_constraints_and_defaults(p5_connection) -> None:
    """Compare live identity, nullability, FK, unique, check and index names."""

    _require_head(p5_connection)
    inspector = inspect(p5_connection)
    for table_name, expected_table in Base.metadata.tables.items():
        actual_columns = {
            column["name"]: column
            for column in inspector.get_columns(table_name, schema="public")
        }
        for expected_column in expected_table.columns:
            actual_column = actual_columns[expected_column.name]
            assert actual_column["nullable"] is expected_column.nullable
            assert str(actual_column["default"]) == str(expected_column.server_default)

        expected_primary_key = [column.name for column in expected_table.primary_key.columns]
        assert inspector.get_pk_constraint(table_name, schema="public")[
            "constrained_columns"
        ] == expected_primary_key

        expected_foreign_keys = {
            (
                constraint.name,
                tuple(element.parent.name for element in constraint.elements),
                tuple(element.target_fullname for element in constraint.elements),
            )
            for constraint in expected_table.foreign_key_constraints
        }
        actual_foreign_keys = {
            (
                foreign_key["name"],
                tuple(foreign_key["constrained_columns"]),
                tuple(
                    f"{foreign_key['referred_table']}.{column}"
                    for column in foreign_key["referred_columns"]
                ),
            )
            for foreign_key in inspector.get_foreign_keys(table_name, schema="public")
        }
        assert actual_foreign_keys == expected_foreign_keys

        expected_unique_names = {
            constraint.name
            for constraint in expected_table.constraints
            if constraint.__class__.__name__ == "UniqueConstraint" and constraint.name
        }
        actual_unique_names = {
            constraint["name"]
            for constraint in inspector.get_unique_constraints(table_name, schema="public")
            if constraint["name"]
        }
        assert actual_unique_names == expected_unique_names

        expected_check_names = {
            constraint.name
            for constraint in expected_table.constraints
            if constraint.__class__.__name__ == "CheckConstraint" and constraint.name
        }
        actual_check_names = {
            constraint["name"]
            for constraint in inspector.get_check_constraints(table_name, schema="public")
            if constraint["name"]
        }
        assert actual_check_names == expected_check_names

        expected_index_names = {index.name for index in expected_table.indexes if index.name}
        actual_index_names = {
            index["name"]
            for index in inspector.get_indexes(table_name, schema="public")
            if index["name"]
        }
        assert expected_index_names <= actual_index_names


def test_schema_parity_primary_keys_foreign_keys_and_indexes(p5_connection) -> None:
    """Verify key identity constraints and the complete explicit index inventory."""

    _require_head(p5_connection)
    inspector = inspect(p5_connection)
    assert inspector.get_pk_constraint("paper_positions")["constrained_columns"] == [
        "account_id",
        "instrument_id",
    ]
    foreign_keys = inspector.get_foreign_keys("paper_orders")
    assert {foreign_key["name"] for foreign_key in foreign_keys} >= {
        "fk_paper_orders_account",
        "fk_paper_orders_instrument",
        "fk_paper_orders_account_strategy_run",
    }
    actual_indexes = {
        index["name"]
        for table_name in MUST_TABLES
        for index in inspector.get_indexes(table_name)
        if index["name"]
    }
    expected_indexes = set(MIGRATION_INDEXES["0010"])
    assert expected_indexes <= actual_indexes
    partial_predicate = p5_connection.execute(
        text(
            "SELECT pg_get_expr(i.indpred, i.indrelid) "
            "FROM pg_index i JOIN pg_class c ON c.oid = i.indexrelid "
            "WHERE c.relname = 'uq_ledger_one_opening_cash_per_account'"
        )
    ).scalar_one()
    assert "entry_type" in partial_predicate
    assert "opening_cash" in partial_predicate


def test_account_and_numeric_constraints_return_postgresql_evidence(p5_connection) -> None:
    """Exercise account checks and the real NUMERIC(38,10) boundary."""

    _require_head(p5_connection)
    assert_integrity_failure(
        p5_connection,
        "INSERT INTO paper_accounts VALUES "
        "(:id, 'EUR', 1, 0, true, false, 'inactive', 'normal', NULL, NULL, '{}'::jsonb, "
        "0, 0, 0, :now, :now)",
        {"id": "bad-currency", "now": NOW},
        "ck_paper_accounts_usd",
    )
    assert_integrity_failure(
        p5_connection,
        "INSERT INTO paper_accounts VALUES "
        "(:id, 'USD', -1, 0, true, false, 'inactive', 'normal', NULL, NULL, '{}'::jsonb, "
        "0, 0, 0, :now, :now)",
        {"id": "bad-cash", "now": NOW},
        "ck_paper_accounts_cash_nonnegative",
    )
    with pytest.raises(SQLAlchemyError) as overflow:
        with p5_connection.begin_nested():
            _insert_account(p5_connection, "numeric-overflow", cash_balance=Decimal("1e29"))
    assert getattr(overflow.value.orig, "sqlstate", None) == "22003"


@pytest.mark.parametrize(
    "special_value", [Decimal("NaN"), Decimal("Infinity"), Decimal("-Infinity")]
)
def test_numeric_special_values_are_rejected(p5_connection, special_value: Decimal) -> None:
    """Database checks must not admit PostgreSQL NUMERIC special values."""

    _require_head(p5_connection)
    with pytest.raises(SQLAlchemyError):
        with p5_connection.begin_nested():
            _insert_account(p5_connection, "numeric-special", cash_balance=special_value)


def test_order_acceptance_pair_and_market_only_constraints(p5_connection) -> None:
    """Acceptance metadata and the market-only order boundary are database checks."""

    _require_head(p5_connection)
    _insert_account(p5_connection)
    p5_connection.execute(
        text(
            "INSERT INTO instruments VALUES "
            "('inst-1', 'NYSE', 'QLAB', 'equity', 'USD', 'v1', :now)"
        ),
        {"now": NOW},
    )
    p5_connection.execute(
        text(
            "INSERT INTO strategies VALUES "
            "('strategy-1', 'demo', 'v1', 'params', 'data-v1', :now)"
        ),
        {"now": NOW},
    )
    p5_connection.execute(
        text(
            "INSERT INTO strategy_runs VALUES "
            "('run-1', 'acct-1', 'strategy-1', 'config', 'running', :now, NULL, :now)"
        ),
        {"now": NOW},
    )
    assert_integrity_failure(
        p5_connection,
        "INSERT INTO paper_orders VALUES "
        "('order-bad', 'acct-1', 'cmd-bad', 'client-bad', 'run-1', 'inst-1', 'buy', "
        "'limit', 1, :created, NULL, NULL, 'created', 0, :created)",
        {"created": NOW},
        "ck_paper_orders_market_only",
    )
    assert_integrity_failure(
        p5_connection,
        "INSERT INTO paper_orders VALUES "
        "('order-accepted-without-metadata', 'acct-1', 'cmd-2', 'client-2', 'run-1', 'inst-1', "
        "'buy', 'market', 1, :created, NULL, NULL, 'accepted', 0, :created)",
        {"created": NOW},
        "ck_paper_orders_accepted_status_metadata",
    )


def test_nullable_composite_fk_and_cross_account_references(p5_connection) -> None:
    """Nullable child identities retain direct account scope and reject mismatches."""

    _require_head(p5_connection)
    _seed_core(p5_connection)
    _insert_account(p5_connection, "acct-2")
    p5_connection.execute(
        text(
            "INSERT INTO paper_command_records VALUES "
            "('acct-2', 'cmd-null-order', 'digest-null', 'cancel', NULL, NULL, 'rejected', "
            "'none', :created, NULL, 0)"
        ),
        {"created": NOW},
    )
    assert_integrity_failure(
        p5_connection,
        "INSERT INTO paper_orders VALUES "
        "('order-cross-account', 'acct-2', 'cmd-cross', 'client-cross', 'run-1', 'inst-1', "
        "'buy', 'market', 1, :created, NULL, NULL, 'created', 0, :created)",
        {"created": NOW},
        "fk_paper_orders_account_strategy_run",
        sqlstate="23503",
    )


def test_reservation_constraints_and_unknown_retention(p5_connection) -> None:
    """Reservation bounds reject invalid rows while UNKNOWN may retain resources."""

    _require_head(p5_connection)
    _seed_core(p5_connection)
    p5_connection.execute(
        text(
            "INSERT INTO paper_cash_reservations VALUES "
            "('cash-res-1', 'acct-1', 'order-1', 'run-1', 100, 100, "
            "'reconciliation_required', :now, NULL, 0)"
        ),
        {"now": NOW},
    )
    assert_integrity_failure(
        p5_connection,
        "INSERT INTO paper_position_reservations VALUES "
        "('pos-res-bad', 'acct-1', 'order-1', 'run-1', 'inst-1', 0, 0, "
        "'active', :now, NULL, 0)",
        {"now": NOW},
        "ck_position_reservations_original_positive",
    )
    assert_integrity_failure(
        p5_connection,
        "INSERT INTO paper_cash_reservations VALUES "
        "('cash-res-bad', 'acct-1', 'order-1', 'run-1', 100, 101, "
        "'active', :now, NULL, 0)",
        {"now": NOW},
        "ck_cash_reservations_remaining_bounds",
    )


def test_position_cost_basis_and_opening_cash_account_isolation(p5_connection) -> None:
    """Projection cost basis and account-scoped Opening Cash are constrained."""

    _require_head(p5_connection)
    _seed_core(p5_connection)
    _insert_account(p5_connection, "acct-2")
    p5_connection.execute(
        text(
            "INSERT INTO paper_positions VALUES "
            "('acct-1', 'inst-1', 10, 2, 1000, 1, :now)"
        ),
        {"now": NOW},
    )
    p5_connection.execute(
        text(
            "INSERT INTO paper_ledger_entries VALUES "
            "('opening-acct-1', 'acct-1', 'opening_cash', NULL, NULL, NULL, NULL, 0, 1000, "
            "0, 0, 0, NULL, 'decimal-v1', :now, :now, 0, 1, 'opening-acct-1')"
        ),
        {"now": NOW},
    )
    p5_connection.execute(
        text(
            "INSERT INTO paper_ledger_entries VALUES "
            "('opening-acct-2', 'acct-2', 'opening_cash', NULL, NULL, NULL, NULL, 0, 1000, "
            "0, 0, 0, NULL, 'decimal-v1', :now, :now, 0, 1, 'opening-acct-2')"
        ),
        {"now": NOW},
    )
    assert_integrity_failure(
        p5_connection,
        "INSERT INTO paper_positions VALUES "
        "('acct-1', 'inst-1', 0, 0, 1, 1, :now)",
        {"now": NOW},
        "ck_positions_zero_quantity_zero_basis",
    )


def _insert_fill(connection, fill_id: str = "fill-1", **overrides: object) -> None:
    """Insert a valid Fill row for database-only constraint tests."""

    values: dict[str, object] = {
        "fill_id": fill_id,
        "account_id": "acct-1",
        "order_id": "order-1",
        "strategy_run_id": "run-1",
        "instrument_id": "inst-1",
        "market_event_id": "event-1",
        "quote_source": "provider",
        "quote_payload_identity": "payload-1",
        "quote_id": "quote-1",
        "quote_event_time": NOW,
        "quote_available_at": NOW,
        "reference_price": Decimal("100.0000000000"),
        "execution_price": Decimal("100.1000000000"),
        "quantity": Decimal("10.0000000000"),
        "side": "buy",
        "commission": Decimal("0.0000000000"),
        "commission_currency": "USD",
        "slippage_model_identity": '{"id":"bps-10"}',
        "commission_model_identity": '{"id":"zero"}',
        "execution_policy_version": "p5-v1",
        "accounting_precision_policy_version": "decimal-v1",
        "accepted_at": NOW,
        "executed_at": NOW,
        "candidate_digest": "candidate-1",
    }
    values.update(overrides)
    connection.execute(
        text(
            "INSERT INTO paper_fills (fill_id, account_id, order_id, strategy_run_id, "
            "instrument_id, market_event_id, quote_source, quote_payload_identity, quote_id, "
            "quote_event_time, quote_available_at, reference_price, execution_price, quantity, "
            "side, commission, commission_currency, slippage_model_identity, "
            "commission_model_identity, execution_policy_version, "
            "accounting_precision_policy_version, accepted_at, executed_at, candidate_digest) "
            "VALUES (:fill_id, :account_id, :order_id, :strategy_run_id, :instrument_id, "
            ":market_event_id, :quote_source, :quote_payload_identity, :quote_id, "
            ":quote_event_time, :quote_available_at, :reference_price, :execution_price, "
            ":quantity, :side, :commission, :commission_currency, "
            "CAST(:slippage_model_identity AS jsonb), "
            "CAST(:commission_model_identity AS jsonb), :execution_policy_version, "
            ":accounting_precision_policy_version, :accepted_at, :executed_at, :candidate_digest)"
        ),
        values,
    )


def test_fill_and_ledger_identity_constraints(p5_connection) -> None:
    """Fill uniqueness, causal timestamps and Ledger identity are enforced."""

    _require_head(p5_connection)
    _seed_core(p5_connection)
    _insert_fill(p5_connection)
    assert_integrity_failure(
        p5_connection,
        "INSERT INTO paper_fills SELECT 'fill-2', account_id, order_id, strategy_run_id, "
        "instrument_id, market_event_id, quote_source, quote_payload_identity, quote_id, "
        "quote_event_time, quote_available_at, reference_price, execution_price, quantity, "
        "side, commission, commission_currency, slippage_model_identity, "
        "commission_model_identity, execution_policy_version, "
        "accounting_precision_policy_version, accepted_at, executed_at, candidate_digest "
        "FROM paper_fills WHERE fill_id = 'fill-1'",
        {},
        "uq_paper_fills_order_success",
        sqlstate="23505",
    )
    p5_connection.execute(
        text(
            "INSERT INTO paper_ledger_entries VALUES "
            "('ledger-opening-1', 'acct-1', 'opening_cash', NULL, NULL, NULL, NULL, 0, 1000, "
            "0, 0, 0, NULL, 'decimal-v1', :now, :now, 0, 1, 'opening-1')"
        ),
        {"now": NOW},
    )
    p5_connection.execute(
        text(
            "INSERT INTO paper_ledger_entries VALUES "
            "('ledger-buy-1', 'acct-1', 'buy', 'fill-1', 'order-1', 'run-1', 'inst-1', "
            "10, -1001, 0, 0, 1001, NULL, 'decimal-v1', :now, :now, 1, 2, 'buy-1')"
        ),
        {"now": NOW},
    )
    assert_integrity_failure(
        p5_connection,
        "INSERT INTO paper_ledger_entries VALUES "
        "('ledger-buy-2', 'acct-1', 'buy', 'fill-1', 'order-1', 'run-1', 'inst-1', "
        "10, -1001, 0, 0, 1001, NULL, 'decimal-v1', :now, :now, 1, 3, 'buy-2')",
        {"now": NOW},
        "uq_ledger_one_effect_per_fill",
        sqlstate="23505",
    )
    assert_integrity_failure(
        p5_connection,
        "INSERT INTO paper_ledger_entries VALUES "
        "('ledger-opening-2', 'acct-1', 'opening_cash', NULL, NULL, NULL, NULL, 0, 1000, "
        "0, 0, 0, NULL, 'decimal-v1', :now, :now, 0, 2, 'opening-2')",
        {"now": NOW},
        "uq_ledger_one_opening_cash_per_account",
        sqlstate="23505",
    )


def test_risk_decision_and_attempt_evidence_constraints(p5_connection) -> None:
    """Rejected risk rows and pre-submit attempt evidence fail closed correctly."""

    _require_head(p5_connection)
    _seed_core(p5_connection)
    p5_connection.execute(
        text(
            "INSERT INTO risk_decisions VALUES "
            "('decision-rejected', 'acct-1', 'cmd-1', '{}'::jsonb, NULL, NULL, 0, NULL, "
            "'rule-1', 'rejected', 'blocked', NULL, NULL, NULL, NULL, NULL, NULL, NULL, "
            "'digest-r', 'risk-v1', :now, :now, :now)"
        ),
        {"now": NOW},
    )
    assert_integrity_failure(
        p5_connection,
        "INSERT INTO risk_decisions VALUES "
        "('decision-approved', 'acct-1', 'cmd-1', '{}'::jsonb, 'order-1', 'run-1', 0, NULL, "
        "'rule-1', 'approved', 'allowed', NULL, NULL, NULL, NULL, NULL, NULL, NULL, "
        "'digest-a', 'risk-v1', :now, :now, :now)",
        {"now": NOW},
        "ck_risk_decisions_approved_input_complete",
    )
    p5_connection.execute(
        text(
            "INSERT INTO paper_command_records VALUES "
            "('acct-1', 'cmd-attempt', 'digest-attempt', 'submit_order', 'order-1', "
            "'attempt-1', 'accepted', 'none', :created, NULL, 0)"
        ),
        {"created": NOW},
    )
    assert_integrity_failure(
        p5_connection,
        "INSERT INTO paper_command_attempt_events VALUES "
        "('attempt-event-1', 'attempt-1', 0, 'acct-1', 'cmd-attempt', 'order-1', NULL, NULL, "
        "NULL, '{}'::jsonb, NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, 'submitted', "
        "NULL, NULL, NULL, :now, :now, '{}'::jsonb)",
        {"now": NOW},
        "ck_attempt_events_candidate_before_submit",
    )
    for payload_expression in ("NULL", "'null'::jsonb", "'{}'::jsonb"):
        assert_integrity_failure(
            p5_connection,
            "INSERT INTO paper_command_attempt_events VALUES "
            "('attempt-json', 'attempt-1', 0, 'acct-1', 'cmd-attempt', 'order-1', "
            "'candidate-1', NULL, 'digest-1', "
            f"{payload_expression}, 'payload-v1', 'policy-v1', "
            "'{\"id\":\"slippage\"}'::jsonb, '{\"id\":\"commission\"}'::jsonb, "
            "'decimal-v1', 'event-1', 'session-1', :now, NULL, 'submitted', NULL, NULL, "
            "NULL, :now, :now, '{}'::jsonb)",
            {"now": NOW},
            "ck_attempt_events_candidate_before_submit",
        )


def test_runtime_checkpoint_history_and_watermark_constraints(p5_connection) -> None:
    """Checkpoint history uses history_sequence and rejects reversed watermarks."""

    _require_head(p5_connection)
    _seed_core(p5_connection)
    values = {
        "id": "checkpoint-1",
        "history": 1,
        "now": NOW,
        "available": NOW,
        "processing": NOW,
    }
    p5_connection.execute(
        text(
            "INSERT INTO strategy_runtime_checkpoints VALUES "
            "(:id, 'acct-1', 'run-1', 'strategy-v1', 'contract-v1', :history, 'event-1', "
            "'provider', 'inst-1', 'event-1', 1, :available, :processing, 'session-1', "
            "'context-1', 0, :now)"
        ),
        values,
    )
    p5_connection.execute(
        text(
            "INSERT INTO strategy_runtime_checkpoints VALUES "
            "('checkpoint-2', 'acct-1', 'run-1', 'strategy-v1', 'contract-v1', 2, 'event-1', "
            "'provider', 'inst-1', 'event-1', 2, :available, :processing, 'session-1', "
            "'context-2', 0, :now)"
        ),
        {"available": NOW, "processing": NOW, "now": NOW},
    )
    assert_integrity_failure(
        p5_connection,
        "INSERT INTO strategy_runtime_checkpoints VALUES "
        "('checkpoint-2', 'acct-1', 'run-1', 'strategy-v1', 'contract-v1', 1, 'event-1', "
        "'provider', 'inst-1', 'event-1', 1, :available, :processing, 'session-1', "
        "'context-2', 0, :now)",
        {"available": NOW, "processing": NOW, "now": NOW},
        "uq_runtime_checkpoints_run_history",
        sqlstate="23505",
    )
    assert_integrity_failure(
        p5_connection,
        "INSERT INTO strategy_runtime_checkpoints VALUES "
        "('checkpoint-3', 'acct-1', 'run-1', 'strategy-v1', 'contract-v1', 2, 'event-1', "
        "'provider', 'inst-1', 'event-1', 1, :available, :processing, 'session-1', "
        "'context-3', 0, :now)",
        {"available": NOW.replace(minute=31), "processing": NOW, "now": NOW},
        "ck_runtime_checkpoint_watermark_order",
    )


def test_transaction_rollback_and_savepoint_isolate_constraint_failure(p5_connection) -> None:
    """A failed DML statement does not retain prior work or poison a savepoint."""

    _require_head(p5_connection)
    _insert_account(p5_connection, "rollback-account")
    assert p5_connection.execute(
        text("SELECT count(*) FROM paper_accounts WHERE account_id = 'rollback-account'")
    ).scalar_one() == 1
    assert_integrity_failure(
        p5_connection,
        "INSERT INTO paper_accounts VALUES "
        "('rollback-account', 'USD', 1, 0, true, false, 'inactive', 'normal', NULL, NULL, "
        "'{}'::jsonb, 0, 0, 0, :now, :now)",
        {"now": NOW},
        "paper_accounts_pkey",
        sqlstate="23505",
    )
    p5_connection.rollback()
    assert p5_connection.execute(
        text("SELECT count(*) FROM paper_accounts WHERE account_id = 'rollback-account'")
    ).scalar_one() == 0


def test_ddl_savepoint_rollback_leaves_no_probe_table(p5_connection) -> None:
    """Controlled PostgreSQL DDL rollback leaves no temporary schema object."""

    _require_head(p5_connection)
    with pytest.raises(RuntimeError, match="controlled DDL failure"):
        with p5_connection.begin_nested():
            p5_connection.execute(
                text("CREATE TABLE p5_ddl_rollback_probe (probe_id integer NOT NULL)")
            )
            raise RuntimeError("controlled DDL failure")
    assert p5_connection.execute(
        text("SELECT to_regclass('public.p5_ddl_rollback_probe')")
    ).scalar_one() is None
