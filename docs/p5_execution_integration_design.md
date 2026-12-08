# P5-03-05-01 Execution Integration Design and Transaction Boundary Review

## Scope and status

This document is the design gate for the next quote-driven paper execution
integration. It is based on the actual P5-03-01 through P5-03-04 code and the
approved P5 technical decisions. The design gate changed documentation only;
the separately authorized P5-03-05-02 implementation now adds only the pure
coordinator boundary. It does not add account mutation, reservations,
PostgreSQL persistence, a migration, an API, a provider connection or a live
trading path.

The current implementation is intentionally split into pure boundaries:

- `PaperOrderManager` and `InMemoryAccountWriter` submit and serialize order
  lifecycle commands, assign `accepted_sequence`, and retain process-local
  status history. They do not select quotes, create fills, reserve resources
  or update an account.
- `MarketDataQualityGate` validates normalized events, preserves the first
  duplicate assessment, tracks source/instrument recovery and exposes the
  latest context quote. It does not submit orders or create fills.
- `FakeMarketDataProvider` emits a caller-supplied deterministic event order;
  it does not sort, repair, or provide a production event queue.
- `PaperClock` and `DeterministicPaperClock` provide UTC processing-time
  validation and monotonic test time.
- `QuoteExecutionPolicy` validates the current Bid/Ask, source state,
  availability, freshness and session inputs, then creates an immutable
  `ExecutionDecision` with Ask/Bid pricing, one 10 bps adverse slippage
  application and one default zero-USD commission calculation.
- `PaperFillCandidate` and `PaperFill` preserve the complete execution audit
  context. `InMemoryFillRegistry` provides process-local duplicate and
  conflict detection only; it is not a ledger or durable source of truth.

## Current integration gap

No existing component currently connects the following chain:

```text
accepted PENDING order
  -> current quality-gated quote
  -> execution decision
  -> PaperFillCandidate
  -> PaperFill identity check
  -> account reservation and ledger command
  -> durable order/Fill/ledger commit
```

P5-03-05-02 now supplies the pure coordinator portion up to the explicit
`AccountExecutionPort`. The account, reservation and durable commit portion
remains intentionally unimplemented.

The current account writer can reach `PENDING`, but cannot safely reach
`FILLED` because it has no account balance, position, reservation, fill or
ledger authority. The fill registry can accept an immutable in-memory fact,
but accepting it must not be interpreted as account settlement. A future
coordinator must therefore depend on an explicit account-execution port
rather than reaching into either in-memory implementation.

## Final review clarifications for P5-03-05-02

The implemented coordinator closes only the pure orchestration boundary. Its
quote source is explicitly as-of `PaperOrder.accepted_at`; a quote unavailable
at that instant is a future quote for the order. The selected quote is checked
again at execution time for freshness and session eligibility, but the already
computed decision costs are never recalculated. A mandatory explicit
`ExchangeCalendar` is required at construction and is used at both checks.

The first formal result is recorded in a shareable process-local
`InMemoryExecutionAttemptStore`. This includes quote/quality/session
rejections, not only account-port calls. Invalid calls rejected before quote
evaluation do not consume an attempt. Account submission is recorded as
in-flight before awaiting the asynchronous port; cancellation is recorded as
unknown and then propagated. No repeat may create a new Fill ID or resubmit an
unknown result. The store is evidence for this process only and is not a
PostgreSQL recovery source.

An `InMemoryFillRegistry` entry alone is not evidence that the account port
committed. If a new coordinator sees the same Fill in the registry without a
matching attempt-store result, it returns reconciliation-required. Only the
future account transaction can establish a committed financial fact.

The coordinator sorts by `accepted_sequence`, then `order_id`, and blocks a
later pending order while an earlier pending order has no attempt or an
unresolved outcome. Its async lock is not an account lock. P5-04/P5-05 must
re-read current order, account, strategy, accepted sequence and version inside
the single account-writer transaction that also checks reservations,
cancellation/Kill Switch state, Fill uniqueness and ledger versions.

