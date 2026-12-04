# P5 Quote-Driven Execution Design

## Approved boundary

TD-P5-007 is `APPROVED`: buy simulation uses Ask, sell simulation uses Bid,
Last Trade is not an execution substitute, and a missing or stale Bid/Ask
cannot produce a fill. The details in this document are proposals awaiting
P5-01-02 approval.

## Separation from P4

P4 `MarketOrder`, `OrderStatus`, `Fill`, commission and Decimal accounting
concepts are reusable, but P4's next-eligible-bar-open `ExecutionPolicy`,
`OpeningEvent`, `OpeningEventScheduler` and `BacktestRunner` are
`BACKTEST_ONLY`. Paper execution needs a new quote-driven simulator boundary;
it must not call `BacktestRunner` as a real-time loop.

## Proposed first capability set

The minimum safe implementation is:

- BUY and SELL market orders;
- full-fill-or-reject only;
- cancel for pending orders;
- explicit commission and slippage models;
- quote validity and session checks;
- independent pre-trade risk checks;
- idempotent order and fill identities.

Limit orders, partial fills, stops and additional time-in-force values are
`DEFERRED` until the base lifecycle and audit behavior are accepted.

## Candidate lifecycle

```text
CREATED → RISK_CHECK → ACCEPTED → PENDING
                                      ├→ PARTIALLY_FILLED → FILLED
                                      ├→ FILLED
                                      ├→ CANCELLED
                                      ├→ REJECTED
                                      └→ EXPIRED
```

The existing P4 statuses are retained where possible. Introducing
`RISK_CHECK`, `ACCEPTED`, `PARTIALLY_FILLED` and `EXPIRED` requires a new
P5-specific lifecycle contract rather than silently extending the P4 enum.
Every transition is append-only, timestamped, attributed to a reason and
idempotent by command/event identity.

## Market order proposal

1. Validate order identity, instrument, side and positive Decimal quantity.
2. Check strategy run, account, session, connection and quote quality.
3. Select the newest eligible quote whose `available_at` is not after the
   processing time and whose freshness satisfies the approved policy.
4. Use Ask for BUY and Bid for SELL.
5. Apply only the approved paper slippage rule; never make a BUY price lower
   than Ask or a SELL price higher than Bid through slippage.
6. Check/reserve cash or available position before creating a candidate fill.
7. Commit ledger, fill, reservation release and order transition atomically.

The quote identity, quote event time, availability, processing time, reference
side/price, applied model identities and diagnostic are part of the audit.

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

No P5 partial-fill behavior is approved by P5-01-01.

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
- Last-only data does not fill.
- stale/missing/crossed quote does not fill.
- quote availability and order acceptance causality are enforced.
- duplicate fill is idempotent; conflicting Fill ID is a hard conflict.
- cancellation releases remaining reservation.
- ledger and fill records cannot diverge after a committed transaction.
- P4 Golden/Runner/Reproducibility tests remain green after shared-model work.
