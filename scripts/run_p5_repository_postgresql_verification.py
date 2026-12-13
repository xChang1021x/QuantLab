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
import tempfile
import time
import xml.etree.ElementTree as ET
from dataclasses import asdict, dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any

from sqlalchemy.engine import URL

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# ruff: noqa: E402
from tests.integration.p5_repository_postgresql_support import (
    REQUIRED_RUNTIME_TESTS,
    RUNTIME_ALLOW_ENV,
    RUNTIME_CLUSTER_ID_ENV,
    RUNTIME_CONTAINER_ENV,
    RUNTIME_CONTAINER_ID_ENV,
    RUNTIME_CONTEXT_ENV,
    RUNTIME_DATABASE_ENV,
    RUNTIME_DATABASE_NAME_ENV,
    RUNTIME_DATABASE_OID_ENV,
    RUNTIME_DATABASE_USER_ENV,
    RUNTIME_ENDPOINT_ENV,
    RUNTIME_HOST_PORT_ENV,
    RUNTIME_IMAGE_ID_ENV,
    RUNTIME_RESOURCE_ENV,
    RUNTIME_SCOPE,
    RUNTIME_SCOPE_ENV,
    validate_container_identity,
    validate_docker_context,
)

IMAGE = "postgres:17"
DATABASE_PREFIX = "quantlab_p5_repository_test_"


class DockerInspectStatus(StrEnum):
    """Classify Docker inspect outcomes without treating failures as absence."""

    EXISTS = "EXISTS"
    ABSENT = "ABSENT"
    FAILED = "FAILED"
    INVALID = "INVALID"


@dataclass(frozen=True, slots=True)
class DockerInspectResult:
    status: DockerInspectStatus
    payload: dict[str, Any] | None
    diagnostic: str = ""


@dataclass(frozen=True, slots=True)
class RuntimeTestReport:
    collected: int
    passed: int
    failed: int
    errors: int
    skipped: int
    xfailed: int
    required_cases_verified: int
    optional_cases_not_verified: int


def _docker_args(context: dict[str, str], args: list[str]) -> list[str]:
    """Pin every Docker Engine command to the verified endpoint."""

    return ["docker", "--host", context["endpoint"], *args]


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


def _verify_context() -> dict[str, str]:
    if os.environ.get("DOCKER_HOST") or os.environ.get("DOCKER_CONTEXT"):
        raise RuntimeError("Docker redirection environment is set; refusing implicit endpoint use")
    current = _run(["docker", "context", "show"], timeout=10)
    if current.returncode != 0:
        raise RuntimeError("Docker context could not be determined")
    name = current.stdout.strip()
    details = _run(["docker", "context", "inspect", name], timeout=10)
    if details.returncode != 0:
        raise RuntimeError("Docker context identity could not be inspected")
    payload = json.loads(details.stdout)[0]
    validate_docker_context(payload, name)
    context = {"name": name, "endpoint": payload["Endpoints"]["docker"]["Host"]}
    engine = _run(_docker_args(context, ["version", "--format", "{{.Server.Version}}"]), timeout=20)
    if engine.returncode != 0:
        raise RuntimeError("verified Docker endpoint is unavailable")
    return context


def _image_identity(context: dict[str, str]) -> tuple[str, str | None]:
    result = _run(
        _docker_args(context, ["image", "inspect", IMAGE, "--format", "{{json .}}"]),
        timeout=20,
    )
    if result.returncode != 0:
        raise RuntimeError("postgres:17 image is unavailable")
    payload = json.loads(result.stdout)
    image_id = str(payload["Id"])
    digests = payload.get("RepoDigests") or []
    return image_id, str(digests[0]) if digests else None


def _host_port(payload: dict[str, Any]) -> int:
    ports = payload.get("NetworkSettings", {}).get("Ports", {})
    if set(ports) != {"5432/tcp"}:
        raise RuntimeError("runtime PostgreSQL port set is not exact")
    bindings = ports.get("5432/tcp") or []
    if len(bindings) != 1 or bindings[0].get("HostIp") != "127.0.0.1":
        raise RuntimeError("runtime PostgreSQL port is not a single loopback mapping")
    return int(bindings[0]["HostPort"])


