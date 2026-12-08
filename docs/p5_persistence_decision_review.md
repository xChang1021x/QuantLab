# P5-05-02 Persistence Technical Decision Review

## Scope and approval boundary

This document is the **historical pre-approval decision-review draft** based on
commit `d8a9222`. It converted the P5-05-01 persistence design into eight
technical decision proposals. Its `PROPOSED` labels describe the state before
the final approval recorded in `docs/p5_persistence_final_freeze.md`; the
current registry now marks TD-P5-034 through TD-P5-041 `APPROVED`. The final
approval still does not authorize SQLAlchemy models, Alembic revisions,
database writes or a paper-account runtime.

The approved decisions TD-P5-001 through TD-P5-033 are preserved. The review
also preserves the existing P4 TD-001 through TD-064 and does not change P4
simulation semantics.

## Actual implementation baseline

The following findings are based on the repository code, not only on design
documents:

| Area | Actual status | Evidence and consequence |
| --- | --- | --- |
| P1 database infrastructure | `IMPLEMENTED` / integration `NOT_VERIFIED` | `backend/app/db/session.py` provides a synchronous SQLAlchemy engine, `SessionLocal`, `get_db()` and `SELECT 1`; PostgreSQL business tables do not exist. |
| Alembic baseline | `IMPLEMENTED` as an empty baseline | `migrations/versions/0001_baseline.py` has no business DDL. It must remain the parent of the first additive business migration. |
| P4 Decimal cost and ledger rules | `IMPLEMENTED` for pure Python | `quant_core/backtesting/costs.py` and `ledger.py` use finite `Decimal`, calculate commission/slippage once, use moving weighted average cost and zero cost basis on a complete close. No persistence scale or local Decimal Context is frozen. |
| P5 order and execution contracts | `IMPLEMENTED` pure Python | Orders, quotes, decisions, candidates, immutable PaperFills and deterministic Fill identities are validated in memory. |
| P5 account and reservations | `PARTIALLY_IMPLEMENTED` | `SharedPaperAccountWriter` serializes process-local commands and reservations. It does not provide PostgreSQL row locking, durable command identity, or restart recovery. |
| Fill projection | `PARTIALLY_IMPLEMENTED` | `submit_fill()` mutates an in-memory projection but intentionally leaves the order `PENDING`; a subsequent cancel can therefore observe a pending order after financial effects. |
| SELL settlement | `NOT_IMPLEMENTED` at the P5 shared writer | The current P5 SELL branch reduces position and attribution but does not add execution proceeds or subtract commission from `next_cash`; P4 has the correct immediate-cash formula and is not changed by this review. |
| Fill-time account gates | `PARTIALLY_IMPLEMENTED` | The P5 shared writer checks order, identity and reservation, but does not independently recheck enabled, halted and Kill Switch state at the durable Fill boundary. |
| Risk binding | `PARTIALLY_IMPLEMENTED` | `MinimumRiskChecker` is independently testable and the writer checks RiskDecision identity, but the durable command must bind the decision to the live account/session/quote inputs. |
| Attempt and UNKNOWN blocking | `PARTIALLY_IMPLEMENTED` | `InMemoryExecutionAttemptStore` is process-local and Coordinator-level. There is no durable account-wide unresolved-attempt gate. |
| Fill Registry | `PARTIALLY_IMPLEMENTED` | `InMemoryFillRegistry` is useful identity evidence but is not a financial source of truth and is lost on restart. |
| Projection atomicity | `PARTIALLY_IMPLEMENTED` | Prepare-then-commit reduces in-process failure risk; only one database transaction can guarantee Fill, ledger, reservation, projection and lifecycle atomicity across processes. |

Until the `NOT_IMPLEMENTED` and `PARTIALLY_IMPLEMENTED` items are repaired and
verified, the simulated account runtime must remain disabled for durable use.

## TD-P5-034 — Financial Precision and Quantization

**Status: PROPOSED.**

### Recommendation

Use `Decimal` for every application-side financial calculation with an
explicit local context candidate of `prec=80`. Use PostgreSQL `NUMERIC` only
after a field-specific, versioned persistence policy has validated the value.
The candidate storage types are:

