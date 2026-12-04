# P4-06-03 Backtest Order Queue and Opening-Event Scheduler

## Scope

P4-06-03 adds the deterministic, framework-independent execution bridge
between P4-06-02 strategy orders and the P4-04 portfolio ledger. It covers
pending-order storage, lifecycle history, explicit opening-event scheduling,
opening-price fill creation, conflict diagnostics, and exclusive backtest-end
cancellation.

It does not add a complete backtest runner, automatic strategy loop, broker or
paper-trading adapter, persistence, API, frontend, or live-order path.

## Order lifecycle

Orders are immutable domain values. `PendingOrderQueue` records the lifecycle
as:

```text
CREATED -> PENDING -> FILLED
                    -> REJECTED
                    -> CANCELLED
```

`CREATED` and `PENDING` are recorded at submission. Terminal states cannot be
requeued or transitioned again. Every transition records the UTC time, order
ID, reason, optional message, and fill ID. Re-submitting the same immutable
pending order is idempotent; reusing an ID with different content is a
conflict.

## Queue ordering and conflict handling

Pending orders are ordered by `(created_at, order_id)`. The queue never uses a
set or an unordered collection to choose execution order. The bridge rechecks
each order against the current ledger immediately before applying its fill.

`cancel_conflicting` supports target-position replacement: the retained
direction stays pending, opposite pending orders are explicitly cancelled with
`CONFLICTING_TARGET`, and the caller can then submit the newly resolved target
order. Unsupported short targets remain rejected by the existing P4-06-02
resolver without changing queue or ledger state.

## Opening-event scheduling

`OpeningEventScheduler` consumes an explicit, already ordered sequence of
`OpeningEvent` values and an `ExchangeCalendar` implementation. It validates:

- UTC event ordering and stable event identity;
- the exclusive backtest end boundary;
- open-price availability at the event time;
- an explicit `America/New_York` session, including early close boundaries;
- instrument and timeframe equality;
- strict event time after `eligible_after` and not before order creation;
- a source-bar boundary and a different source-bar identity;
- an event bar that completes after the source bar.

An event at or after the exclusive end is never executable. A scheduler replay
of the same event is a diagnostic no-op, while conflicting event content is an
error. No weekday approximation is used; weekends, holidays, DST, and early
closes must be represented by the supplied calendar fixture/provider.

## Execution bridge and atomicity

`OpeningEventExecutionBridge` obtains eligible orders from the scheduler in
FIFO order. For each order it:

1. creates a deterministic fill ID from order and event identity;
2. applies the existing opening-event execution policy;
3. applies adverse bps slippage once;
4. calculates the named commission once;
5. applies the candidate fill to `PortfolioLedger`;
6. marks the queue order `FILLED` only after ledger success.

If fill construction or ledger validation fails, the order is marked
`REJECTED`, no partial fill is created, and the ledger remains unchanged. The
ledger's existing fill-ID idempotency and conflict rules remain authoritative.
The bridge never manually deducts commission or slippage in addition to the
fill/ledger path.

At the end of a run, pending orders are cancelled with `END_OF_BACKTEST`.
There is no forced liquidation and no fill at the end boundary.

## Verification fixtures

The unit suite uses an explicit in-memory calendar fixture containing normal
sessions, a missing holiday, a DST transition, and an early close. The fixture
is deliberately not an exchange-calendar provider. Tests cover lifecycle
transitions, FIFO, next-open causality, same-timestamp and same-source-bar
rejection, unavailable/mismatched events, duplicate replay, commission and
slippage flow, cash/position rejection, end cancellation, and calendar edge
shapes.

## Known limitations and next integration point

The bridge consumes caller-provided orders and opening events; it does not yet
connect the event loop to a strategy automatically. It returns execution
outcomes and scheduler diagnostics but does not build an equity curve or the
final `BacktestResult`. P4-06-04 must connect accepted ledger snapshots to
point-in-time valuation and equity-curve recording while preserving the same
event ordering and no-future-price rules.
