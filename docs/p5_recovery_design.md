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