## Dependency and responsibility graph

```mermaid
flowchart LR
    CMD[PaperOrderIntent / command] --> OM[PaperOrderManager]
    OM --> AW[Single Account Writer]
    AW --> ORD[PaperOrder PENDING + accepted_sequence]
    MD[MarketDataProvider] --> QG[MarketDataQualityGate]
    CLK[PaperClock] --> QG
    QG --> QS[Latest eligible quote snapshot]
    ORD --> CO[Execution Coordinator]
    QS --> CO
    CO --> EP[QuoteExecutionPolicy]
    EP --> ED[ExecutionDecision]
    ED --> FC[PaperFillCandidate]
    FC --> FI[Deterministic PaperFill ID]
    FI --> FR[Process-local Fill Registry]
    FR --> AX[Account Execution Port]
    AX --> RES[P5-04 reservations and risk]
    AX --> TX[P5-05 durable account transaction]
    TX --> LEDGER[Append-only ledger + verified projections]
    TX --> STATE[Fill + order status history]
```

The arrows from `Execution Coordinator` to the account execution port are an
interface boundary, not an authorization to implement P5-04 or P5-05 in this
package. Provider messages must be processed and snapshotted before a database
transaction begins; the database transaction must never wait for a provider
message.

## Target execution sequence

The following is the target sequence for a valid first-version market order.
It preserves 0 ms simulated delay as a policy rule: the quote is already
available at the processing/acceptance time, rather than being fetched after
an artificial delay.

```mermaid
sequenceDiagram
    participant S as Strategy/Application
    participant OM as PaperOrderManager
    participant AW as Account Writer
    participant QG as Quality Gate
    participant EP as QuoteExecutionPolicy
    participant FC as Fill Conversion
    participant AX as Account Execution Port
    participant DB as Durable Account Transaction
    participant AL as Audit/Event Sink

    S->>OM: submit PaperOrderIntent
    OM->>AW: serialized command + risk evaluation
    AW->>AW: command/order idempotency and accepted_sequence FIFO
    AW-->>OM: accepted PENDING order or fail-closed result
    Note over QG,EP: quote event was already received, quality-checked and available
    OM->>QG: obtain eligible source/instrument quote snapshot
    QG-->>OM: ACTIVE, valid, fresh Bid/Ask or diagnostic
    OM->>EP: evaluate order + quote at processing time
    EP-->>OM: eligible ExecutionDecision or rejection
    OM->>FC: convert decision to candidate
    FC-->>OM: deterministic PaperFillCandidate
    OM->>AX: submit candidate with original identities
    AX->>DB: one account transaction
    DB->>DB: lock/version-check account and order
    DB->>DB: verify reservations, Fill ID and ledger preconditions
    DB->>DB: insert Fill, ledger, release reservation, status event
    DB-->>AX: committed result
    AX-->>OM: PaperOrder FILLED only after commit
    OM->>AL: publish audit notification after commit
```

The first two steps are currently implemented only as the P5-03-02
submission boundary. The remaining steps are a design target. In particular,
the account execution port must not report `FILLED` merely because a candidate
was created or an in-memory registry accepted it.

## Module responsibility matrix

