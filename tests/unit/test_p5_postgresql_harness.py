"""Offline security and dispatch tests for the PostgreSQL integration Harness."""

from __future__ import annotations

from unittest.mock import MagicMock, Mock, patch

import pytest
from sqlalchemy import text as sql_text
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
        "NetworkSettings": {
            "Ports": {"5432/tcp": [{"HostIp": "127.0.0.1", "HostPort": "55432"}]}
        },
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
    with patch.object(support.command, "upgrade") as upgrade, patch.object(
        support.command, "downgrade"
    ) as downgrade:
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


def test_head_requirement_is_fail_closed() -> None:
    connection = Mock()
    with patch.object(support, "current_revision", return_value="0001_baseline"):
        with pytest.raises(support.HarnessSecurityError, match="head"):
            support.require_migration_head(connection)


def test_schema_expression_normalization_handles_defaults_and_casts() -> None:
    assert support.normalize_sql_expression("CHECK ((currency = 'USD'::bpchar))") == (
        "(currency = 'usd')"
    )
    assert support.normalize_default_clause(DefaultClause(sql_text("0::bigint"))) == "0"
    assert support.normalize_default_clause(None) is None


def test_schema_comparison_reports_semantic_drift() -> None:
    actual = {"paper": {"columns": [{"name": "cash", "type": "numeric"}]}}
    expected = {"paper": {"columns": [{"name": "cash", "type": "text"}]}}
    differences = support.compare_schema_descriptions(actual, expected)
    assert differences
    assert "type" in differences[0]
