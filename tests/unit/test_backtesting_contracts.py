"""Tests for the P4-01 backtesting contracts only."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from quant_core.backtesting import (
    BacktestConfig,
    BacktestResultId,
    BacktestRunIdentity,
    BacktestSignal,
    BasisPointSlippage,
    CostModelIdentity,
    ExecutionPolicy,
    IntrabarAmbiguityAction,
    IntrabarAmbiguityDiagnostic,
    IntrabarAmbiguityPolicy,
    LedgerPolicy,
    OrderSide,
    PerShareCommission,
)
from quant_core.data import Instrument, Timeframe
from quant_core.strategies import StrategyDefinition, StrategyParameters
from tests.unit.test_data_providers import make_bar, make_request


def _config(**changes: object) -> BacktestConfig:
    request = make_request()
    values: dict[str, object] = {
        "strategy": StrategyDefinition(
            "hold", "1.0.0", StrategyParameters.from_mapping({"period": 5})
        ),
        "dataset_id": "daily-snapshot",
        "data_version": "prices-v3",
        "instruments": (request.instrument, Instrument("aapl", "nasdaq")),
        "timeframes": (Timeframe.MINUTE_5, Timeframe.DAY_1),
        "start": request.start,
        "end": request.end,
        "initial_capital": Decimal("10000.00"),
        "base_currency": "USD",
        "commission_model": CostModelIdentity(
            "per_share_commission",
            "1.0.0",
            (("minimum", "1.00"), ("per_share", "0.005")),
            "USD",
        ),
        "slippage_model": CostModelIdentity(
            "basis_point_slippage", "1.0.0", (("basis_points", "5"),)
        ),
        "execution_policy": ExecutionPolicy(),
        "intrabar_ambiguity_policy": IntrabarAmbiguityPolicy(),
        "engine_version": "0.1.0",
    }
    values.update(changes)
    return BacktestConfig(**values)  # type: ignore[arg-type]


def test_signal_requires_available_utc_source_bar() -> None:
    """A signal cannot consume a bar before its availability instant."""

    request = make_request()
    bar = replace(
        make_bar(request.start),
        available_at=request.start + timedelta(minutes=1),
    )
    with pytest.raises(ValueError, match="not available"):
        BacktestSignal(source_bar=bar, decision_time=request.start)

    with pytest.raises(ValueError, match="aware UTC"):
        BacktestSignal(
            source_bar=make_bar(request.start),
            decision_time=request.start.replace(tzinfo=None),
        )


def test_next_bar_open_policy_rejects_same_bar_and_uses_open() -> None:
    """The approved policy represents only a later bar's open opportunity."""

    request = make_request()
    source = make_bar(request.start)
    next_bar = replace(
        make_bar(request.start + timedelta(minutes=5)),
        open=Decimal("101.00"),
    )
    signal = BacktestSignal(source, request.start + timedelta(minutes=1))
    policy = ExecutionPolicy()

    with pytest.raises(ValueError, match="later than the source"):
        policy.validate_eligibility(
            signal,
            source,
            execution_time=request.start + timedelta(minutes=2),
        )

    reference = policy.validate_eligibility(
        signal,
        next_bar,
        execution_time=request.start + timedelta(minutes=5, seconds=-1),
    )
    assert reference.reference_price == Decimal("101.00")
    assert reference.reference_price != source.close


def test_commission_and_slippage_use_decimal_and_adverse_direction() -> None:
    """Reference cost models validate inputs and move prices against the trader."""

    commission = PerShareCommission(
        per_share=Decimal("0.005"), minimum=Decimal("1.00"), currency="usd"
    )
    slippage = BasisPointSlippage(Decimal("10"))

    assert commission.calculate(
        side=OrderSide.BUY,
        quantity=Decimal("100"),
        execution_price=Decimal("100"),
    ) == Decimal("1.00")
    assert slippage.apply(
        side=OrderSide.BUY, reference_price=Decimal("100")
    ) == Decimal("100.100")
    assert slippage.apply(
        side=OrderSide.SELL, reference_price=Decimal("100")
    ) == Decimal("99.900")

    with pytest.raises(ValueError, match="must not be negative"):
        BasisPointSlippage(Decimal("-1"))
    with pytest.raises(TypeError, match="must use Decimal"):
        PerShareCommission(0.005, Decimal("1"), "USD")  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="non-finite"):
        CostModelIdentity("cost", "1.0.0", (("rate", "NaN"),))