| Responsibility | P5-03 current code | P5-04 account/risk | P5-05 persistence/recovery |
| --- | --- | --- | --- |
| Normalize order identity and validate Market BUY/SELL | `PaperOrderIntent` | reuse | persist immutable identity |
| Assign accepted sequence and order lifecycle | `InMemoryAccountWriter` process-local | durable account writer contract | durable order/status history |
| Provider event receipt and deterministic test stream | `FakeMarketDataProvider` | runtime adapter boundary | event/audit persistence |
| Event quality, recovery state and quote eligibility | `MarketDataQualityGate` | consume as a risk prerequisite | persist recovery/checkpoint facts |
| Session and UTC processing time | `ExplicitExchangeCalendar`, `PaperClock` | enforce before acceptance/fill | persist session identity when required |
| Bid/Ask selection, 10 bps slippage, zero commission | `QuoteExecutionPolicy` | use decision as input; do not recalculate | persist model identities and values |
| Candidate/fill identity and process-local duplicate check | `PaperFillCandidate`, `PaperFill`, `InMemoryFillRegistry` | consume candidate; enforce account constraints | durable unique Fill identity |
| Cash/position reservations and attribution | not implemented | owner of shared-account rules | persist reservation facts and versions |
| Financial source of truth | not implemented | issue account command | append-only durable ledger |
| Order/fill/ledger atomicity | not implemented | define command preconditions | implement DB transaction and constraints |
| Recovery after unknown commit | explicit in-memory diagnostic only | pause and expose reconciliation state | query original identities and state-only recover |
| External notification | no execution notification | publish after commit only | outbox/audit delivery after commit |

This matrix deliberately prevents P5-03 from becoming an implicit account or
database implementation.

## Quote and causality contract

Before a decision is requested, the coordinator must use a quote that:

1. belongs to the order instrument and has both positive Bid and Ask;
2. is not crossed and has passed the quality gate for the same source and
   instrument;
3. is from an `ACTIVE` stream, not `DISCONNECTED`, `RECOVERY_REQUIRED` or
   `RECOVERING`;
4. has `available_at <= processing_time` and age no greater than the inclusive
   three-second boundary;
5. is within the explicit regular session, 09:30–16:00
   `America/New_York`; the coordinator requires this calendar explicitly;
6. is selected by the approved newest-valid ordering, without using Last Trade
   as a substitute or consuming Bid/Ask size.

The coordinator must pass the same processing timestamp to the policy and
candidate conversion. It must not reprice a decision, apply slippage again,
calculate commission again, or replace quote timestamps. A quote that becomes
available after the order's processing/acceptance boundary is a future quote
for that order and cannot be used.

## State machine and Fill boundary

The existing order state machine remains:

```text
CREATED -> RISK_CHECK -> ACCEPTED -> PENDING
                                      ├-> FILLED
                                      ├-> CANCELLED
                                      ├-> REJECTED
                                      ├-> EXPIRED
                                      └-> RECONCILIATION_REQUIRED
```

`PaperOrder` may enter `FILLED` only after the account execution transaction
has committed the complete financial result: immutable PaperFill, ledger
entry, consumed reservation release, account projection/version and the
append-only status event. The committed transaction must verify that the
order is still `PENDING`, the reservation belongs to that order, and the
Fill ID does not conflict.

The boundaries are:

- `PaperFillCandidate`: immutable, unsubmitted proposal; no order or account
  side effect.
- `PaperFill`: immutable execution fact value; still no order or account side
  effect until accepted by the account execution transaction.
- `InMemoryFillRegistry`: process-local test idempotency; not durable and not
  authoritative for financial state.
- Durable ledger: append-only financial source of truth in P5-05. A verified
  account projection is derived state and never replaces the ledger.

Candidate creation, in-memory registration, and durable fill submission must
remain separately observable so that an accepted candidate cannot be mistaken
for a committed fill.

## Atomic account transaction

The P5-04/P5-05 implementation should use one single-account writer command
and one database transaction for a fill:

1. Serialize the account command and acquire the account row lock or verify
   the account version.
2. Load the order, active cash/position reservations, account projection and
   current ledger/version state.
3. Verify the order is `PENDING`, the candidate identities match the order,
   the quote decision is still within its recorded causal boundary, and the
   reservation is sufficient.
4. Look up `fill_id`. An identical immutable fill is an idempotent replay; a
   different payload is an identity conflict and must fail closed.
5. Validate long-only USD cash-account constraints and strategy attribution;
   do not auto-scale quantity or create a partial fill.
6. Insert the immutable Fill and corresponding append-only ledger entry,
   update cash/position projection, consume/release the reservation, and
   append `PENDING -> FILLED` in the same transaction.
