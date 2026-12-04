"""Immutable backtest result assembly and deterministic result digests."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import datetime, timedelta

from quant_core.backtesting.analytics import (
    DailyEquityPoint,
    EventEquityPoint,
    PerformanceMetrics,
    calculate_performance,
)
from quant_core.backtesting.benchmark import (
    BenchmarkResult,
    BenchmarkSample,
    calculate_benchmark,
)
from quant_core.backtesting.identity import BacktestResultId, BacktestRunIdentity
from quant_core.backtesting.ledger import LedgerEntry
from quant_core.backtesting.trade_stats import (
    CostStatistics,
    TradeStatistics,
    calculate_cost_statistics,
    calculate_trade_statistics,
)
from quant_core.strategies.metadata import StrategyRunIdentity


@dataclass(frozen=True, slots=True)
class BacktestResult:
    """Immutable result envelope independent of databases and API layers."""

    result_id: BacktestResultId
    run_fingerprint: str
    strategy_run_identity: StrategyRunIdentity
    engine_version: str
    event_equity_curve: tuple[EventEquityPoint, ...]
    daily_equity_curve: tuple[DailyEquityPoint, ...]
    performance: PerformanceMetrics
    trade_statistics: TradeStatistics
    cost_statistics: CostStatistics
    benchmark: BenchmarkResult | None
    diagnostics: tuple[str, ...]
    limitations: tuple[str, ...]
    result_digest: str

    def __post_init__(self) -> None:
        """Validate result identity and the immutable result envelope."""

        if self.result_id.run_fingerprint != self.run_fingerprint:
            raise ValueError("result ID must reference the result run fingerprint")
        if not re.fullmatch(r"[0-9a-f]{64}", self.run_fingerprint):
            raise ValueError("run_fingerprint must be a lowercase SHA-256 hex digest")
        if not re.fullmatch(r"[0-9a-f]{64}", self.result_digest):
            raise ValueError("result_digest must be a lowercase SHA-256 hex digest")
        engine_version = self.engine_version.strip()
        if not engine_version:
            raise ValueError("engine_version must not be empty")
        _validate_event_curve(self.event_equity_curve)
        object.__setattr__(self, "engine_version", engine_version)

    @classmethod
    def build(
        cls,
        *,
        run_identity: BacktestRunIdentity,
        strategy_run_identity: StrategyRunIdentity,
        event_equity_curve: tuple[EventEquityPoint, ...],
        daily_equity_curve: tuple[DailyEquityPoint, ...],
        ledger_entries: tuple[LedgerEntry, ...],
        benchmark_samples: tuple[BenchmarkSample, ...] = (),
        diagnostics: tuple[str, ...] = (),
        limitations: tuple[str, ...] = (),
        result_id: BacktestResultId | None = None,
    ) -> BacktestResult:
        """Assemble metrics and a digest from deterministic simulation outputs."""

        configuration = run_identity.configuration
        if strategy_run_identity.strategy != configuration.strategy:
            raise ValueError("strategy run identity does not match backtest configuration")
        if strategy_run_identity.dataset_id != configuration.dataset_id:
            raise ValueError("strategy run identity dataset does not match configuration")
        if strategy_run_identity.data_version != configuration.data_version:
            raise ValueError("strategy run identity data version does not match configuration")
        _validate_event_curve(event_equity_curve)
        performance = calculate_performance(
            daily_equity_curve,
            config=configuration.performance_config,
        )
        trade_statistics = calculate_trade_statistics(ledger_entries)
        cost_statistics = calculate_cost_statistics(
            ledger_entries,
            initial_capital=configuration.initial_capital,
        )
        benchmark = None
        if configuration.benchmark_config is not None:
            benchmark = calculate_benchmark(
                daily_equity_curve,
                benchmark_samples,
                config=configuration.benchmark_config,
                performance_config=configuration.performance_config,
                strategy_total_return=performance.total_return,
            )
        elif benchmark_samples:
            raise ValueError("benchmark samples require a benchmark configuration")

        digest = _result_digest(
            run_identity=run_identity,
            strategy_run_identity=strategy_run_identity,
            engine_version=configuration.engine_version,
            event_equity_curve=event_equity_curve,
            daily_equity_curve=daily_equity_curve,
            ledger_entries=ledger_entries,
            performance=performance,
            trade_statistics=trade_statistics,
            cost_statistics=cost_statistics,
            benchmark=benchmark,
            benchmark_samples=benchmark_samples,
            diagnostics=diagnostics,
            limitations=limitations,
        )
        identity = result_id or BacktestResultId.create(run_identity.run_fingerprint)
        return cls(
            result_id=identity,
            run_fingerprint=run_identity.run_fingerprint,
            strategy_run_identity=strategy_run_identity,
            engine_version=configuration.engine_version,
            event_equity_curve=event_equity_curve,
            daily_equity_curve=daily_equity_curve,
            performance=performance,
            trade_statistics=trade_statistics,
            cost_statistics=cost_statistics,
            benchmark=benchmark,
            diagnostics=diagnostics,
            limitations=limitations,
            result_digest=digest,
        )


def _result_digest(
    *,
    run_identity: BacktestRunIdentity,
    strategy_run_identity: StrategyRunIdentity,
    engine_version: str,
    event_equity_curve: tuple[EventEquityPoint, ...],
    daily_equity_curve: tuple[DailyEquityPoint, ...],
    ledger_entries: tuple[LedgerEntry, ...],
    performance: PerformanceMetrics,
    trade_statistics: TradeStatistics,
    cost_statistics: CostStatistics,
    benchmark: BenchmarkResult | None,
    benchmark_samples: tuple[BenchmarkSample, ...],
    diagnostics: tuple[str, ...],
    limitations: tuple[str, ...],
) -> str:
    """Hash deterministic result content while excluding the random result ID."""

    payload: dict[str, object] = {
        "cost_statistics": cost_statistics.canonical_mapping(),
        "daily_equity_curve": tuple(
            {
                "as_of": point.as_of.isoformat(),
                "complete": point.complete,
                "diagnostics": point.diagnostics,
                "equity": format(point.equity, "f"),
                "snapshot_id": point.snapshot_id,
                "trading_day": point.trading_day.isoformat(),
                "valuation_status": point.valuation_status.value,
            }
            for point in daily_equity_curve
        ),
        "diagnostics": diagnostics,
        "engine_version": engine_version,
        "event_equity_curve": tuple(
            {
                "complete": point.complete,
                "diagnostics": point.diagnostics,
                "equity": format(point.equity, "f"),
                "snapshot_id": point.snapshot_id,
                "timestamp": point.timestamp.isoformat(),
                "valuation_status": point.valuation_status.value,
            }
            for point in event_equity_curve
        ),
        "ledger_entries": tuple(entry.canonical_mapping() for entry in ledger_entries),
        "limitations": limitations,
        "performance": performance.canonical_mapping(),
        "run_fingerprint": run_identity.run_fingerprint,
        "strategy_run_identity": json.loads(strategy_run_identity.canonical_json),
        "trade_statistics": trade_statistics.canonical_mapping(),
        "benchmark": None if benchmark is None else benchmark.canonical_mapping(),
        "benchmark_samples": tuple(
            {
                "available_at": sample.available_at.isoformat(),
                "complete": sample.complete,
                "price": format(sample.price, "f"),
                "price_time": sample.price_time.isoformat(),
                "trading_day": sample.trading_day.isoformat(),
            }
            for sample in benchmark_samples
        ),
    }
    canonical = json.dumps(payload, ensure_ascii=True, separators=(",", ":"), sort_keys=True)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _validate_event_curve(curve: tuple[EventEquityPoint, ...]) -> None:
    """Require strictly increasing event timestamps."""

    previous: datetime | None = None
    for point in curve:
        if previous is not None and point.timestamp <= previous:
            raise ValueError("event equity timestamps must be strictly increasing")
        previous = point.timestamp


def _validate_utc(value: datetime, field_name: str) -> None:
    """Require an aware UTC datetime."""

    if value.tzinfo is None or value.utcoffset() != timedelta(0):
        raise ValueError(f"{field_name} must be an aware UTC datetime")