| Value | Candidate type | Boundary rule under this proposal |
| --- | --- | --- |
| USD cash, cash delta, reservation amount | `NUMERIC(38,10)` | Reject a value that cannot be represented exactly, or apply an explicitly approved reservation policy; never rely on an implicit cast. |
| Execution, reference and mark price | `NUMERIC(38,10)` | Raw price identity is validated before persistence; no silent scale reduction. |
| Quantity and position quantity | `NUMERIC(38,10)` | Positive finite values only; a value that would become zero after quantization is rejected. |
| Commission, fee delta and cost basis | `NUMERIC(38,10)` | Commission is persisted once; total cost basis remains authoritative over average cost. |
| Average cost, realized PnL, unrealized PnL and equity | `NUMERIC(38,10)` | Derived values use the versioned policy; a zero-quantity close explicitly writes zero cost basis. |
| Slippage amount | `NUMERIC(38,10)` | Persist only if part of the approved audit payload. |
| BPS parameter | `NUMERIC(12,6)` | Model identity value, never a binary float. |
| Sequence and version | `BIGINT` | Positive or non-negative as defined by the entity contract. |
| Time | `TIMESTAMPTZ` | UTC-aware application values only. |

The preferred accounting rule is to reject authoritative facts that cannot be
represented at the approved scale. A separate, versioned policy may quantize
derived/display values. `ROUND_HALF_EVEN` is only a candidate for an explicit
approved boundary; it is not a universal rounding rule. A BUY reservation must
not round down. If a reservation policy is approved, it must round the held
amount upward or reject the order.

### Alternatives and rationale

1. **Strict rejection:** preserves exact financial facts and is the safest
   default for Fill, cash and cost basis, at the cost of rejecting unusual
   fractional values.
2. **One universal `ROUND_HALF_EVEN`:** easy to implement but unsafe because
   it can under-reserve a BUY and can hide cost-basis residuals.
3. **Field-specific versioned quantization:** supports derived values and
   reservations safely, but requires a durable policy identity and more tests.

The recommendation combines strict rejection for authoritative facts with
field-specific versioned quantization for explicitly approved derived or
reservation boundaries. It does not authorize any implementation yet.

### Required Decimal invariants

- Calculations run inside an application-owned local context; callers cannot
  change financial semantics through the process-global context.
- Multiplication and cost-basis arithmetic retain intermediate precision.
- PostgreSQL implicit scale conversion is prohibited at the repository
  boundary; values are checked or quantized before binding.
- Integer overflow, NaN, Infinity, negative forbidden values, and positive
  values that quantize to zero fail closed.
- Cost basis is authoritative; average cost is derived.
- A complete close sets both quantity and cost basis to exact Decimal zero.
- Fill identity canonicalization occurs before any database round trip.

### Independent Decimal examples

These examples are review evidence, not approved production constants. All
products below are computed using Decimal without intermediate rounding.

| # | Input and calculation | Expected result and acceptance implication |
| --- | --- | --- |
| 1 | `0.1234567890 × 0.0000000001` | `0.00000000001234567890`; this has 20 fractional digits and must be rejected or handled by an approved field policy, never implicitly rounded by PostgreSQL. |
| 2 | BUY `10 × 100.00 × 1.001` | Execution `100.100`, notional `1001.000`; with maximum commission `1.000`, full reservation is `1002.000`. |
| 3 | SELL `10 × 100.100 - 1.000` | Cash delta `+1000.000`; commission is included once and is not charged again during replay. |
| 4 | Buy `100 @ 100 + 1`, then `50 @ 101 + 0.50` | Cost basis `10001 + 5050.50 = 15051.50`; quantity `150`; exact average cost `100.343333333333...`. Average cost is derived, not the authority. |
| 5 | Sell `25 @ 102` with `0.25` commission from example 4 | Sold cost `2508.583333333333...`; remaining quantity `125`; remaining cost basis `12542.916666666666...`; realized PnL `41.416666666666...`. |
| 6 | Sell the remaining `125` shares at any valid positive price | Remaining quantity and cost basis are both exactly `0`, not a scale-rounded residual. |
| 7 | Two sequential sells of `25` and `125` from the same `150`-share position | The sum of sold cost bases equals the original `15051.50` exactly under the moving-average rule; the second close applies the explicit zeroing rule. |
| 8 | Very small positive `0.0000000001 × 0.0000000001` | Exact notional `0.00000000000000000001`; it must not silently become zero quantity, zero price or a false zero reservation. |
| 9 | `Decimal('1.0')` and `Decimal('1.00')` as the same numeric input | Fill identity must use the approved canonical Decimal representation before storage; a database round trip must not create a new Fill identity merely by changing trailing zeros. |

