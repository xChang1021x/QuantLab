# P5-05 Transaction and Recovery Design

This document defines the proposed PostgreSQL transaction boundaries for the
Paper Account. It is design-only. It does not implement SQLAlchemy, Alembic,
DDL, DML or database recovery code.

## Global transaction rules

- The Single Account Writer owns command ordering for one `account_id`.
- Every financial transaction begins with `SELECT paper_accounts FOR UPDATE`.
- The account row, `account_version`, `accepted_sequence` and
  `ledger_sequence` are the serialization points.
- Lock order is deterministic: account, command/order, reservations ordered by
  stable ID, then projection rows. Kill Switch uses account then pending orders
  in `(accepted_sequence, order_id)` order.
- The transaction never waits for provider, broker, clock or user code.
- Frozen isolation is `READ COMMITTED` plus row locks and version predicates.
  `SERIALIZABLE` remains a test comparison, not a required implementation.
- A known deadlock/serialization failure may retry a bounded number of times
  with the same original identity. Validation failures and unknown commit
  outcomes are not blind-retry conditions.
- External success is reported only after the database commit is confirmed.
- One durable Fill transaction must commit Fill, ledger, account/position
  projections, reservation consumption and order `FILLED` together.

## Idempotency and identity matrix

| Identity | Scope and database constraint | Same content | Different content |
| --- | --- | --- | --- |
| `account_id` | Global account PK | Load same account | Reject account mismatch |
| `command_id` | Account-scoped unique command record | Return original result | `IDENTITY_CONFLICT`; no risk or write retry |
| `client_order_id` | Account-scoped unique order identity | Return original order result | Reject; no second order |
| `order_id` | Global order PK | Return original lifecycle result | Reject; no state mutation |
| `status_event_id` | Global append-only status-event PK | Idempotent no-op/result replay | Reject conflicting event |
| `reservation_id` | Global reservation PK and unique order/type | Return original reservation | Reject; no resource overwrite |
| `fill_id` | Global Fill PK and unique successful order in v1 | Return original Fill/ledger result | Reject; no new Fill |
| `ledger_entry_id` | Global ledger PK | Return original ledger result | Reject; no duplicate financial effect |
| `risk_decision_id` / `decision_id` | Global immutable decision PK | Return original audit decision | Reject conflict |
| `execution_attempt_id` | Unique in `paper_command_records` for the account/order | Return original attempt outcome | Reconciliation/identity conflict; no resubmit |

The database unique constraints are the final cross-process guard; application
checks improve diagnostics but never replace constraints. `paper_command_records`
stores the original content digest, execution attempt identity and first
durable result so restart does not turn an in-memory replay into a new command.

## A. Order Submission + Risk Audit + Reservation

**Input:** `PaperOrderIntent`, original `command_id`, `client_order_id`, an
explicit quote/session input snapshot, a complete `RiskDecision`, and the
validated execution decision used for reservation sizing.

**Preconditions:** account exists and is USD/enabled/not halted; Kill Switch
inactive; order identity is new or idempotently replayed; strategy run is
authorized; quote and session are valid; quantity/notional satisfy configured
limits.

**Lock/read order:** begin transaction; lock account; insert-or-read command
record; lock any existing order/client identity; read active reservations,
account positions, strategy position and account version.

**Write order:** insert immutable risk decision and command audit; insert order
and CREATED/RISK_CHECK/ACCEPTED/PENDING status events; allocate
`accepted_sequence`; insert the cash or position reservation; update account
version with `WHERE account_version = old_version`.

**Success:** one committed order, audit history and full reservation. The
response includes the assigned sequence only after commit.

**Rollback:** all order/risk/command/reservation writes roll back; no cash or
position availability changes. A known identity conflict returns the original
result or a conflict without creating a new order.

**UNKNOWN:** return `RECONCILIATION_REQUIRED`; do not assign another sequence,
reservation or identity. If acceptance was durably written before the response
was lost, reconciliation must find and return the original acceptance and its
reservation.

**Audit/notification:** risk decision, status events and command record are
durable before any post-commit notification. Notifications are not the source
of truth.

## B. Order Rejection

**Input:** a new or replayed command failing a deterministic precondition.

**Preconditions and locks:** account lock is still required for account-scoped
identity and current state; no reservation is created. Existing command/order
identities are checked first.

**Writes:** insert an immutable command record, risk decision/reason and
REJECTED status history if this is the first command. Do not insert an order
that was not accepted unless the project approves rejected-order persistence as
part of the command audit; the recommended v1 behavior is to persist the
command and rejection audit, not a fictitious accepted order.

