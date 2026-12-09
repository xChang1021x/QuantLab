"""Offline security and dispatch tests for the PostgreSQL integration Harness."""

from __future__ import annotations

from unittest.mock import MagicMock, Mock, patch

import pytest
from sqlalchemy import BigInteger, Date, DateTime, Text, Time
from sqlalchemy import text as sql_text
from sqlalchemy.dialects.postgresql import TIMESTAMP
from sqlalchemy.engine import make_url
from sqlalchemy.schema import DefaultClause

from tests.integration import p5_postgresql_support as support


def _url(query: str = ""):
    return make_url(
        "postgresql+psycopg://test_user:secret@127.0.0.1:55432/"
        "quantlab_p5_migration_test_abc" + query
    )


def test_url_guard_accepts_only_owned_target() -> None:
    support.validate_url_target(
        _url(),
        expected_database="quantlab_p5_migration_test_abc",
        expected_user="test_user",
        expected_host_port=55432,
    )


@pytest.mark.parametrize(
    "url, expected_message",
    [
        (_url().set(host="remote.example"), "loopback"),
        (_url().set(port=55433), "port"),
        (_url().set(database="quantlab"), "database"),
        (_url().set(username="other"), "user"),
        (_url("?service=untrusted"), "redirection"),
    ],
)
def test_url_guard_rejects_redirect_or_identity_mismatch(url, expected_message: str) -> None:
    with pytest.raises(support.HarnessSecurityError, match=expected_message):
        support.validate_url_target(
            url,
            expected_database="quantlab_p5_migration_test_abc",
            expected_user="test_user",
            expected_host_port=55432,
        )


def _container_payload(**overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "Id": "container-full-id",
        "Name": "/quantlab-p5-migration-test-abc",
        "Config": {
            "Labels": {
                "quantlab.test_scope": "p5-05-04-02",
                "quantlab.test_resource_id": "resource-abc",
            }
        },
        "State": {"Running": True},
        "NetworkSettings": {"Ports": {"5432/tcp": [{"HostIp": "127.0.0.1", "HostPort": "55432"}]}},
    }
    payload.update(overrides)
    return payload


def test_container_guard_checks_id_label_state_and_port() -> None:
    support.validate_container_identity(
        _container_payload(),
        container_name="quantlab-p5-migration-test-abc",
        container_id="container-full-id",
        resource_id="resource-abc",
        expected_host_port=55432,
    )


@pytest.mark.parametrize(
    "mutation, message",
    [
        (lambda data: data.update(Id="other-id"), "ID"),
        (
            lambda data: data["Config"]["Labels"].update({"quantlab.test_scope": "wrong"}),
            "scope",
        ),
        (lambda data: data["State"].update(Running=False), "running"),
        (
            lambda data: data["NetworkSettings"]["Ports"].update(
                {"5432/tcp": [{"HostIp": "0.0.0.0", "HostPort": "55432"}]}
            ),
            "mapping",
        ),
    ],
)
def test_container_guard_fails_closed(mutation, message: str) -> None:
    payload = _container_payload()
    mutation(payload)
    with pytest.raises(support.HarnessSecurityError, match=message):
        support.validate_container_identity(
            payload,
            container_name="quantlab-p5-migration-test-abc",
            container_id="container-full-id",
            resource_id="resource-abc",
            expected_host_port=55432,
        )


def test_container_guard_requires_complete_id() -> None:
    with pytest.raises(support.HarnessSecurityError, match="ID"):
        support.validate_container_identity(
            _container_payload(),
            container_name="quantlab-p5-migration-test-abc",
            container_id="container-full",
            resource_id="resource-abc",
            expected_host_port=55432,
        )


def test_database_identity_guard_checks_user_database_version_and_topology() -> None:
    support.validate_identity_values(
        (
            "quantlab_p5_migration_test_abc",
            "test_user",
            "PostgreSQL 17.5 on x86_64",
            "172.18.0.2",
            5432,
        ),
        expected_database="quantlab_p5_migration_test_abc",
        expected_user="test_user",
    )


@pytest.mark.parametrize(
    "row",
    [
        ("quantlab", "test_user", "PostgreSQL 17.5", "172.18.0.2", 5432),
        ("quantlab_p5_migration_test_abc", "other", "PostgreSQL 17.5", "172.18.0.2", 5432),
        (
            "quantlab_p5_migration_test_abc",
            "test_user",
            "PostgreSQL 16.8",
            "172.18.0.2",
            5432,
        ),
        ("quantlab_p5_migration_test_abc", "test_user", "PostgreSQL 17.5", None, 5432),
    ],
)
def test_database_identity_guard_rejects_mismatch(row) -> None:
    with pytest.raises(support.HarnessSecurityError):
        support.validate_identity_values(
            row,
            expected_database="quantlab_p5_migration_test_abc",
            expected_user="test_user",
        )


