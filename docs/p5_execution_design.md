# P5 Quote-Driven Execution Design

## Approved boundary

TD-P5-007 is `APPROVED`: buy simulation uses Ask, sell simulation uses Bid,
Last Trade is not an execution substitute, and a missing or stale Bid/Ask
cannot produce a fill. TD-P5-015, TD-P5-018, TD-P5-019, TD-P5-020 and
TD-P5-021 are also approved: newest valid quote, 3-second freshness, unlimited
simulated liquidity, 10 bps adverse slippage and zero-USD commission.

## Separation from P4

P4 `MarketOrder`, `OrderStatus`, `Fill`, commission and Decimal accounting
concepts are reusable, but P4's next-eligible-bar-open `ExecutionPolicy`,
`OpeningEvent`, `OpeningEventScheduler` and `BacktestRunner` are
`BACKTEST_ONLY`. Paper execution needs a new quote-driven simulator boundary;
it must not call `BacktestRunner` as a real-time loop.

## Frozen first capability set

The first-version capability scope is frozen as:

- BUY and SELL market orders;
- full-fill-or-reject only;
- cancel for pending orders;
- commission and slippage models using the approved 0 USD and 10 bps defaults;
- quote validity and session checks;
- independent pre-trade risk checks;
- idempotent order and fill identities.

Limit orders, partial fills, stops, stop limits, complex time-in-force values
and depth simulation are `DEFERRED`. The first execution path is full-fill or
reject only.

## P5-03-01 order contracts

`quant_core.paper.orders` defines immutable `PaperOrderIntent` and
`PaperOrder` records, `PaperOrderStatus`, `PaperOrderStatusEvent` and
`CancelPaperOrderCommand`. The contracts validate normalized identities,
positive finite `Decimal` quantities, Market-only order type, UTC timestamps,
accepted sequence metadata and causal timestamps. `accepted_sequence` is
optional only before acceptance and must be a positive account-writer value for
accepted, pending or terminal accepted-order states. A
`RECONCILIATION_REQUIRED` order may omit both acceptance fields when the
uncertainty occurred before acceptance; when uncertainty occurs after
acceptance, both real `accepted_at` and positive `accepted_sequence` are
required and retained.

The first-version status set is `CREATED → RISK_CHECK → ACCEPTED → PENDING`,
with `FILLED`, `CANCELLED`, `REJECTED` or `EXPIRED` terminal outcomes.
`REJECTED` may be recorded before acceptance during risk checking or after a
pending order has been accepted; only the latter carries acceptance metadata.
`RECONCILIATION_REQUIRED` is an exceptional, non-success terminal state for
an unknown commit result; it is never treated as `REJECTED` or `FILLED`.
`PARTIALLY_FILLED` is intentionally absent and therefore unreachable.

Order, client-order, command and status-event identities remain distinct.
`order_identity_conflicts()` and the status-event duplicate/conflict helpers
only compare immutable records; they do not provide storage, locking or
account-level idempotency. The future Order Manager and Account Writer own
those operations. `CancelPaperOrderCommand` is a request envelope only and
cannot mutate an order, release a reservation or create a fill.

## Frozen lifecycle

```text
CREATED → RISK_CHECK → ACCEPTED → PENDING
                                      ├→ FILLED
                                      ├→ CANCELLED
                                      ├→ REJECTED
                                      └→ EXPIRED

Future extension only: PENDING → PARTIALLY_FILLED → FILLED
```

The existing P4 statuses are retained where compatible. `PARTIALLY_FILLED` is
not an actual first-version state: the P5 executor must never emit it. If the
name is retained in a future-compatible enum, it remains unreachable until
TD-P5-017 is approved. Every actual transition is append-only, timestamped,
attributed to a reason and idempotent by command/event identity.

## Approved market order rule

1. Validate order identity, instrument, side and positive Decimal quantity.
2. Check strategy run, account, session, connection and quote quality.
3. Select the newest eligible quote whose `available_at` is not after the
   processing time and whose age is at most 3 seconds.
4. Use Ask for BUY and Bid for SELL.
5. Apply exactly 10 bps adverse Decimal slippage: BUY `Ask * 1.001`, SELL
   `Bid * 0.999`. Never make a BUY price lower than Ask or a SELL price higher
   than Bid through slippage.
6. Ignore displayed Bid/Ask size under TD-P5-019. Do not consume quote
   quantity, simulate depth, queue position or market impact.
7. Calculate commission once using the approved `ZeroCommissionModel` default
   of 0 USD.
8. Check/reserve cash or available position before creating a candidate fill.
9. Commit ledger, fill, reservation release and order transition atomically.

The simulated execution delay is approved as 0 milliseconds. This means the
engine uses the already-available, already-validated quote at order acceptance;
it is not a claim of real-market zero latency. No valid quote means immediate
order rejection rather than waiting for a future quote.

The quote identity, quote event time, availability, processing time, reference
side/price, displayed sizes, the `unlimited_simulated_liquidity` policy, applied
model identities and diagnostic are part of the audit. Multiple independent
orders may reference the same valid Quote ID; the quote is not depleted.

Quote validity requires `0 <= processing_time - available_at <= 3 seconds`,
positive Bid and Ask, `Bid <= Ask`, synchronized source state and no identity
conflict. A future, stale, incomplete, crossed or unsynchronized quote is
rejected.

## Limit order proposal

BUY Limit is eligible when Ask is at or below the limit; SELL Limit is eligible
when Bid is at or above the limit. Eligibility is not a guaranteed fill. Price
improvement, quote size, queue priority, quote reuse, slippage and expiry must
be fixed by a later decision. A limit fill must never cross the limit because
of slippage. This entire section is `DEFERRED` until approved.

## Partial fills

Partial order execution is distinct from partial-sell accounting:

- P4 Ledger can account for a partial sell fill.
- P5 partial fill means one order produces multiple fills and retains a
  remaining quantity.
- Each Fill has a unique identity and references one order and quote.
- Reservation decreases only by the accepted fill quantity.
- Commission policy must state per-fill versus per-order minimums.
- Cancelling the remainder releases only the remaining reservation.

No P5 partial-fill behavior is approved. P4 partial-sell ledger support does
not authorize P5 multi-fill orders.

## Atomicity invariant

The target sequence is:

```text
validate order
  → risk decision
  → reserve cash/position
  → choose valid quote
  → create fill candidate
  → apply ledger transaction
  → persist fill and audit
  → release consumed reservation
  → confirm order state
```

On any failure, no successful fill response is returned. The durable state
must make the outcome recoverable without blind retry. If commit outcome is
unknown, the order enters a reconciliation-required state rather than being
resent.

## Required execution tests

- BUY uses Ask and SELL uses Bid.
- Ask/Bid size does not reject a full simulated fill and is not decremented.
- Two valid orders may reference one Quote ID independently.
- Quote age of 3 seconds is accepted; age over 3 seconds or future availability
  is rejected.
- BUY and SELL apply exactly 10 bps adverse Decimal slippage.
- Default commission is 0 USD and is calculated once per Fill.
- Last-only data does not fill.
- stale/missing/crossed quote does not fill.
- quote availability and order acceptance causality are enforced.
- duplicate fill is idempotent; conflicting Fill ID is a hard conflict.
- cancellation releases remaining reservation.
- ledger and fill records cannot diverge after a committed transaction.
- P4 Golden/Runner/Reproducibility tests remain green after shared-model work.
