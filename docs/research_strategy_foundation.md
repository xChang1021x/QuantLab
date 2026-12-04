# Research Dataset and Strategy Foundation

P3-01 defines the reusable boundary between research data and strategy logic.
The foundation is framework-independent and does not place orders or access a
broker.

## ResearchDataset

`ResearchDataset` is a read-only Protocol. The current local implementation is
`InMemoryResearchDataset`, an immutable snapshot with `dataset_id`,
`data_version`, and normalized `MarketBar` values.

`get_bars(..., as_of=...)` returns only bars where:

```text
bar.available_at <= as_of
```

The optional timestamp window is half-open `[start, end)`. Snapshot bars must
use one data version and be ordered per instrument/timeframe series. Database
and file-backed implementations can be added later without changing strategy
code.

## StrategyContext

`StrategyContext` is a point-in-time input containing:

- instrument and timeframe;
- UTC `as_of` decision time;
- only bars available at that time;
- dataset ID and data version.

It rejects mismatched instruments/timeframes, unavailable bars, and unordered
bar sequences. This makes accidental future-data access fail at the boundary.

## Strategy

The `Strategy` Protocol requires a stable `name`, `version`, and `evaluate`
method. Evaluation returns `StrategySignal` with a target intent (`hold`,
`target_flat`, `target_long`, or `target_short`). A signal is not a broker
order and contains no execution, sizing, routing, or risk logic.

The same interface is intended for research, backtesting, and paper trading.
Execution and risk layers remain separate consumers of the signal.