def test_missing_authorization_blocks_before_engine_or_migration(monkeypatch) -> None:
    monkeypatch.delenv(support.ALLOW_DESTRUCTIVE_ENV, raising=False)
    with pytest.raises(support.HarnessSecurityError):
        support.require_destructive_authorization()


def test_docker_unavailable_is_security_failure_without_secret_output(monkeypatch) -> None:
    monkeypatch.setenv(support.TEST_CONTAINER_ENV, "owned-container")
    monkeypatch.setenv(support.TEST_CONTAINER_ID_ENV, "container-id")
    monkeypatch.setenv(support.TEST_RESOURCE_ID_ENV, "resource-id")
    with patch(
        "tests.integration.p5_postgresql_support.subprocess.run",
        side_effect=FileNotFoundError,
    ):
        with pytest.raises(support.HarnessSecurityError) as caught:
            support.inspect_owned_container()
    assert "secret" not in str(caught.value).lower()


def test_upgrade_dispatch_owns_transaction_and_revision(monkeypatch) -> None:
    monkeypatch.setenv(support.ALLOW_DESTRUCTIVE_ENV, "1")
    engine = Mock()
    connection = Mock()
    transaction = MagicMock()
    engine.begin.return_value = transaction
    transaction.__enter__.return_value = connection
    transaction.__exit__.return_value = False
    config = Mock()
    monkeypatch.setattr(support, "_verify_identity", Mock())
    monkeypatch.setattr(support, "_verify_runtime_target", Mock())
    monkeypatch.setattr(support, "alembic_config", Mock(return_value=config))
    with patch.object(support.command, "upgrade") as upgrade:
        support.run_upgrade(engine, "0007_fills_risk_events")
    engine.begin.assert_called_once_with()
    upgrade.assert_called_once_with(config, "0007_fills_risk_events")
    transaction.__exit__.assert_called_once_with(None, None, None)


def test_downgrade_dispatch_requires_authorization_and_uses_downgrade(monkeypatch) -> None:
    monkeypatch.setenv(support.ALLOW_DESTRUCTIVE_ENV, "1")
    engine = Mock()
    connection = Mock()
    transaction = MagicMock()
    engine.begin.return_value = transaction
    transaction.__enter__.return_value = connection
    config = Mock()
    monkeypatch.setattr(support, "_verify_identity", Mock())
    monkeypatch.setattr(support, "_verify_runtime_target", Mock())
    monkeypatch.setattr(support, "alembic_config", Mock(return_value=config))
    with (
        patch.object(support.command, "upgrade") as upgrade,
        patch.object(support.command, "downgrade") as downgrade,
    ):
        support.run_downgrade(engine, "0001_baseline")
    downgrade.assert_called_once_with(config, "0001_baseline")
    upgrade.assert_not_called()
    transaction.__exit__.assert_called_once_with(None, None, None)


def test_upgrade_propagates_error_and_rolls_back_transaction(monkeypatch) -> None:
    monkeypatch.setenv(support.ALLOW_DESTRUCTIVE_ENV, "1")
    engine = Mock()
    connection = Mock()
    transaction = MagicMock()
    engine.begin.return_value = transaction
    transaction.__enter__.return_value = connection
    transaction.__exit__.return_value = False
    monkeypatch.setattr(support, "_verify_identity", Mock())
    monkeypatch.setattr(support, "_verify_runtime_target", Mock())
    monkeypatch.setattr(support, "alembic_config", Mock(return_value=Mock()))
    failure = RuntimeError("migration failed")
    with patch.object(support.command, "upgrade", side_effect=failure):
        with pytest.raises(RuntimeError, match="migration failed"):
            support.run_upgrade(engine, "head")
    transaction.__exit__.assert_called_once()
    assert transaction.__exit__.call_args.args[0] is RuntimeError


def test_identity_failure_prevents_upgrade_dispatch(monkeypatch) -> None:
    monkeypatch.setenv(support.ALLOW_DESTRUCTIVE_ENV, "1")
    engine = Mock()
    connection = Mock()
    transaction = MagicMock()
    engine.begin.return_value = transaction
    transaction.__enter__.return_value = connection
    monkeypatch.setattr(
        support,
        "_verify_identity",
        Mock(side_effect=support.HarnessSecurityError("identity mismatch")),
    )
    monkeypatch.setattr(support, "_verify_runtime_target", Mock())
    with patch.object(support.command, "upgrade") as upgrade:
        with pytest.raises(support.HarnessSecurityError):
            support.run_upgrade(engine, "head")
    upgrade.assert_not_called()


