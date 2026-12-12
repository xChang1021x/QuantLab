"""Cross-process reproducibility test for the persistence identity adapter."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path


def test_persistence_reproducibility_script_completes_without_database() -> None:
    """Equivalent child processes produce identical bytes and digest."""

    root = Path(__file__).resolve().parents[2]
    completed = subprocess.run(
        [sys.executable, "scripts/verify_persistence_reproducibility.py"],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr or completed.stdout
    report = json.loads(completed.stdout)
    assert report["verification_status"] == "passed"
    assert report["equivalent_processes_match"] is True
    assert report["changed_content_differs"] is True
    assert report["changed_array_order_differs"] is True
    assert report["changed_domain_differs"] is True