7. Update account/version and checkpoint data when required.
8. Commit. Only then return successful `FILLED` and publish an external audit
   notification.

No database transaction may wait for provider I/O. Quote selection and risk
inputs are captured before entering the transaction. A transaction must not
silently discard a confirmed Fill or report success before commit.

## Idempotency and concurrency rules

| Scenario | Required result |
| --- | --- |
| Same command ID and identical order content | Return the first immutable command result; do not rerun risk or execution. |
| Same command ID with different content | `IdentityConflictError`; no mutation. |
| Same order ID/client order ID with identical content | Return the current immutable lifecycle result; never allocate a new accepted sequence. |
| Same order with a second different Fill ID | Hard identity conflict; order remains unchanged. |
| Same Fill ID and identical content | Return the original durable Fill/ledger result; no duplicate cash, position or commission. |
| Same Fill ID with different content | Hard identity conflict; fail closed. |
| Two orders use one Quote ID | Both may proceed independently; quote size is not consumed. |
| Two BUY orders compete for cash | Single account writer/FIFO reservation transaction allows only the affordable full order(s). |
| Two SELL orders compete for shares | Position reservation serializes availability; no oversell or implicit partial fill. |
| Kill Switch races with execution | The same account command boundary checks the kill-switch version; stop new orders and cancel/release pending work without force liquidation. |
| Provider disconnect or quality gap | No new execution qualification for the affected stream; recovery never creates a retroactive fill. |

`accepted_sequence` remains the account-owned FIFO key. It is assigned once,
retained through terminal or reconciliation states, and never regenerated by
an execution retry.

## Failure and recovery behavior

### Commit succeeds but order update appears to fail

The durable transaction must update Fill, ledger and order status together, so
there is no valid committed state in which a financial Fill is silently
detached from its order. If the client loses the response after commit, the
same command/fill identity is queried and the committed result is returned.
No new Fill ID is generated.

### Database commit result is unknown

The request enters `RECONCILIATION_REQUIRED` and execution is paused for the
affected order/account. Recovery queries the original command ID, order ID,
Fill ID, ledger identity and account version. If the original transaction is
found committed, the original result is restored. If it is definitively not
committed, a retry may reuse the same identity. If unresolved, the system
remains paused; it never blindly resubmits and never creates a new Fill ID.

### Provider disconnect, sequence gap or stale quote

The quality gate blocks the affected source/instrument until verified
recovery. Reconnection does not make the stream active by itself. State-only
recovery may rebuild strategy context but cannot replay a historical quote as
a new execution opportunity.

### Exception before durable commit

No successful Fill or `FILLED` response is returned. In-memory candidates and
registrations are diagnostic/test artifacts only and must not be treated as
proof of account mutation.

## P5-03-05 implementation split

The following split keeps P5-03, P5-04 and P5-05 responsibilities explicit:

| Subtask | Scope | Gate |
| --- | --- | --- |
| P5-03-05-01 | This design review: inspect current boundaries, define coordinator ports, state/identity rules, atomicity and failure semantics. | Complete by this document; no Python changes. |
| P5-03-05-02 | Pure-Python execution coordinator over accepted orders, quality-gated quote snapshots, `QuoteExecutionPolicy`, candidate conversion and explicit account-execution port. No cash, position, reservation or database mutation. | Complete; coordinator tests prove causality, no duplicate costs, no false `FILLED`, and fail-closed diagnostics. |
| P5-03-05-03 | P5-04 account writer extension: shared USD account, cash/position reservations, attribution, minimum risk and Kill Switch integration. | Cash competition, sell reservation and strategy-conflict tests pass. |
| P5-03-05-04 | P5-05 durable execution transaction: SQLAlchemy models, repositories, Alembic, unique identities, row lock/version checks and append-only ledger/fill/status commit. | PostgreSQL integration, migration, unknown-commit and restart tests pass. |
| P5-03-05-05 | Integration hardening: recovery, audit/outbox, long-running failure tests and P4 regression. | No duplicate financial effects across restart/failure; P4 remains green. |