def test_failed_identity_prevents_cleanup_dispatch(monkeypatch) -> None:
    engine = Mock()
    connection = Mock()
    engine.connect.return_value = MagicMock()
    engine.connect.return_value.__enter__.return_value = connection
    monkeypatch.setattr(
        support,
        "_verify_identity",
        Mock(side_effect=support.HarnessSecurityError("identity mismatch")),
    )
    monkeypatch.setattr(support, "_verify_runtime_target", Mock())
    with patch.object(support, "run_downgrade") as downgrade:
        with pytest.raises(support.HarnessSecurityError):
            support.reset_to_baseline(engine)
    downgrade.assert_not_called()


def test_reset_to_baseline_downgrades_a_head_database(monkeypatch) -> None:
    engine = Mock()
    connection = MagicMock()
    connection_context = MagicMock()
    connection_context.__enter__.return_value = connection
    engine.connect.return_value = connection_context
    monkeypatch.setattr(support, "_verify_runtime_target", Mock())
    monkeypatch.setattr(support, "_verify_identity", Mock())
    monkeypatch.setattr(
        support,
        "current_revision",
        Mock(side_effect=["0011_numeric_finite_checks", "0001_baseline"]),
    )
    monkeypatch.setattr(support, "public_tables", Mock(return_value=set()))
    with patch.object(support, "run_downgrade") as downgrade:
        support.reset_to_baseline(engine, environment_name="DIRECT_ENV")
    downgrade.assert_called_once_with(engine, "0001_baseline", environment_name="DIRECT_ENV")


def test_runtime_identity_failure_prevents_upgrade_dispatch(monkeypatch) -> None:
    monkeypatch.setattr(
        support,
        "_verify_runtime_target",
        Mock(side_effect=support.HarnessSecurityError("container identity mismatch")),
    )
    engine = Mock()
    with patch.object(support.command, "upgrade") as upgrade:
        with pytest.raises(support.HarnessSecurityError):
            support.run_upgrade(engine, "head")
    engine.begin.assert_not_called()
    upgrade.assert_not_called()


def test_runtime_identity_failure_prevents_downgrade_dispatch(monkeypatch) -> None:
    monkeypatch.setattr(
        support,
        "_verify_runtime_target",
        Mock(side_effect=support.HarnessSecurityError("container identity mismatch")),
    )
    engine = Mock()
    with patch.object(support.command, "downgrade") as downgrade:
        with pytest.raises(support.HarnessSecurityError):
            support.run_downgrade(engine, "0001_baseline")
    engine.begin.assert_not_called()
    downgrade.assert_not_called()


def test_runtime_identity_failure_prevents_reset_dispatch(monkeypatch) -> None:
    monkeypatch.setattr(
        support,
        "_verify_runtime_target",
        Mock(side_effect=support.HarnessSecurityError("container identity mismatch")),
    )
    engine = Mock()
    with patch.object(support, "run_downgrade") as downgrade:
        with pytest.raises(support.HarnessSecurityError):
            support.reset_to_baseline(engine)
    engine.connect.assert_not_called()
    downgrade.assert_not_called()


def test_prepare_verified_baseline_rechecks_state_after_reset(monkeypatch) -> None:
    engine = Mock()
    connection = MagicMock()
    connection_context = MagicMock()
    connection_context.__enter__.return_value = connection
    engine.connect.return_value = connection_context
    reset = Mock()
    identity = Mock()
    monkeypatch.setattr(support, "reset_to_baseline", reset)
    monkeypatch.setattr(support, "_verify_identity", identity)
    monkeypatch.setattr(support, "current_revision", Mock(return_value="0001_baseline"))
    support.prepare_verified_baseline(engine, environment_name="DIRECT_ENV")
    reset.assert_called_once_with(engine, environment_name="DIRECT_ENV")
    identity.assert_called_once_with(connection, environment_name="DIRECT_ENV", require_empty=True)


def test_prepare_verified_baseline_rejects_nonbaseline_revision(monkeypatch) -> None:
    engine = Mock()
    connection = MagicMock()
    connection_context = MagicMock()
    connection_context.__enter__.return_value = connection
    engine.connect.return_value = connection_context
    monkeypatch.setattr(support, "reset_to_baseline", Mock())
    monkeypatch.setattr(support, "_verify_identity", Mock())
    monkeypatch.setattr(
        support, "current_revision", Mock(return_value="0011_numeric_finite_checks")
    )
    with pytest.raises(support.HarnessSecurityError, match="verified baseline"):
        support.prepare_verified_baseline(engine)


