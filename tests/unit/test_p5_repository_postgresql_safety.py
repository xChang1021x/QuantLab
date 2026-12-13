"""Offline fail-closed tests for the P5 Repository runtime target."""

from __future__ import annotations

from dataclasses import replace
from subprocess import CompletedProcess
from xml.sax.saxutils import escape

import pytest
from sqlalchemy.engine import make_url

import scripts.run_p5_repository_postgresql_verification as runtime_runner
import tests.integration.p5_repository_postgresql_support as runtime_support
from scripts.run_p5_repository_postgresql_verification import (
    DockerInspectResult,
    DockerInspectStatus,
    _cleanup,
    _docker_args,
    _inspect_container,
    validate_runtime_test_report,
)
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
    RuntimeConfig,
    RuntimeSecurityError,
    validate_container_identity,
    validate_docker_context,
    validate_runtime_environment,
    validate_runtime_url,
    verify_empty_schema,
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
        RUNTIME_CONTEXT_ENV: "desktop-linux",
        RUNTIME_ENDPOINT_ENV: "npipe:////./pipe/dockerDesktopLinuxEngine",
        RUNTIME_IMAGE_ID_ENV: "sha256:image-id",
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
        docker_context=values[RUNTIME_CONTEXT_ENV],
        docker_endpoint=values[RUNTIME_ENDPOINT_ENV],
        image_id=values[RUNTIME_IMAGE_ID_ENV],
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
        "HostConfig": {"Tmpfs": {"/var/lib/postgresql/data": "rw,noexec,nosuid"}},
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


def test_runtime_environment_rejects_all_libpq_overrides() -> None:
    for key in (
        "PGHOST",
        "PGHOSTADDR",
        "PGPORT",
        "PGDATABASE",
        "PGUSER",
        "PGPASSWORD",
        "PGPASSFILE",
        "PGSERVICE",
        "PGSERVICEFILE",
        "PGOPTIONS",
        "PGSSLMODE",
    ):
        environment = _environment()
        environment[key] = "unsafe"
        with pytest.raises(RuntimeSecurityError):
            validate_runtime_environment(environment)


def test_runtime_url_requires_password_and_rejects_options() -> None:
    with pytest.raises(RuntimeSecurityError):
        validate_runtime_url(
            make_url("postgresql+psycopg://u@127.0.0.1:55432/quantlab_p5_repository_test_abc"),
            expected_database="quantlab_p5_repository_test_abc",
            expected_user="u",
            expected_host_port=55432,
        )
    with pytest.raises(RuntimeSecurityError):
        validate_runtime_url(
            make_url(
                "postgresql+psycopg://u:p@127.0.0.1:55432/"
                "quantlab_p5_repository_test_abc?options=-csearch_path=public"
            ),
            expected_database="quantlab_p5_repository_test_abc",
            expected_user="u",
            expected_host_port=55432,
        )


def test_container_identity_rejects_extra_published_port() -> None:
    config = _config()
    payload = _payload(config)
    payload["NetworkSettings"]["Ports"]["8080/tcp"] = [{"HostIp": "127.0.0.1", "HostPort": "58080"}]
    with pytest.raises(RuntimeSecurityError):
        validate_container_identity(
            payload,
            container_name=config.container_name,
            container_id=config.container_id,
            resource_id=config.resource_id,
            image_id=config.image_id,
            host_port=config.host_port,
        )


def _junit_report(tmp_path, outcomes: dict[str, str] | None = None):
    outcomes = outcomes or {}
    cases = []
    for node_id in REQUIRED_RUNTIME_TESTS:
        module, name = node_id.split("::")
        outcome = outcomes.get(name, "passed")
        suffix = ""
        if outcome == "skipped":
            suffix = '<skipped message="skipped" />'
        elif outcome == "xfail":
            suffix = '<skipped message="xfail" />'
        elif outcome == "failed":
            suffix = '<failure message="failure" />'
        elif outcome == "error":
            suffix = '<error message="error" />'
        cases.append(
            f'<testcase classname="{escape(module)}" name="{escape(name)}">{suffix}</testcase>'
        )
    report = tmp_path / "runtime.xml"
    report.write_text(
        f'<testsuite name="pytest" tests="{len(cases)}">{"".join(cases)}</testsuite>',
        encoding="utf-8",
    )
    return report


def test_structured_runtime_report_all_passed(tmp_path) -> None:
    result = validate_runtime_test_report(_junit_report(tmp_path), invocation_started_ns=0)
    assert result.required_cases_verified == len(REQUIRED_RUNTIME_TESTS)
    assert result.passed == len(REQUIRED_RUNTIME_TESTS)