**Success:** explicit rejection with no resource or financial mutation.

**Rollback/UNKNOWN:** rollback on error. If commit is unknown, reconcile the
original command/rejection identity; never retry risk as a new command.

## C. Cancel Order + Reservation Release

**Input:** original or replayed cancellation command.

**Preconditions:** account lock; order lock; command identity matches; order is
currently PENDING and reservation is ACTIVE. A RECONCILIATION_REQUIRED order
cannot be auto-cancelled as a recovery shortcut; it needs explicit controlled
reconciliation policy.

**Writes:** append cancellation status event; transition the exact cash or
position reservation to RELEASED and update the account version in one
transaction. For a position reservation, release the same strategy attribution
quantity.

**Success:** order CANCELLED and resource availability restored together.

**Rollback:** no status or release is visible. If Fill already won the lock,
cancel returns the current terminal result and does not release consumed
resources.

**UNKNOWN:** query command/order/status/reservation identities. Do not issue a
new cancellation command ID or release twice.

## D. Fill + Ledger + Projection + Attribution + Reservation + FILLED

This section is the logical effect list. Its previous single-transaction
presentation is superseded by the final TD-P5-041 split below: Attempt Evidence
is committed in Transaction A, and the financial effects listed here are
committed atomically only in Transaction B.

**Input:** original immutable `PaperFillCandidate`/Fill identity, original
execution attempt identity, current account state and a current valid order.

**Preconditions:** attempt is resolved and eligible; order is PENDING; account
is enabled/not halted and Kill Switch permits execution; provider/session and
quote evidence is valid at the approved point in time; Fill identity matches
order/account/strategy/instrument/side/quantity; reservation is ACTIVE; cash
or position constraints still hold.

**Lock/read order:** account row; command/execution attempt; order row;
reservation row(s); account position and strategy-position projections in
stable order; existing Fill and ledger unique identities.

**Write order:**

1. If Fill ID exists with identical content, return the original committed
   result without writes. If content differs, abort with identity conflict.
2. Insert immutable `paper_fills`.
3. Insert exactly one Fill-linked `paper_ledger_entries` row for v1.
4. Consume the reservation and update `paper_positions` and
   `paper_strategy_positions`.
5. Update account cash, account version and ledger sequence.
6. Append the `FILLED` status event.
7. Insert a verified account snapshot when the configured checkpoint boundary
   requires it.

**Success:** all seven effects commit together. Only then may the Account
Writer report durable success and the order be `FILLED`.

**Rollback:** any constraint, identity, projection, cost-basis or version
failure rolls back Fill, ledger, reservation, cash, positions, attribution,
snapshot and status together.

**UNKNOWN:** do not create another Fill ID or reapply costs. Reconcile the
original Fill, ledger, order status, reservation and account version. If the
original commit is found, return it; if proven absent, retry the original
attempt identity only; otherwise remain paused.

**Audit/notification:** Fill, ledger, status, risk and source quote identities
are queryable before post-commit notification. The Fill Registry remains a
process-local optimization, never the financial authority.

## E. Kill Switch + Pending Cancellation + Reservation Release

**Input:** operator/system Kill Switch command and account identity.

**Preconditions:** account identity is valid; command is new or an identical
replay. Unknown current Kill Switch state is treated as stopped. An unresolved
account reconciliation gate does not block emergency Kill Switch activation,
but it blocks ordinary cancellation/release of an UNKNOWN order.

**Lock/read order:** account row; pending orders sorted by accepted sequence;
reservations in order ID order; account version.

**Writes:** append risk/system event; mark Kill Switch ACTIVE; append
CANCELLED events only for confirmed cancellable PENDING orders without an
unresolved Attempt; release only their corresponding cash/position and strategy
reservations; increment account version. UNKNOWN orders and their reservations
remain unchanged.

**Success:** no new order can be accepted, confirmed cancellable pending
resources are released, UNKNOWN resources remain held, and completed history
is preserved. No force liquidation or reverse order occurs.

**Race behavior:** a Fill that commits before the account lock remains history;
a Fill that sees ACTIVE/terminal state is rejected. A single transaction owns
the winner and there is no partial release.

**UNKNOWN:** account remains stopped; reconciliation checks the Kill Switch
event, each cancellation and each reservation before any resume operation.

## F. Unknown Commit Reconciliation

**Input:** original command/order/fill/attempt identity and the recorded
`RECONCILIATION_REQUIRED` phase.

