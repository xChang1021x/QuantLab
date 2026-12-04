"""Framework-independent backtesting contracts and configuration."""

from quant_core.backtesting.ambiguity import (
    IntrabarAmbiguityAction,
    IntrabarAmbiguityDiagnostic,
    IntrabarAmbiguityPolicy,
)
from quant_core.backtesting.clock import (
    AvailabilityEventClock,
    MarketDataAvailable,
)
from quant_core.backtesting.contracts import (
    BacktestSignal,
    ExecutionPolicy,
    ExecutionReference,
    OrderSide,
)
from quant_core.backtesting.costs import (
    BasisPointSlippage,
    CommissionModel,
    CostModelIdentity,
    PerShareCommission,
    SlippageModel,
)
from quant_core.backtesting.identity import (
    BacktestConfig,
    BacktestResultId,
    BacktestRunIdentity,
)
from quant_core.backtesting.loop import BacktestEventLoop, StrategyEvaluation

__all__ = [
    "BacktestConfig",
    "BacktestEventLoop",
    "BacktestResultId",
    "BacktestRunIdentity",
    "BacktestSignal",
    "BasisPointSlippage",
    "CommissionModel",
    "CostModelIdentity",
    "AvailabilityEventClock",
    "ExecutionPolicy",
    "ExecutionReference",
    "IntrabarAmbiguityAction",
    "IntrabarAmbiguityDiagnostic",
    "IntrabarAmbiguityPolicy",
    "MarketDataAvailable",
    "OrderSide",
    "PerShareCommission",
    "SlippageModel",
    "StrategyEvaluation",
]
