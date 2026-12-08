"""Static, side-effect-free validation of the P5 SQLAlchemy metadata."""

from __future__ import annotations

from pathlib import Path

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Float,
    ForeignKeyConstraint,
    Index,
    Numeric,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import dialect
from sqlalchemy.schema import CreateIndex, CreateTable

from backend.app.db.base import Base
from backend.app.db.models import (
    DEFERRED_FOREIGN_KEYS,
    MIGRATION_TABLES,
    PaperCommandAttemptEvent,
    revision_for_table,
)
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
        "notional",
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


def _constraint(table_name: str, constraint_name: str) -> CheckConstraint:
    """Return a named check constraint for focused metadata assertions."""

    table = Base.metadata.tables[table_name]
    constraint = next(
        constraint
        for constraint in table.constraints
        if isinstance(constraint, CheckConstraint) and constraint.name == constraint_name
    )
    return constraint


def _constraint_text(table_name: str, constraint_name: str) -> str:
    """Return normalized SQL text for a named check constraint."""

    return str(_constraint(table_name, constraint_name).sqltext).lower()


def _has_direct_account_fk(table_name: str) -> bool:
    """Check that an account-owned table binds directly to paper_accounts."""

    table = Base.metadata.tables[table_name]
    return any(
        isinstance(foreign_key, ForeignKeyConstraint)
        and foreign_key.referred_table.name == "paper_accounts"
        for foreign_key in table.foreign_key_constraints
    )


def test_migration_plan_covers_tables_and_parent_revisions_precede_children() -> None:
    """The static migration ownership matrix is complete and acyclic."""

    owned_tables = [table for tables in MIGRATION_TABLES.values() for table in tables]
    assert set(owned_tables) == EXPECTED_TABLES
    assert len(owned_tables) == len(set(owned_tables))
    assert DEFERRED_FOREIGN_KEYS == {}
    for table in Base.metadata.tables.values():
        for foreign_key in table.foreign_key_constraints:
            parent = foreign_key.referred_table.name
            assert revision_for_table(parent) < revision_for_table(table.name)


def test_attempt_events_preserve_candidate_payload_and_phase_evidence() -> None:
    """Submission evidence binds one candidate identity to immutable attempt phases."""

    attempt = Base.metadata.tables["paper_command_attempt_events"]
    assert attempt.c.candidate_payload.nullable is True
    assert attempt.c.candidate_payload_schema_version.nullable is True
    assert attempt.c.execution_policy_version.nullable is True
    assert attempt.c.accepted_at.nullable is True
    assert attempt.c.executed_at.nullable is True
    assert "candidate_payload is not null" in _constraint_text(
        "paper_command_attempt_events", "ck_attempt_events_candidate_before_submit"
    )
    assert "commit_evidence is not null" in _constraint_text(
        "paper_command_attempt_events", "ck_attempt_events_committed_evidence"
    )
    command = Base.metadata.tables["paper_command_records"]
    assert any(
        tuple(column.name for column in constraint.columns) == ("execution_attempt_id",)
        for constraint in command.constraints
        if isinstance(constraint, UniqueConstraint)
    )


def test_runtime_checkpoint_maps_full_cursor_and_watermarks() -> None:
    """Runtime checkpoints retain provider, database-event and processing evidence."""

    checkpoint = Base.metadata.tables["strategy_runtime_checkpoints"]
    assert checkpoint.c.strategy_version.type.__class__.__name__ == "Text"
    assert checkpoint.c.checkpoint_version.type.__class__.__name__ == "Text"
    for name in (
        "last_event_id",
        "last_event_source",
        "last_event_instrument_id",
        "last_market_event_id",
        "source_sequence",
        "available_watermark",
        "processing_watermark",
        "session_id",
        "context_hash",
    ):
        assert checkpoint.c[name].nullable is False
    assert "available_watermark <= processing_watermark" in _constraint_text(
        "strategy_runtime_checkpoints", "ck_runtime_checkpoint_watermark_order"
    )
    assert any(
        foreign_key.referred_table.name == "instruments"
        for foreign_key in checkpoint.foreign_key_constraints
    )


