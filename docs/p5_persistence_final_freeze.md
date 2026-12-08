# P5-05-02 PostgreSQL Persistence Final Freeze

## Human approval record

- Approval statement: “我正式批准 TD-P5-034 至 TD-P5-041 全部八项技术决策及上述冻结参数和工程约束。”
- Approval date: 2026-12-08.
- Approval baseline: `55a4706 docs: finalize p5 persistence decision review`.
- Scope: PostgreSQL persistence design and engineering constraints.
- This freeze authorizes the separate P5-05-03 static SQLAlchemy model task;
  Alembic migrations, database DDL/DML, paper-account runtime enablement and
  live trading remain unauthorized.

The eight decisions below are `APPROVED`. `APPROVED` means the design is
frozen; it does not mean the implementation or verification is complete.

## Frozen decisions

| Decision | Frozen result |
| --- | --- |
| TD-P5-034 | Python `Decimal`, application-owned `localcontext(prec=80)`, `NUMERIC(38,10)` financial values, `NUMERIC(12,6)` BPS, `BIGINT` sequence/version and `TIMESTAMPTZ`; authoritative overflow/non-representable values reject; PostgreSQL implicit rounding forbidden. |
| TD-P5-035 | Single USD Long-only account-event ledger; no double-entry, margin, leverage, shorting or multi-currency settlement; allowed entries are `OPENING_CASH`, `OPENING_POSITION`, `BUY`, `SELL`. |
| TD-P5-036 | Stable TEXT identities; `(account_id, command_id)`, `(account_id, client_order_id)`, `(account_id, accepted_sequence)` and `(account_id, ledger_sequence)` are account-scoped; account/order/Fill/ledger/reservation/status/risk/attempt IDs are globally unique; composite account FKs protect ownership. |
| TD-P5-037 | No automatic deletion, compression or rewrite of financial/audit history; retain Fill-referenced quote evidence; large historical market data remains in Parquet. |
| TD-P5-038 | `READ COMMITTED`; account row first with `SELECT FOR UPDATE`; deterministic child lock order; `lock_timeout=2000ms`; `statement_timeout=10000ms`; at most 2 additional retries for confirmed `40P01` and applicable `40001`; UNKNOWN is reconciled, never blindly retried. |
| TD-P5-039 | Preserve `0001_baseline`; use additive dependency-ordered Alembic revisions; destructive live downgrade and Volume recreation are forbidden. |
| TD-P5-040 | Append-only Ledger is the financial source of truth; account, positions, attribution and snapshots are verified projections; rebuild includes non-financial lifecycle and recovery evidence. |
| TD-P5-041 | Use `paper_command_records` plus immutable `paper_command_attempt_events`; Attempt Preparation and Financial Commit are separate transactions; unresolved UNKNOWN/identity conflict blocks financial operations, while emergency Kill Switch activation remains allowed. |

## Financial and ledger rules

For partial SELL:

```text
sold_cost_basis = quantize(
    current_cost_basis * sold_quantity / current_quantity,
    scale=10,
    rounding=ROUND_HALF_EVEN,
)
remaining_cost_basis = current_cost_basis - sold_cost_basis
```

For complete close, the entire current Cost Basis is assigned to the final
sale and both remaining quantity and Cost Basis become exact zero. Cost Basis
is authoritative; Average Cost is derived. `accounting_precision_policy_version`
is part of the financial audit identity.

```text
BUY  cash_delta = -(quantity * execution_price + commission)
SELL cash_delta =  (quantity * execution_price - commission)
SELL realized_pnl_delta = cash_delta - sold_cost_basis
```

`fee_delta` is an audit component and is never charged again during replay.

## Identity and Attempt Event rules

`execution_attempt_id` identifies one attempt. `attempt_event_id` identifies
one immutable event within that attempt. An Attempt may have multiple events;
the Attempt ID must not be unique across the event history. Identical events
are idempotent; different content for the same event identity is a conflict.

The phase graph is:

```text
CREATED -> VALIDATED -> SUBMITTED -> COMMITTED
                                  -> NOT_COMMITTED
                                  -> COMMIT_UNKNOWN -> RECONCILIATION_REQUIRED
                                  -> IDENTITY_CONFLICT
```

## Transaction boundaries

Transaction A locks the Account, validates command/order/FIFO/risk/gate state,
persists the original Attempt, Candidate Fill identity, digest, model/policy
identity, Account Version and `SUBMITTED`, then commits.

Transaction B is allowed only after confirmed A commit. It locks and verifies
the original Attempt, Account Version, order, Reservation, account gates,
current Quote/Session eligibility, then atomically writes PaperFill, one
Ledger Entry, cash, positions, attribution, Cost Basis, PnL, Reservation
consumption, Account Version, Ledger Sequence, `FILLED` and Attempt
`COMMITTED`. Gate clearing is conditional on there being no other unresolved
Attempt.

If either commit response is lost, the result is UNKNOWN. No new identity,
duplicate commission, duplicate slippage, duplicate ledger effect or
Reservation release is allowed. Only complete original evidence may return
success; definitive proof of non-commit is required before re-evaluation.

## Account Gate and Kill Switch

| Operation | Unresolved UNKNOWN |
| --- | --- |
| New order, BUY, SELL, Fill | BLOCKED |
| Historical re-execution / automatic recovery | BLOCKED |
| Unverified cancel or Reservation release | BLOCKED |
| Kill Switch activation | ALLOWED |
| Keep Kill Switch ACTIVE | ALLOWED |
| Kill Switch release / account resume | BLOCKED |
| Reconciliation query / read-only verification | ALLOWED |

Kill Switch activation is account-locked, durable, versioned and audited. It
does not clear the reconciliation gate, release an UNKNOWN Reservation or
change the unknown order to `CANCELLED` or `FILLED`. PostgreSQL outage permits
only local fail-closed stopping; durable activation must be verified later.

## Migration dependency order

1. `0002`: instruments, strategies and trading sessions.
2. `0003`: paper accounts and account state/version.
3. `0004`: strategy runs, market data events and quote evidence.
4. `0005`: paper orders.
5. `0006`: command records, status history and reservations.
6. `0007`: Fill facts and risk/system evidence after command records.
7. `0008`: append-only ledger and account/position/strategy projections.
8. `0009`: Attempt Event History and recovery/runtime checkpoints.
9. `0010`: dependent indexes, partial unique indexes and validated operational
   constraints.

P5-05-04-01 implements this ownership plan as explicit Alembic revisions only.
The existing baseline is unchanged; upgrade and downgrade were validated in
offline SQL mode. No PostgreSQL migration was executed.

`market_data_subscriptions` remains `DEFERRED`. `0001_baseline` is unchanged.
Downgrade testing is limited to isolated disposable databases.

## Implementation gates and blockers

The following remain open and are not resolved by approval:

- in-memory Fill can leave an order `PENDING`;
- P5 SELL cash settlement is incomplete;
- Fill-time account/Kill Switch gates need durable enforcement;
- durable Attempt/UNKNOWN blocking is not implemented;
- RiskDecision live-account binding is incomplete;
- in-memory state changes are not cross-process atomic;
- recovery watermark/quality isolation requires durable verification;
- direct Account Execution Port bypass and rejected-order Reservation leakage
  require database-boundary tests;
- a new command ID must not bypass the account reconciliation gate.

These are assigned to P5-05-05 through P5-05-08 and must be implemented and
tested before the durable paper-account runtime is enabled. PostgreSQL
integration remains `NOT_VERIFIED`; Live Trading remains `DISABLED`.
