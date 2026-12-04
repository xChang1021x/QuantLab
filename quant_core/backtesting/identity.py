"""Deterministic backtest configuration identity and independent result IDs."""

import hashlib
import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal
from uuid import uuid4

from quant_core.backtesting.ambiguity import IntrabarAmbiguityPolicy
from quant_core.backtesting.analytics import PerformanceConfig
from quant_core.backtesting.benchmark import BenchmarkConfig
from quant_core.backtesting.contracts import ExecutionPolicy
from quant_core.backtesting.costs import CostModelIdentity
from quant_core.backtesting.ledger import LedgerPolicy
from quant_core.backtesting.position_sizing import FixedQuantitySizing
from quant_core.backtesting.valuation import ValuationConfig
from quant_core.data.contracts import Instrument, Timeframe
from quant_core.strategies.metadata import StrategyDefinition


@dataclass(frozen=True, slots=True)
class BacktestConfig:
    """Complete immutable configuration for one reproducible backtest run."""

    strategy: StrategyDefinition
    dataset_id: str
    data_version: str
    instruments: tuple[Instrument, ...]
    timeframes: tuple[Timeframe, ...]
    start: datetime
    end: datetime
    initial_capital: Decimal
    base_currency: str
    commission_model: CostModelIdentity
    slippage_model: CostModelIdentity
    execution_policy: ExecutionPolicy = field(default_factory=ExecutionPolicy)
    intrabar_ambiguity_policy: IntrabarAmbiguityPolicy = field(
        default_factory=IntrabarAmbiguityPolicy
    )
    engine_version: str = "0.1.0"
    ledger_policy: LedgerPolicy = field(default_factory=LedgerPolicy)
    valuation_config: ValuationConfig = field(default_factory=ValuationConfig)
    performance_config: PerformanceConfig = field(default_factory=PerformanceConfig)
    benchmark_config: BenchmarkConfig | None = None
    position_sizing: FixedQuantitySizing = field(default_factory=FixedQuantitySizing)

    def __post_init__(self) -> None:
        """Validate and canonicalize all configuration identity dimensions."""

        dataset_id = self.dataset_id.strip()
        data_version = self.data_version.strip()
        if not dataset_id:
            raise ValueError("dataset_id must not be empty")
        if not data_version:
            raise ValueError("data_version must not be empty")
        _validate_utc(self.start, "start")
        _validate_utc(self.end, "end")
        if self.start >= self.end:
            raise ValueError("start must be earlier than end")
        _validate_positive_decimal(self.initial_capital, "initial_capital")
        currency = self.base_currency.strip().upper()
        if not re.fullmatch(r"[A-Z]{3}", currency):
            raise ValueError("base_currency must be a three-letter code")
        if not self.instruments:
            raise ValueError("instruments must not be empty")
        if not self.timeframes:
            raise ValueError("timeframes must not be empty")
        instruments = tuple(
            sorted(set(self.instruments), key=lambda item: (item.exchange, item.symbol))
        )
        timeframes = tuple(sorted(set(self.timeframes), key=lambda item: item.value))
        if len(instruments) != len(self.instruments):
            raise ValueError("instruments must be unique")
        if len(timeframes) != len(self.timeframes):
            raise ValueError("timeframes must be unique")
        if not self.engine_version.strip():
            raise ValueError("engine_version must not be empty")
        object.__setattr__(self, "dataset_id", dataset_id)
        object.__setattr__(self, "data_version", data_version)
        object.__setattr__(self, "base_currency", currency)
        object.__setattr__(self, "instruments", instruments)
        object.__setattr__(self, "timeframes", timeframes)
        object.__setattr__(self, "engine_version", self.engine_version.strip())

    @property
    def canonical_json(self) -> str:
        """Return stable UTF-8 JSON input for the run fingerprint."""

        payload = {
            "base_currency": self.base_currency,
            "commission_model": self.commission_model.canonical_mapping,
            "data_version": self.data_version,
            "dataset_id": self.dataset_id,
            "end": self.end.isoformat(),
            "engine_version": self.engine_version,
            "execution_policy": {
                "name": self.execution_policy.name,
                "version": self.execution_policy.version,
            },
            "initial_capital": format(self.initial_capital, "f"),
            "instruments": [
                {"exchange": item.exchange, "symbol": item.symbol}
                for item in self.instruments
            ],
            "intrabar_ambiguity_policy": {
                "action": self.intrabar_ambiguity_policy.action.value,
                "name": self.intrabar_ambiguity_policy.name,
                "version": self.intrabar_ambiguity_policy.version,
            },
            "ledger_policy": self.ledger_policy.canonical_mapping,
            "performance_config": self.performance_config.canonical_mapping,
            "position_sizing": self.position_sizing.canonical_mapping,
            "valuation_config": self.valuation_config.canonical_mapping,
            "slippage_model": self.slippage_model.canonical_mapping,
            "start": self.start.isoformat(),
            "strategy": json.loads(self.strategy.canonical_json),
            "timeframes": [item.value for item in self.timeframes],
        }
        if self.benchmark_config is not None:
            payload["benchmark_config"] = self.benchmark_config.canonical_mapping
        return json.dumps(
            payload,
            ensure_ascii=True,
            separators=(",", ":"),
            sort_keys=True,
        )


@dataclass(frozen=True, slots=True)
class BacktestRunIdentity:
    """Deterministic identity of the complete backtest configuration."""

    configuration: BacktestConfig

    @property
    def canonical_json(self) -> str:
        """Return the canonical configuration JSON."""

        return self.configuration.canonical_json

    @property
    def run_fingerprint(self) -> str:
        """Return the SHA-256 fingerprint of canonical UTF-8 configuration JSON."""

        return hashlib.sha256(self.canonical_json.encode("utf-8")).hexdigest()


@dataclass(frozen=True, slots=True)
class BacktestResultId:
    """Unique ID for one execution, independent from its run fingerprint."""

    value: str
    run_fingerprint: str

    def __post_init__(self) -> None:
        """Validate the link to a previously computed run fingerprint."""

        if not re.fullmatch(r"[0-9a-f]{64}", self.run_fingerprint):
            raise ValueError("run_fingerprint must be a lowercase SHA-256 hex digest")
        if not re.fullmatch(r"br-[0-9a-f]{32}", self.value):
            raise ValueError("result ID must use the br- UUID format")

    @classmethod
    def create(cls, run_fingerprint: str) -> "BacktestResultId":
        """Create a fresh execution ID for a run fingerprint."""

        return cls(value=f"br-{uuid4().hex}", run_fingerprint=run_fingerprint)


def _validate_utc(value: datetime, field_name: str) -> None:
    """Require an aware UTC datetime for configuration intervals."""

    if value.tzinfo is None or value.utcoffset() != timedelta(0):
        raise ValueError(f"{field_name} must be an aware UTC datetime")


def _validate_positive_decimal(value: Decimal, field_name: str) -> None:
    """Require a finite positive Decimal for money configuration."""

    if not isinstance(value, Decimal):
        raise TypeError(f"{field_name} must use Decimal")
    if not value.is_finite():
        raise ValueError(f"{field_name} must be finite")
    if value <= Decimal("0"):
        raise ValueError(f"{field_name} must be positive")
