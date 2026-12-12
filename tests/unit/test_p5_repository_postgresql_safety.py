"""Offline fail-closed tests for the P5 Repository runtime target."""

from __future__ import annotations

from dataclasses import replace

import pytest
from sqlalchemy.engine import make_url

from tests.integration.p5_repository_postgresql_support import (
    RUNTIME_ALLOW_ENV,
    RUNTIME_CLUSTER_ID_ENV,
    RUNTIME_CONTAINER_ENV,
    RUNTIME_CONTAINER_ID_ENV,
    RUNTIME_DATABASE_ENV,
    RUNTIME_DATABASE_NAME_ENV,
    RUNTIME_DATABASE_OID_ENV,
    RUNTIME_DATABASE_USER_ENV,
    RUNTIME_HOST_PORT_ENV,
    RUNTIME_RESOURCE_ENV,
    RUNTIME_SCOPE,
    RUNTIME_SCOPE_ENV,
    RuntimeConfig,
    RuntimeSecurityError,
    validate_container_identity,
    validate_docker_context,
    validate_runtime_environment,
    validate_runtime_url,
)


def _environment() -> dict[str, str]:
    return {
        RUNTIME_DATABASE_ENV: "postgresql+psycopg://runtime_user:secret@127.0.0.1:55432/"
        "quantlab_p5_repository_test_abc",
        RUNTIME_SCOPE_ENV: RUNTIME_SCOPE,
        RUNTIME_RESOURCE_ENV: "resource-abc",
        RUNTIME_CONTAINER_ENV: "container-abc",
        RUNTIME_CONTAINER_ID_ENV: "container-id-abc",
        RUNTIME_DATABASE_NAME_ENV: "quantlab_p5_repository_test_abc",
        RUNTIME_DATABASE_USER_ENV: "runtime_user",
        RUNTIME_HOST_PORT_ENV: "55432",
        RUNTIME_CLUSTER_ID_ENV: "cluster-abc",
        RUNTIME_DATABASE_OID_ENV: "12345",
        RUNTIME_ALLOW_ENV: "1",
    }


def _config() -> RuntimeConfig:
    values = _environment()
    return RuntimeConfig(
        url=make_url(values[RUNTIME_DATABASE_ENV]),
        scope=values[RUNTIME_SCOPE_ENV],
        resource_id=values[RUNTIME_RESOURCE_ENV],
        container_name=values[RUNTIME_CONTAINER_ENV],
        container_id=values[RUNTIME_CONTAINER_ID_ENV],
        database_name=values[RUNTIME_DATABASE_NAME_ENV],
        database_user=values[RUNTIME_DATABASE_USER_ENV],
        host_port=55432,
        cluster_id=values[RUNTIME_CLUSTER_ID_ENV],
        database_oid=12345,
    )


@pytest.mark.parametrize(
    "mutator",
    [
        lambda env: env.pop(RUNTIME_DATABASE_ENV),
        lambda env: env.__setitem__(RUNTIME_SCOPE_ENV, "p5-05-04-02"),
        lambda env: env.pop(RUNTIME_RESOURCE_ENV),
        lambda env: env.pop(RUNTIME_CONTAINER_ID_ENV),
        lambda env: env.__setitem__(RUNTIME_DATABASE_NAME_ENV, "quantlab"),
        lambda env: env.__setitem__(RUNTIME_DATABASE_USER_ENV, "postgres"),
        lambda env: env.__setitem__(RUNTIME_ALLOW_ENV, "0"),
    ],
)
def test_runtime_environment_fails_closed(mutator) -> None:
    environment = _environment()
    mutator(environment)
    with pytest.raises(RuntimeSecurityError):
        validate_runtime_environment(environment)


