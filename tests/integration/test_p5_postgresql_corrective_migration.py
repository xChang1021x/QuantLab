"""PostgreSQL integration coverage for the P5-05-04-02-E corrections.

These tests are opt-in through the existing identity-guarded fixtures. They
are collected without a database and explicitly skipped when no dedicated
PostgreSQL target is configured.
"""

from __future__ import annotations

from decimal import Decimal

import pytest
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from tests.integration.test_p5_postgresql_schema_constraints import (
    NOW,
    _insert_account,
    _insert_fill,
    _seed_core,
)

pytestmark = [pytest.mark.integration, pytest.mark.p5_schema]


NUMERIC_FIELDS = (
    ("paper_accounts", "cash_balance", "ck_paper_accounts_cash_balance_finite", False),
    (
        "paper_accounts",
        "total_reserved_cash",
        "ck_paper_accounts_total_reserved_cash_finite",
        False,
    ),
    (
        "paper_account_snapshots",
        "cash_balance",
        "ck_paper_account_snapshots_cash_balance_finite",
        False,
    ),
    (
        "paper_account_snapshots",
        "total_reserved_cash",
        "ck_paper_account_snapshots_total_reserved_cash_finite",
        False,
    ),
    (
        "paper_cash_reservations",
        "original_amount",
        "ck_paper_cash_reservations_original_amount_finite",
        False,
    ),
    (
        "paper_cash_reservations",
        "remaining_amount",
        "ck_paper_cash_reservations_remaining_amount_finite",
        False,
    ),
    ("paper_orders", "quantity", "ck_paper_orders_quantity_finite", False),
    ("paper_fills", "reference_price", "ck_paper_fills_reference_price_finite", False),
    ("paper_fills", "execution_price", "ck_paper_fills_execution_price_finite", False),
    ("paper_fills", "quantity", "ck_paper_fills_quantity_finite", False),
    ("paper_fills", "commission", "ck_paper_fills_commission_finite", False),
    (
        "paper_ledger_entries",
        "quantity_delta",
        "ck_paper_ledger_entries_quantity_delta_finite",
        False,
    ),
    (
        "paper_ledger_entries",
        "cash_delta",
        "ck_paper_ledger_entries_cash_delta_finite",
        False,
    ),
    (
        "paper_ledger_entries",
        "fee_delta",
        "ck_paper_ledger_entries_fee_delta_finite",
        False,
    ),
    (
        "paper_ledger_entries",
        "realized_pnl_delta",
        "ck_paper_ledger_entries_realized_pnl_delta_finite",
        False,
    ),
    (
        "paper_ledger_entries",
        "cost_basis_delta",
        "ck_paper_ledger_entries_cost_basis_delta_finite",
        False,
    ),
    (
        "paper_ledger_entries",
        "sold_cost_basis",
        "ck_paper_ledger_entries_sold_cost_basis_finite",
        True,
    ),
    (
        "paper_position_reservations",
        "original_quantity",
        "ck_paper_position_reservations_original_quantity_finite",
        False,
    ),
    (
        "paper_position_reservations",
        "remaining_quantity",
        "ck_paper_position_reservations_remaining_quantity_finite",
        False,
    ),
    ("paper_positions", "quantity", "ck_paper_positions_quantity_finite", False),
    ("paper_positions", "reserved_quantity", "ck_paper_positions_reserved_quantity_finite", False),
    ("paper_positions", "cost_basis", "ck_paper_positions_cost_basis_finite", False),
    (
        "paper_strategy_positions",
        "quantity",
        "ck_paper_strategy_positions_quantity_finite",
        False,
    ),
    (
        "paper_strategy_positions",
        "reserved_quantity",
        "ck_paper_strategy_positions_reserved_quantity_finite",
        False,
    ),
    (
        "paper_strategy_positions",
        "cost_basis",
        "ck_paper_strategy_positions_cost_basis_finite",
        False,
    ),
    ("risk_decisions", "quantity", "ck_risk_decisions_quantity_finite", True),
    ("risk_decisions", "execution_price", "ck_risk_decisions_execution_price_finite", True),
    ("risk_decisions", "notional", "ck_risk_decisions_notional_finite", True),
)

assert len(NUMERIC_FIELDS) == 28

NONFINITE_DIAGNOSTIC_ALTERNATIVES = {
    ("paper_accounts", "total_reserved_cash"): "ck_paper_accounts_reserved_cash_lte_cash",
    ("paper_cash_reservations", "remaining_amount"): "ck_cash_reservations_remaining_bounds",
}