**Query/lock order:** account lock; command record; order/status history; Fill;
ledger entry; reservation; account version and positions; execution attempt;
risk/system/recovery checkpoint.

**Outcomes:**

- original complete effect found: verify projection and return original result;
- definitive absence of original effect: reuse the same command/attempt/Fill
  identity under the normal transaction;
- mismatch, partial effect or unavailable database outcome: retain
  `RECONCILIATION_REQUIRED`, pause the account and require controlled review.

There is no automatic recovery to PENDING/FILLED, no new Fill ID, no repeated
commission/slippage and no historical side-effect replay.

## G. Projection Rebuild

**Input:** an account and a durable ledger/snapshot replay boundary.

**Preconditions:** account execution is paused; no live writer transaction is
  concurrently mutating the account; ledger identity and sequence validation
  passes.

**Lock/read order:** account lock; read immutable ledger entries in account
  ledger sequence; read Fill/order/reservation identities and the last trusted
  snapshot; lock/update projection rows only after replay validation.

**Process:** start from the trusted opening-balance/opening-position ledger
  facts; apply signed cash and quantity deltas once; rebuild average cost,
  realized PnL, account positions, strategy positions and reservation-derived
  availability; compare account version and hashes.

**Success:** replace or insert a new verified projection version and recovery
  checkpoint. Never modify historical ledger rows.

**Mismatch/UNKNOWN:** keep the account paused, record a system/recovery event
  and require review. Replay never calls the Coordinator, creates a Fill,
  recomputes slippage or issues an order.

## Ledger and accounting semantics

The recommended v1 is an account-event ledger, not a double-entry journal. The
account has one USD cash balance and long-only positions with no financing or
liability legs; adding debit/credit rows would create a new unapproved
financial semantic. The single Fill-linked ledger row carries signed
`quantity_delta`, `cash_delta`, `fee_delta`, `realized_pnl_delta`, account and
ledger sequences, and full source identities.

Opening cash and opening positions are explicit immutable opening ledger facts,
not seed values that exist only in memory. BUY, SELL, commission, cost-basis
and strategy-attribution effects are replayed from those facts. Projection and
ledger verification must prove:

```text
total_reserved_cash <= cash_balance
available_cash = cash_balance - total_reserved_cash
available_position = position_quantity - reserved_position
account_position = sum(strategy_position quantities)
```

Any mismatch pauses the account; historical ledger edits are forbidden.

## Transaction timeout and post-commit notifications

P5-05-02 should set an explicit statement/lock timeout and treat timeout as a
failed or unknown outcome according to whether PostgreSQL definitively rolled
back. It must not hold a transaction while waiting for a provider. Outbox or
post-commit notifications are observation aids only; consumers must reload the
durable identity and remain idempotent.

## P5-05-02 decision-review amendments

The proposed identity scope is account-aware: `(account_id, command_id)` and
`(account_id, client_order_id)` are unique command/order identities, while
`order_id`, `fill_id`, `ledger_entry_id`, `reservation_id`, `status_event_id`,
`risk_decision_id` and `execution_attempt_id` are globally unique stable
identities. Accepted and ledger sequences are unique within the account.
Composite account foreign keys are required wherever a child row can otherwise
be attached to an identity from another account.

`CREATED` status history may have a NULL previous status. A rejected command
can have a RiskDecision and rejection status event without an accepted order or
reservation. Opening ledger facts may have NULL Fill/order references and must
carry their own immutable initialization identity.

## Account-wide execution-attempt gate

An attempt event must be durably recorded before the Account Writer can submit
a financial Fill. The event includes the original command, order, candidate
Fill, canonical digest, phase, account version and diagnostic. `UNKNOWN`,
`IDENTITY_CONFLICT` and unresolved commit evidence set an account-wide
reconciliation gate. The gate blocks later BUY, SELL, cancel-release,
Kill-Switch financial transitions and projection changes until an explicit
reconciliation operation verifies the original identity.

The gate is broader than FIFO. It cannot be bypassed with a new command ID or
by calling the Account Execution Port directly. Recovery must query the command,
attempt, order, Fill, ledger and reservation identities in the account lock.
Only a definitive proof that the original transaction did not commit permits
the same original identities to be re-evaluated. No new Fill ID, repeated
commission, repeated slippage or historical expired trade is permitted.

## Decimal and ledger boundary notes

