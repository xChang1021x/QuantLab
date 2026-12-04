# P4-06-05 Pure-Python Backtest Runner

## Scope

`BacktestRunner` is a coordinator for one isolated in-memory historical run.
It does not implement a second strategy, order, fill, ledger, valuation, or
analytics engine. The runner accepts all data and policies explicitly and
returns the existing immutable `BacktestResult` envelope.

The runner has no database, FastAPI, frontend, broker, or live-trading
dependency. Live trading remains outside this path and disabled by default.

## Input and lifecycle

`BacktestRunnerInput` requires:

- an immutable `BacktestConfig`;
- a `ResearchDataset` and the historical `MarketBar` sequence;
- a strategy factory that creates a fresh strategy for each invocation;
- explicit `OpeningEvent` and valuation-price streams;
- an `ExchangeCalendar` using `America/New_York` sessions;
- the configured commission and slippage model instances.

The runner validates dataset identity, data version, instrument/timeframe
scope, and cost-model identities before the run. A strategy name and version
must match the configured `StrategyDefinition`. If the strategy exposes a
`finalize()` method, the runner calls it after event processing. Strategy
state is therefore not reused between runs when the caller supplies a factory.

## Deterministic event order

The runner builds one stable timeline from availability events, opening events,
and explicit session closes:

1. An opening event processes previously queued eligible orders.
2. A data-available event creates a point-in-time `StrategyContext`, evaluates
   the strategy, resolves its intent, and submits at most one target order.
3. A session-close event records a daily valuation point.

The priority ordering is explicit: opening before data before daily close at an
equal timestamp. Consequently, a signal created at an opening timestamp cannot
fill that same opening event. Opening events are ordered by UTC event time and
stable instrument/timeframe/session/source identity fields.

The strategy context is created through `ResearchDataset.get_bars(as_of=...)`.
Only bars whose `available_at` is no later than the event are visible. The
runner does not pass a complete future OHLCV collection to the strategy.

## Execution and accounting chain

The supported flow is:

`StrategySignal -> TargetPositionResolver -> PendingOrderQueue ->
OpeningEventScheduler -> OpeningEventExecutionBridge -> MarketOrderFill ->
PortfolioLedger`.

The queue and scheduler retain GTC orders across explicit sessions. The bridge
applies the configured adverse slippage and commission exactly once, applies a
successful full fill to the ledger, and only then marks the queued order
`FILLED`. Ledger rejection leaves the fill unapplied and the order rejected.
Remaining pending orders are cancelled at the exclusive backtest end with the
existing `END_OF_BACKTEST` lifecycle reason. The runner never force-liquidates
the portfolio.

## Valuation and result assembly

After fills at one opening timestamp, the runner records one event-level point
using the accepted ledger snapshot. It selects only valuation prices whose
`available_at` and `price_time` are no later than the valuation timestamp; the
existing `PointInTimeValuator` enforces raw-price and freshness policy.

At explicit calendar session closes it records daily points through the same
valuator and formula. Missing or stale marks remain `INCOMPLETE`; the runner
does not replace them with zero. The existing `EquityCurveRecorder` preserves
snapshot IDs, audit records, diagnostics, and idempotency behavior.

Finally, `BacktestResult.build()` derives performance metrics, fill-based trade
statistics, cost statistics, optional benchmark output, and the result digest.
The run fingerprint comes from the full `BacktestConfig`; the result ID is a
new independent execution ID. Repeated equivalent runs therefore share the
fingerprint and digest but receive different result IDs.

## P4-06-05 fixture coverage

`tests/integration/test_backtest_runner.py` uses only fixed in-memory bars,
opening events, valuation prices, a synthetic explicit calendar, and Decimal
cost models. It verifies the complete buy/flat path, fixed sizing, next-open
execution, same-timestamp causality, delayed/missing valuation behavior,
short-target and insufficient-cash rejection, GTC overnight execution,
end-of-run cancellation, strategy finalization, curve creation, and repeated
run digest determinism.

The existing P4-03/P4-04/P4-06-03/P4-06-04 tests continue to cover the lower
level sell-over-position, duplicate-fill, FIFO, DST, early-close, and detailed
ledger/valuation invariants.

## Known limitations and P4-06-06 follow-up

- The caller supplies opening events and valuation prices; a provider adapter
  and automatic bar-to-opening-event construction are not part of this task.
- The existing action-only strategy contract plus static fixed-quantity sizing
  expresses full target-flat liquidation, not the independent four-share
  partial-sell arithmetic example. That example remains covered by the P4-04
  ledger tests; a future quantity-aware strategy contract must be approved
  before adding partial-target semantics to the runner.
- Multi-timeframe contexts remain isolated per instrument/timeframe because
  the current `StrategyContext` contract has no composite cross-timeframe view.
- P4-06-06 should add the documented Golden Test with independent hand
  calculations, multi-instrument FIFO allocation evidence, and explicit
  end-to-end acceptance reporting.
