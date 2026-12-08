"""Offline safety tests for the opt-in PostgreSQL Docker verification script."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

from scripts import run_p5_postgresql_migration_verification as verification


def _payload() -> dict[str, object]:
    return {
        "Id": "container-full-id",
        "Name": "/owned-container",
        "Config": {
            "Labels": {
                "quantlab.test_scope": verification.SCOPE,
                "quantlab.test_resource_id": "resource-1",
            }
        },
        "State": {"Running": True},
        "NetworkSettings": {
            "Ports": {"5432/tcp": [{"HostIp": "127.0.0.1", "HostPort": "55432"}]}
        },
    }


def _cleanup(**kwargs: object) -> None:
    verification.cleanup_owned_container(
        "owned-container",
        container_id="container-full-id",
        resource_id="resource-1",
        host_port=55432,
        **kwargs,
    )


def test_cleanup_verifies_then_removes_and_confirms_absence() -> None:
    run = Mock(return_value=SimpleNamespace(returncode=0, stderr=""))
    with patch.object(verification, "_docker_json", side_effect=[_payload(), None]), patch.object(
        verification, "_run", run
    ):
        _cleanup()
    run.assert_called_once_with(["docker", "rm", "--force", "owned-container"])


def test_cleanup_fails_when_remove_command_fails() -> None:
    with patch.object(verification, "_docker_json", return_value=_payload()), patch.object(
        verification,
        "_run",
        return_value=SimpleNamespace(returncode=1, stderr="remove failed"),
    ):
        with pytest.raises(RuntimeError, match="removal failed"):
            _cleanup()


def test_cleanup_refuses_changed_identity() -> None:
    changed = _payload()
    changed["Id"] = "different-container"
    run = Mock()
    with patch.object(verification, "_docker_json", return_value=changed), patch.object(
        verification, "_run", run
    ):
        with pytest.raises(RuntimeError, match="identity"):
            _cleanup()
    run.assert_not_called()


def test_cleanup_fails_if_container_remains_after_remove() -> None:
    with patch.object(
        verification, "_docker_json", side_effect=[_payload(), _payload()]
    ), patch.object(
        verification,
        "_run",
        return_value=SimpleNamespace(returncode=0, stderr=""),
    ):
        with pytest.raises(RuntimeError, match="still exists"):
            _cleanup()


def test_cleanup_fails_closed_when_docker_engine_is_unavailable() -> None:
    with patch.object(
        verification, "_docker_json", side_effect=RuntimeError("Docker identity inspection")
    ), patch.object(verification, "_run") as run:
        with pytest.raises(RuntimeError, match="inspection"):
            _cleanup()
    run.assert_not_called()
