"""Integration test for independent-process reproducibility evidence."""

import json
import subprocess
import sys
from pathlib import Path


def test_reproducibility_script_completes_without_database() -> None:
    """The verification script compares two fresh Python child processes."""

    root = Path(__file__).resolve().parents[2]
    completed = subprocess.run(
        [sys.executable, "scripts/verify_backtest_reproducibility.py"],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr or completed.stdout
    report = json.loads(completed.stdout)
    assert report["verification_status"] == "passed"
    assert report["comparisons"]["run_fingerprint"] is True
    assert report["comparisons"]["result_digest"] is True
    assert report["comparisons"]["result_ids_distinct"] is True
    for field in (
        "orders",
        "fills",
        "order_status_history",
        "ledger_entries",
        "portfolio_snapshots",
        "event_equity_curve",
        "daily_equity_curve",
        "performance_metrics",
        "trade_statistics",
        "commission",
        "slippage",
        "diagnostics",
    ):
        assert report["comparisons"][field] is True
    assert {item["name"] for item in report["configuration_variations"]} == {
        "strategy_parameters",
        "data_version",
        "commission",
        "slippage",
        "valuation_config",
        "engine_version",
        "ledger_policy",
    }