@pytest.mark.parametrize(
    "url",
    [
        "postgresql+psycopg://u:p@example.com:55432/quantlab_p5_repository_test_abc",
        "postgresql+psycopg://u:p@127.0.0.1:5432/quantlab_p5_repository_test_abc",
        "postgresql+psycopg://u:p@127.0.0.1:55432/quantlab_p5_repository_test_abc?host=remote",
        "postgresql+psycopg://u:p@127.0.0.1:55432/quantlab_p5_repository_test_abc?service=x",
    ],
)
def test_runtime_url_rejects_redirect_or_wrong_target(url: str) -> None:
    with pytest.raises(RuntimeSecurityError):
        validate_runtime_url(
            make_url(url),
            expected_database="quantlab_p5_repository_test_abc",
            expected_user="u",
            expected_host_port=55432,
        )


def test_runtime_url_accepts_only_explicit_loopback_target() -> None:
    validate_runtime_url(
        make_url("postgresql+psycopg://u:p@127.0.0.1:55432/quantlab_p5_repository_test_abc"),
        expected_database="quantlab_p5_repository_test_abc",
        expected_user="u",
        expected_host_port=55432,
    )


def test_docker_context_rejects_remote_or_changed_endpoint() -> None:
    valid = {"Endpoints": {"docker": {"Host": "npipe:////./pipe/dockerDesktopLinuxEngine"}}}
    validate_docker_context(valid, "desktop-linux")
    with pytest.raises(RuntimeSecurityError):
        validate_docker_context(valid, "default")
    with pytest.raises(RuntimeSecurityError):
        validate_docker_context(
            {"Endpoints": {"docker": {"Host": "ssh://remote.example"}}}, "desktop-linux"
        )


def _payload(config: RuntimeConfig) -> dict[str, object]:
    return {
        "Id": config.container_id,
        "Name": f"/{config.container_name}",
        "Image": "sha256:image-id",
        "Config": {
            "Labels": {
                "quantlab.test_scope": RUNTIME_SCOPE,
                "quantlab.test_resource_id": config.resource_id,
            }
        },
        "State": {"Running": True},
        "NetworkSettings": {"Ports": {"5432/tcp": [{"HostIp": "127.0.0.1", "HostPort": "55432"}]}},
        "Mounts": [],
        "HostConfig": {
            "Tmpfs": {"/var/lib/postgresql/data": "rw,noexec,nosuid"}
        },
    }


@pytest.mark.parametrize(
    "mutator",
    [
        lambda payload: payload.__setitem__("Id", "other-id"),
        lambda payload: payload["Config"]["Labels"].__setitem__(
            "quantlab.test_scope", "p5-05-04-02"
        ),
        lambda payload: payload["Config"]["Labels"].__setitem__(
            "quantlab.test_resource_id", "other-resource"
        ),
        lambda payload: payload["State"].__setitem__("Running", False),
        lambda payload: payload["NetworkSettings"]["Ports"].__setitem__(
            "5432/tcp", [{"HostIp": "0.0.0.0", "HostPort": "55432"}]
        ),
        lambda payload: payload["HostConfig"]["Tmpfs"].__setitem__(
            "/var/lib/postgresql/data", "rw"
        ),
    ],
)
def test_container_identity_guard_rejects_unsafe_payload(mutator) -> None:
    config = _config()
    payload = _payload(config)
    mutator(payload)
    with pytest.raises(RuntimeSecurityError):
        validate_container_identity(
            payload,
            container_name=config.container_name,
            container_id=config.container_id,
            resource_id=config.resource_id,
            image_id="sha256:image-id",
            host_port=config.host_port,
        )


def test_container_identity_guard_accepts_owned_payload() -> None:
    config = _config()
    validate_container_identity(
        _payload(config),
        container_name=config.container_name,
        container_id=config.container_id,
        resource_id=config.resource_id,
        image_id="sha256:image-id",
        host_port=config.host_port,
    )


def test_runtime_config_is_immutable() -> None:
    config = _config()
    with pytest.raises(AttributeError):
        config.host_port = 5432  # type: ignore[misc]
    assert replace(config, host_port=55433).host_port == 55433
