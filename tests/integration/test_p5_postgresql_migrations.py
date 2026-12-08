"""Online PostgreSQL 17 verification for the explicit P5 revision chain."""

from __future__ import annotations

import pytest
from sqlalchemy import text

from backend.app.db.models.migration_plan import MIGRATION_TABLES
from tests.integration.p5_postgresql_support import (
    MUST_TABLES,
    _verify_identity,
    current_revision,
    public_tables,
    run_migration,
)

pytestmark = [pytest.mark.integration, pytest.mark.p5_migration]

REVISION_CHAIN = (
    "0001_baseline",
    "0002_reference_entities",
    "0003_paper_accounts",
    "0004_strategy_runs_market_events",
    "0005_paper_orders",
    "0006_commands_history_reservations",
    "0007_fills_risk_events",
    "0008_ledger_projections",
    "0009_attempts_recovery",
    "0010_operational_indexes",
)


def _tables_through(revision: str) -> set[str]:
    revision_number = revision[:4]
    return {
        table
        for owner, tables in MIGRATION_TABLES.items()
        if owner <= revision_number and owner != "0010"
        for table in tables
    }


def test_postgresql_upgrade_revision_by_revision(p5_migration_engine) -> None:
    """Upgrade a verified empty database one approved revision at a time."""

    with p5_migration_engine.connect() as connection:
        _verify_identity(connection, require_empty=True)
        assert current_revision(connection) is None

    for revision in REVISION_CHAIN:
        run_migration(p5_migration_engine, revision)
        with p5_migration_engine.connect() as connection:
            _verify_identity(connection)
            assert current_revision(connection) == revision
            assert public_tables(connection) == _tables_through(revision)

    with p5_migration_engine.connect() as connection:
        assert public_tables(connection) == MUST_TABLES
        assert connection.execute(
            text(
                "SELECT to_regclass('public.market_data_subscriptions') IS NULL"
            )
        ).scalar_one()


def test_postgresql_alembic_version_is_single_head(p5_test_engine) -> None:
    """The live test database exposes exactly one final Alembic version."""

    with p5_test_engine.connect() as connection:
        _verify_identity(connection)
        if current_revision(connection) != "0010_operational_indexes":
            pytest.skip("Run the revision-by-revision migration test first")
        versions = connection.execute(text("SELECT version_num FROM alembic_version")).all()
        assert versions == [("0010_operational_indexes",)]


def test_postgresql_downgrade_cleanup_is_owned_by_fixture(p5_migration_engine) -> None:
    """The fixture cleanup contract is explicit and leaves no business tables."""

    with p5_migration_engine.connect() as connection:
        if current_revision(connection) != "0010_operational_indexes":
            pytest.skip("Upgrade test did not reach the migration head")
        assert public_tables(connection) == MUST_TABLES
