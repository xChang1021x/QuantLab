# P5-05-03 SQLAlchemy Domain Models

## Scope

P5-05-03 implements the approved static ORM scope on the existing
`backend.app.db.base.Base`. Importing `backend.app.db.models` only registers
metadata. It does not create an Engine, open PostgreSQL connections, execute
`metadata.create_all()`, write data, run Alembic, or enable paper trading.

The ORM layer is an adapter owned by `backend`; `quant_core` remains free of
SQLAlchemy imports and continues to own provider-neutral paper and backtest
contracts.

## Module layout and entity inventory

| Module | Models | Tables |
| --- | --- | --- |
| `reference.py` | `Instrument`, `Strategy`, `StrategyRun`, `TradingSession` | `instruments`, `strategies`, `strategy_runs`, `trading_sessions` |
| `market.py` | `MarketDataEvent` | `market_data_events` |
| `account.py` | `PaperAccount`, `PaperCommandRecord` | `paper_accounts`, `paper_command_records` |
| `orders.py` | `PaperOrder`, `PaperOrderStatusHistory` | `paper_orders`, `paper_order_status_history` |
| `reservations.py` | `PaperCashReservation`, `PaperPositionReservation` | `paper_cash_reservations`, `paper_position_reservations` |
| `financial.py` | `PaperFill`, `PaperLedgerEntry`, `PaperAccountSnapshot`, `PaperPosition`, `PaperStrategyPosition` | `paper_fills`, `paper_ledger_entries`, `paper_account_snapshots`, `paper_positions`, `paper_strategy_positions` |
| `attempts.py` | `PaperCommandAttemptEvent` | `paper_command_attempt_events` |
| `risk.py` | `RiskDecision`, `RiskEvent`, `SystemEvent` | `risk_decisions`, `risk_events`, `system_events` |
| `recovery.py` | `RecoveryCheckpoint`, `StrategyRuntimeCheckpoint` | `recovery_checkpoints`, `strategy_runtime_checkpoints` |

There are 22 MUST entities. `market_data_subscriptions` remains DEFERRED and
has no ORM table.

## R1–R4 implementation corrections

### R1 — migration dependency order

The corrected dependency order is:

```text
0001 baseline
  -> 0002 instruments / strategies / trading_sessions
  -> 0003 paper_accounts
  -> 0004 strategy_runs / market_data_events
  -> 0005 paper_orders
  -> 0006 commands / status / reservations
  -> 0007 fills / risk / system evidence
  -> 0008 ledger / projections / snapshots
  -> 0009 attempt events / recovery and runtime checkpoints
  -> 0010 operational indexes and validated constraints
```

The ORM has no circular foreign-key dependency. `PaperCommandRecord.order_id`
is nullable so rejected commands do not require a fictitious accepted order.
Attempt events reference the command and optionally the order/ledger; a
`SUBMITTED` event does not require a Fill or Ledger row. The Ledger FK is
created in `0009`, after `paper_ledger_entries` is created in `0008`; no current
FK is deferred.

### R2 — Attempt Event identity

`execution_attempt_id` is the stable identity of one attempt and is deliberately
not unique in `paper_command_attempt_events`. Each immutable event has its own
globally unique `attempt_event_id` and an `attempt_event_sequence` unique within
the attempt. The row preserves account, command, optional order, candidate Fill
identity, canonical candidate digest, phase, version/evidence and diagnostic.

`COMMITTED` may reference the durable Ledger identity. `SUBMITTED`,
`COMMIT_UNKNOWN`, `NOT_COMMITTED` and `IDENTITY_CONFLICT` do not require a Fill
or Ledger to exist. Cross-account command/order/ledger references use composite
foreign keys.

### R3 — Account Gate persistence

`paper_accounts.execution_gate_state` distinguishes `normal`, `in_flight`,
`reconciliation_required` and `identity_conflict`. Gate ownership is retained
in `gate_owner_execution_attempt_id`, `gate_owner_command_id` and the versioned
`gate_diagnostic` payload. `kill_switch_state` is an independent `inactive` or
`active` state, while `enabled` and `halted` remain separate account controls.

