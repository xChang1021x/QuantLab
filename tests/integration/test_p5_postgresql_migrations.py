"""Online PostgreSQL 17 verification for the explicit P5 revision chain."""

from __future__ import annotations

from typing import Any, cast

import pytest
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from backend.app.db.models.migration_plan import (
    MIGRATION_FINITE_NUMERIC_CHECKS,
    MIGRATION_TABLES,
)
from tests.integration.p5_postgresql_support import (
    MUST_TABLES,
    _verify_identity,
    current_revision,
    normalized_schema_description,
    prepare_verified_baseline,
    public_tables,
    run_downgrade,
    run_upgrade,
    schema_fingerprint,
    stable_schema_snapshot,
)
from tests.integration.test_p5_postgresql_schema_constraints import NOW, _seed_core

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


def _catalog_snapshot(connection) -> dict[str, object]:
    """Capture the complete normalized catalog without reading business rows."""

    return stable_schema_snapshot(normalized_schema_description(connection))


def _check_identity(snapshot: dict[str, object]) -> set[tuple[str, str, str, bool]]:
    return {
        (
            table_name,
            str(check["name"]),
            str(check["expression"]),
            bool(check["validated"]),
        )
        for table_name, raw_table in snapshot.items()
        for check in cast(dict[str, Any], raw_table)["check_constraints"]
    }


def _index_identity(snapshot: dict[str, object]) -> set[tuple[str, str]]:
    return {
        (table_name, str(index["name"]))
        for table_name, raw_table in snapshot.items()
        for index in cast(dict[str, Any], raw_table)["indexes"]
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
            text("SELECT to_regclass('public.market_data_subscriptions') IS NULL")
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


def test_postgresql_0011_independent_upgrade_downgrade_boundary(
    empty_migration_database,
) -> None:
    """0010↔0011 changes exactly the approved checks and nothing else."""

    prepare_verified_baseline(empty_migration_database)
    for revision in REVISION_CHAIN[1:-1]:
        run_upgrade(empty_migration_database, revision)
    with empty_migration_database.connect() as connection:
        before = _catalog_snapshot(connection)
    run_upgrade(empty_migration_database, "0011_numeric_finite_checks")
    with empty_migration_database.connect() as connection:
        after = _catalog_snapshot(connection)
        first_head_fingerprint = schema_fingerprint(connection)
    finite_names = {item[2] for item in MIGRATION_FINITE_NUMERIC_CHECKS}
    added_checks = _check_identity(after) - _check_identity(before)
    assert len(added_checks) == 28
    assert {item[1] for item in added_checks} == finite_names
    assert set(after) == set(before)
    assert _index_identity(after) == _index_identity(before)

    run_downgrade(empty_migration_database, "0010_operational_indexes")
    with empty_migration_database.connect() as connection:
        assert _catalog_snapshot(connection) == before
    run_upgrade(empty_migration_database, "0011_numeric_finite_checks")
    with empty_migration_database.connect() as connection:
        assert schema_fingerprint(connection) == first_head_fingerprint


def test_postgresql_0011_rejects_existing_nonfinite_data_atomically(
    direct_upgrade_database,
) -> None:
    """Existing 0010 data makes the whole 0011 transaction fail closed."""

    prepare_verified_baseline(
        direct_upgrade_database,
        environment_name="QUANTLAB_P5_TEST_DIRECT_DATABASE_URL",
    )
    for revision in REVISION_CHAIN[1:-1]:
        run_upgrade(
            direct_upgrade_database,
            revision,
            environment_name="QUANTLAB_P5_TEST_DIRECT_DATABASE_URL",
        )
    with direct_upgrade_database.connect() as connection:
        _seed_core(connection)
        connection.execute(
            text(
                "INSERT INTO paper_strategy_positions VALUES "
                "('acct-1', 'run-1', 'inst-1', 10, 0, 'NaN', 1, :now)"
            ),
            {"now": NOW},
        )
        connection.commit()
        before = _catalog_snapshot(connection)

    with pytest.raises(SQLAlchemyError) as failure:
        run_upgrade(
            direct_upgrade_database,
            "0011_numeric_finite_checks",
            environment_name="QUANTLAB_P5_TEST_DIRECT_DATABASE_URL",
        )
    assert getattr(failure.value.orig, "sqlstate", None) == "23514"
    diagnostic = getattr(failure.value.orig, "diag", None)
    assert getattr(diagnostic, "constraint_name", None) == (
        "ck_paper_strategy_positions_cost_basis_finite"
    )
    with direct_upgrade_database.connect() as connection:
        assert current_revision(connection) == "0010_operational_indexes"
        assert _catalog_snapshot(connection) == before
        assert (
            connection.execute(
                text(
                    "SELECT cost_basis::text FROM paper_strategy_positions "
                    "WHERE account_id = 'acct-1' AND strategy_run_id = 'run-1' "
                    "AND instrument_id = 'inst-1'"
                )
            ).scalar_one()
            == "NaN"
        )
        assert not any(
            check["name"].endswith("_finite")
            for raw_table in _catalog_snapshot(connection).values()
            for check in cast(dict[str, Any], raw_table)["check_constraints"]
        )