def test_intrabar_ambiguity_is_diagnostic_not_a_price_path() -> None:
    """Ambiguous OHLC conditions are explicit and never silently resolved."""

    request = make_request()
    diagnostic = IntrabarAmbiguityDiagnostic(
        instrument=request.instrument,
        timeframe=request.timeframe,
        bar_timestamp=request.start,
        reason="stop and target were both touched",
        policy=IntrabarAmbiguityPolicy(IntrabarAmbiguityAction.REJECT),
        conditions=("stop", "target"),
    )

    assert diagnostic.policy.action is IntrabarAmbiguityAction.REJECT
    assert diagnostic.conditions == ("stop", "target")


def test_run_fingerprint_is_canonical_and_result_ids_are_distinct() -> None:
    """Equivalent inputs hash identically while executions receive new IDs."""

    request = make_request()
    first = BacktestRunIdentity(_config())
    second = BacktestRunIdentity(
        _config(
            instruments=(Instrument("aapl", "nasdaq"), request.instrument),
            timeframes=(Timeframe.DAY_1, Timeframe.MINUTE_5),
        )
    )
    changed = BacktestRunIdentity(
        _config(initial_capital=Decimal("10001.00"))
    )

    assert first.canonical_json == second.canonical_json
    assert first.run_fingerprint == second.run_fingerprint
    assert len(first.run_fingerprint) == 64
    assert first.run_fingerprint != changed.run_fingerprint

    result_one = BacktestResultId.create(first.run_fingerprint)
    result_two = BacktestResultId.create(first.run_fingerprint)
    assert result_one.run_fingerprint == result_two.run_fingerprint
    assert result_one.value != result_two.value


def test_each_run_identity_dimension_changes_the_fingerprint() -> None:
    """Every frozen TD-020 input participates in the run fingerprint."""

    base = _config()
    baseline = BacktestRunIdentity(base).run_fingerprint
    variants = (
        replace(
            base,
            strategy=StrategyDefinition("hold", "2.0.0", base.strategy.parameters),
        ),
        replace(
            base,
            strategy=StrategyDefinition(
                "hold",
                base.strategy.version,
                StrategyParameters.from_mapping({"period": 6}),
            ),
        ),
        replace(base, dataset_id="other-dataset"),
        replace(base, data_version="prices-v4"),
        replace(base, instruments=(Instrument("qqq", "nasdaq"),)),
        replace(base, timeframes=(Timeframe.DAY_1,)),
        replace(base, start=base.start + timedelta(minutes=1)),
        replace(base, initial_capital=Decimal("10001.00")),
        replace(base, base_currency="EUR"),
        replace(
            base,
            commission_model=CostModelIdentity(
                "per_share_commission",
                "1.0.0",
                (("minimum", "2.00"), ("per_share", "0.005")),
                "USD",
            ),
        ),
        replace(
            base,
            slippage_model=CostModelIdentity(
                "basis_point_slippage", "1.0.0", (("basis_points", "6"),)
            ),
        ),
        replace(base, execution_policy=ExecutionPolicy(version="2.0.0")),
        replace(
            base,
            intrabar_ambiguity_policy=IntrabarAmbiguityPolicy(version="2.0.0"),
        ),
        replace(base, engine_version="0.2.0"),
        replace(base, ledger_policy=LedgerPolicy(version="2.0.0")),
    )

    assert all(BacktestRunIdentity(variant).run_fingerprint != baseline for variant in variants)


@pytest.mark.parametrize(
    "field, value",
    [
        ("start", datetime(2024, 1, 1)),
        ("end", datetime(2024, 1, 2, tzinfo=UTC)),
        ("initial_capital", Decimal("NaN")),
        ("base_currency", "US"),
    ],
)
def test_backtest_config_rejects_invalid_identity_dimensions(
    field: str, value: object
) -> None:
    """Configuration identity must reject invalid time, money, and currency values."""

    with pytest.raises((ValueError, TypeError)):
        _config(**{field: value})
