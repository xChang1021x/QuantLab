"""Verify Persistence canonical bytes and digests across child processes."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from decimal import Decimal, localcontext
from pathlib import Path
from typing import Any

from backend.app.persistence.identity import compute_persistence_digest


def _fields(reverse: bool, changed_content: bool, reverse_array: bool) -> dict[str, object]:
    """Build equivalent field mappings with deliberately different insertion order."""

    values: list[object] = [Decimal("-0.00"), False if changed_content else True]
    if reverse_array:
        values.reverse()
    items = [
        ("amount", Decimal("1.000")),
        ("nested", {"z": 2, "a": values}),
        ("text", "量化"),
    ]
    if reverse:
        items.reverse()
    return dict(items)


def _child() -> None:
    """Emit one child-process result without database or ambient time access."""

    precision = int(os.environ.get("QUANTLAB_PERSISTENCE_PRECISION", "80"))
    reverse = os.environ.get("QUANTLAB_PERSISTENCE_REVERSE", "0") == "1"
    changed_content = os.environ.get("QUANTLAB_PERSISTENCE_CHANGED", "0") == "1"
    reverse_array = os.environ.get("QUANTLAB_PERSISTENCE_REVERSE_ARRAY", "0") == "1"
    domain = os.environ.get("QUANTLAB_PERSISTENCE_DOMAIN", "reproducibility")
    with localcontext() as context:
        context.prec = precision
        result = compute_persistence_digest(
            _fields(reverse, changed_content, reverse_array), domain=domain
        )
    print(
        json.dumps(
            {
                "bytes": result.canonical_bytes.hex(),
                "digest": result.digest,
                "serializer_version": result.serializer_version,
                "identity_version": result.identity_version,
            },
            sort_keys=True,
        )
    )


def _run_child(
    *,
    seed: str,
    precision: str,
    reverse: bool,
    timezone: str,
    changed_content: bool = False,
    reverse_array: bool = False,
    domain: str = "reproducibility",
) -> dict[str, Any]:
    """Run one independent Python child with controlled process variation."""

    environment = os.environ.copy()
    environment.update(
        {
            "PYTHONHASHSEED": seed,
            "QUANTLAB_PERSISTENCE_PRECISION": precision,
            "QUANTLAB_PERSISTENCE_REVERSE": "1" if reverse else "0",
            "QUANTLAB_PERSISTENCE_CHANGED": "1" if changed_content else "0",
            "QUANTLAB_PERSISTENCE_REVERSE_ARRAY": "1" if reverse_array else "0",
            "QUANTLAB_PERSISTENCE_DOMAIN": domain,
            "TZ": timezone,
        }
    )
    completed = subprocess.run(
        [sys.executable, str(Path(__file__).resolve()), "--child"],
        capture_output=True,
        text=True,
        check=False,
        env=environment,
    )
    if completed.returncode != 0:
        raise RuntimeError(completed.stderr or completed.stdout)
    return json.loads(completed.stdout)


def main() -> int:
    """Verify equivalent inputs match and a changed ordered value differs."""

    if len(sys.argv) > 1 and sys.argv[1] == "--child":
        _child()
        return 0
    first = _run_child(seed="1", precision="6", reverse=False, timezone="UTC")
    second = _run_child(seed="987", precision="28", reverse=True, timezone="America/New_York")
    changed_content = _run_child(
        seed="987", precision="80", reverse=False, timezone="UTC", changed_content=True
    )
    changed_array = _run_child(
        seed="987", precision="80", reverse=False, timezone="UTC", reverse_array=True
    )
    changed_domain = _run_child(
        seed="987", precision="80", reverse=False, timezone="UTC", domain="other-domain"
    )
    equivalent = first["bytes"] == second["bytes"] and first["digest"] == second["digest"]
    changed_content_differs = (
        first["bytes"] != changed_content["bytes"]
        and first["digest"] != changed_content["digest"]
    )
    changed_array_order_differs = (
        first["bytes"] != changed_array["bytes"] and first["digest"] != changed_array["digest"]
    )
    changed_domain_differs = (
        first["bytes"] == changed_domain["bytes"]
        and first["digest"] != changed_domain["digest"]
    )
    verification_passed = (
        equivalent
        and changed_content_differs
        and changed_array_order_differs
        and changed_domain_differs
    )
    report = {
        "verification_status": "passed" if verification_passed else "failed",
        "equivalent_processes_match": equivalent,
        "changed_content_differs": changed_content_differs,
        "changed_array_order_differs": changed_array_order_differs,
        "changed_domain_differs": changed_domain_differs,
        "legacy_reproducibility_status": "not_run_by_persistence_script",
        "serializer_versions": sorted(
            {first["serializer_version"], second["serializer_version"]}
        ),
        "identity_versions": sorted({first["identity_version"], second["identity_version"]}),
    }
    print(json.dumps(report, sort_keys=True))
    return 0 if report["verification_status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
