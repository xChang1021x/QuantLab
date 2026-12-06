# P5-03-04 Paper Fill Contracts and Idempotency

## Scope

P5-03-04 defines the immutable Paper Fill fact boundary after a valid
`ExecutionDecision`. `PaperFillCandidate` is an unsubmitted value. Calling
`materialize()` creates an immutable `PaperFill` value, and only explicit
registration in `InMemoryFillRegistry` records it in the process-local test
registry. None of these operations changes an order, creates a status event,
updates cash or positions, releases a reservation, writes a ledger, or touches
PostgreSQL.

## PaperFill fields

Each candidate and fill records:

- deterministic `fill_id`;
- `order_id`, `account_id` and `strategy_run_id`;
- normalized `Instrument` and `BUY`/`SELL` side;
- complete Decimal quantity, reference price, execution price and commission;
- normalized commission currency;
- `quote_id`, quote event time and quote available time;
- order `accepted_at` and `executed_at` in UTC;
- versioned slippage and commission model identities;
- execution policy version.

The contract rejects non-Decimal or non-finite financial values, empty
identities, naive/non-UTC timestamps, non-positive quantities/prices,
negative commission and inconsistent commission currency.

BUY execution price cannot be below Ask reference; SELL execution price cannot
exceed Bid reference. The candidate conversion never recalculates or applies
slippage/commission again. It also requires the quote to be available by
`executed_at` and no older than the inclusive three-second freshness boundary.

## Deterministic identity and registry

`generate_paper_fill_id()` hashes canonical JSON containing the complete order,
account, strategy, instrument, side, quantity, prices, costs, quote identity
and timestamps, model identities and execution policy version. It uses SHA-256
and the `pfill-` prefix; it does not rely on wall-clock identity alone.

`InMemoryFillRegistry` provides only process-local test semantics:

- same Fill ID and identical complete content returns `DUPLICATE`;
- same Fill ID with different content raises `IdentityConflictError`;
- a second different Fill ID for one order raises `IdentityConflictError`;
- different orders may reference the same Quote ID;
- duplicate registration does not add a second record.

The registry is not PostgreSQL persistence and is not a transaction or account
writer. Durable append-only fill facts remain a later persistence concern.

## Deferred behavior

P5-03-04 does not mark orders `FILLED`, create status events, perform account
accounting, apply reservations, perform broker reconciliation, expose an API,
or connect to live trading. A successfully registered in-memory PaperFill is a
contract fact for testing only, not proof of durable account settlement.