The final precision, scale, context, rounding, overflow and canonicalization
parameters require owner approval under P5-05-02.

## TD-P5-035 — Single-account Append-only Event Ledger

**Status: PROPOSED.**

### Recommendation

Use a single-account append-only event ledger rather than double-entry
accounting in v1. The account is one USD Long-only Cash Account with no
financing, margin, external settlement legs or multi-currency transfers.
Introducing journal debits and credits now would add semantics not present in
the approved P5 model.

Allowed initial entry types:

- `OPENING_CASH`
- `OPENING_POSITION`
- `BUY`
- `SELL`

Other financial operations remain `DEFERRED` until separately approved.

The proposed signed effects are:

```text
BUY  cash_delta = -(quantity * execution_price + commission)
SELL cash_delta =  (quantity * execution_price - commission)
```

`fee_delta` is an audit decomposition of the Fill effect. It is not an
additional replay charge. A Fill ID may create at most one financial ledger
effect. `OPENING_CASH` and `OPENING_POSITION` are immutable initialization
facts and have nullable `fill_id` and `order_id`; they require their own
idempotency identity and may not invent an accepted order to satisfy a
foreign key.

The rebuild source is ordered immutable ledger entries plus immutable order,
command, reservation, risk, Fill, attribution and recovery evidence. The
ledger is the financial authority; account and position rows are projections.
Initial cash is the sole opening cash fact. Initial positions require an
instrument, quantity, cost basis, attribution owner and initialization
identity. Realized PnL comes from SELL entries; cost basis is carried through
BUY and SELL allocation; Strategy Attribution is a verified ownership
projection, not a separate cash authority.

## TD-P5-036 — Database Naming and Identity Scope

**Status: PROPOSED.**

### Recommendation

Retain stable normalized TEXT business identifiers and make the execution
scope explicit:

| Identity | Proposed scope and constraint |
| --- | --- |
| `account_id` | Stable account primary key. |
| `command_id` | Unique per account: `(account_id, command_id)`. The content digest must conflict on reuse. |
| `client_order_id` | Unique per account: `(account_id, client_order_id)`. A broker/provider namespace is not silently added. |
| `order_id` | Globally unique immutable primary key. |
| `status_event_id` | Globally unique immutable primary key. |
| `reservation_id` | Globally unique immutable primary key; one active reservation per order. |
| `fill_id` | Globally unique immutable primary key; one successful Fill per order in v1. |
| `ledger_entry_id` | Globally unique immutable primary key; one financial effect per Fill. |
| `risk_decision_id` | Globally unique immutable primary key; original command/order identity is unique. |
| `execution_attempt_id` | Globally unique immutable primary key, linked to the original command, order and candidate digest. |
| `accepted_sequence` | Unique and non-null only for accepted orders within an account. |
| `ledger_sequence` | Unique and monotonic within an account. |

Use composite foreign keys containing `account_id` wherever an account-owned
ID is referenced. This prevents a valid-looking order, reservation, Fill or
ledger row from crossing accounts. `CREATED` status events allow
`previous_status IS NULL`; later transitions require a previous status.
Rejected commands may have a RiskDecision and status history without an
accepted order. A foreign key must never be satisfied by creating a fictitious
accepted order.

Quote evidence uses the original `(source, event_id)` and source sequence
identity, with instrument and payload digest checks. A Quote ID alone is not
enough to identify the source event. Cash and position reservations are
mutually exclusive by order and kind; an active BUY cannot have a position
reservation and an active SELL cannot have a cash reservation.

Database constraints enforce row-local facts. Account-wide sums, reservation
availability, FIFO blocking, cross-strategy ownership and account version
checks remain service-layer validations inside the locked account transaction.

## TD-P5-037 — Audit Retention and Market Data Evidence

**Status: PROPOSED.**

Retain indefinitely, or until a separately approved archival policy exists:

- orders, status history, commands and content digests;
- Fills, ledger entries, risk decisions, risk events and system events;
- active and terminal reservations;
- recovery and runtime checkpoints;
- all original quote/event evidence referenced by a Fill, decision, recovery
  watermark or dispute.

