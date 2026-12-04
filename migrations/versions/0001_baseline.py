"""Establish the initial Alembic revision without business tables."""

from collections.abc import Sequence

# revision identifiers, used by Alembic.
revision: str = "0001_baseline"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Establish the empty baseline for future schema migrations."""


def downgrade() -> None:
    """Revert the empty baseline."""