These fields are durable state contracts only. Gate transitions, account locks,
UNKNOWN reconciliation and clearing ownership are later Repository/transaction
work; an ORM Boolean does not authorize unconditional gate clearing.

### R4 — Financial projection fields

Cost Basis is authoritative. `paper_positions` and
`paper_strategy_positions` persist quantity, reserved quantity and Cost Basis;
Average Cost is derived as Cost Basis / Quantity and is intentionally not
stored, avoiding an unapproved second rounding policy. Account version and
ledger sequence remain explicit on account/projection/ledger rows.

The account's `accepted_sequence` is the durable last-allocation cursor used by
the later locked Account Writer. `ledger_sequence` is account-scoped and
unique on the Ledger. Strategy attribution is represented by
`paper_strategy_positions` and the strategy-run composite foreign key.

Risk decisions retain account/order/strategy identities plus input snapshot,
market event, quantity, execution price and quote evidence fields. Market event
rows retain source, source event ID, quote ID, instrument, payload identity and
availability timestamps. Runtime checkpoints retain event cursor, sequence,
availability, session, context hash, account version and checkpoint version.

## Constraints and classifications

- Financial values use `NUMERIC(38,10)` with `asdecimal=True`; BPS policy is
  `NUMERIC(12,6)`. No Float/Double financial column exists.
- Identities use `TEXT`; sequence and version values use `BIGINT`; timestamps
  use timezone-aware `TIMESTAMP WITH TIME ZONE`.
- Composite account keys protect order, strategy-run, reservation, Fill, risk,
  ledger, command and attempt ownership.
- Row-level checks cover positive quantities/prices, non-negative cash and
  positions, reservation bounds, accepted metadata pairing, event causality,
  status values, ledger types and attempt phases.
- Unique constraints cover account-scoped command/client/accepted sequences,
  one successful Fill per order, one financial Ledger effect per Fill and one
  Attempt Event sequence per execution attempt.
- Immutable facts/history: market events, fills, ledger entries, status history,
  risk decisions/events, system events, checkpoints and snapshots.
- Mutable verified projections: account, current order, reservations,
  positions, strategy attribution and runtime state.

ORM constraints do not enforce cross-row FIFO, aggregate reservation totals,
transaction atomicity, append-only permissions, PostgreSQL lock behavior or
Decimal overflow/rejection at the Repository boundary. Those remain later
P5-05-04 through P5-05-09 work.

## Static validation and next input

`tests/unit/test_p5_sqlalchemy_models.py` validates the 22-table inventory,
deferred-table absence, one Base, PostgreSQL DDL compilation, FK target and
composite-key integrity, numeric/time mappings, identity constraints, opening
Ledger nullability, attempt-event multiplicity and domain-layer independence.

PostgreSQL DDL compilation is static evidence only. PostgreSQL integration,
Alembic upgrade/downgrade, repository behavior, append-only permissions,
concurrency and durable UNKNOWN recovery remain `NOT_VERIFIED` and belong to
P5-05-04 onward.

## Final review fixes R5–R12

The follow-up review is recorded in `docs/p5_sqlalchemy_model_review_fixes.md`.
The migration ownership registry now places command records before risk
decisions, keeps the Attempt Event Ledger reference after the Ledger table,
and verifies that every current FK parent precedes its child without a
deferred FK. Attempt events retain the complete candidate payload and phase-
specific commit evidence. Runtime checkpoints map source event identity,
internal market-event identity, instrument, session, strategy version,
available/processing watermarks and context hash.

All account-owned entities now have direct account scope, nullable global
events fail closed, and row-level constraints cover opening cash, signed BUY /
SELL quantities, cost-basis cleanup and reservation terminal states. Risk
decisions carry command/requested-order/input-snapshot/session/policy evidence.
Paper orders remain market-only with no unapproved TIF/GTC semantics; Fill
timestamps preserve quote availability and acceptance causality. The original
10 tests remain and the R5–R12 static review tests are now included.

P5-05-04-01 now provides the explicit Alembic revisions through
`0010_operational_indexes`. Offline validation is documented in
`docs/p5_alembic_migration.md`; this does not constitute PostgreSQL execution.
