"""Reject non-finite values in all reviewed financial NUMERIC columns."""

from collections.abc import Sequence

from alembic import op

revision: str = "0011_numeric_finite_checks"
down_revision: str | None = "0010_operational_indexes"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Deliberately fixed here rather than derived from current ORM metadata.
FINITE_NUMERIC_CHECKS = (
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
    ("paper_accounts", "cash_balance", "ck_paper_accounts_cash_balance_finite", False),
    (
        "paper_accounts",
        "total_reserved_cash",
        "ck_paper_accounts_total_reserved_cash_finite",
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
    ("paper_ledger_entries", "cash_delta", "ck_paper_ledger_entries_cash_delta_finite", False),
    ("paper_ledger_entries", "fee_delta", "ck_paper_ledger_entries_fee_delta_finite", False),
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
    ("paper_orders", "quantity", "ck_paper_orders_quantity_finite", False),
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
    ("paper_strategy_positions", "quantity", "ck_paper_strategy_positions_quantity_finite", False),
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


def _expression(column: str, nullable: bool) -> str:
    values = "'NaN'::numeric, 'Infinity'::numeric, '-Infinity'::numeric"
    if nullable:
        return f"{column} IS NULL OR {column} NOT IN ({values})"
    return f"{column} NOT IN ({values})"


def upgrade() -> None:
    """Add one explicit finite-value check for each reviewed NUMERIC field."""

    for table, column, name, nullable in FINITE_NUMERIC_CHECKS:
        op.create_check_constraint(name, table, _expression(column, nullable))


def downgrade() -> None:
    """Remove only the finite-value checks owned by this revision."""

    for table, _column, name, _nullable in reversed(FINITE_NUMERIC_CHECKS):
        op.drop_constraint(name, table_name=table, type_="check")