def test_stable_schema_snapshot_is_sorted_and_catalog_only() -> None:
    left = {
        "orders": {"columns": [{"name": "order_id"}], "indexes": []},
        "accounts": {"columns": [{"name": "account_id"}], "indexes": []},
    }
    right = {
        "accounts": {"columns": [{"name": "account_id"}], "indexes": []},
        "orders": {"columns": [{"name": "order_id"}], "indexes": []},
    }
    snapshot = support.stable_schema_snapshot(left)
    assert snapshot == support.stable_schema_snapshot(right)
    assert list(snapshot) == ["accounts", "orders"]
    assert all("rows" not in table for table in snapshot.values())


def test_head_requirement_is_fail_closed() -> None:
    connection = Mock()
    with patch.object(support, "current_revision", return_value="0001_baseline"):
        with pytest.raises(support.HarnessSecurityError, match="head"):
            support.require_migration_head(connection)


def test_schema_expression_normalization_handles_defaults_and_casts() -> None:
    assert support.normalize_sql_expression("CHECK ((currency = 'USD'::bpchar))") == (
        "currency = 'USD'"
    )
    assert support.normalize_default_clause(DefaultClause(sql_text("0::bigint"))) == "0::bigint"
    assert support.normalize_default_clause(None) is None


@pytest.mark.parametrize(
    ("left", "right"),
    [
        ("TRIM(value)", "TRIM(BOTH FROM value)"),
        (
            "side IN ('buy', 'sell')",
            "side = ANY (ARRAY['buy'::text, 'sell'::text])",
        ),
        (
            "value NOT IN ('NaN'::numeric, 'Infinity'::numeric)",
            "value <> ALL (ARRAY['NaN'::numeric, 'Infinity'::numeric])",
        ),
        ("((value = 1))", "value = 1"),
        ("value IS NULL", "(value IS NULL)"),
        ("cash_balance >= 0::numeric", "cash_balance >= 0"),
        (
            "execution_gate_state = 'normal' or (a and b)",
            "execution_gate_state = 'normal' or a and b",
        ),
    ],
)
def test_schema_expression_normalization_golden_equivalences(left: str, right: str) -> None:
    assert support.normalize_sql_expression(left) == support.normalize_sql_expression(right)


@pytest.mark.parametrize(
    ("left", "right"),
    [
        ("'USD'", "'usd'"),
        ("'a  b'", "'a b'"),
        ("'a,b'", "'a,b,c'"),
        ("'a)'", "'a('"),
        ("'a( b'", "'a(b'"),
        ("'a ,b'", "'a,b'"),
        ("'a :: b'", "'a::b'"),
        ('"QuotedName"', '"quotedname"'),
        ("TRIM(BOTH FROM value)", "TRIM(LEADING FROM value)"),
        ("TRIM(value)", "TRIM('x' FROM value)"),
        ("value IN ('a')", "value NOT IN ('a')"),
        ("value = ANY (ARRAY['a'])", "value = ALL (ARRAY['a'])"),
        ("value IN ('a', 'b')", "value IN ('a', 'c')"),
        ("value IS NULL", "value IS NOT NULL"),
        ("amount::numeric", "amount::text"),
        ("'x'::varchar(2)", "'x'"),
        ("a AND (b OR c)", "(a AND b) OR c"),
        ("entry_type = 'opening_cash'", "entry_type = 'buy'"),
    ],
)
def test_schema_expression_normalization_negative_cases(left: str, right: str) -> None:
    assert support.normalize_sql_expression(left) != support.normalize_sql_expression(right)


def test_type_description_is_symmetric_and_structured() -> None:
    assert support._type_description(BigInteger()) == {"type": "BIGINT"}
    assert support._type_description(DateTime(timezone=True)) == support._type_description(
        TIMESTAMP(timezone=True)
    )
    assert support._type_description(DateTime(timezone=True)) != support._type_description(
        DateTime(timezone=False)
    )
    assert support._type_description(TIMESTAMP(precision=3)) != support._type_description(
        TIMESTAMP(precision=6)
    )
    assert support._type_description(DateTime()) != support._type_description(Date())
    assert support._type_description(DateTime()) != support._type_description(Text())
    assert support._type_description(Time(timezone=True)) != support._type_description(
        DateTime(timezone=True)
    )


