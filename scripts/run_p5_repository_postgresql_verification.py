"""Run the opt-in, isolated PostgreSQL 17 Repository runtime verification.

The runner creates one temporary, loopback-only container with tmpfs storage.
It never uses the application DATABASE_URL, never touches Docker Compose or
existing containers, and removes only the container whose full identity was
verified during this invocation.
"""

from __future__ import annotations

import json
import os
import secrets
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from sqlalchemy.engine import URL

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# ruff: noqa: E402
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
    validate_container_identity,
    validate_docker_context,
)

IMAGE = "postgres:17"
DATABASE_PREFIX = "quantlab_p5_repository_test_"


def _run(
    args: list[str], *, env: dict[str, str] | None = None, timeout: float = 30
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        args,
        cwd=ROOT,
        env=env,
        check=False,
        capture_output=True,
        text=True,
        timeout=timeout,
    )


def _docker_payload(identifier: str) -> dict[str, Any] | None:
    result = _run(["docker", "inspect", "--format", "{{json .}}", identifier], timeout=10)
    if result.returncode != 0:
        return None
    payload = json.loads(result.stdout)
    if not isinstance(payload, dict):
        raise RuntimeError("Docker inspect returned invalid identity data")
    return payload


def _verify_context() -> dict[str, str]:
    if os.environ.get("DOCKER_HOST"):
        raise RuntimeError("DOCKER_HOST is set; remote Docker redirection is not allowed")
    current = _run(["docker", "context", "show"], timeout=10)
    if current.returncode != 0:
        raise RuntimeError("Docker context could not be determined")
    name = current.stdout.strip()
    details = _run(["docker", "context", "inspect", name], timeout=10)
    if details.returncode != 0:
        raise RuntimeError("Docker context identity could not be inspected")
    payload = json.loads(details.stdout)[0]
    validate_docker_context(payload, name)
    return {"name": name, "endpoint": payload["Endpoints"]["docker"]["Host"]}


def _image_identity() -> tuple[str, str | None]:
    result = _run(["docker", "image", "inspect", IMAGE, "--format", "{{json .}}"], timeout=20)
    if result.returncode != 0:
        raise RuntimeError("postgres:17 image is unavailable")
    payload = json.loads(result.stdout)
    image_id = str(payload["Id"])
    digests = payload.get("RepoDigests") or []
    return image_id, str(digests[0]) if digests else None


def _host_port(payload: dict[str, Any]) -> int:
    bindings = payload.get("NetworkSettings", {}).get("Ports", {}).get("5432/tcp") or []
    if len(bindings) != 1 or bindings[0].get("HostIp") != "127.0.0.1":
        raise RuntimeError("runtime PostgreSQL port is not a single loopback mapping")
    return int(bindings[0]["HostPort"])


def _wait_ready(container_id: str, user: str, database: str) -> None:
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        result = _run(
            ["docker", "exec", container_id, "pg_isready", "-U", user, "-d", database],
            timeout=5,
        )
        if result.returncode == 0:
            return
        time.sleep(2)
    raise RuntimeError("PostgreSQL 17 did not become ready within 60 seconds")


def _trusted_identity(container_id: str, user: str, database: str) -> tuple[str, int]:
    query = (
        "SELECT system_identifier::text, oid::text FROM pg_control_system(), "
        "pg_database WHERE datname=current_database();"
    )
    result = _run(
        [
            "docker",
            "exec",
            container_id,
            "psql",
            "-U",
            user,
            "-d",
            database,
            "-At",
            "-F",
            "|",
            "-c",
            query,
        ],
        timeout=10,
    )
    if result.returncode != 0:
        raise RuntimeError("trusted PostgreSQL identity query failed")
    parts = result.stdout.strip().split("|")
    if len(parts) != 2 or not parts[0] or not parts[1].isdigit():
        raise RuntimeError("trusted PostgreSQL identity output was invalid")
    return parts[0], int(parts[1])


def _clean_child_environment() -> dict[str, str]:
    blocked = {
        "DATABASE_URL",
        "DOCKER_HOST",
        "DOCKER_CONTEXT",
        "QUANTLAB_P5_ALLOW_DESTRUCTIVE_MIGRATION_TESTS",
    }
    return {
        key: value
        for key, value in os.environ.items()
        if key not in blocked
        and not key.startswith("PG")
        and not key.startswith("QUANTLAB_P5_TEST_")
    }


