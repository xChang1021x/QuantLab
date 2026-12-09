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
    run_downgrade,
    run_upgrade,
    schema_fingerprint,
)

pytestmark = [pytest.mark.integration, pytest.mark.p5_migration]

REVISION_CHAIN = (
    "0001_baseline",
    "0002_reference_entities",
    "0003_paper_accounts",
    "0004_strategy_runs_market_events",
    "0005_paper_orders",
    "0006_p5_commands",
    "0007_fills_risk_events",
    "0008_ledger_projections",
    "0009_attempts_recovery",
    "0010_operational_indexes",
    "0011_numeric_finite_checks",
)


def _tables_through(revision: str) -> set[str]:
    revision_number = revision[:4]
    return {
        table
        for owner, tables in MIGRATION_TABLES.items()
        if owner <= revision_number and owner != "0010"
        for table in tables
    }


def test_postgresql_upgrade_downgrade_and_reupgrade(empty_migration_database) -> None:
    """Upgrade a verified empty database one approved revision at a time."""

    with empty_migration_database.connect() as connection:
        _verify_identity(connection, require_empty=True)
        assert current_revision(connection) == "0001_baseline"

    for revision in REVISION_CHAIN[1:]:
        run_upgrade(empty_migration_database, revision)
        with empty_migration_database.connect() as connection:
            _verify_identity(connection)
            assert current_revision(connection) == revision
            assert public_tables(connection) == _tables_through(revision)

    with empty_migration_database.connect() as connection:
        assert public_tables(connection) == MUST_TABLES
        first_fingerprint = schema_fingerprint(connection)
        assert connection.execute(
            text(
                "SELECT to_regclass('public.market_data_subscriptions') IS NULL"
            )
        ).scalar_one()

    for revision in reversed(REVISION_CHAIN[1:-1]):
        run_downgrade(empty_migration_database, revision)
        with empty_migration_database.connect() as connection:
            assert current_revision(connection) == revision
            assert public_tables(connection) == _tables_through(revision)

    run_downgrade(empty_migration_database, "0001_baseline")
    with empty_migration_database.connect() as connection:
        _verify_identity(connection)
        assert current_revision(connection) == "0001_baseline"
        assert public_tables(connection) == set()

    run_upgrade(empty_migration_database, "head")
    with empty_migration_database.connect() as connection:
        assert current_revision(connection) == "0011_numeric_finite_checks"
        assert schema_fingerprint(connection) == first_fingerprint


def test_postgresql_alembic_version_is_single_head(migrated_head_database) -> None:
    """The live test database exposes exactly one final Alembic version."""

    with migrated_head_database.connect() as connection:
        _verify_identity(connection)
        assert current_revision(connection) == "0011_numeric_finite_checks"
        versions = connection.execute(text("SELECT version_num FROM alembic_version")).all()
        assert versions == [("0011_numeric_finite_checks",)]


def test_postgresql_direct_upgrade_matches_lifecycle(
    migrated_head_database, direct_upgrade_database
) -> None:
    """A separately declared empty database reaches the same schema fingerprint."""

    with migrated_head_database.connect() as lifecycle_connection:
        lifecycle_fingerprint = schema_fingerprint(lifecycle_connection)
    run_upgrade(
        direct_upgrade_database,
        "head",
        environment_name="QUANTLAB_P5_TEST_DIRECT_DATABASE_URL",
    )
    with direct_upgrade_database.connect() as direct_connection:
        _verify_identity(direct_connection, environment_name="QUANTLAB_P5_TEST_DIRECT_DATABASE_URL")
        assert current_revision(direct_connection) == "0011_numeric_finite_checks"
        assert public_tables(direct_connection) == MUST_TABLES
        assert schema_fingerprint(direct_connection) == lifecycle_fingerprint
