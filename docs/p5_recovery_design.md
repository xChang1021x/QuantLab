# P5 Recovery and Continuity Design

## Recovery invariant

TD-P5-005, TD-P5-012 and TD-P5-031 are `APPROVED`: recovery uses State-only
Replay. TD-P5-032 is `APPROVED`: the append-only durable ledger is the
financial source of truth and all projections must be verified against it.
TD-P5-033 is `APPROVED`: checkpoints carry account and strategy versions,
event/sequence watermarks, session identity, context hash and schema version.

When state cannot be verified, the system remains paused. Recovery may rebuild
state, but it must not replay old market events as new execution opportunities.
Event replay is for state reconstruction and audit; it is not a second trading
path. Historical orders, fills, fees and ledger effects are never re-triggered.

## Recovery sequence

```mermaid
sequenceDiagram
    participant App as Paper Runtime
    participant DB as PostgreSQL
    participant Feed as Provider
    participant Risk as Risk Gate
    App->>Risk: stop new orders / enter recovering
    App->>DB: load account, reservations, orders, fills, ledger, checkpoint
    DB-->>App: durable state
    App->>App: verify identities, versions and ledger projection
    App->>DB: record recovery diagnostics
    App->>Feed: reconnect without executing historical opportunities
    Feed-->>App: current event stream + watermark
    App->>App: detect gaps and request bounded recovery
    App->>App: rebuild strategy context only
    App->>Risk: confirm account/data/risk state
    Risk-->>App: resume or remain paused
```

Detailed order:

1. Stop new orders and pause strategy runtimes.
2. Load account, ledger, reservations, orders, fills and checkpoints.
3. Verify append-only identities, sequence/version and projection consistency.
4. Restore unfilled orders and reservation amounts exactly once.
5. Mark unknown transaction outcomes for reconciliation; do not resubmit.
6. Reconnect provider and establish a new live watermark.
7. Detect and record gaps; recover data for context only.
8. Validate quote freshness and trading session.
9. Rebuild strategy contexts without backdated order creation.
10. Re-run risk-state checks and require a valid resume gate.
11. Resume only after all checks pass; otherwise remain paused.

An unknown database commit enters `RECONCILIATION_REQUIRED`. Recovery queries
the original command ID, order ID, fill ID and ledger identity. If committed,
it restores the original result; if definitively not committed, it may retry
with the same idempotency identity. If unresolved, it remains paused and never
creates a new Fill ID.

## Failure behavior

| Failure | Required behavior |
| --- | --- |
| Provider disconnect | Pause new execution, retain audit state, reconnect with bounded backoff. |
| Network/WebSocket disconnect | Do not fill from absent data; reconnect and establish a new watermark. |
| Duplicate event | Idempotent no-op after identity/content check. |
| Out-of-order event | Buffer/reject according to approved watermark policy; never silently reorder history. |
| Gap | Record gap, request bounded recovery, do not retroactively fill missed opportunities. |
| Strategy exception | Isolate and pause that run; account and other strategy runs remain auditable. |
| Database failure | Do not report success; keep command in reconciliation-required state. |
| Application restart | Restore from durable source and verify before resuming. |
| Inconsistent account state | Fail closed; require operator review. |
| Stale quote after recovery | No fill until a valid current quote arrives. |

## Checkpoints

A checkpoint should include account version, strategy-run version, last
processed source/sequence, availability watermark, processing watermark,
session identity, runtime state version, and a hash of the replayed input
identity. Checkpoints are advisory recovery metadata, not a replacement for
the append-only ledger.

## P5-08 acceptance scenarios

- Restart with filled and pending orders restores identical state.
- A duplicate fill after restart is idempotent.
- A database commit failure yields no false successful fill.
- Gap recovery rebuilds context but produces no retroactive fill.
- Recovery pauses until account, quotes, session and risk state are valid.
- P4 Golden, Runner and cross-process tests remain green after shared changes.

## P5-03-02 process-local boundary

The P5-03-02 Order Manager and Account Writer are deliberately in-memory
scaffolding. They provide command idempotency, immutable status history and
accepted-sequence ordering only for the lifetime of the process. They do not
provide restart durability, PostgreSQL transaction outcomes, checkpoint
recovery, reservations, fills or ledger replay.