def _redact_output(output: str, secrets_to_redact: tuple[str, ...]) -> str:
    """Return child-process diagnostics without runtime credentials."""

    redacted = output
    for secret in secrets_to_redact:
        if secret:
            redacted = redacted.replace(secret, "[REDACTED]")
    return redacted


def _pytest_summary(output: str) -> str | None:
    """Extract a compact pytest result line without exposing test diagnostics."""

    for line in reversed(output.splitlines()):
        stripped = line.strip()
        if any(token in stripped for token in (" passed", " failed", " skipped", " error")):
            return stripped
    return None


def _runtime_environment(
    *,
    container_name: str,
    container_id: str,
    resource_id: str,
    database: str,
    user: str,
    password: str,
    host_port: int,
    cluster_id: str,
    database_oid: int,
) -> dict[str, str]:
    url = URL.create(
        "postgresql+psycopg",
        username=user,
        password=password,
        host="127.0.0.1",
        port=host_port,
        database=database,
    )
    environment = _clean_child_environment()
    environment.update(
        {
            RUNTIME_DATABASE_ENV: url.render_as_string(hide_password=False),
            RUNTIME_SCOPE_ENV: RUNTIME_SCOPE,
            RUNTIME_RESOURCE_ENV: resource_id,
            RUNTIME_CONTAINER_ENV: container_name,
            RUNTIME_CONTAINER_ID_ENV: container_id,
            RUNTIME_DATABASE_NAME_ENV: database,
            RUNTIME_DATABASE_USER_ENV: user,
            RUNTIME_HOST_PORT_ENV: str(host_port),
            RUNTIME_CLUSTER_ID_ENV: cluster_id,
            RUNTIME_DATABASE_OID_ENV: str(database_oid),
            RUNTIME_ALLOW_ENV: "1",
        }
    )
    return environment


def _cleanup(
    *,
    context: dict[str, str],
    container_id: str,
    container_name: str,
    resource_id: str,
    image_id: str,
    host_port: int,
) -> None:
    if _verify_context() != context:
        raise RuntimeError("Docker context changed before cleanup")
    payload = _docker_payload(container_id)
    if payload is None:
        raise RuntimeError("owned container disappeared before verified cleanup")
    validate_container_identity(
        payload,
        container_name=container_name,
        container_id=container_id,
        resource_id=resource_id,
        image_id=image_id,
        host_port=host_port,
    )
    result = _run(["docker", "rm", "--force", container_id], timeout=30)
    if result.returncode != 0:
        raise RuntimeError("owned PostgreSQL container removal failed")
    if _docker_payload(container_id) is not None or _docker_payload(container_name) is not None:
        raise RuntimeError("owned PostgreSQL container still exists after cleanup")


