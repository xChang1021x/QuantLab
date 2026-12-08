"""Create the paper-account projection and gate state."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0003_paper_accounts"
down_revision: str | None = "0002_reference_entities"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create account state without seeding a business account."""

    op.create_table(
        "paper_accounts",
        sa.Column("account_id", sa.Text(), nullable=False),
        sa.Column("currency", sa.CHAR(length=3), nullable=False),
        sa.Column("cash_balance", sa.Numeric(38, 10, asdecimal=True), nullable=False),
        sa.Column("total_reserved_cash", sa.Numeric(38, 10, asdecimal=True), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("halted", sa.Boolean(), nullable=False),
        sa.Column("kill_switch_state", sa.Text(), nullable=False),
        sa.Column("execution_gate_state", sa.Text(), nullable=False),
        sa.Column("gate_owner_execution_attempt_id", sa.Text(), nullable=True),
        sa.Column("gate_owner_command_id", sa.Text(), nullable=True),
        sa.Column("gate_diagnostic", JSONB(), nullable=False),
        sa.Column("account_version", sa.BigInteger(), nullable=False),
        sa.Column("accepted_sequence", sa.BigInteger(), nullable=False),
        sa.Column("ledger_sequence", sa.BigInteger(), nullable=False),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("updated_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("account_id"),
        sa.CheckConstraint("currency = 'USD'", name="ck_paper_accounts_usd"),
        sa.CheckConstraint("cash_balance >= 0", name="ck_paper_accounts_cash_nonnegative"),
        sa.CheckConstraint(
            "total_reserved_cash >= 0", name="ck_paper_accounts_reserved_cash_nonnegative"
        ),
        sa.CheckConstraint("account_version >= 0", name="ck_paper_accounts_version_nonnegative"),
        sa.CheckConstraint(
            "accepted_sequence >= 0", name="ck_paper_accounts_accepted_sequence_nonnegative"
        ),
        sa.CheckConstraint(
            "ledger_sequence >= 0", name="ck_paper_accounts_ledger_sequence_nonnegative"
        ),
        sa.CheckConstraint(
            "kill_switch_state IN ('inactive', 'active')",
            name="ck_paper_accounts_kill_switch_state",
        ),
        sa.CheckConstraint(
            "execution_gate_state IN ("
            "'normal', 'in_flight', 'reconciliation_required', 'identity_conflict')",
            name="ck_paper_accounts_execution_gate_state",
        ),
        sa.CheckConstraint(
            "total_reserved_cash <= cash_balance",
            name="ck_paper_accounts_reserved_cash_lte_cash",
        ),
        sa.CheckConstraint(
            "(execution_gate_state = 'normal' AND gate_owner_execution_attempt_id IS NULL "
            "AND gate_owner_command_id IS NULL) OR "
            "(execution_gate_state <> 'normal' AND gate_owner_execution_attempt_id IS NOT NULL "
            "AND gate_owner_command_id IS NOT NULL)",
            name="ck_paper_accounts_gate_owner_pair",
        ),
        sa.CheckConstraint(
            "execution_gate_state = 'normal' OR "
            "(length(trim(gate_owner_execution_attempt_id)) > 0 AND "
            "length(trim(gate_owner_command_id)) > 0)",
            name="ck_paper_accounts_gate_owner_nonempty",
        ),
        sa.CheckConstraint("length(trim(account_id)) > 0", name="ck_paper_accounts_id_nonempty"),
    )


def downgrade() -> None:
    """Remove only the account table owned by this revision."""

    op.drop_table("paper_accounts")