@pytest.mark.parametrize(
    "outcomes",
    [
        {"test_runtime_schema_and_identity": "skipped"},
        {"test_runtime_schema_and_identity": "xfail"},
        {"test_runtime_schema_and_identity": "failed"},
        {"test_runtime_schema_and_identity": "error"},
    ],
)
def test_structured_runtime_report_rejects_non_passed_required_case(tmp_path, outcomes) -> None:
    with pytest.raises(RuntimeError):
        validate_runtime_test_report(_junit_report(tmp_path, outcomes), invocation_started_ns=0)


def test_structured_runtime_report_rejects_missing_required_node(tmp_path) -> None:
    report = _junit_report(tmp_path)
    report.write_text(
        report.read_text(encoding="utf-8").replace(
            'classname="tests.integration.test_p5_repository_runtime_fixture" '
            'name="test_runtime_schema_and_identity"',
            'classname="tests.integration.test_p5_repository_runtime_fixture" name="not_required"',
        ),
        encoding="utf-8",
    )
    with pytest.raises(RuntimeError):
        validate_runtime_test_report(report, invocation_started_ns=0)


def test_structured_runtime_report_rejects_duplicate_entry(tmp_path) -> None:
    report = _junit_report(tmp_path)
    body = report.read_text(encoding="utf-8")
    duplicate = body.replace(
        "</testsuite>",
        body.split("<testcase", 1)[1].split("</testcase>", 1)[0] + "</testcase></testsuite>",
    )
    report.write_text(duplicate, encoding="utf-8")
    with pytest.raises(RuntimeError):
        validate_runtime_test_report(report, invocation_started_ns=0)


def test_structured_runtime_report_rejects_missing_or_malformed_report(tmp_path) -> None:
    missing = tmp_path / "missing.xml"
    with pytest.raises(RuntimeError):
        validate_runtime_test_report(missing, invocation_started_ns=0)
    malformed = tmp_path / "malformed.xml"
    malformed.write_text("not xml", encoding="utf-8")
    with pytest.raises(RuntimeError):
        validate_runtime_test_report(malformed, invocation_started_ns=0)


def test_all_runtime_tests_skipped_is_not_accepted(tmp_path) -> None:
    outcomes = {node.split("::")[1]: "skipped" for node in REQUIRED_RUNTIME_TESTS}
    with pytest.raises(RuntimeError):
        validate_runtime_test_report(_junit_report(tmp_path, outcomes), invocation_started_ns=0)


def _environment_context() -> dict[str, str]:
    return {"name": "desktop-linux", "endpoint": "npipe:////./pipe/dockerDesktopLinuxEngine"}


def test_docker_command_is_pinned_to_verified_endpoint() -> None:
    assert _docker_args(_environment_context(), ["ps"]) == [
        "docker",
        "--host",
        "npipe:////./pipe/dockerDesktopLinuxEngine",
        "ps",
    ]


@pytest.mark.parametrize(
    ("returncode", "stderr", "expected"),
    [
        (0, "", DockerInspectStatus.EXISTS),
        (1, "Error: No such object: x", DockerInspectStatus.ABSENT),
        (1, "error during connect", DockerInspectStatus.FAILED),
    ],
)
def test_docker_inspection_failure_classes(monkeypatch, returncode, stderr, expected) -> None:
    payload = '{"Id":"container"}' if returncode == 0 else ""
    monkeypatch.setattr(
        "scripts.run_p5_repository_postgresql_verification._run",
        lambda *_args, **_kwargs: CompletedProcess(
            args=[], returncode=returncode, stdout=payload, stderr=stderr
        ),
    )
    result = _inspect_container(_environment_context(), "x")
    assert result.status is expected


class _FakeResult:
    def __init__(self, values):
        self.values = values

    def scalars(self):
        return self

    def all(self):
        return self.values

    def __iter__(self):
        return iter(self.values)


class _FakeConnection:
    def __init__(self, schemas=(), objects=()):
        self.schemas = schemas
        self.objects = objects

    def execute(self, statement, *_args):
        sql = str(statement)
        if "pg_class" in sql:
            return _FakeResult(self.objects)
        if "pg_namespace" in sql:
            return _FakeResult(self.schemas)
        raise AssertionError(f"unexpected SQL in preflight: {sql}")

    def rollback(self):
        return None


def test_empty_schema_preflight_accepts_only_clean_user_state(monkeypatch) -> None:
    config = _config()
    monkeypatch.setattr(runtime_support, "verify_owned_container", lambda _config: {})
    monkeypatch.setattr(runtime_support, "verify_connection_identity", lambda *_args: None)
    monkeypatch.setattr(runtime_support, "current_revision", lambda _connection: None)
    verify_empty_schema(_FakeConnection(), config)


