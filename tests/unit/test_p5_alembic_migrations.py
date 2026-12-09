"""Offline-only validation of the explicit P5 Alembic revision chain."""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory

import backend.app.db.models  # noqa: F401  # register metadata for parity checks
from backend.app.db.base import Base
from backend.app.db.models.migration_plan import (
    MIGRATION_FINITE_NUMERIC_CHECKS,
    MIGRATION_INDEXES,
    MIGRATION_TABLES,
)

ROOT = Path(__file__).parents[2]
BASELINE_REVISION = "0001_baseline"
MUST_TABLES = {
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

EXPECTED_COLUMNS: dict[str, tuple[str, ...]] = {
    "instruments": (
        "instrument_id",
        "exchange",
        "symbol",
        "asset_class",
        "currency",
        "identity_version",
        "created_at",
    ),
    "strategies": (
        "strategy_id",
        "strategy_name",
        "strategy_version",
        "parameter_fingerprint",
        "data_version",
        "created_at",
    ),
    "strategy_runs": (
        "strategy_run_id",
        "account_id",
        "strategy_id",
        "config_fingerprint",
        "status",
        "started_at",
        "ended_at",
        "created_at",
    ),
    "trading_sessions": (
        "session_id",
        "exchange",
        "trading_day",
        "timezone",
        "opened_at",
        "closed_at",
        "session_state",
        "policy_version",
        "created_at",
    ),
    "market_data_events": (
        "market_event_id",
        "source",
        "source_event_id",
        "instrument_id",
        "event_type",
        "event_time",
        "received_at",
        "available_at",
        "source_sequence",
        "payload_identity",
        "quote_id",
        "price_type",
        "payload",
    ),
    "paper_accounts": (
        "account_id",
        "currency",
        "cash_balance",
        "total_reserved_cash",
        "enabled",
        "halted",
        "kill_switch_state",
        "execution_gate_state",
        "gate_owner_execution_attempt_id",
        "gate_owner_command_id",
        "gate_diagnostic",
        "account_version",
        "accepted_sequence",
        "ledger_sequence",
        "created_at",
        "updated_at",
    ),
    "paper_orders": (
        "order_id",
        "account_id",
        "command_id",
        "client_order_id",
        "strategy_run_id",
        "instrument_id",
        "side",
        "order_type",
        "quantity",
        "created_at",
        "accepted_at",
        "accepted_sequence",
        "status",
        "status_version",
        "updated_at",
    ),
    "paper_order_status_history": (
        "status_event_id",
        "account_id",
        "order_id",
        "command_id",
        "previous_status",
        "new_status",
        "event_time",
        "recorded_at",
        "reason_code",
        "diagnostic",
    ),
    "paper_command_records": (
        "account_id",
        "command_id",
        "content_digest",
        "command_type",
        "order_id",
        "execution_attempt_id",
        "first_result",
        "reconciliation_state",
        "created_at",
        "completed_at",
        "record_version",
    ),
    "paper_cash_reservations": (
        "reservation_id",
        "account_id",
        "order_id",
        "strategy_run_id",
        "original_amount",
        "remaining_amount",
        "status",
        "created_at",
        "terminal_at",
        "version",
    ),
    "paper_position_reservations": (
        "reservation_id",
        "account_id",
        "order_id",
        "strategy_run_id",
        "instrument_id",
        "original_quantity",
        "remaining_quantity",
        "status",
        "created_at",
        "terminal_at",
        "version",
    ),
    "paper_fills": (
        "fill_id",
        "account_id",
        "order_id",
        "strategy_run_id",
        "instrument_id",
        "market_event_id",
        "quote_source",
        "quote_payload_identity",
        "quote_id",
        "quote_event_time",
        "quote_available_at",
        "reference_price",
        "execution_price",
        "quantity",
        "side",
        "commission",
        "commission_currency",
        "slippage_model_identity",
        "commission_model_identity",
        "execution_policy_version",
        "accounting_precision_policy_version",
        "accepted_at",
        "executed_at",
        "candidate_digest",
    ),
    "paper_command_attempt_events": (
        "attempt_event_id",
        "execution_attempt_id",
        "attempt_event_sequence",
        "account_id",
        "command_id",
        "order_id",
        "candidate_fill_id",
        "fill_id",
        "candidate_digest",
        "candidate_payload",
        "candidate_payload_schema_version",
        "execution_policy_version",
        "slippage_model_identity",
        "commission_model_identity",
        "accounting_precision_policy_version",
        "market_event_id",
        "session_id",
        "accepted_at",
        "executed_at",
        "attempt_phase",
        "commit_evidence",
        "account_version",
        "ledger_entry_id",
        "event_time",
        "recorded_at",
        "diagnostic",
    ),
    "paper_ledger_entries": (
        "ledger_entry_id",
        "account_id",
        "entry_type",
        "fill_id",
        "order_id",
        "strategy_run_id",
        "instrument_id",
        "quantity_delta",
        "cash_delta",
        "fee_delta",
        "realized_pnl_delta",
        "cost_basis_delta",
        "sold_cost_basis",
        "accounting_precision_policy_version",
        "event_time",
        "recorded_at",
        "account_version",
        "ledger_sequence",
        "idempotency_key",
    ),
    "paper_account_snapshots": (
        "snapshot_id",
        "account_id",
        "account_version",
        "ledger_sequence",
        "cash_balance",
        "total_reserved_cash",
        "position_digest",
        "strategy_attribution_digest",
        "snapshot_hash",
        "created_at",
    ),
    "paper_positions": (
        "account_id",
        "instrument_id",
        "quantity",
        "reserved_quantity",
        "cost_basis",
        "account_version",
        "updated_at",
    ),
    "paper_strategy_positions": (
        "account_id",
        "strategy_run_id",
        "instrument_id",
        "quantity",
        "reserved_quantity",
        "cost_basis",
        "account_version",
        "updated_at",
    ),
    "risk_decisions": (
        "decision_id",
        "account_id",
        "command_id",
        "requested_order_identity",
        "order_id",
        "strategy_run_id",
        "account_version",
        "session_id",
        "rule_id",
        "status",
        "reason_code",
        "input_snapshot_id",
        "input_snapshot",
        "input_event_id",
        "quantity",
        "execution_price",
        "notional",
        "quote_id",
        "decision_digest",
        "risk_policy_version",
        "processing_time",
        "event_time",
        "recorded_at",
    ),
    "risk_events": (
        "risk_event_id",
        "account_id",
        "order_id",
        "strategy_run_id",
        "event_type",
        "result",
        "event_time",
        "source",
        "diagnostic",
    ),
    "system_events": (
        "system_event_id",
        "source",
        "event_type",
        "account_id",
        "order_id",
        "instrument_id",
        "strategy_run_id",
        "event_time",
        "source_sequence",
        "payload_identity",
        "payload",
        "diagnostic",
    ),
    "recovery_checkpoints": (
        "recovery_checkpoint_id",
        "account_id",
        "strategy_run_id",
        "phase",
        "status",
        "account_version",
        "ledger_sequence",
        "verified",
        "verification_digest",
        "event_time",
        "recorded_at",
        "diagnostic",
    ),
    "strategy_runtime_checkpoints": (
        "checkpoint_id",
        "account_id",
        "strategy_run_id",
        "strategy_version",
        "checkpoint_version",
        "history_sequence",
        "last_event_id",
        "last_event_source",
        "last_event_instrument_id",
        "last_market_event_id",
        "source_sequence",
        "available_watermark",
        "processing_watermark",
        "session_id",
        "context_hash",
        "account_version",
        "recorded_at",
    ),
}


def _script() -> ScriptDirectory:
    """Load the configured revision directory without opening a database."""

    return ScriptDirectory.from_config(Config(str(ROOT / "alembic.ini")))


def _offline(*arguments: str) -> str:
    """Run Alembic in SQL output mode only and return generated SQL."""

    result = subprocess.run(
        [sys.executable, "-m", "alembic", *arguments, "--sql"],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout


def _table_sql(sql: str, table_name: str) -> str:
    """Extract one CREATE TABLE statement from offline SQL."""

    match = re.search(
        rf"CREATE TABLE {re.escape(table_name)} \((.*?)\);",
        sql,
        flags=re.IGNORECASE | re.DOTALL,
    )
    assert match is not None, table_name
    return match.group(1)


def test_revision_chain_is_single_head_and_baseline_is_preserved() -> None:
    """All revisions load into one linear chain rooted at the empty baseline."""

    script = _script()
    assert script.get_heads() == ["0011_numeric_finite_checks"]
    revisions = {item.revision: item for item in script.walk_revisions()}
    assert revisions[BASELINE_REVISION].down_revision is None
    assert len(revisions) == 11
    current = "0011_numeric_finite_checks"
    visited: set[str] = set()
    while current is not None:
        assert current not in visited
        visited.add(current)
        parent = revisions[current].down_revision
        assert parent is None or parent in revisions
        current = parent
    assert visited == set(revisions)
    baseline_source = (ROOT / "migrations/versions/0001_baseline.py").read_text(encoding="utf-8")
    assert 'revision: str = "0001_baseline"' in baseline_source
    assert "CREATE TABLE" not in baseline_source


def test_migration_ownership_matrix_covers_all_must_tables() -> None:
    """Every required table is owned once and the deferred catalog is absent."""

    owned = [table for tables in MIGRATION_TABLES.values() for table in tables]
    assert set(owned) == MUST_TABLES
    assert len(owned) == len(set(owned)) == 22
    assert "market_data_subscriptions" not in owned
    assert len(MIGRATION_INDEXES["0010"]) == len(set(MIGRATION_INDEXES["0010"]))


def test_offline_upgrade_contains_all_tables_constraints_and_indexes() -> None:
    """Offline upgrade emits the full business schema and no destructive DDL."""

    sql = _offline("upgrade", "head")
    upper = sql.upper()
    assert "CREATE TABLE market_data_subscriptions" not in upper
    for table_name, columns in EXPECTED_COLUMNS.items():
        table = _table_sql(sql, table_name)
        for column in columns:
            assert re.search(rf"\b{re.escape(column)}\b", table)
    assert upper.count("CREATE TABLE ALEMBIC_VERSION") == 1
    assert sum(f"CREATE TABLE {table.upper()}" in upper for table in MUST_TABLES) == 22
    assert "NUMERIC(38, 10)" in upper
    assert "TIMESTAMP WITH TIME ZONE" in upper
    assert "JSONB" in upper
    assert re.search(r"FOREIGN KEY\s*\(account_id, order_id\)", upper, re.IGNORECASE)
    assert re.search(r"UNIQUE\s*\(fill_id\)", upper, re.IGNORECASE)
    assert re.search(r"UNIQUE\s*\(order_id\)", upper, re.IGNORECASE)
    assert "CREATE UNIQUE INDEX UQ_LEDGER_ONE_OPENING_CASH_PER_ACCOUNT" in upper
    assert "WHERE entry_type = 'opening_cash'" in sql
    assert "DROP TABLE" not in upper
    assert "DROP SCHEMA" not in upper
    assert "TRUNCATE" not in upper
    assert "ALTER ROLE" not in upper
    for index_name in MIGRATION_INDEXES["0010"]:
        assert index_name in sql


def test_offline_upgrade_respects_parent_table_order() -> None:
    """Create-table order follows the frozen dependency graph."""

    sql = _offline("upgrade", "head")
    positions = {table: sql.index(f"CREATE TABLE {table}") for table in MUST_TABLES}
    for parent, child in (
        ("instruments", "market_data_events"),
        ("paper_accounts", "paper_orders"),
        ("strategy_runs", "paper_orders"),
        ("paper_orders", "paper_fills"),
        ("paper_fills", "paper_ledger_entries"),
        ("paper_ledger_entries", "paper_command_attempt_events"),
        ("paper_command_records", "risk_decisions"),
    ):
        assert positions[parent] < positions[child]


def test_offline_downgrade_is_reverse_order_and_safe() -> None:
    """Downgrade SQL removes only this chain and never uses cascading deletion."""

    sql = _offline("downgrade", "head:0001_baseline")
    upper = sql.upper()
    assert "DROP CASCADE" not in upper
    for forbidden in ("DROP DATABASE", "DROP SCHEMA", "DROP ROLE", "ALTER ROLE", "TRUNCATE"):
        assert forbidden not in upper
    positions = {table: sql.rfind(f"DROP TABLE {table}") for table in MUST_TABLES}
    assert all(position >= 0 for position in positions.values())
    assert positions["paper_command_attempt_events"] < positions["paper_ledger_entries"]
    assert positions["paper_ledger_entries"] < positions["paper_fills"]
    assert positions["paper_fills"] < positions["paper_orders"]
    assert positions["paper_orders"] < positions["paper_accounts"]


def test_offline_schema_parity_covers_nullable_and_identity_contracts() -> None:
    """Independent expected properties match emitted table DDL."""

    sql = _offline("upgrade", "head")
    account = _table_sql(sql, "paper_accounts")
    assert re.search(r"cash_balance NUMERIC\(38, 10\) NOT NULL", account)
    assert re.search(
        r"gate_owner_command_id TEXT$|gate_owner_command_id TEXT,", account, re.MULTILINE
    )
    risk = _table_sql(sql, "risk_decisions")
    assert re.search(r"session_id TEXT,", risk)
    runtime = _table_sql(sql, "strategy_runtime_checkpoints")
    assert "history_sequence BIGINT NOT NULL" in runtime
    assert "UNIQUE (strategy_run_id, history_sequence)" in runtime
    assert "UNIQUE (strategy_run_id, checkpoint_version)" not in runtime
    attempt = _table_sql(sql, "paper_command_attempt_events")
    assert "candidate_payload JSONB" in attempt
    assert "candidate_payload_schema_version TEXT" in attempt
    assert "UNIQUE (execution_attempt_id, attempt_event_sequence)" in attempt


def test_migration_and_orm_metadata_have_matching_columns_constraints_and_indexes() -> None:
    """The explicit history covers the independently reviewed ORM contract."""

    sql = _offline("upgrade", "head")
    orm_indexes = {
        index.name
        for table in Base.metadata.tables.values()
        for index in table.indexes
        if index.name is not None
    }
    assert orm_indexes == set(MIGRATION_INDEXES["0010"])
    for table_name, expected_columns in EXPECTED_COLUMNS.items():
        orm_table = Base.metadata.tables[table_name]
        assert set(expected_columns) == {column.name for column in orm_table.columns}
        table = _table_sql(sql, table_name)
        for constraint in orm_table.constraints:
            if constraint.name:
                target = sql if constraint.name.endswith("_finite") else table
                assert f"CONSTRAINT {constraint.name}" in target
        for index in orm_table.indexes:
            assert index.name in sql


def test_migration_nullable_contract_matches_reviewed_fields() -> None:
    """Critical nullable fields preserve rejection and historical evidence semantics."""

    sql = _offline("upgrade", "head")
    expected_nonnull = {
        "paper_accounts": ("cash_balance", "total_reserved_cash", "gate_diagnostic"),
        "risk_decisions": ("account_id", "command_id", "requested_order_identity"),
        "strategy_runtime_checkpoints": (
            "checkpoint_id",
            "history_sequence",
            "last_event_id",
        ),
    }
    for table_name, columns in expected_nonnull.items():
        table = _table_sql(sql, table_name)
        for column in columns:
            assert re.search(rf"^\s*{column}\s+.*NOT NULL", table, re.MULTILINE)
    risk = _table_sql(sql, "risk_decisions")
    assert re.search(r"^\s*session_id\s+", risk, re.MULTILINE)
    assert "session_id TEXT NOT NULL" not in risk
    attempt = _table_sql(sql, "paper_command_attempt_events")
    assert re.search(r"^\s*candidate_payload\s+", attempt, re.MULTILINE)
    assert re.search(r"^\s*executed_at\s+", attempt, re.MULTILINE)


def test_revision_identifiers_fit_alembic_version_column() -> None:
    """Every persisted revision ID fits the stock VARCHAR(32) version column."""

    revisions = {item.revision: item for item in _script().walk_revisions()}
    assert revisions["0006_p5_commands"].revision == "0006_p5_commands"
    assert revisions["0007_fills_risk_events"].down_revision == "0006_p5_commands"
    assert all(len(revision) <= 32 for revision in revisions)


def test_migration_source_does_not_import_current_orm_or_create_metadata() -> None:
    """Historical migrations are explicit and independent of mutable metadata."""

    for path in (ROOT / "migrations/versions").glob("*.py"):
        source = path.read_text(encoding="utf-8")
        assert "Base.metadata" not in source
        assert "create_all" not in source
        assert "drop_all" not in source


def test_finite_numeric_registry_is_fixed_and_emitted_by_0011() -> None:
    """The corrective revision owns exactly the reviewed 28 numeric fields."""

    assert len(MIGRATION_FINITE_NUMERIC_CHECKS) == 28
    assert len({item[2] for item in MIGRATION_FINITE_NUMERIC_CHECKS}) == 28
    sql = _offline("upgrade", "0010_operational_indexes:0011_numeric_finite_checks")
    for _table, column, constraint_name, nullable in MIGRATION_FINITE_NUMERIC_CHECKS:
        assert f"CONSTRAINT {constraint_name}" in sql
        if nullable:
            assert f"{column} IS NULL OR" in sql
        else:
            assert f"{column} NOT IN" in sql


def test_orm_has_exactly_the_fixed_finite_numeric_registry() -> None:
    """ORM metadata mirrors every corrective check without adding extras."""

    actual = {
        (table.name, constraint.name)
        for table in Base.metadata.tables.values()
        for constraint in table.constraints
        if constraint.name and constraint.name.endswith("_finite")
    }
    expected = {
        (table, name) for table, _column, name, _nullable in MIGRATION_FINITE_NUMERIC_CHECKS
    }
    assert actual == expected
