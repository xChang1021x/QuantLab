# Backtest results and performance semantics

P4-05 defines an immutable, framework-independent result envelope. It does
not persist results, expose an API, or run a complete backtest engine.

## Result envelope

`quant_core.backtesting.BacktestResult.build` assembles:

- the independent `BacktestResultId` and the originating `run_fingerprint`;
- `StrategyRunIdentity` and engine version;
- an event-time equity curve and an explicitly supplied trading-day equity
  curve;
- Decimal performance metrics with an explicit `MetricStatus`;
- fill/ledger-based trade statistics and transaction-cost statistics;
- an optional caller-supplied benchmark;
- diagnostics, limitations, and a deterministic SHA-256 `result_digest`.

The result ID is intentionally random and is excluded from `result_digest`.
The digest includes deterministic curves, accepted ledger entries, metrics,
costs, benchmark data, diagnostics, and limitations. Execution time and other
run-specific metadata are excluded, so repeating the same deterministic input
and output produces the same digest.

## Equity sampling

Event equity points retain their UTC event timestamp. Daily equity points carry
an explicit `trading_day` and UTC `as_of` timestamp supplied by the caller.
The analytics layer never derives a trading day from a UTC calendar date, uses
a fixed UTC close, forward-fills a missing sample, or mixes event and daily
frequencies. The caller is responsible for supplying a legal continuous
US-trading-day sequence; duplicate or reverse-ordered samples are rejected.

The initial daily equity point is the performance baseline. Annualization uses
the configured factor (default 252) and valid daily return periods. Short
curves expose `INSUFFICIENT_DATA`; incomplete curves expose `INCOMPLETE`.

## Metrics

All numeric values use finite `Decimal` values. A metric is one of `VALID`,
`NOT_APPLICABLE`, `INSUFFICIENT_DATA`, `INCOMPLETE`, or `UNDEFINED`; an
undefined denominator is never replaced by zero or infinity.

- Total P&L is final equity minus initial equity.
- Total return is final equity divided by initial equity minus one.
- Annualized return is `(final / initial) ** (factor / periods) - 1`.
- Volatility uses sample standard deviation (`ddof=1`) times `sqrt(factor)`.
- Maximum drawdown uses the running peak and records peak/trough trading days.
- Sharpe uses mean daily excess return over sample standard deviation.
- Sortino uses downside deviation over all valid periods; positive excess
  returns contribute zero to its numerator.
- Calmar uses geometric annualized return divided by maximum drawdown.

The annual risk-free rate defaults to Decimal `0`. Sampling strategy,
annualization factor, risk-free rate, metric-rule version, Decimal precision,
and rounding are part of `PerformanceConfig` and the backtest fingerprint.

## Benchmark and costs

Benchmarks are optional and must be supplied as an aligned price or NAV
sequence with explicit data version, instrument, effective interval, initial
capital, dividend treatment, and cost assumptions. Samples must match every
strategy daily valuation date and be available at that date's `as_of` time.
Missing or future benchmark values are never filled.

Trade statistics count accepted fills and sell events. They do not claim full
round-trip matching. Breakeven sell events remain in the sell-event win-rate
denominator. Commissions and the recorded slippage notional are aggregated
from ledger entries. These costs are already reflected in ledger cash/equity;
the result layer never deducts them a second time.

## Scope and limitations

P4-05 does not implement an event-driven simulation engine, account
reconciliation, database tables, Alembic migrations, broker adapters, API
routes, frontend views, or live trading. Result digest equality is a
deterministic output check, not proof that a future full engine is globally
deterministic; that evidence belongs to P4-06.
