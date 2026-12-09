"""Create and verify an isolated PostgreSQL 17 test resource on demand.

This script is intentionally not executed by the normal test suite. It creates
no Docker resource unless invoked explicitly by a human after Docker Desktop
is available. Credentials exist only in the child-process environment.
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

ROOT = Path(__file__).parents[1]
SCOPE = "p5-05-04-02"
IMAGE = "postgres:17"


def _run(
    args: list[str],
    *,
    env: dict[str, str] | None = None,
    timeout: float = 30,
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


def _docker_json(container_name: str) -> dict[str, Any] | None:
    result = _run(["docker", "inspect", "--format", "{{json .}}", container_name])
    if result.returncode != 0:
        stderr = result.stderr.lower()
        if "no such object" in stderr or "no such container" in stderr:
            return None
        raise RuntimeError("Docker identity inspection was unavailable")
    try:
        payload = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise RuntimeError("Docker inspect returned invalid identity data") from exc
    if not isinstance(payload, dict):
        raise RuntimeError("Docker inspect returned invalid identity data")
    return {str(key): value for key, value in payload.items()}


def _port(container_name: str) -> int:
    result = _run(["docker", "port", container_name, "5432/tcp"])
    if result.returncode != 0:
        raise RuntimeError("could not read the owned PostgreSQL port mapping")
    mapping = result.stdout.strip().splitlines()
    if len(mapping) != 1 or not mapping[0].startswith("127.0.0.1:"):
        raise RuntimeError("PostgreSQL mapping is not loopback-only")
    return int(mapping[0].rsplit(":", maxsplit=1)[1])


def _wait_ready(container_name: str, user: str, database: str) -> None:
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        try:
            result = _run(
                ["docker", "exec", container_name, "pg_isready", "-U", user, "-d", database],
                timeout=5,
            )
        except subprocess.TimeoutExpired:
            time.sleep(2)
            continue
        if result.returncode == 0:
            return
        time.sleep(2)
    raise RuntimeError("PostgreSQL 17 container did not become ready within 60 seconds")


def _verify_owned_container(
    payload: dict[str, Any],
    *,
    container_name: str,
    container_id: str,
    resource_id: str,
    host_port: int,
) -> None:
    actual_id = str(payload.get("Id", ""))
    actual_name = str(payload.get("Name", "")).lstrip("/")
    labels = payload.get("Config", {}).get("Labels", {})
    ports = payload.get("NetworkSettings", {}).get("Ports", {}).get("5432/tcp") or []
    if (
        actual_id != container_id
        or actual_name != container_name
        or labels.get("quantlab.test_scope") != SCOPE
        or labels.get("quantlab.test_resource_id") != resource_id
        or payload.get("State", {}).get("Running") is not True
        or ("127.0.0.1", str(host_port))
        not in {(item.get("HostIp"), item.get("HostPort")) for item in ports}
    ):
        raise RuntimeError("owned PostgreSQL container identity verification failed")


def cleanup_owned_container(
    container_name: str,
    *,
    container_id: str,
    resource_id: str,
    host_port: int,
) -> None:
    """Remove only a currently verified container and prove removal completed."""

    payload = _docker_json(container_name)
    if payload is None:
        raise RuntimeError("owned PostgreSQL container could not be inspected before cleanup")
    _verify_owned_container(
        payload,
        container_name=container_name,
        container_id=container_id,
        resource_id=resource_id,
        host_port=host_port,
    )
    result = _run(["docker", "rm", "--force", container_name])
    if result.returncode != 0:
        raise RuntimeError("owned PostgreSQL container removal failed")
    if _docker_json(container_name) is not None:
        raise RuntimeError("owned PostgreSQL container still exists after cleanup")


def main() -> int:
    """Run opt-in PostgreSQL migration tests and clean only owned resources."""

    if _run(["docker", "info"]).returncode != 0:
        print("Docker Engine unavailable; no PostgreSQL test resource was created.")
        return 2

    suffix = secrets.token_hex(8)
    resource_id = f"p5-{suffix}"
    container_name = f"quantlab-p5-migration-test-{suffix}"
    database = f"quantlab_p5_migration_test_{suffix}"
    direct_database = f"quantlab_p5_migration_test_direct_{suffix}"
    user = f"qlab_test_{suffix}"
    password = secrets.token_urlsafe(32)
    child_env = os.environ.copy()
    child_env.update(
        {
            "POSTGRES_DB": database,
            "POSTGRES_USER": user,
            "POSTGRES_PASSWORD": password,
        }
    )
    container_id: str | None = None
    host_port: int | None = None
    exit_code = 1
    try:
        result = _run(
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
                "--publish",
                "127.0.0.1::5432",
                "--label",
                f"quantlab.test_scope={SCOPE}",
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
            env=child_env,
            timeout=180,
        )
        if result.returncode != 0:
            raise RuntimeError("could not create the isolated PostgreSQL 17 container")
        container_id = result.stdout.strip()
        host_port = _port(container_name)
        payload = _docker_json(container_name)
        if payload is None:
            raise RuntimeError("could not inspect the created PostgreSQL container")
        _verify_owned_container(
            payload,
            container_name=container_name,
            container_id=container_id,
            resource_id=resource_id,
            host_port=host_port,
        )
        _wait_ready(container_name, user, database)
        createdb = _run(["docker", "exec", container_name, "createdb", "-U", user, direct_database])
        if createdb.returncode != 0:
            raise RuntimeError("could not create the isolated direct-upgrade database")

        child_env.update(
            {
                "QUANTLAB_P5_TEST_SCOPE": SCOPE,
                "QUANTLAB_P5_TEST_CONTAINER_NAME": container_name,
                "QUANTLAB_P5_TEST_CONTAINER_ID": container_id,
                "QUANTLAB_P5_TEST_RESOURCE_ID": resource_id,
                "QUANTLAB_P5_TEST_HOST_PORT": str(host_port),
                "QUANTLAB_P5_TEST_DATABASE_NAME": database,
                "QUANTLAB_P5_TEST_DATABASE_USER": user,
                "QUANTLAB_P5_ALLOW_DESTRUCTIVE_MIGRATION_TESTS": "1",
                "QUANTLAB_P5_TEST_DATABASE_URL": (
                    f"postgresql+psycopg://{user}:{password}@127.0.0.1:{host_port}/{database}"
                ),
                "QUANTLAB_P5_TEST_DIRECT_DATABASE_NAME": direct_database,
                "QUANTLAB_P5_TEST_DIRECT_DATABASE_URL": (
                    f"postgresql+psycopg://{user}:{password}@127.0.0.1:{host_port}/{direct_database}"
                ),
            }
        )
        result = _run(
            [
                sys.executable,
                "-m",
                "pytest",
                "-m",
                "p5_migration or p5_schema",
                "-q",
            ],
            env=child_env,
            timeout=180,
        )
        sys.stdout.write(result.stdout)
        sys.stderr.write(result.stderr)
        exit_code = result.returncode
    except subprocess.TimeoutExpired:
        print("P5 PostgreSQL verification timed out; cleanup is still required.", file=sys.stderr)
        exit_code = 1
    except (OSError, RuntimeError) as exc:
        print(f"P5 PostgreSQL verification did not run: {exc}", file=sys.stderr)
    finally:
        if container_id is not None:
            try:
                cleanup_owned_container(
                    container_name,
                    container_id=container_id,
                    resource_id=resource_id,
                    host_port=host_port or 0,
                )
            except RuntimeError as exc:
                print(f"P5 PostgreSQL cleanup failed: {exc}", file=sys.stderr)
                exit_code = 1
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