Do not automatically delete, compress or rewrite audit evidence. Large-scale
historical market data remains in the existing Parquet data architecture with
its own version, provenance and retention policy. `market_data_events` stores
the bounded event envelope and evidence needed for execution audit; it is not
a replacement for the complete historical Parquet lake. A future archive,
partition, compression or deletion policy requires an independent approval,
verifiable archive and recovery test.

## TD-P5-038 — PostgreSQL Isolation, Locking and Retry

**Status: PROPOSED.**

The candidate policy is `READ COMMITTED` plus a locked account aggregate and
an account-version predicate:

1. Begin the transaction and lock the account row with `SELECT ... FOR UPDATE`.
2. Read command, order, reservations, attempts and current projections only
   after the account lock.
3. Lock child rows in deterministic order: command/attempt, order, active
   reservations sorted by ID, then Fill/ledger identity rows.
4. Validate account version, accepted sequence, ledger sequence, risk,
   reservation and current execution gates.
5. Commit all facts and projections together; publish notifications only after
   commit.

The account row is always the first financial lock. No transaction waits for a
provider, network, user callback or external broker. The exact statement and
lock timeout values are approval parameters. Candidate SQLSTATE handling is:

| Condition | SQLSTATE family | Proposed handling |
| --- | --- | --- |
| Deadlock | `40P01` | Roll back, then retry the same command identity only within the approved retry budget. |
| Serialization failure if introduced by a future isolation change | `40001` | Roll back and retry only after re-reading all state. |
| Lock not available | `55P03` | Roll back and return a deterministic retryable diagnostic; do not partial-commit. |
| Statement/lock timeout | `57014` | Roll back. Outcome is not automatically known to be uncommitted; reconcile first. |
| Connection loss during commit | driver/connection error | Treat as UNKNOWN until command/order/Fill/ledger evidence proves the outcome. |

The candidate retry budget is at most two additional attempts for confirmed
concurrency failures, subject to owner approval. Retries preserve command,
order, reservation, attempt and Fill identities. UNKNOWN Commit is never
blindly retried. A retry after definitive absence of the original effect must
still revalidate current quote, session, Kill Switch and account state; it may
not perform an expired historical trade.

## TD-P5-039 — Alembic Migration and Rollback Policy

**Status: PROPOSED.**

Keep `0001_baseline` unchanged and introduce only additive, reviewed Alembic
revisions. The proposed dependency sequence is:

1. `0002` reference identities: instruments, strategies, strategy runs and
   trading sessions.
2. `0003` market event envelopes and immutable quote evidence.
3. `0004` paper accounts and account-level state/version constraints.
4. `0005` commands, orders, status history and risk decisions.
5. `0006` cash/position reservations and reservation lifecycle evidence.
6. `0007` durable Fill facts and execution-attempt evidence.
7. `0008` append-only ledger and account/position/strategy projections.
8. `0009` recovery checkpoints, runtime checkpoints, risk/system events and
   snapshot hashes.
9. `0010` cross-row-safe indexes, partial unique indexes and validated
   operational constraints that depend on all prior tables.

`market_data_subscriptions` remains deferred and is not a dependency of this
chain. `paper_command_records`, `paper_positions`,
`paper_strategy_positions`, `trading_sessions` and durable attempt evidence
must each have an explicit ownership and migration entry before models are
implemented.

Upgrade tests run against a disposable PostgreSQL database. Downgrade tests
must prove reversibility for an empty test database, but production downgrade
must not delete existing business data or rebuild a live Volume. Destructive
downgrades, table drops, data truncation and Volume recreation require a
separate human confirmation and are outside this task.

## TD-P5-040 — Verified Account Projections and Ledger Rebuild

**Status: PROPOSED.**

The durable source of financial truth is the ordered ledger. Rebuild and
verification must reconstruct at least:

- account cash and total reserved cash;
- account-level position quantities and cost basis;
- strategy attribution quantities and reserved quantities;
- realized PnL and the ledger cursor;
- account version, ledger sequence and snapshot hash.

The rebuild input is not the ledger alone. Immutable orders, command records,
status history, reservations, risk decisions, Fills, quote evidence,
execution attempts and recovery checkpoints are required to reconstruct
non-financial lifecycle and reconciliation state. Therefore the system must
not claim that a financial ledger alone recreates all order state.