TD-P5-034 approves an application-owned local Decimal context of precision 80
and `NUMERIC(38,10)` financial columns. Intermediate products and cost basis
are not implicitly rounded. Authoritative values that cannot be represented at
the approved scale fail closed; BUY reservations require strict exact
representation. `ROUND_HALF_EVEN` is approved for the ten-place partial-sell
cost allocation boundary, with residual retained in remaining Cost Basis.

TD-P5-035 approves the account-event ledger. The financial effects are:

```text
BUY  cash_delta = -(quantity * execution_price + commission)
SELL cash_delta =  (quantity * execution_price - commission)
```

`fee_delta` is an audit component and is never charged again during replay.
`OPENING_CASH` and `OPENING_POSITION` are initialization facts, not synthetic
orders. The full precision examples and rejection/quantization alternatives
are recorded in `docs/p5_persistence_decision_review.md`.

## Final TD-P5-041 two-transaction boundary

The earlier Fill transaction outline is refined by two independent database
transactions. Attempt preparation and financial settlement must not share one
transaction.

### Transaction A — Durable Attempt Preparation

```text
BEGIN
  lock account
  validate command/order identity, accepted_sequence and FIFO
  validate reconciliation gate and Kill Switch state
  validate account and order eligibility
  persist Attempt Evidence, candidate Fill identity and canonical digest
  persist model/policy identities
  set the Attempt/account reconciliation gate active
  append SUBMITTED
COMMIT
```

Transaction B is forbidden until Transaction A commit is confirmed. If A is
UNKNOWN, keep the account blocked and reuse no new Attempt or Fill identity.

### Transaction B — Atomic Financial Commit

```text
BEGIN
  lock account
  verify original Attempt and eligible phase
  verify account version, order identity and active Reservation
  revalidate enabled/halted, Kill Switch, quote, session and execution rules
  insert PaperFill and exactly one Ledger Entry
  consume Reservation
  update cash, position, strategy attribution, Account Version and Ledger Sequence
  append FILLED and COMMITTED Attempt events
  clear the account gate only if no other unresolved Attempt exists
COMMIT
```

PaperFill, Ledger, cash, positions, attribution, Reservation, order status,
Attempt completion and the conditional gate transition are all-or-nothing in B.
The account gate clears only when no other unresolved Attempt remains. A failure
before B commit rolls back all of them. A lost B commit response is UNKNOWN;
it does not authorize a new Fill ID, duplicate fee/slippage, reservation
release or automatic account recovery. The original command, Attempt, order,
Fill, ledger, Reservation, Account Version and status-event identities must be
queried before returning any result.

### UNKNOWN Kill Switch permission matrix

An account reconciliation gate blocks financial operations but permits an
emergency risk-control activation:

| Operation | Unresolved UNKNOWN |
| --- | --- |
| New order, BUY, SELL or Fill submission | BLOCKED |
| Automatic recovery or historical re-execution | BLOCKED |
| Ordinary cancel/release | BLOCKED unless original state is verified |
| Kill Switch activation | ALLOWED |
| Keep Kill Switch ACTIVE | ALLOWED |
| Kill Switch release or normal account resume | BLOCKED |
| Reconciliation query and read-only projection check | ALLOWED |

Kill Switch activation locks the account, persists ACTIVE, appends immutable
Risk/System evidence and increments Account Version. It does not delete
Attempt Evidence, clear the reconciliation gate, release an UNKNOWN order's
Reservation, or convert that order to `CANCELLED`/`FILLED`. Confirmed PENDING
orders without unresolved Attempts may follow the normal cancellation and
release transaction. If PostgreSQL is unavailable, only an immediate
process-local stop is possible; durable activation must not be claimed and
normal execution remains disabled after recovery until verified.

### Proposed timeout and retry parameters

TD-P5-038 is approved with `READ COMMITTED`, account lock first,
`lock_timeout = 2000ms`, `statement_timeout = 10000ms`, and at most two
additional retries for confirmed `40P01` deadlock or applicable `40001`
serialization failures. `55P03`, `57014` and connection loss do not prove
rollback; they require reconciliation. PostgreSQL contention tests remain an
implementation verification gate and may not silently alter the frozen
parameters.

The P5-05-03 static ORM review adds no new transaction semantics. Its schema
evidence records the candidate payload before submission, binds RiskDecision
input to the original command/order/account/session/quote, and places direct
account FKs plus row-level ledger/reservation/Fill causality checks at the
database boundary. Account-wide FIFO, locks, atomic commit, UNKNOWN recovery
and append-only permissions remain unimplemented and unverified.