@pytest.mark.parametrize(
    "fake",
    [_FakeConnection(schemas=("unexpected",)), _FakeConnection(objects=("rogue:r",))],
)
def test_empty_schema_preflight_rejects_unknown_objects(monkeypatch, fake) -> None:
    config = _config()
    monkeypatch.setattr(runtime_support, "verify_owned_container", lambda _config: {})
    monkeypatch.setattr(runtime_support, "verify_connection_identity", lambda *_args: None)
    monkeypatch.setattr(runtime_support, "current_revision", lambda _connection: None)
    with pytest.raises(RuntimeSecurityError):
        verify_empty_schema(fake, config)


def test_cleanup_success_checks_absence(monkeypatch) -> None:
    config = _config()
    context = _environment_context()
    payload = _payload(config)
    results = iter(
        [
            DockerInspectResult(DockerInspectStatus.EXISTS, payload),
            DockerInspectResult(DockerInspectStatus.ABSENT, None),
            DockerInspectResult(DockerInspectStatus.ABSENT, None),
        ]
    )
    monkeypatch.setattr(runtime_runner, "_verify_context", lambda: context)
    monkeypatch.setattr(runtime_runner, "_inspect_container", lambda *_args: next(results))
    monkeypatch.setattr(
        runtime_runner,
        "_run",
        lambda *_args, **_kwargs: CompletedProcess(args=[], returncode=0, stdout="", stderr=""),
    )
    _cleanup(
        context=context,
        container_id=config.container_id,
        container_name=config.container_name,
        resource_id=config.resource_id,
        image_id=config.image_id,
        host_port=config.host_port,
    )


def test_cleanup_command_failure_is_not_verified(monkeypatch) -> None:
    config = _config()
    context = _environment_context()
    payload = _payload(config)
    monkeypatch.setattr(runtime_runner, "_verify_context", lambda: context)
    monkeypatch.setattr(
        runtime_runner,
        "_inspect_container",
        lambda *_args: DockerInspectResult(DockerInspectStatus.EXISTS, payload),
    )
    monkeypatch.setattr(
        runtime_runner,
        "_run",
        lambda *_args, **_kwargs: CompletedProcess(
            args=[], returncode=1, stdout="", stderr="failed"
        ),
    )
    with pytest.raises(RuntimeError):
        _cleanup(
            context=context,
            container_id=config.container_id,
            container_name=config.container_name,
            resource_id=config.resource_id,
            image_id=config.image_id,
            host_port=config.host_port,
        )


def test_cleanup_identity_change_is_not_deleted(monkeypatch) -> None:
    config = _config()
    context = _environment_context()
    payload = _payload(config)
    payload["Config"]["Labels"]["quantlab.test_resource_id"] = "different"
    monkeypatch.setattr(runtime_runner, "_verify_context", lambda: context)
    monkeypatch.setattr(
        runtime_runner,
        "_inspect_container",
        lambda *_args: DockerInspectResult(DockerInspectStatus.EXISTS, payload),
    )
    with pytest.raises(RuntimeSecurityError):
        _cleanup(
            context=context,
            container_id=config.container_id,
            container_name=config.container_name,
            resource_id=config.resource_id,
            image_id=config.image_id,
            host_port=config.host_port,
        )


def test_cleanup_persistent_resource_is_not_verified(monkeypatch) -> None:
    config = _config()
    context = _environment_context()
    payload = _payload(config)
    results = iter(
        [
            DockerInspectResult(DockerInspectStatus.EXISTS, payload),
            DockerInspectResult(DockerInspectStatus.EXISTS, payload),
            DockerInspectResult(DockerInspectStatus.EXISTS, payload),
        ]
    )
    monkeypatch.setattr(runtime_runner, "_verify_context", lambda: context)
    monkeypatch.setattr(runtime_runner, "_inspect_container", lambda *_args: next(results))
    monkeypatch.setattr(
        runtime_runner,
        "_run",
        lambda *_args, **_kwargs: CompletedProcess(args=[], returncode=0, stdout="", stderr=""),
    )
    with pytest.raises(RuntimeError):
        _cleanup(
            context=context,
            container_id=config.container_id,
            container_name=config.container_name,
            resource_id=config.resource_id,
            image_id=config.image_id,
            host_port=config.host_port,
        )


def test_cleanup_context_failure_is_not_verified(monkeypatch) -> None:
    config = _config()
    monkeypatch.setattr(
        runtime_runner,
        "_verify_context",
        lambda: (_ for _ in ()).throw(RuntimeError("engine unavailable")),
    )
    with pytest.raises(RuntimeError):
        _cleanup(
            context=_environment_context(),
            container_id=config.container_id,
            container_name=config.container_name,
            resource_id=config.resource_id,
            image_id=config.image_id,
            host_port=config.host_port,
        )
