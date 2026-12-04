"""Verify cross-process backtest reproducibility and result completeness."""

from __future__ import annotations

import json
import platform
import subprocess
import sys
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

SCRIPT_PATH = Path(__file__).resolve()
REPOSITORY_ROOT = SCRIPT_PATH.parents[1]
if str(REPOSITORY_ROOT) not in sys.path:
    sys.path.insert(0, str(REPOSITORY_ROOT))

from quant_core.backtesting.costs import BasisPointSlippage, PerShareCommission  # noqa: E402
from quant_core.backtesting.reproducibility import (  # noqa: E402
    build_result_summary,
    canonical_json,
    compare_result_summaries,
)
from quant_core.backtesting.runner import (  # noqa: E402
    BacktestRun,
    BacktestRunner,
    BacktestRunnerInput,
)
from quant_core.research.datasets import InMemoryResearchDataset  # noqa: E402
from quant_core.strategies.metadata import StrategyParameters  # noqa: E402
from tests.integration.test_backtest_runner import _inputs  # noqa: E402

VARIANTS = (
    "strategy_parameters",
    "data_version",
    "commission",
    "slippage",
    "valuation_config",
    "engine_version",
    "ledger_policy",
)


def main() -> int:
    """Run two base child processes and a configuration variation matrix."""

    if len(sys.argv) > 1 and sys.argv[1] == "--child":
        variant = sys.argv[2] if len(sys.argv) > 2 else "base"
        inputs = _inputs_for_variant(variant)
        print(canonical_json(build_result_summary(_run(inputs))))
        return 0

    failures: list[dict[str, str]] = []
    first = _invoke_child("process_a", "base", failures)
    second = _invoke_child("process_b", "base", failures)
    comparisons: dict[str, bool] = {}
    result_ids_distinct = False
    variations: list[dict[str, object]] = []
    if first is not None and second is not None:
        comparisons = compare_result_summaries(first, second)
        result_ids_distinct = first.get("result_id") != second.get("result_id")
        for variant in VARIANTS:
            changed = _invoke_child(variant, variant, failures)
            if changed is None:
                continue
            field_equal = compare_result_summaries(first, changed)
            variations.append(
                {
                    "name": variant,
                    "run_fingerprint_changed": first.get("run_fingerprint")
                    != changed.get("run_fingerprint"),
                    "result_digest_changed": first.get("result_digest")
                    != changed.get("result_digest"),
                    "changed_result_fields": {
                        field: not equal for field, equal in field_equal.items()
                    },
                }
            )

    variation_fingerprints_valid = len(variations) == len(VARIANTS) and all(
        bool(item["run_fingerprint_changed"]) for item in variations
    )
    report = {
        "schema_version": "1.0.0",
        "verification_status": (
            "passed"
            if first is not None
            and second is not None
            and all(comparisons.values())
            and result_ids_distinct
            and variation_fingerprints_valid
            and not failures
            else "failed"
        ),
        "runs": [
            _run_identity_summary("process_a", first),
            _run_identity_summary("process_b", second),
        ],
        "comparisons": {
            **comparisons,
            "result_ids_distinct": result_ids_distinct,
        },
        "configuration_variations": variations,
        "environment": {
            "python_version": platform.python_version(),
            "python_implementation": platform.python_implementation(),
            "engine_version": None if first is None else first.get("engine_version"),
            "dependency_lock": None,
        },
        "failures": failures,
    }
    print(json.dumps(report, ensure_ascii=True, indent=2, sort_keys=True))
    return 0 if report["verification_status"] == "passed" else 1


def _run(inputs: BacktestRunnerInput) -> BacktestRun:
    """Run one isolated pure-Python backtest input."""

    return BacktestRunner(inputs).run()


def _inputs_for_variant(variant: str) -> BacktestRunnerInput:
    """Create one deterministic input variant without changing production rules."""

    inputs, _ = _inputs()
    config = inputs.config
    if variant == "base":
        return inputs
    if variant == "strategy_parameters":
        strategy = replace(
            config.strategy,
            parameters=StrategyParameters.from_mapping({"case": "repro-variant"}),
        )
        return replace(inputs, config=replace(config, strategy=strategy))
    if variant == "data_version":
        bars = tuple(
            replace(
                bar,
                close=bar.close + Decimal("0.01"),
                high=max(bar.high, bar.close + Decimal("0.01")),
                metadata=replace(bar.metadata, data_version="runner-v2"),
            )
            for bar in inputs.bars
        )
        dataset = InMemoryResearchDataset("runner-fixture", "runner-v2", bars)
        events = tuple(
            replace(event, source=replace(event.source, data_version="runner-v2"))
            for event in inputs.opening_events
        )
        prices = tuple(
            replace(price, data_identity="runner-v2")
            for price in inputs.valuation_prices
        )
        return replace(
            inputs,
            config=replace(config, data_version="runner-v2"),
            dataset=dataset,
            bars=bars,
            opening_events=events,
            valuation_prices=prices,
        )
    if variant == "commission":
        commission = PerShareCommission(Decimal("0"), Decimal("2"), "USD")
        return replace(
            inputs,
            config=replace(config, commission_model=commission.identity),
            commission_model=commission,
        )
    if variant == "slippage":
        slippage = BasisPointSlippage(Decimal("5"))
        return replace(
            inputs,
            config=replace(config, slippage_model=slippage.identity),
            slippage_model=slippage,
        )
    if variant == "valuation_config":
        valuation_config = replace(
            config.valuation_config,
            max_price_age=timedelta(minutes=30),
        )
        return replace(inputs, config=replace(config, valuation_config=valuation_config))
    if variant == "engine_version":
        return replace(inputs, config=replace(config, engine_version="0.1.1"))
    if variant == "ledger_policy":
        policy = replace(config.ledger_policy, version="1.0.1")
        return replace(inputs, config=replace(config, ledger_policy=policy))
    raise ValueError(f"unknown reproducibility variant: {variant}")


def _invoke_child(
    label: str,
    variant: str,
    failures: list[dict[str, str]],
) -> dict[str, object] | None:
    """Run one independent Python process and parse exactly one JSON summary."""

    completed = subprocess.run(
        [sys.executable, str(SCRIPT_PATH), "--child", variant],
        cwd=REPOSITORY_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    if completed.returncode != 0:
        failures.append(
            {
                "label": label,
                "message": completed.stderr.strip() or "child process failed",
            }
        )
        return None
    try:
        parsed = json.loads(completed.stdout)
    except json.JSONDecodeError as exc:
        failures.append({"label": label, "message": f"invalid child JSON: {exc}"})
        return None
    if not isinstance(parsed, dict):
        failures.append({"label": label, "message": "child output is not a JSON object"})
        return None
    return parsed


def _run_identity_summary(label: str, summary: dict[str, object] | None) -> dict[str, object]:
    """Keep report run entries small while retaining audit identities."""

    if summary is None:
        return {"label": label, "status": "failed"}
    return {
        "label": label,
        "status": "ok",
        "run_fingerprint": summary.get("run_fingerprint"),
        "result_digest": summary.get("result_digest"),
        "result_id": summary.get("result_id"),
    }


if __name__ == "__main__":
    raise SystemExit(main())
