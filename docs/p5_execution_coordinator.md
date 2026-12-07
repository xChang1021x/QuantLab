# P5-03-05-02 Paper Execution Coordinator

## Scope

`PaperExecutionCoordinator` is the pure-Python orchestration boundary between
accepted paper orders and the future account/reservation/ledger services. It
does not settle cash, change positions, reserve resources, persist a Fill,
change order status, or connect to a provider or broker.

The implemented flow is:

```text
accepted PENDING PaperOrder
  -> QuoteSnapshotSource
  -> ACTIVE and quality-qualified quote snapshots
  -> QuoteExecutionPolicy.select_quote()
  -> eligible ExecutionDecision
  -> PaperFillCandidate
  -> immutable PaperFill
  -> InMemoryFillRegistry identity check
  -> AccountExecutionPort.submit_fill()
```

The coordinator uses the existing policy and Fill conversion contracts. It
does not reimplement quote validation, slippage or commission calculation.

## Ports and value types

### `PendingOrderSource`

Read-only source exposing `accepted_orders_fifo()`. The existing
`InMemoryAccountWriter` satisfies this boundary. The coordinator only acts on
orders with status `PENDING`, preserving account-assigned
`accepted_sequence` ordering.

### `QuoteSnapshotSource`

Read-only source returning `QuoteSnapshot` values for an instrument and
processing time. A snapshot contains:

- the immutable `PaperQuote`;
- its `MarketEventAssessment` from `MarketDataQualityGate`;
- the stream-local `MarketDataConnectionState`.

The source represents already-received data. It must not perform provider I/O
while a future account transaction is running.

### `AccountExecutionPort`

The asynchronous port receives a `PaperFillCandidate` and returns an
`AccountExecutionResult`. Its result statuses are:

| Port status | Coordinator meaning |
| --- | --- |
| `COMMITTED` | `ACCOUNT_PORT_ACCEPTED`; the injected test port accepted the candidate, not a durable settlement claim. |
| `DUPLICATE` | `DUPLICATE`; the identity was already accepted by the account boundary. |
| `NOT_COMMITTED` | `ACCOUNT_PORT_NOT_COMMITTED`; explicit non-success. |
| `UNKNOWN` | `RECONCILIATION_REQUIRED`; original identity is retained and no automatic retry occurs. |
| `IDENTITY_CONFLICT` | `IDENTITY_CONFLICT`; fail closed. |

The port is intentionally not an account ledger interface. P5-04/P5-05 will
provide the financial implementation later.

## Coordinator result statuses

`ExecutionResultStatus` is not an order lifecycle enum and never emits
`FILLED`:

- `ACCOUNT_PORT_ACCEPTED`: the injected port returned `COMMITTED`;
- `DUPLICATE`: the order or Fill identity was already attempted or accepted;
- `REJECTED`: order, quote, session, quality or Fill contract rejected the
  attempt;
- `ACCOUNT_PORT_NOT_COMMITTED`: the account port definitively did not commit;
- `RECONCILIATION_REQUIRED`: the account port or boundary result is unknown;
- `IDENTITY_CONFLICT`: an immutable identity was reused with different content.

Every result preserves the order, Fill, decision and diagnostic context that is
available. An account-port exception is treated as unknown, never as success.

## Execution rules

Before calling the account port, the coordinator verifies:

1. the order belongs to the configured account;
2. the order is `PENDING` and retains `accepted_at`;
3. processing time is UTC-aware and not earlier than acceptance;
4. at least one supplied quote belongs to an `ACTIVE` provider stream;
5. the existing policy accepts Bid/Ask, quality, availability, freshness and
   session constraints;
6. the existing policy produces the approved Ask/Bid reference and exactly
   one 10 bps adverse slippage and zero-USD default commission;
7. candidate conversion preserves order, account, strategy, quote and model
   identities without recalculating costs;
8. the immutable Fill identity is accepted by the process-local registry.

Canceled, terminal and `RECONCILIATION_REQUIRED` orders are rejected before
quote or account-port work. Missing, stale, future, crossed, wrong-instrument,
Last-only, disconnected, recovering and sequence-gap data fail closed.

## Idempotency and concurrency

The coordinator has an instance-local async lock and remembers the first
candidate/attempt for each order. Repeating an order therefore does not call
the quote source, rerun the policy, recalculate commission/slippage or call
the account port a second time. A prior unknown or non-committed result is
returned with its original Fill identity; no automatic retry is performed.

The shared `InMemoryFillRegistry` additionally detects:

- identical Fill ID and identical content as a duplicate;
- identical Fill ID with different content as an identity conflict;
- a second different Fill ID for the same order as an identity conflict;
- the same Quote ID reused by different orders as allowed.

The coordinator lock protects only this process-local orchestration state. It
does not simulate account-level cash/position concurrency. That protection is
owned by the P5-04 single account writer and P5-05 row-lock/version transaction.

## Safety boundary

The following distinctions are intentional:

```text
PaperFillCandidate created       != PaperFill persisted
PaperFill registered in memory   != account settlement
Account Port COMMITTED returned  != PostgreSQL transaction committed
```

The coordinator never mutates `PaperOrder`, never appends a status event and
never changes an order to `FILLED`. A future durable account transaction must
commit Fill, ledger, reservation release and `PENDING -> FILLED` atomically
before exposing that lifecycle state.

## Test coverage

The coordinator unit tests cover:

- BUY Ask and SELL Bid pricing, 10 bps Decimal slippage and zero commission;
- complete identity preservation and Fill ID determinism;
- candidate and PaperFill creation without order mutation;
- duplicate execution without repeated cost calculation or port submission;
- two orders reusing one Quote ID and concurrent coordinator calls;
- missing/crossed/stale/future/wrong-instrument/Last-only quotes;
- provider disconnected state, sequence gaps and quality-gate rejection;
- canceled, terminal and reconciliation-required orders;
- account-port committed, duplicate, not-committed, unknown and conflict
  results;
- account-port exceptions and returned identity mismatches;
- same-order different Fill identity conflict;
- FIFO pending-order selection.

## Known limitations and next boundaries

- The account port is a fake/test boundary in this phase; no cash, position,
  reservation or ledger behavior exists.
- The process-local lock and Fill Registry do not survive restart and do not
  replace PostgreSQL uniqueness or row locking.
- There is no provider event loop or production quote cache. The deterministic
  Fake Provider and caller-supplied snapshots are the only test inputs.
- P5-04 must implement shared-account reservations, attribution, minimum risk
  and Kill Switch behavior.
- P5-05 must implement SQLAlchemy/Alembic persistence, the append-only ledger,
  atomic transaction and unknown-commit reconciliation.
- No REST/WebSocket, broker, real provider or live-trading path is added.