P5-03-05-02 must not be described as full financial execution. P5-04 and
P5-05 remain required before a durable PaperOrder can safely become `FILLED`.

## Acceptance test design

### Coordinator-level tests

- PENDING BUY uses Ask and PENDING SELL uses Bid.
- A quote at exactly three seconds is accepted; an older or future quote is
  rejected with an explicit diagnostic.
- `DISCONNECTED`, `RECOVERY_REQUIRED` and `RECOVERING` streams cannot produce
  an eligible decision.
- Last-only, missing, crossed or wrong-instrument data cannot produce a fill.
- The same valid Quote ID can be used by two independent orders without size
  depletion.
- Candidate conversion preserves prices, commission, model identities and
  timestamps and does not apply cost models twice.
- Candidate creation or process-local registration never changes order status.
- Same order/fill identity is idempotent; conflicting content fails closed.

### Account and persistence tests

- Two simultaneous BUY orders cannot over-reserve shared cash.
- Two simultaneous SELL orders cannot over-reserve one position.
- Fill, ledger, reservation release and `PENDING -> FILLED` commit atomically.
- A duplicate durable request does not duplicate commission, cash, quantity or
  P&L.
- A commit exception does not report success; unknown result enters
  reconciliation and uses the original identity.
- Restart restores the same order/fill/ledger/reservation state once.
- Kill Switch cannot race into a new accepted fill or force liquidation.
- Provider gaps and recovery never create retroactive fills.
- P4 Golden, Runner, cross-process reproducibility and canonical serialization
  tests remain green.

## Open implementation gates and human review items

No new trading rule is introduced by this design, and no approved TD is
changed. The following existing gates remain explicit:

- P5-04 must implement and test the approved reservation, attribution,
  minimum-risk and Kill Switch rules before account mutation is enabled.
- P5-05 must approve concrete table names, numeric precision/scale,
  retention, constraints, repository ownership and migration ordering before
  any schema or Alembic change.
- PostgreSQL row-lock/version behavior and unknown commit reconciliation must
  be integration-tested against the actual database.
- TD-P5-013 REST/WebSocket API remains `PROPOSED`; this design does not
  authorize API implementation.
- Provider credentials and a real provider adapter remain outside this work;
  `FakeMarketDataProvider` is the only deterministic test source here.

These are implementation and approval gates, not silent assumptions. Until
they are satisfied, the only safe success state is an immutable decision or
candidate, not a durable `FILLED` order.

## Explicit non-goals

This design does not add limit orders, partial fills, stops, broker adapters,
real credentials, PostgreSQL tables, Alembic migrations, REST/WebSocket
routes, frontend behavior, live trading, or changes to P4 backtesting
semantics.

## P5-03-05-03 implementation status

The pure-Python P5-04 boundary is available through
`SharedPaperAccountWriter`, which implements the existing account execution
port without changing the coordinator's responsibility. The coordinator
selects and validates the quote and produces the immutable candidate; the
shared account writer rechecks the current pending order, account/strategy
identity, active reservation and current cash/position before applying its
in-memory projection.

The writer uses one account-level `asyncio.Lock` for process-local
serialization and assigns accepted sequences through its composed order
writer. It supports cash and position reservations, strategy attribution,
minimum risk decisions and the approved Kill Switch behavior. It returns
explicit committed, duplicate, not-committed, unknown and identity-conflict
port results. A `COMMITTED` result at this stage means only that the in-memory
account projection accepted the candidate; it does not mark the PaperOrder
`FILLED` and is not a durable financial fact.

P5-05 remains responsible for PostgreSQL row locking/version checks, the
append-only ledger, persistent Fill and status records, unknown database commit
reconciliation and the atomic durable transition to `FILLED`. The process-local
lock must not be described as cross-process protection.