Projection verification compares rebuilt values, sequence/version and hashes
with the stored projection. Any mismatch pauses the account, records a
diagnostic and enters reconciliation. Historical ledger entries are never
edited to repair a projection; the projection is rebuilt or the discrepancy
is manually resolved under an approved operation.

## TD-P5-041 — Durable Execution Attempts and Account Reconciliation Gate

**Status: PROPOSED.**

### Alternatives

- **A — independent `paper_execution_attempts` table:** clear lifecycle,
  unique Attempt ID and direct queries for UNKNOWN; adds one durable table.
- **B — `paper_command_records` plus immutable Attempt Event History:** fewer
  top-level business concepts, but requires a normalized append-only child
  history and careful query rules.

The recommended choice is **B as a logical model**, implemented as an
append-only `paper_command_attempt_events` child relation of
`paper_command_records`. This avoids treating a mutable command row as the
only evidence while keeping command and attempt recovery in one identity
boundary. If implementation review shows that a child relation cannot meet
the query/locking requirements, the explicit table in option A is the safe
fallback; this is an approval gate, not an implementation decision here.

Every attempt event must carry:

- `execution_attempt_id`;
- original `account_id`, `command_id`, `order_id` and candidate `fill_id`;
- canonical candidate digest and policy/model identities;
- phase (`CREATED`, `VALIDATED`, `SUBMITTED`, `COMMIT_UNKNOWN`, `COMMITTED`,
  `NOT_COMMITTED`, `IDENTITY_CONFLICT`, `RECONCILIATION_REQUIRED`);
- commit evidence, account version and ledger identity when available;
- event time, recorded time and diagnostic.

The first attempt evidence is persisted before a financial submission is
allowed. A lost response, missing commit evidence or identity conflict sets an
account-level reconciliation gate. The gate blocks all later account
financial operations, not only the next FIFO order, except emergency Kill
Switch activation. A missing attempt record does not prove that nothing
committed. Only an authoritative query proving the original transaction ended
without effect permits re-evaluation of the same identities.

Recovery never creates a new Fill ID, never reapplies slippage or commission,
never replays a historical order, and never bypasses a stale quote, closed
session or active Kill Switch. There is no automatic conflict-release API in
this proposal; release requires a separately approved reconciliation command
that revalidates current account and order state.

## Persistence blockers and repair work packages

The following are explicit gates, not silently accepted behavior:

| Blocker | Required package | Minimum acceptance evidence |
| --- | --- | --- |
| In-memory Fill can leave a cancellable `PENDING` order | P5-05-06/07 | Atomic durable Fill test proves one transaction consumes reservation, writes Fill/ledger/projections and transitions `PENDING -> FILLED`; cancel race has one winner. |
| P5 SELL cash settlement missing | P5-05-06 | BUY/SELL cash, commission, cost basis and realized PnL golden tests agree with P4 formulas. |
| Fill does not recheck account/Kill Switch gates | P5-05-07 | Gate changes between acceptance and Fill fail closed without financial writes. |
| UNKNOWN lacks durable account-wide blocking | P5-05-07/08 | Restart and multi-process tests show all later account financial commands blocked until verified reconciliation. |
| Risk decision not bound to live account/session/quote inputs | P5-05-05/07 | Mismatched account, strategy, order, quantity, price, quote and version tests create no reservation or Fill. |
| Partial in-memory state mutation | P5-05-07 | Injected failure proves no partial Fill, ledger, reservation, projection or lifecycle state. |
| Recovery watermarks/history can be misused | P5-05-08 | Old sequence, invalid recovery and duplicate invalid quality events remain blocked and cannot create a Fill. |
| Direct Account Execution Port bypasses FIFO | P5-05-07 | Durable command boundary rejects a candidate without accepted order/attempt/FIFO evidence. |
| Rejected command leaks reservation | P5-05-05/07 | Rejected and definitely-not-committed order tests show no active reservation remains. |
| New command ID bypasses UNKNOWN | P5-05-05/08 | Account-level reconciliation gate blocks a new command until the original identity is resolved. |

No real or durable simulated account path is enabled until these gates pass.

## P5-05-02 approval checklist — historical pre-approval record

Before the final freeze, human approval was required for:

- TD-P5-034 through TD-P5-041;
- exact NUMERIC precision/scale, Decimal context and field-specific rounding;
- identity scope and canonical Decimal representation;
- retention/archive policy and market-event evidence boundary;
- READ COMMITTED, timeout and retry budget;
- migration sequence and downgrade policy;
- attempt evidence relation/table and account-wide reconciliation gate;
- acceptance of the listed P5-03/P5-04 repair work packages.

Until approval, P5-05-03 must not create SQLAlchemy business models or tables.

## Historical status superseded by final freeze

The `PROPOSED` labels and approval checklist above are retained as the audit
record of the pre-approval review. They are superseded by the approved
registry and the concentrated freeze record in
`docs/p5_persistence_final_freeze.md`. Implementation is still gated by the
open blockers documented in this file.

## Final decision-review revisions

The following sections are the final freeze-preparation amendments and
supersede any earlier less-specific wording in this document. They do not
change the status of any decision: TD-P5-034 through TD-P5-041 remain
`PROPOSED`.

### TD-P5-034 residual-preserving cost allocation

The authoritative value is the current total Cost Basis. Average Cost is
derived and must never be used as an independently persisted authority. With
an approved accounting precision policy version, a partial SELL uses:

```text
if sold_quantity < current_quantity:
    sold_cost_basis = quantize(
        current_cost_basis * sold_quantity / current_quantity,
        scale=10,
        rounding=ROUND_HALF_EVEN,
    )
    remaining_cost_basis = current_cost_basis - sold_cost_basis
else:
    sold_cost_basis = current_cost_basis
    remaining_cost_basis = Decimal("0")
```

The calculation runs in an application-owned `localcontext(prec=80)`
candidate policy. The caller's global Decimal Context cannot change the
financial result. PostgreSQL never performs an implicit scale conversion.
Authoritative values outside the approved `NUMERIC(38,10)` representation fail
closed before binding.

Residual allocation is deliberately asymmetric: only the sold allocation is
quantized for a partial sale, and the remainder is obtained by subtraction.
This preserves:

```text
original_cost_basis = sum(all_sold_cost_basis) + remaining_cost_basis
```

Each subsequent partial sale starts from the current remaining Cost Basis. On
the final sale, the sold cost equals the entire current Cost Basis and the
remaining quantity and Cost Basis are both exact `Decimal("0")`. No historical
Ledger Entry is edited to repair a residual.

For a SELL, the same Fill's authoritative fields produce:

```text
cash_delta = execution_quantity * execution_price - commission
realized_pnl_delta = cash_delta - sold_cost_basis
```

Commission is deducted exactly once. Replay consumes the recorded
`sold_cost_basis`/ledger effect and never recomputes an additional fee.
`accounting_precision_policy_version` must be included in the Fill/ledger
audit identity and in any future persistence identity that can change these
results.

Required design tests are A–I: single partial sale, repeated partial sales,
full close after repeated sales, cumulative conservation, tiny quantity/price,
commission-bearing realized PnL, duplicate replay, NUMERIC overflow rejection,
and `ROUND_HALF_EVEN` tie boundaries. Expected values must be independently
calculated Decimal values, not copied from production functions. These tests
are not implemented in this documentation task.

### TD-P5-038 explicit PostgreSQL parameters

The proposed initial engineering budget is:

| Parameter | Proposed value | Rationale and status |
| --- | --- | --- |
| Isolation | `READ COMMITTED` | Account row lock and version predicate serialize financial writes; `PROPOSED`, requires PostgreSQL concurrency evidence. |
| `lock_timeout` | `2000ms` | Bounds lock waits in a local paper runtime; `PROPOSED`, must be measured under contention. |
| `statement_timeout` | `10000ms` | Prevents an individual account command from hanging indefinitely; `PROPOSED`, must be validated with real queries. |
| Deadlock/serialization retry budget | At most 2 additional attempts | Same identities only, after confirmed `40P01` or approved `40001`; `PROPOSED`. |
| Retryable SQLSTATE | `40P01`; `40001` only if applicable | Roll back and re-read all state before retrying. `55P03` and `57014` are not proof of non-commit. |
| UNKNOWN commit | No blind retry | Query original evidence and keep the account blocked until resolved. |

The lock order is: account row; command/attempt row; order row; active
reservations in stable ID order; Fill/ledger identity rows; projection rows.
Kill Switch uses the account row and then pending orders in
`(accepted_sequence, order_id)` order, but it may activate even while the
reconciliation gate is active.

