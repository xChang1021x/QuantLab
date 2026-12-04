"""Framework-independent backtesting contracts and configuration."""

from quant_core.backtesting.ambiguity import (
    IntrabarAmbiguityAction,
    IntrabarAmbiguityDiagnostic,
    IntrabarAmbiguityPolicy,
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

__all__ = [
    "BacktestConfig",
    "BacktestResultId",
    "BacktestRunIdentity",
    "BacktestSignal",
    "BasisPointSlippage",
    "CommissionModel",
    "CostModelIdentity",
    "ExecutionPolicy",
    "ExecutionReference",
    "IntrabarAmbiguityAction",
    "IntrabarAmbiguityDiagnostic",
    "IntrabarAmbiguityPolicy",
    "OrderSide",
    "PerShareCommission",
    "SlippageModel",
]