@pytest.mark.parametrize(
    ("expression", "expected"),
    [
        ("instruments.exchange", "exchange"),
        ("instruments.symbol", "symbol"),
        ("'instruments.exchange'", "'instruments.exchange'"),
        ('"instruments"."exchange"', '"instruments"."exchange"'),
    ],
)
def test_index_expression_normalization_is_table_aware(
    expression: str, expected: str
) -> None:
    assert support.normalize_index_expression(expression, "instruments") == expected


@pytest.mark.parametrize(
    ("actual_name", "expected_name", "expected_difference"),
    [
        ("orders_pkey", None, False),
        ("orders_custom_pk", "orders_custom_pk", False),
        ("orders_actual_pk", "orders_expected_pk", True),
    ],
)
def test_primary_key_identity_comparison(
    actual_name: str | None, expected_name: str | None, expected_difference: bool
) -> None:
    actual = {
        "orders": {"primary_key": {"name": actual_name, "columns": ("account_id", "order_id")}}
    }
    expected = {
        "orders": {"primary_key": {"name": expected_name, "columns": ("account_id", "order_id")}}
    }
    differences = support.compare_schema_descriptions(actual, expected)
    assert bool(differences) is expected_difference


@pytest.mark.parametrize(
    ("actual_columns", "expected_columns"),
    [
        (("order_id", "account_id"), ("account_id", "order_id")),
        (("account_id",), ("account_id", "order_id")),
        ((), ("account_id", "order_id")),
    ],
)
def test_primary_key_columns_and_presence_are_not_hidden(
    actual_columns: tuple[str, ...], expected_columns: tuple[str, ...]
) -> None:
    actual = {"orders": {"primary_key": {"name": "orders_pkey", "columns": actual_columns}}}
    expected = {"orders": {"primary_key": {"name": None, "columns": expected_columns}}}
    assert support.compare_schema_descriptions(actual, expected)


def test_schema_comparison_reports_unexpected_index_and_catalog_state() -> None:
    actual = {
        "orders": {
            "indexes": [
                {
                    "name": "unexpected_idx",
                    "method": "btree",
                    "keys": ["symbol DESC"],
                    "unique": False,
                    "valid": False,
                    "ready": False,
                    "predicate": "side = 'buy'",
                }
            ]
        }
    }
    expected = {"orders": {"indexes": []}}
    differences = support.compare_schema_descriptions(actual, expected)
    assert any("indexes" in difference for difference in differences)


def test_schema_comparison_reports_fk_check_and_index_state_drift() -> None:
    actual = {
        "orders": {
            "columns": [{"name": "order_id", "type": "integer"}],
            "foreign_keys": [
                {
                    "name": "fk_orders_account",
                    "target_schema": "other",
                    "local_columns": ("account_id",),
                    "target_table": "accounts",
                    "target_columns": ("account_id",),
                    "on_delete": "CASCADE",
                    "on_update": None,
                }
            ],
            "unique_constraints": [{"name": "uq_orders_client", "columns": ["client_id"]}],
            "check_constraints": [
                {"name": "ck_orders", "expression": "quantity > 0", "validated": False}
            ],
            "indexes": [
                {
                    "name": "ix_orders",
                    "method": "btree",
                    "keys": ["order_id"],
                    "unique": False,
                    "valid": False,
                    "ready": False,
                    "predicate": None,
                }
            ],
        }
    }
    expected = {
        "orders": {
            "columns": [{"name": "order_id", "type": "bigint"}],
            "foreign_keys": [
                {
                    "name": "fk_orders_account",
                    "target_schema": "public",
                    "local_columns": ("account_id",),
                    "target_table": "accounts",
                    "target_columns": ("account_id",),
                    "on_delete": "CASCADE",
                    "on_update": None,
                }
            ],
            "unique_constraints": [],
            "check_constraints": [
                {"name": "ck_orders", "expression": "quantity > 0", "validated": True}
            ],
            "indexes": [
                {
                    "name": "ix_orders",
                    "method": "btree",
                    "keys": ["order_id"],
                    "unique": False,
                    "valid": True,
                    "ready": True,
                    "predicate": None,
                }
            ],
        }
    }
    differences = support.compare_schema_descriptions(actual, expected)
    assert any("target_schema" in difference for difference in differences)
    assert any("validated" in difference for difference in differences)
    assert any("valid" in difference or "ready" in difference for difference in differences)
    assert any("columns" in difference for difference in differences)
    assert any("unique_constraints" in difference for difference in differences)


def test_schema_comparison_reports_semantic_drift() -> None:
    actual = {"paper": {"columns": [{"name": "cash", "type": "numeric"}]}}
    expected = {"paper": {"columns": [{"name": "cash", "type": "text"}]}}
    differences = support.compare_schema_descriptions(actual, expected)
    assert differences
    assert "type" in differences[0]