def _insert_numeric_base(connection, table: str, field: str) -> tuple[str, str]:
    """Insert one valid dependency graph and return its update predicate."""

    if table == "paper_accounts":
        account_id = f"numeric-{field}"
        _insert_account(connection, account_id)
        return f"account_id = '{account_id}'", "account_id"
    if table == "paper_account_snapshots":
        connection.execute(
            text(
                "INSERT INTO paper_account_snapshots VALUES "
                "('snapshot-numeric', 'acct-1', 0, 0, 100000, 0, 'position', "
                "'strategy', 'hash', :now)"
            ),
            {"now": NOW},
        )
        return "snapshot_id = 'snapshot-numeric'", "snapshot_id"
    if table == "paper_cash_reservations":
        connection.execute(
            text(
                "INSERT INTO paper_cash_reservations VALUES "
                "('cash-numeric', 'acct-1', 'order-1', 'run-1', 1, 1, "
                "'active', :now, NULL, 0)"
            ),
            {"now": NOW},
        )
        return "reservation_id = 'cash-numeric'", "reservation_id"
    if table == "paper_position_reservations":
        connection.execute(
            text(
                "INSERT INTO paper_position_reservations VALUES "
                "('position-numeric', 'acct-1', 'order-1', 'run-1', 'inst-1', "
                "1, 1, 'active', :now, NULL, 0)"
            ),
            {"now": NOW},
        )
        return "reservation_id = 'position-numeric'", "reservation_id"
    if table == "paper_orders":
        return "order_id = 'order-1'", "order_id"
    if table == "paper_fills":
        _insert_fill(connection, fill_id="fill-numeric")
        return "fill_id = 'fill-numeric'", "fill_id"
    if table == "paper_ledger_entries":
        is_sell = field == "sold_cost_basis"
        _insert_fill(
            connection,
            fill_id="fill-numeric",
            side="sell" if is_sell else "buy",
        )
        entry_type = "sell" if is_sell else "buy"
        quantity_delta = -10 if is_sell else 10
        cash_delta = 1000 if is_sell else -1000
        cost_basis_delta = -1000 if is_sell else 1000
        sold_cost_basis = 1000 if is_sell else "NULL"
        connection.execute(
            text(
                "INSERT INTO paper_ledger_entries VALUES "
                "('ledger-numeric', 'acct-1', :entry_type, 'fill-numeric', 'order-1', "
                "'run-1', 'inst-1', :quantity_delta, :cash_delta, 0, 0, "
                ":cost_basis_delta, "
                f"{sold_cost_basis}, 'decimal-v1', "
                ":now, :now, 1, 1, 'ledger-numeric')"
            ),
            {
                "entry_type": entry_type,
                "quantity_delta": quantity_delta,
                "cash_delta": cash_delta,
                "cost_basis_delta": cost_basis_delta,
                "now": NOW,
            },
        )
        return "ledger_entry_id = 'ledger-numeric'", "ledger_entry_id"
    if table == "paper_positions":
        connection.execute(
            text("INSERT INTO paper_positions VALUES ('acct-1', 'inst-1', 10, 0, 1000, 1, :now)"),
            {"now": NOW},
        )
        return "account_id = 'acct-1' AND instrument_id = 'inst-1'", "account_id"
    if table == "paper_strategy_positions":
        connection.execute(
            text(
                "INSERT INTO paper_strategy_positions VALUES "
                "('acct-1', 'run-1', 'inst-1', 10, 0, 1000, 1, :now)"
            ),
            {"now": NOW},
        )
        return (
            "account_id = 'acct-1' AND strategy_run_id = 'run-1' AND instrument_id = 'inst-1'",
            "account_id",
        )
    if table == "risk_decisions":
        connection.execute(
            text(
                "INSERT INTO risk_decisions (decision_id, account_id, command_id, "
                "requested_order_identity, order_id, strategy_run_id, account_version, "
                "session_id, rule_id, status, reason_code, input_snapshot_id, "
                "input_snapshot, input_event_id, quantity, execution_price, notional, "
                "quote_id, decision_digest, risk_policy_version, processing_time, "
                "event_time, recorded_at) VALUES "
                "('decision-numeric', 'acct-1', 'cmd-1', '{}'::jsonb, NULL, NULL, 0, "
                "NULL, 'rule', 'rejected', 'blocked', NULL, NULL, NULL, 1, 1, 1, "
                "NULL, 'digest-numeric', 'risk-v1', :now, :now, :now)"
            ),
            {"now": NOW},
        )
        return "decision_id = 'decision-numeric'", "decision_id"
    raise AssertionError(table)


