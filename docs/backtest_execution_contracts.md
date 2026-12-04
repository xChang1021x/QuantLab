# Backtest signal, order, opening-event, and calendar contracts

P4-06-02 defines the contracts required before a pending-order scheduler or
complete backtest runner can be implemented. The contracts are pure Python and
remain independent of FastAPI, SQLAlchemy, concrete data vendors, exchange
calendar vendors, and brokers.

## Signal mapping

`StrategySignal` remains the strategy-facing intent type. `map_strategy_signal`
converts it into an immutable `SignalMapping`:

- `TARGET_LONG` requires a configured positive fixed target quantity;
- `TARGET_FLAT` always maps to target quantity zero;
- `TARGET_SHORT` is rejected with `UNSUPPORTED_SHORT` and never creates an
  order;
- `HOLD` produces `NO_ACTION`;
- missing or invalid target quantities produce an explicit diagnostic rather
  than a default.

Signal IDs are deterministic hashes of the instrument, action, decision time,
and reason. They are not execution IDs.

## Fixed-quantity target resolution

`FixedQuantitySizing` stores one positive Decimal target per instrument. The
configuration is immutable, sorted, and included in `BacktestConfig`'s run
fingerprint.

`TargetPositionResolver` calculates:

```text
required_quantity = target_quantity
                    - current_position_quantity
                    - signed_pending_quantity
```

Pending BUY quantity is positive and pending SELL quantity is negative. A
zero result is `NO_ACTION`; a positive result creates BUY; a negative result
creates SELL with absolute quantity. Opposite-direction pending orders,
duplicate pending IDs, out-of-scope pending orders, invalid current quantity,
and unsupported shorts produce explicit diagnostics. The resolver does not
mutate an account and does not maintain a queue.

Order IDs are deterministic for the signal, timeframe, direction, quantity,
and current state. `validate_unique_order_ids` rejects conflicting reuse of an
ID with different immutable content.

## Market orders

The existing P4-03 `MarketOrder` remains the single order model. It now also
exposes `order_id`, `source_signal_id`, UTC `created_at`, UTC `eligible_after`,
and immutable `OrderStatus`, defaulting to `PENDING`.

Legacy bar-bound orders created from `BacktestSignal` remain supported by the
existing fill factory. Strategy-intent orders can be represented without
filling; the fill factory deliberately requires a `BacktestSignal` until the
future opening-event scheduler connects the two paths.

## Opening events

`OpeningEvent` is not a `MarketBar` replacement and contains no High, Low,
Close, or Volume. It contains an instrument, raw Decimal open price, explicit
`bar_start_at`, `bar_end_at`, `open_event_at`, `available_at`, session ID,
source-bar identity, and source metadata.

The event requires aware UTC times, `open_event_at == bar_start_at <
bar_end_at`, `available_at <= open_event_at`, a finite positive raw price, and
non-empty session/source identities. This separates the open price opportunity
from the completed OHLCV bar. A future engine must use this event to avoid
exposing a bar's High, Low, Close, or Volume before `MarketBar.available_at`.

## Exchange calendar

`ExchangeCalendar` is a Protocol only. It requires methods for `session_for`,
`is_trading_day`, `session_open`, `session_close`, and `next_open`. The
`ExchangeSession` value records normal/early-close state and validates aware
`America/New_York` boundaries. `NEW_YORK` is the shared `ZoneInfo` constant.

No weekday-only implementation, holiday table, DST scheduler, or vendor
adapter is included in P4-06-02. Real calendar behavior remains a later
integration task and must not be represented by fabricated integration tests.

## Explicit non-goals

This change does not implement a pending-order queue, event scheduler,
complete event loop, backtest runner, real exchange calendar, database model,
API, frontend, broker, paper trading, or live trading. Those boundaries are
tracked in `docs/p4_end_to_end_validation_plan.md` as P4-06-03 through
P4-06-07.