The submission boundary models unknown commit outcomes explicitly. Before
acceptance, an unknown result has no acceptance timestamp or sequence. After
acceptance, it preserves both values and enters `RECONCILIATION_REQUIRED`.
Neither state is automatically resumed or resubmitted. A missing or failed
risk decision also fails closed at the pre-acceptance reconciliation boundary.
The later durable implementation must reconcile the original command/order
identity against PostgreSQL before deciding whether an operation committed;
it must not create a new identity to bypass uncertainty.

## P5-05-01 durable reconciliation design

The durable reconciliation sequence is defined in
`docs/p5_persistence_implementation_plan.md`: query the original command,
order/status history, Fill, ledger identity, account version, reservation and
risk/system diagnostics under the account lock. A committed original result is
returned unchanged; a definitively absent transaction may retry with the same
command identity; an unresolved or inconsistent result remains paused in
`RECONCILIATION_REQUIRED`.

State-only Replay rebuilds projections from immutable ledger facts and verified
snapshots. It never calls the execution coordinator, creates a new Fill ID,
reapplies commission/slippage or releases an uncertain reservation. The
process-local `SharedPaperAccountWriter` remains non-durable until P5-05
implements and verifies this PostgreSQL boundary.

The expanded transaction specification in
`docs/p5_transaction_design.md` also covers Fill submission unknowns, Kill
Switch races and projection rebuild. Recovery must account for durable command
records and execution-attempt identity in addition to order, Fill, ledger,
reservation and account-version evidence.

Pending cancellation is process-local and only changes an order from
`PENDING` to `CANCELLED`; it does not release a reservation because no
reservation exists in P5-03-02. No recovery claim should be made from these
in-memory snapshots after a process restart.
## P5-05-02 decision-review additions

The recovery design remains State-only Replay. TD-P5-041 approves durable
execution-attempt evidence recorded before financial submission, with an
account-wide reconciliation gate for UNKNOWN Commit and unresolved identity
conflict. A missing attempt record is not proof that a transaction did not
commit.

Recovery queries the original command, attempt, order, status history, Fill,
ledger, reservation, account version and projection hash under the account
lock. Only a definitive proof of non-commit permits re-evaluation using the
same command/order/Fill identities. Recovery never creates a new Fill ID,
reapplies commission or slippage, replays historical orders, bypasses a stale
quote or closed session, or auto-releases a conflict gate.

Projection rebuild requires immutable financial and non-financial evidence:
ledger entries, orders, commands, reservations, risk decisions, quote
evidence, attribution and checkpoints. A ledger-only replay cannot recreate
all order lifecycle state. Any ledger/projection/hash mismatch pauses the
account and preserves historical facts for controlled reconciliation.

## UNKNOWN and emergency Kill Switch boundary

TD-P5-041 separates execution into two transactions. Transaction A commits
Attempt Evidence, candidate Fill identity, canonical digest, policy identities
and `SUBMITTED` before Transaction B may begin. Transaction B atomically
commits PaperFill, one Ledger Entry, cash, positions, attribution, Reservation
consumption, `FILLED`, Attempt `COMMITTED` and the account gate transition.
Transaction A UNKNOWN prevents B. Transaction B commit-response loss remains
UNKNOWN until the original command, attempt, order, Fill, ledger, Reservation,
Account Version and status-event identities are reconciled.

An unresolved account gate blocks new orders, BUY/SELL/Fill execution,
automatic recovery, historical re-execution and ordinary cancellation/release
unless the original state is verified. Emergency Kill Switch activation is
allowed: it uses a stable command identity, locks the account, persists ACTIVE,
appends immutable Risk/System evidence and increments Account Version. It does
not clear the gate, overwrite Attempt Evidence, release an UNKNOWN
Reservation or force the unknown order to `CANCELLED`/`FILLED`. Kill Switch
release and normal execution remain blocked.

If PostgreSQL is unavailable, the runtime may stop locally but must not claim
durable Kill Switch activation. Database recovery requires durable state
verification before normal execution. State-only Replay preserves all attempt
and gate evidence and never creates a new Fill ID or repeats financial costs.

The static persistence mapping preserves the full recovery evidence required
by this design: Attempt candidate payload and policy identities, command/order
identity, Fill/Ledger references, account version, source and internal market
event identity, session, strategy version, context hash and ordered available/
processing watermarks. These fields are metadata contracts only until the
Repository and PostgreSQL transaction gates are implemented.