def test_account_owned_entities_have_direct_account_foreign_keys() -> None:
    """Account scope is explicit even when an entity also has composite FKs."""

    account_owned = {
        "strategy_runs",
        "paper_orders",
        "paper_order_status_history",
        "paper_command_records",
        "paper_command_attempt_events",
        "paper_cash_reservations",
        "paper_position_reservations",
        "paper_fills",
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
    assert all(_has_direct_account_fk(table_name) for table_name in account_owned)


def test_nullable_event_scope_fails_closed() -> None:
    """Global risk/system events cannot carry child identities without an account."""

    risk_text = _constraint_text("risk_events", "ck_risk_events_optional_account_scope")
    system_text = _constraint_text("system_events", "ck_system_events_optional_account_scope")
    assert "account_id is not null" in risk_text
    assert "order_id is null" in risk_text
    assert "strategy_run_id is null" in risk_text
    assert "account_id is not null" in system_text
    assert "order_id is null" in system_text
    assert "instrument_id is null" in system_text
    assert Base.metadata.tables["paper_command_records"].c.account_id.nullable is False
    assert Base.metadata.tables["paper_ledger_entries"].c.account_id.nullable is False


def test_ledger_type_rules_and_opening_cash_identity_are_explicit() -> None:
    """Ledger row checks distinguish trading and opening facts."""

    ledger = Base.metadata.tables["paper_ledger_entries"]
    assert "opening_cash" in _constraint_text("paper_ledger_entries", "ck_ledger_entry_type")
    assert "opening_position" in _constraint_text("paper_ledger_entries", "ck_ledger_entry_type")
    assert "quantity_delta > 0" in _constraint_text(
        "paper_ledger_entries", "ck_ledger_buy_quantity_positive"
    )
    assert "quantity_delta < 0" in _constraint_text(
        "paper_ledger_entries", "ck_ledger_sell_quantity_negative"
    )
    assert any(
        index.name == "uq_ledger_one_opening_cash_per_account" and isinstance(index, Index)
        for index in ledger.indexes
    )
    assert ledger.c.fill_id.nullable is True
    assert ledger.c.order_id.nullable is True


def test_projection_constraints_preserve_nonnegative_and_zero_basis_rules() -> None:
    """Projection rows cannot represent negative holdings or residual zero lots."""

    for table_name, prefix in (
        ("paper_positions", "positions"),
        ("paper_strategy_positions", "strategy_positions"),
    ):
        table = Base.metadata.tables[table_name]
        assert f"ck_{prefix}_cost_basis_nonnegative" in {
            constraint.name for constraint in table.constraints
        }
        assert f"ck_{prefix}_zero_quantity_zero_basis" in {
            constraint.name for constraint in table.constraints
        }
    assert "total_reserved_cash <= cash_balance" in _constraint_text(
        "paper_account_snapshots", "ck_snapshots_reserved_cash_lte_cash"
    )


def test_risk_decision_contains_complete_identity_and_input_evidence() -> None:
    """Approved risk results cannot exist without the evaluated input snapshot."""

    risk = Base.metadata.tables["risk_decisions"]
    for name in (
        "account_id",
        "command_id",
        "requested_order_identity",
        "account_version",
        "session_id",
        "input_snapshot",
        "input_event_id",
        "quote_id",
        "notional",
        "risk_policy_version",
        "processing_time",
    ):
        assert name in risk.c
    assert "status <> 'approved'" in _constraint_text(
        "risk_decisions", "ck_risk_decisions_approved_input_complete"
    )
    assert risk.c.account_id.nullable is False
    assert risk.c.command_id.nullable is False


def test_order_contract_is_market_only_without_unapproved_time_in_force() -> None:
    """The ORM does not introduce TIF/GTC semantics absent from PaperOrderIntent."""

    order = Base.metadata.tables["paper_orders"]
    assert "time_in_force" not in order.c
    assert "accepted_sequence > 0" in _constraint_text(
        "paper_orders", "ck_paper_orders_acceptance_pair"
    )
    assert "updated_at >= accepted_at" in _constraint_text(
        "paper_orders", "ck_paper_orders_update_after_acceptance"
    )
    assert "accepted_at is not null" in _constraint_text(
        "paper_orders", "ck_paper_orders_accepted_status_metadata"
    )


def test_fill_contract_contains_quote_provenance_and_causal_timestamps() -> None:
    """A Fill retains quote provenance and cannot precede acceptance or availability."""

    fill = Base.metadata.tables["paper_fills"]
    for name in (
        "side",
        "quote_source",
        "quote_payload_identity",
        "quote_id",
        "quote_event_time",
        "quote_available_at",
        "accepted_at",
        "executed_at",
    ):
        assert name in fill.c
    assert "quote_event_time <= quote_available_at" in _constraint_text(
        "paper_fills", "ck_paper_fills_quote_event_before_available"
    )
    assert "quote_available_at <= accepted_at" in _constraint_text(
        "paper_fills", "ck_paper_fills_quote_available_before_acceptance"
    )
    assert "accepted_at <= executed_at" in _constraint_text(
        "paper_fills", "ck_paper_fills_acceptance_before_execution"
    )
    assert any(
        constraint.name == "uq_paper_fills_order_success"
        for constraint in fill.constraints
        if isinstance(constraint, UniqueConstraint)
    )


def test_reservation_terminal_and_reconciliation_states_are_constrained() -> None:
    """Unknown reservations retain resources until an explicit terminal transition."""

    for table_name, remaining in (
        ("paper_cash_reservations", "remaining_amount"),
        ("paper_position_reservations", "remaining_quantity"),
    ):
        assert "reconciliation_required" in _constraint_text(
            table_name, table_name.replace("paper_", "ck_") + "_status"
        )
        assert "terminal_at is null" in _constraint_text(
            table_name, table_name.replace("paper_", "ck_") + "_terminal_pair"
        )
        assert remaining in Base.metadata.tables[table_name].c


def test_postgresql_partial_index_compiles_without_connecting() -> None:
    """The opening-cash uniqueness rule is represented as PostgreSQL DDL only."""

    pg_dialect = dialect()
    for table in Base.metadata.tables.values():
        for index in table.indexes:
            assert str(CreateIndex(index).compile(dialect=pg_dialect))


def test_risk_rejections_can_be_audited_without_a_session() -> None:
    """Only approved risk decisions require a verified trading session."""

    risk = Base.metadata.tables["risk_decisions"]
    assert risk.c.session_id.nullable is True
    assert "session_id is not null" in _constraint_text(
        "risk_decisions", "ck_risk_decisions_approved_input_complete"
    )


def test_runtime_checkpoint_version_is_not_a_history_uniqueness_key() -> None:
    """One contract version can produce multiple ordered checkpoint rows."""

    checkpoint = Base.metadata.tables["strategy_runtime_checkpoints"]
    unique_sets = {
        tuple(column.name for column in constraint.columns)
        for constraint in checkpoint.constraints
        if isinstance(constraint, UniqueConstraint)
    }
    assert ("strategy_run_id", "history_sequence") in unique_sets
    assert ("strategy_run_id", "checkpoint_version") not in unique_sets
    assert checkpoint.c.history_sequence.nullable is False


def test_attempt_evidence_rejects_json_null_and_empty_policy_objects() -> None:
    """Submission evidence must contain object payloads, not JSON null/empty objects."""

    candidate = _constraint_text(
        "paper_command_attempt_events", "ck_attempt_events_candidate_before_submit"
    )
    assert "jsonb_typeof(candidate_payload) = 'object'" in candidate
    assert "candidate_payload <> '{}'::jsonb" in candidate
    assert "market_event_id is not null" in candidate
    assert "session_id is not null" in candidate
    for constraint_name in (
        "ck_attempt_events_slippage_identity_object",
        "ck_attempt_events_commission_identity_object",
    ):
        text = _constraint_text("paper_command_attempt_events", constraint_name)
        assert "jsonb_typeof" in text
        assert "<> '{}'::jsonb" in text
    assert "fill_id = candidate_fill_id" in _constraint_text(
        "paper_command_attempt_events", "ck_attempt_events_committed_evidence"
    )
