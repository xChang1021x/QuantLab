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

## P5-03-02 submission boundary

P5-03-02 adds a pure-Python boundary between order submission and the future
execution/accounting services. `PaperOrderManager` owns request-time
validation and invokes an injected risk-check implementation. It does not
select quotes, calculate fills, reserve funds or mutate a ledger. The
`InMemoryAccountWriter` is the single-account writer for this stage and
serializes commands with an account-local `asyncio.Lock`.

The writer assigns account-owned `accepted_sequence` values only after an
approved risk decision and persists immutable in-memory order snapshots plus
append-only `PaperOrderStatusEvent` history. A new order follows:

```text
CREATED → RISK_CHECK → ACCEPTED → PENDING
```

Risk rejection ends at `REJECTED`. A missing, invalid or failed risk decision
fails closed at pre-acceptance `RECONCILIATION_REQUIRED`. The injected commit
fault model also distinguishes:

```text
before acceptance: RISK_CHECK → RECONCILIATION_REQUIRED
after acceptance:  RISK_CHECK → ACCEPTED → PENDING → RECONCILIATION_REQUIRED
```

The second path retains its real acceptance timestamp and sequence. Both
reconciliation paths are non-success, non-ordinary-rejection states, cannot
automatically return to `PENDING` or `FILLED`, and must not be blindly
resubmitted. A definitely-not-committed result is represented as an explicit
rejection in this in-memory boundary; durable database outcome reconciliation
is deferred to P5-05.

Command IDs are idempotent when the complete command content is identical and
raise an identity conflict when reused with different content. Order IDs and
client-order IDs also detect conflicting content while allowing a new command
to reference the same already-accepted order. Accepted orders can be read in
account FIFO order by `(accepted_sequence, order_id)`. Cancellation is limited
to `PENDING`; it is idempotent, appends `PENDING → CANCELLED`, and creates no
fill, reservation, quote reference or ledger mutation.

This boundary deliberately has no PostgreSQL durability, transaction commit,
cash or position reservation, Fill, commission, slippage, quote freshness or
broker behavior. It therefore does not constitute paper execution and cannot
enable live trading.

### Final review hardening

The writer distinguishes three replay cases. A previously processed command
ID returns its immutable first result. A new command ID that repeats the same
order identity is evaluated against the current order state. Active states may
report the existing accepted order, reconciliation remains
`RECONCILIATION_REQUIRED`, and terminal states (`FILLED`, `CANCELLED`,
`EXPIRED` or `REJECTED`) return a non-success terminal diagnostic. Terminal
orders are never reactivated, and these lookups do not append history or
allocate a new accepted sequence. The original order ID, acceptance timestamp
and acceptance sequence remain intact.

The Manager supplies a risk-evaluation callback to the Writer. The Writer's
single account lock checks command and order identity before invoking that
callback, so an identical or conflicting command cannot execute risk checks a
second time. This ordering applies to concurrent submissions sharing the same
Writer and does not add any execution, reservation or persistence behavior.

## P5-03-03 quote policy

`QuoteExecutionPolicy` adds the next pure decision boundary. It validates
instrument identity, positive non-crossed Bid/Ask, `VALID` data quality,
point-in-time availability, the inclusive three-second freshness limit and
verified `ACTIVE` provider state. It can consume the existing quality-gate
assessment so duplicate invalid or recovery-blocked events retain their first
blocking result. It selects the newest valid quote by event time, availability
time and Quote ID, without consuming displayed size.

BUY uses Ask and SELL uses Bid. The default `BasisPointSlippageModel` applies
exactly 10 bps adverse Decimal arithmetic, while `ZeroCommissionModel` applies
zero USD commission. Both identities and all candidate cost values are stored
in the immutable `ExecutionDecision`. Invalid model output is rejected. This
decision is not a Fill and does not change cash, positions, reservations,
orders or the ledger.

## P5-03-04 Paper Fill contract

`PaperFillCandidate` is the explicit conversion target of an eligible
`ExecutionDecision`. Conversion verifies the decision is eligible and complete,
then checks instrument, side, quantity, acceptance time, quote availability,
and the three-second freshness boundary. It copies the already-calculated
reference price, execution price, commission and model identities; it never
applies slippage or commission again. A rejected or incomplete decision cannot
produce a candidate.

`PaperFill` is a separate frozen fact type containing order/account/strategy
identity, complete Decimal trade values, Quote ID and timestamps, accepted and
executed times, model identities and policy version. It does not create an
order status event or mark an order `FILLED`.

`InMemoryFillRegistry` provides explicit process-local idempotency: identical
Fill ID/content is a duplicate, conflicting Fill ID content is an identity
conflict, and one order cannot register a second different successful fill.
Different orders may reuse one Quote ID. This registry is not PostgreSQL
persistence and does not perform account or ledger accounting.

## P5-03-05-01 integration design gate

The complete integration review, responsibility matrix, execution sequence,
candidate-versus-fact boundary, atomic account transaction, idempotency,
failure recovery and P5-03-05 subtask split are documented in
`docs/p5_execution_integration_design.md`. The review confirms that the
current P5-03 code has no safe path to `FILLED`: the account writer has no
reservation or ledger authority, and the fill registry is process-local only.
An execution coordinator may be added only behind an explicit account
execution port. Durable `PaperOrder -> FILLED` requires the P5-04/P5-05
account transaction to commit the Fill, ledger, reservation release and status
event together. No Python business code was changed by this design gate.

## P5-03-05-02 execution coordinator

`PaperExecutionCoordinator` now connects accepted FIFO `PENDING` snapshots to
the existing quality-gated `QuoteExecutionPolicy`, immutable PaperFill
conversion and an explicit asynchronous `AccountExecutionPort`. It accepts
caller-supplied `QuoteSnapshot` values that retain the quality assessment and
stream-local `ACTIVE` state. It does not access a provider SDK, database,
reservation, account balance or ledger.

Coordinator outcomes deliberately do not include `FILLED`:

- `ACCOUNT_PORT_ACCEPTED` means only that the injected port returned its test
  `COMMITTED` classification;
- `DUPLICATE` preserves the first Fill identity without repeating policy or
  account-port work;
- `ACCOUNT_PORT_NOT_COMMITTED`, `RECONCILIATION_REQUIRED` and
  `IDENTITY_CONFLICT` are non-success fail-closed outcomes;
- quote, order, session, quality and Fill-contract failures are `REJECTED`.

An account-port exception is treated as an unknown result. The coordinator
never changes an order status, appends an event, creates a second Fill ID or
automatically retries an unknown outcome. The full interface and test matrix
are documented in `docs/p5_execution_coordinator.md`.