def main() -> int:
    """Create, verify, test and safely remove one temporary PostgreSQL resource."""

    context = _verify_context()
    image_id, image_digest = _image_identity()
    suffix = secrets.token_hex(8)
    resource_id = f"p5-repository-{suffix}"
    container_name = f"quantlab-p5-repository-test-{suffix}"
    database = f"{DATABASE_PREFIX}{suffix}"
    user = f"qlab_repo_{suffix}"
    password = secrets.token_urlsafe(32)
    container_id: str | None = None
    host_port: int | None = None
    result_status = "FAILED_FOR_RUNTIME_VERIFICATION_SCOPE"
    runtime_output = ""
    runtime_summary: str | None = None
    alembic_status = "NOT_STARTED"
    cleanup_status = "NOT_STARTED"
    environment = _clean_child_environment()
    environment.update(
        {"POSTGRES_DB": database, "POSTGRES_USER": user, "POSTGRES_PASSWORD": password}
    )
    try:
        created = _run(
            [
                "docker",
                "run",
                "--detach",
                "--rm",
                "--name",
                container_name,
                "--memory",
                "1g",
                "--cpus",
                "1",
                "--tmpfs",
                "/var/lib/postgresql/data:rw,noexec,nosuid",
                "--publish",
                "127.0.0.1::5432",
                "--label",
                f"quantlab.test_scope={RUNTIME_SCOPE}",
                "--label",
                f"quantlab.test_resource_id={resource_id}",
                "--env",
                "POSTGRES_DB",
                "--env",
                "POSTGRES_USER",
                "--env",
                "POSTGRES_PASSWORD",
                IMAGE,
            ],
            env=environment,
            timeout=180,
        )
        if created.returncode != 0:
            raise RuntimeError("isolated PostgreSQL 17 container creation failed")
        container_id = created.stdout.strip()
        payload = _docker_payload(container_id)
        if payload is None:
            raise RuntimeError("created PostgreSQL container could not be inspected")
        host_port = _host_port(payload)
        validate_container_identity(
            payload,
            container_name=container_name,
            container_id=container_id,
            resource_id=resource_id,
            image_id=image_id,
            host_port=host_port,
        )
        _wait_ready(container_id, user, database)
        cluster_id, database_oid = _trusted_identity(container_id, user, database)
        runtime_environment = _runtime_environment(
            container_name=container_name,
            container_id=container_id,
            resource_id=resource_id,
            database=database,
            user=user,
            password=password,
            host_port=host_port,
            cluster_id=cluster_id,
            database_oid=database_oid,
        )
        initialize = _run(
            [
                sys.executable,
                "-m",
                "tests.integration.p5_repository_postgresql_support",
                "--initialize",
            ],
            env=runtime_environment,
            timeout=180,
        )
        if initialize.returncode != 0:
            diagnostics = _redact_output(
                initialize.stdout + initialize.stderr,
                (password, str(runtime_environment[RUNTIME_DATABASE_ENV])),
            )
            raise RuntimeError("runtime Alembic initialization failed: " + diagnostics[-20000:])
        alembic_status = "VERIFIED"
        runtime = _run(
            [sys.executable, "-m", "pytest", "-m", "p5_repository_runtime", "-q"],
            env=runtime_environment,
            timeout=300,
        )
        runtime_output = runtime.stdout
        runtime_summary = _pytest_summary(runtime.stdout)
        if runtime.returncode != 0:
            diagnostics = _redact_output(
                runtime.stdout + runtime.stderr,
                (password, str(runtime_environment[RUNTIME_DATABASE_ENV])),
            )
            raise RuntimeError(
                "PostgreSQL Repository runtime tests failed: " + diagnostics[-20000:]
            )
        result_status = "VERIFIED_FOR_APPROVED_RUNTIME_FIXTURE_SCOPE"
    except (OSError, RuntimeError, subprocess.TimeoutExpired, ValueError) as exc:
        print(f"Runtime verification failed: {type(exc).__name__}: {exc}", file=sys.stderr)
    finally:
        if container_id is not None and host_port is not None:
            try:
                _cleanup(
                    context=context,
                    container_id=container_id,
                    container_name=container_name,
                    resource_id=resource_id,
                    image_id=image_id,
                    host_port=host_port,
                )
                cleanup_status = "VERIFIED"
            except (OSError, RuntimeError, subprocess.TimeoutExpired, ValueError) as exc:
                cleanup_status = f"FAILED: {type(exc).__name__}"
                result_status = "FAILED_FOR_RUNTIME_VERIFICATION_SCOPE"
                print(f"Runtime cleanup failed: {type(exc).__name__}: {exc}", file=sys.stderr)
    report = {
        "verification_status": result_status,
        "cleanup_status": cleanup_status,
        "scope": RUNTIME_SCOPE,
        "docker_context": context,
        "image": IMAGE,
        "image_id": image_id,
        "image_digest": image_digest,
        "container_id": container_id,
        "host_port": host_port,
        "runtime_tests_output_present": bool(runtime_output),
        "alembic_initialization_status": alembic_status,
        "runtime_test_summary": runtime_summary,
        "credentials_redacted": True,
    }
    print(json.dumps(report, sort_keys=True))
    return (
        0
        if result_status == "VERIFIED_FOR_APPROVED_RUNTIME_FIXTURE_SCOPE"
        and cleanup_status == "VERIFIED"
        else 1
    )


if __name__ == "__main__":
    raise SystemExit(main())