### TD-P5-041 emergency Kill Switch permission

An unresolved UNKNOWN, `IDENTITY_CONFLICT` or
`RECONCILIATION_REQUIRED` state blocks financial execution but does not remove
the emergency ability to activate the Kill Switch:

| Operation | Unresolved UNKNOWN |
| --- | --- |
| New order submission | BLOCKED |
| New BUY/SELL execution or Fill submission | BLOCKED |
| Automatic order recovery or historical re-execution | BLOCKED |
| Ordinary cancel and reservation release | BLOCKED unless original state is verified |
| Kill Switch activation | ALLOWED |
| Keep Kill Switch ACTIVE | ALLOWED |
| Kill Switch release | BLOCKED |
| Account return to normal execution | BLOCKED |
| Reconciliation query and audit | ALLOWED |
| Read-only projection check | ALLOWED |

Kill Switch activation uses a stable command identity, locks the account,
persists ACTIVE state, appends an immutable Risk/System Event, increments the
Account Version and leaves all Attempt Evidence and the reconciliation gate
untouched. ACTIVE is checked before any later execution qualification.

An UNKNOWN order's Reservation is not released, and its order is not changed
to `CANCELLED` or `FILLED`. Other orders that are confirmed `PENDING` and have
no unresolved execution Attempt may be cancelled and released by the normal
Kill Switch transaction. This does not authorize touching the unknown order.

If PostgreSQL is unavailable, runtime execution fails closed immediately. A
process-local stop must not be reported as a durable Kill Switch commit. After
database recovery, durable state must be verified before any normal execution
is considered.

### TD-P5-041 two-transaction execution boundary

Durable Attempt Evidence and financial settlement are separate transactions.
The following replaces any interpretation in which an Attempt row and a Fill
financial effect share one transaction.

#### Transaction A — Durable Attempt Preparation

```text
BEGIN
  lock account
  validate command/order identity, accepted_sequence and FIFO
  validate account reconciliation gate and Kill Switch state
  validate account/order eligibility
  persist original Attempt Evidence
  persist candidate Fill identity, canonical digest and model/policy identities
  set the reconciliation gate to active for this Attempt
  append SUBMITTED phase
COMMIT
```

Only a confirmed Transaction A commit permits Transaction B. If its commit
result is UNKNOWN, no new Attempt or Fill identity is created and Transaction B
is forbidden. The account remains blocked and the original identities enter
reconciliation.

#### Transaction B — Atomic Financial Commit

```text
BEGIN
  lock account
  verify original Attempt identity and eligible phase
  verify account version, order identity and active Reservation
  revalidate account enabled/halted state and Kill Switch
  revalidate current quote/session/execution eligibility
  insert immutable PaperFill
  insert exactly one Ledger Entry
  consume Reservation
  update cash, position and strategy-attribution projections
  update Account Version and Ledger Sequence
  append FILLED status event
  append COMMITTED Attempt Event
  clear the account reconciliation gate only if no other unresolved Attempt exists
COMMIT
```

Fill, Ledger, cash, positions, attribution, Reservation, `FILLED`, Attempt
COMMITTED and the conditional gate transition are one Transaction B. The
account gate clears only when no other unresolved Attempt remains. Any failure before commit
rolls back all of them. A lost commit response is `UNKNOWN`: no new Fill ID,
commission, slippage, ledger entry, reservation release or automatic recovery
is allowed. The system queries command, Attempt, order, Fill, ledger,
Reservation, Account Version and status-event identities; only a complete
committed set returns the original success, and only definitive non-commit
allows re-evaluation with the same identities and fresh current eligibility.

Attempt Event History is append-only and supports:
`CREATED -> VALIDATED -> SUBMITTED -> COMMIT_UNKNOWN/COMMITTED/NOT_COMMITTED`
with `IDENTITY_CONFLICT` and `RECONCILIATION_REQUIRED` as fail-closed terminal
or holding phases. Identical repeated events are idempotent; different content
for the same identity is a conflict. There is no automatic conflict-release
operation.

Required fault-injection coverage includes Transaction A failure/unknown,
process death before B, B failure before Fill, after Fill, after Ledger, after
projection and before `FILLED`, complete B with lost response, restart,
multi-process same Attempt, new-command bypass and direct-port bypass. These
are acceptance tests for P5-05-07/08, not implemented here.