@pytest.mark.parametrize(
    "table,field,constraint_name,nullable",
    NUMERIC_FIELDS,
    ids=[f"{table}.{field}" for table, field, _constraint, _nullable in NUMERIC_FIELDS],
)
def test_postgresql_0011_numeric_matrix(
    p5_connection, table: str, field: str, constraint_name: str, nullable: bool
) -> None:
    """Each reviewed NUMERIC field rejects non-finite values independently."""

    _seed_core(p5_connection)
    predicate, _ = _insert_numeric_base(p5_connection, table, field)
    statement = text(f"UPDATE {table} SET {field} = :value WHERE {predicate}")
    finite_value = Decimal("1.0000000000")
    with p5_connection.begin_nested():
        result = p5_connection.execute(statement, {"value": finite_value})
        assert result.rowcount == 1
    assert (
        p5_connection.execute(text(f"SELECT {field} FROM {table} WHERE {predicate}")).scalar_one()
        == finite_value
    )
    if nullable:
        with p5_connection.begin_nested():
            result = p5_connection.execute(statement, {"value": None})
            assert result.rowcount == 1
        assert (
            p5_connection.execute(
                text(f"SELECT {field} FROM {table} WHERE {predicate}")
            ).scalar_one()
            is None
        )
    else:
        with pytest.raises(SQLAlchemyError) as null_failure:
            with p5_connection.begin_nested():
                p5_connection.execute(statement, {"value": None})
        assert getattr(null_failure.value.orig, "sqlstate", None) == "23502"
        assert (
            p5_connection.execute(
                text(f"SELECT {field} FROM {table} WHERE {predicate}")
            ).scalar_one()
            == finite_value
        )

    if nullable:
        with p5_connection.begin_nested():
            result = p5_connection.execute(statement, {"value": finite_value})
            assert result.rowcount == 1

    for special_value in (Decimal("NaN"), Decimal("Infinity"), Decimal("-Infinity")):
        with pytest.raises(SQLAlchemyError) as failure:
            with p5_connection.begin_nested():
                p5_connection.execute(statement, {"value": special_value})
        sqlstate = getattr(failure.value.orig, "sqlstate", None)
        assert sqlstate in {"22003", "23514"}
        if sqlstate == "23514":
            diagnostic = getattr(failure.value.orig, "diag", None)
            actual_constraint = getattr(diagnostic, "constraint_name", None)
            allowed_constraints = {constraint_name}
            alternative = NONFINITE_DIAGNOSTIC_ALTERNATIVES.get((table, field))
            if alternative is not None:
                allowed_constraints.add(alternative)
            assert actual_constraint in allowed_constraints
            if actual_constraint != constraint_name:
                definition = p5_connection.execute(
                    text(
                        "SELECT pg_get_constraintdef(oid) FROM pg_constraint "
                        "WHERE conname = :constraint_name"
                    ),
                    {"constraint_name": actual_constraint},
                ).scalar_one()
                assert actual_constraint == alternative
                assert definition
        assert (
            p5_connection.execute(
                text(f"SELECT {field} FROM {table} WHERE {predicate}")
            ).scalar_one()
            == finite_value
        )


@pytest.mark.parametrize(
    "table,field,constraint_name",
    [case[:3] for case in NUMERIC_FIELDS if case[3]],
    ids=[
        f"{table}.{field}" for table, field, _constraint, _nullable in NUMERIC_FIELDS if _nullable
    ],
)
def test_postgresql_0011_nullable_fields_preserve_null_semantics(
    p5_connection, table: str, field: str, constraint_name: str
) -> None:
    """Each approved nullable financial field accepts NULL independently."""

    _seed_core(p5_connection)
    predicate, _ = _insert_numeric_base(p5_connection, table, field)
    with p5_connection.begin_nested():
        result = p5_connection.execute(text(f"UPDATE {table} SET {field} = NULL WHERE {predicate}"))
        assert result.rowcount == 1
    assert (
        p5_connection.execute(text(f"SELECT {field} FROM {table} WHERE {predicate}")).scalar_one()
        is None
    )


def test_postgresql_0011_constraint_catalog_contains_exactly_28_checks(p5_connection) -> None:
    """The live catalog check count is tested independently from behavior tests."""

    names = {
        row[0]
        for row in p5_connection.execute(
            text(
                "SELECT conname FROM pg_constraint "
                "WHERE conrelid IN ("
                "SELECT c.oid FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
                "WHERE n.nspname = 'public') AND conname LIKE '%_finite'"
            )
        )
    }
    assert names == {case[2] for case in NUMERIC_FIELDS}
