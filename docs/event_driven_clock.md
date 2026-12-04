# P4-02 Event-Driven Clock

P4-02 adds the smallest event-driven evaluation loop needed before order-fill
and portfolio work. It consumes `MarketBar.available_at` events in UTC order
and evaluates the existing framework-independent `Strategy` interface.

## Ordering

`AvailabilityEventClock` orders events by:

1. `available_at`;
2. completed-bar `timestamp`;
3. exchange and symbol;
4. timeframe value.

This makes equal-time events deterministic without using an arbitrary fixed
wall-clock step. It does not invent missing bars or reorder a strategy decision
using a future availability value.

## Evaluation boundary

`BacktestEventLoop` creates a `StrategyContext` at each event's availability
time. The dataset's point-in-time query ensures that only bars with
`available_at <= event_time` are visible. The loop returns immutable
`StrategyEvaluation` records containing the event, context, and strategy
intent. A strategy intent is not a broker order and no fill, account, cost, or
performance calculation occurs here.

Next-bar-open execution remains the P4-01 contract and is intentionally not
implemented by this loop.