def _wait_ready(context: dict[str, str], container_id: str, user: str, database: str) -> None:
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        result = _run(
            _docker_args(context, ["exec", container_id, "pg_isready", "-U", user, "-d", database]),
            timeout=5,
        )
        if result.returncode == 0:
            return
        time.sleep(2)
    raise RuntimeError("PostgreSQL 17 did not become ready within 60 seconds")


def _trusted_identity(
    context: dict[str, str], container_id: str, user: str, database: str
) -> tuple[str, int]:
    query = (
        "SELECT system_identifier::text, oid::text FROM pg_control_system(), "
        "pg_database WHERE datname=current_database();"
    )
    result = _run(
        [
            *_docker_args(context, ["exec"]),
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


def _inspect_container(context: dict[str, str], identifier: str) -> DockerInspectResult:
    """Classify one exact Docker inspect operation."""

    result = _run(
        _docker_args(context, ["inspect", "--format", "{{json .}}", identifier]), timeout=10
    )
    if result.returncode != 0:
        if "No such object" in result.stderr or "No such container" in result.stderr:
            return DockerInspectResult(DockerInspectStatus.ABSENT, None, result.stderr)
        return DockerInspectResult(DockerInspectStatus.FAILED, None, result.stderr)
    try:
        payload = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        return DockerInspectResult(DockerInspectStatus.INVALID, None, str(exc))
    if not isinstance(payload, dict):
        return DockerInspectResult(
            DockerInspectStatus.INVALID, None, "inspect payload is not an object"
        )
    return DockerInspectResult(DockerInspectStatus.EXISTS, payload)


def _resolve_unconfirmed_container(
    context: dict[str, str],
    *,
    container_name: str,
    resource_id: str,
    image_id: str,
) -> str | None:
    """Recover an exact resource after a Docker run timeout, never by prefix."""

    inspected = _inspect_container(context, container_name)
    if inspected.status is not DockerInspectStatus.EXISTS or inspected.payload is None:
        if inspected.status is DockerInspectStatus.ABSENT:
            return None
        raise RuntimeError("container ownership could not be classified after creation failure")
    payload = inspected.payload
    labels = payload.get("Config", {}).get("Labels", {})
    if (
        str(payload.get("Name", "")).lstrip("/") != container_name
        or payload.get("Id") is None
        or payload.get("Image") != image_id
        or labels.get("quantlab.test_scope") != RUNTIME_SCOPE
        or labels.get("quantlab.test_resource_id") != resource_id
    ):
        raise RuntimeError("unconfirmed container ownership could not be proven")
    return str(payload["Id"])


def _pytest_summary(output: str) -> str | None:
    """Extract a compact pytest result line without exposing test diagnostics."""

    for line in reversed(output.splitlines()):
        stripped = line.strip()
        if any(token in stripped for token in (" passed", " failed", " skipped", " error")):
            return stripped
    return None


def validate_runtime_test_report(
    report_path: Path,
    *,
    invocation_started_ns: int,
    required_tests: tuple[str, ...] = REQUIRED_RUNTIME_TESTS,
) -> RuntimeTestReport:
    """Fail closed unless this invocation ran every required test successfully."""

    if not report_path.is_file() or report_path.stat().st_mtime_ns < invocation_started_ns:
        raise RuntimeError("runtime JUnit report is missing or stale")
    try:
        root = ET.parse(report_path).getroot()
    except (ET.ParseError, OSError) as exc:
        raise RuntimeError("runtime JUnit report is malformed") from exc
    cases = root.findall(".//testcase")
    seen: set[str] = set()
    required = set(required_tests)
    required_seen: set[str] = set()
    failed = errors = skipped = xfailed = passed = 0
    for case in cases:
        node_id = f"{case.attrib.get('classname', '')}::{case.attrib.get('name', '')}"
        if node_id in seen:
            raise RuntimeError("runtime JUnit report contains duplicate test entries")
        seen.add(node_id)
        failure = case.find("failure")
        error = case.find("error")
        skip = case.find("skipped")
        if failure is not None:
            failed += 1
        elif error is not None:
            errors += 1
        elif skip is not None:
            message = (skip.attrib.get("message", "") + skip.attrib.get("type", "")).lower()
            if "xfail" in message:
                xfailed += 1
            else:
                skipped += 1
        else:
            passed += 1
        if node_id in required:
            required_seen.add(node_id)
            if failure is not None or error is not None or skip is not None:
                raise RuntimeError(f"required runtime test did not pass: {node_id}")
    missing = required - required_seen
    if missing:
        raise RuntimeError("required runtime test was not collected: " + ", ".join(sorted(missing)))
    if failed or errors or xfailed:
        raise RuntimeError("runtime required test result set is not all-passed")
    return RuntimeTestReport(
        collected=len(cases),
        passed=passed,
        failed=failed,
        errors=errors,
        skipped=skipped,
        xfailed=xfailed,
        required_cases_verified=len(required_seen),
        optional_cases_not_verified=max(0, len(cases) - len(required_seen)),
    )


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
    docker_context: str,
    docker_endpoint: str,
    image_id: str,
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
            RUNTIME_CONTEXT_ENV: docker_context,
            RUNTIME_ENDPOINT_ENV: docker_endpoint,
            RUNTIME_IMAGE_ID_ENV: image_id,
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
    host_port: int | None,
) -> None:
    if _verify_context() != context:
        raise RuntimeError("Docker context changed before cleanup")
    inspected = _inspect_container(context, container_id)
    if inspected.status is DockerInspectStatus.ABSENT:
        raise RuntimeError("owned container disappeared before verified cleanup")
    if inspected.status is not DockerInspectStatus.EXISTS or inspected.payload is None:
        raise RuntimeError("owned container inspection failed before cleanup")
    payload = inspected.payload
    validate_container_identity(
        payload,
        container_name=container_name,
        container_id=container_id,
        resource_id=resource_id,
        image_id=image_id,
        host_port=host_port,
    )
    result = _run(_docker_args(context, ["rm", "--force", container_id]), timeout=30)
    if result.returncode != 0:
        raise RuntimeError("owned PostgreSQL container removal failed")
    after_id = _inspect_container(context, container_id)
    after_name = _inspect_container(context, container_name)
    if after_id.status is not DockerInspectStatus.ABSENT:
        raise RuntimeError("owned PostgreSQL container still exists after ID cleanup")
    if after_name.status is not DockerInspectStatus.ABSENT:
        raise RuntimeError("owned PostgreSQL container still exists after cleanup")


def main() -> int:
    """Create, verify, test and safely remove one temporary PostgreSQL resource."""

    context = _verify_context()
    image_id, image_digest = _image_identity(context)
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
    runtime_report: RuntimeTestReport | None = None
    alembic_status = "NOT_STARTED"
    cleanup_status = "NOT_STARTED"
    creation_status = "NOT_ATTEMPTED"
    primary_error: str | None = None
    cleanup_error: str | None = None
    environment = _clean_child_environment()
    environment.update(
        {"POSTGRES_DB": database, "POSTGRES_USER": user, "POSTGRES_PASSWORD": password}
    )
    try:
        creation_status = "ATTEMPTED"
        created = _run(
            _docker_args(
                context,
                [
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
                    image_id,
                ],
            ),
            env=environment,
            timeout=180,
        )
        if created.returncode != 0:
            raise RuntimeError("isolated PostgreSQL 17 container creation failed")
        container_id = created.stdout.strip()
        creation_status = "CONFIRMED"
        inspected = _inspect_container(context, container_id)
        if inspected.status is not DockerInspectStatus.EXISTS or inspected.payload is None:
            raise RuntimeError("created PostgreSQL container could not be inspected")
        payload = inspected.payload
        host_port = _host_port(payload)
        validate_container_identity(
            payload,
            container_name=container_name,
            container_id=container_id,
            resource_id=resource_id,
            image_id=image_id,
            host_port=host_port,
        )
        _wait_ready(context, container_id, user, database)
        cluster_id, database_oid = _trusted_identity(context, container_id, user, database)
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
            docker_context=context["name"],
            docker_endpoint=context["endpoint"],
            image_id=image_id,
        )
        with tempfile.TemporaryDirectory(prefix="quantlab-p5-repository-runtime-") as report_dir:
            report_path = Path(report_dir) / "runtime-junit.xml"
            invocation_started_ns = time.time_ns()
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
                [
                    sys.executable,
                    "-m",
                    "pytest",
                    "-m",
                    "p5_repository_runtime",
                    "-q",
                    f"--junitxml={report_path}",
                ],
                env=runtime_environment,
                timeout=300,
            )
            runtime_output = runtime.stdout
            runtime_summary = _pytest_summary(runtime.stdout)
            try:
                runtime_report = validate_runtime_test_report(
                    report_path, invocation_started_ns=invocation_started_ns
                )
            except RuntimeError as report_error:
                diagnostics = _redact_output(
                    runtime.stdout + runtime.stderr,
                    (password, str(runtime_environment[RUNTIME_DATABASE_ENV])),
                )
                raise RuntimeError(
                    f"{report_error}; runtime diagnostics: {diagnostics[-20000:]}"
                ) from report_error
            if runtime.returncode != 0:
                diagnostics = _redact_output(
                    runtime.stdout + runtime.stderr,
                    (password, str(runtime_environment[RUNTIME_DATABASE_ENV])),
                )
                raise RuntimeError(
                    "PostgreSQL Repository runtime tests failed: " + diagnostics[-20000:]
                )
            result_status = "VERIFIED_FOR_APPROVED_RUNTIME_FIXTURE_SCOPE"
    except subprocess.TimeoutExpired as exc:
        primary_error = f"{type(exc).__name__}: Docker or child process timed out"
        try:
            container_id = container_id or _resolve_unconfirmed_container(
                context,
                container_name=container_name,
                resource_id=resource_id,
                image_id=image_id,
            )
        except (OSError, RuntimeError, ValueError) as resolve_error:
            primary_error += f"; resource resolution failed: {type(resolve_error).__name__}"
        print(f"Runtime verification failed: {primary_error}", file=sys.stderr)
    except (OSError, RuntimeError, ValueError) as exc:
        primary_error = f"{type(exc).__name__}: {exc}"
        if container_id is None:
            try:
                container_id = _resolve_unconfirmed_container(
                    context,
                    container_name=container_name,
                    resource_id=resource_id,
                    image_id=image_id,
                )
            except (OSError, RuntimeError, ValueError) as resolve_error:
                primary_error += f"; resource resolution failed: {type(resolve_error).__name__}"
        print(f"Runtime verification failed: {primary_error}", file=sys.stderr)
    finally:
        if container_id is not None:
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
                cleanup_error = f"{type(exc).__name__}: {exc}"
                print(f"Runtime cleanup failed: {type(exc).__name__}: {exc}", file=sys.stderr)
    report = {
        "verification_status": result_status,
        "cleanup_status": cleanup_status,
        "scope": RUNTIME_SCOPE,
        "creation_status": creation_status,
        "docker_context": context,
        "image": IMAGE,
        "image_id": image_id,
        "image_digest": image_digest,
        "container_id": container_id,
        "host_port": host_port,
        "runtime_tests_output_present": bool(runtime_output),
        "alembic_initialization_status": alembic_status,
        "runtime_test_summary": runtime_summary,
        "runtime_report": None if runtime_report is None else asdict(runtime_report),
        "primary_error": primary_error,
        "cleanup_error": cleanup_error,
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
