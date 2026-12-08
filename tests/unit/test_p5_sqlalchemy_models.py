"""Static, side-effect-free validation of the P5 SQLAlchemy metadata."""

from __future__ import annotations

from pathlib import Path

from sqlalchemy import DateTime, Float, Numeric, UniqueConstraint
from sqlalchemy.dialects.postgresql import dialect
from sqlalchemy.schema import CreateTable

from backend.app.db.base import Base
from backend.app.db.models import PaperCommandAttemptEvent
from backend.app.db.models.common import bps_numeric

EXPECTED_TABLES = {
    "instruments",
    "strategies",
    "strategy_runs",
    "trading_sessions",
    "market_data_events",
    "paper_accounts",
    "paper_orders",
    "paper_order_status_history",
    "paper_command_records",
    "paper_cash_reservations",
    "paper_position_reservations",
    "paper_fills",
    "paper_command_attempt_events",
    "paper_ledger_entries",
    "paper_account_snapshots",
    "paper_positions",
    "paper_strategy_positions",
    "risk_decisions",
    "risk_events",
    "system_events",
    "recovery_checkpoints",
    "strategy_runtime_checkpoints",
}


def _unique_column_sets(table: object) -> set[frozenset[str]]:
    """Return primary-key and unique-key column sets for a SQLAlchemy table."""

    typed_table = table  # type: ignore[assignment]
    result = {frozenset(column.name for column in typed_table.primary_key.columns)}
    result.update(
        frozenset(column.name for column in constraint.columns)
        for constraint in typed_table.constraints
        if isinstance(constraint, UniqueConstraint)
    )
    return result


def test_all_must_tables_are_registered_and_deferred_table_is_absent() -> None:
    """All approved MUST entities load on the one Base; deferred tables do not."""

    assert set(Base.metadata.tables) == EXPECTED_TABLES
    assert "market_data_subscriptions" not in Base.metadata.tables


def test_metadata_uses_one_declarative_base_and_attempt_identity_is_append_only() -> None:
    """Attempt identity is stable while event sequence permits multiple rows."""

    assert PaperCommandAttemptEvent.metadata is Base.metadata
    attempt_table = Base.metadata.tables["paper_command_attempt_events"]
    assert not attempt_table.c.execution_attempt_id.unique
    assert {
        "execution_attempt_id",
        "attempt_event_sequence",
    } in {
        frozenset(column.name for column in constraint.columns)
        for constraint in attempt_table.constraints
        if isinstance(constraint, UniqueConstraint)
    }


def test_all_postgresql_table_ddl_compiles_without_connecting() -> None:
    """Static PostgreSQL DDL compilation does not create tables or connect."""

    pg_dialect = dialect()
    for table in Base.metadata.sorted_tables:
        sql = str(CreateTable(table).compile(dialect=pg_dialect))
        assert f"CREATE TABLE {table.name}" in sql


def test_all_foreign_keys_target_existing_unique_keys() -> None:
    """Every FK target exists and composite targets have a parent unique key."""

    for table in Base.metadata.tables.values():
        for constraint in table.foreign_key_constraints:
            target_table = next(iter(constraint.elements)).column.table
            assert target_table in Base.metadata.tables.values()
            target_columns = frozenset(element.column.name for element in constraint.elements)
            assert target_columns in _unique_column_sets(target_table)


def test_dependency_graph_is_resolvable() -> None:
    """SQLAlchemy can produce a dependency order without FK cycles."""

    assert len(Base.metadata.sorted_tables) == len(EXPECTED_TABLES)


def test_financial_numeric_and_timestamp_mappings_are_explicit() -> None:
    """Financial values use approved NUMERIC and all timestamps are TIMESTAMPTZ."""

    assert bps_numeric().precision == 12
    assert bps_numeric().scale == 6
    financial_names = {
        "cash_balance",
        "total_reserved_cash",
        "quantity",
        "reserved_quantity",
        "cost_basis",
        "cash_delta",
        "fee_delta",
        "realized_pnl_delta",
        "cost_basis_delta",
        "quantity_delta",
        "sold_cost_basis",
        "reference_price",
        "execution_price",
        "commission",
        "original_amount",
        "remaining_amount",
        "original_quantity",
        "remaining_quantity",
    }
    for table in Base.metadata.tables.values():
        for column in table.columns:
            if isinstance(column.type, Numeric):
                assert column.type.precision == 38
                assert column.type.scale == 10
                assert column.type.asdecimal is True
                assert column.name in financial_names
            assert not isinstance(column.type, Float)
            if isinstance(column.type, DateTime):
                assert column.type.timezone is True


def test_identity_constraints_and_opening_fact_nullability() -> None:
    """Account-scoped identities and nullable opening references are explicit."""

    order = Base.metadata.tables["paper_orders"]
    order_unique_sets = {
        tuple(column.name for column in constraint.columns)
        for constraint in order.constraints
        if isinstance(constraint, UniqueConstraint)
    }
    assert ("account_id", "command_id") in order_unique_sets
    assert ("account_id", "client_order_id") in order_unique_sets
    assert ("account_id", "accepted_sequence") in order_unique_sets

    ledger = Base.metadata.tables["paper_ledger_entries"]
    assert ledger.c.fill_id.nullable is True
    assert ledger.c.order_id.nullable is True
    assert any(
        tuple(column.name for column in constraint.columns) == ("fill_id",)
        for constraint in ledger.constraints
        if isinstance(constraint, UniqueConstraint)
    )

    command = Base.metadata.tables["paper_command_records"]
    assert command.c.order_id.nullable is True


def test_row_constraints_cover_account_gate_and_reservation_invariants() -> None:
    """Gate, non-negative balance and reservation bounds are database-visible."""

    account_checks = {
        constraint.name for constraint in Base.metadata.tables["paper_accounts"].constraints
    }
    assert "ck_paper_accounts_execution_gate_state" in account_checks
    assert "ck_paper_accounts_kill_switch_state" in account_checks
    assert "ck_paper_accounts_cash_nonnegative" in account_checks

    reservation_checks = {
        constraint.name
        for constraint in Base.metadata.tables["paper_position_reservations"].constraints
    }
    assert "ck_position_reservations_remaining_bounds" in reservation_checks


def test_rejected_command_audit_does_not_require_an_accepted_order() -> None:
    """Command and risk audit rows can exist before an order is accepted."""

    assert Base.metadata.tables["paper_command_records"].c.order_id.nullable is True
    assert Base.metadata.tables["risk_decisions"].c.order_id.nullable is True
    assert Base.metadata.tables["paper_command_attempt_events"].c.order_id.nullable is True


def test_quant_core_has_no_sqlalchemy_dependency() -> None:
    """The domain layer remains independent from backend ORM mappings."""

    for path in Path("quant_core").rglob("*.py"):
        source = path.read_text(encoding="utf-8").lower()
        assert "import sqlalchemy" not in source
        assert "from sqlalchemy" not in source
