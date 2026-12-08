# P5-05-03 Final Review Fixes — Static ORM Evidence

Status: `STATIC_VERIFIED` for SQLAlchemy metadata and metadata-only tests.
This document records the R5–R12 fixes applied after the initial model review.
It does not authorize Alembic, database writes, repositories, or runtime
settlement.

## R5 — Dependency graph and migration ownership

The 22 MUST tables are owned by the following ordered groups. Every current
foreign-key parent is in an earlier group; no deferred foreign keys are
required by the current metadata.

| Revision | Tables |
| --- | --- |
| 0002 | `instruments`, `strategies`, `trading_sessions` |
| 0003 | `paper_accounts` |
| 0004 | `strategy_runs`, `market_data_events` |
| 0005 | `paper_orders` |
| 0006 | `paper_command_records`, `paper_order_status_history`, `paper_cash_reservations`, `paper_position_reservations` |
| 0007 | `paper_fills`, `risk_decisions`, `risk_events`, `system_events` |
| 0008 | `paper_ledger_entries`, `paper_account_snapshots`, `paper_positions`, `paper_strategy_positions` |
| 0009 | `paper_command_attempt_events`, `recovery_checkpoints`, `strategy_runtime_checkpoints` |
| 0010 | operational indexes and post-create validation only |

The command record exists before RiskDecision, and the Ledger exists before
Attempt Event Ledger references. The graph was checked against every actual
SQLAlchemy `ForeignKeyConstraint`; a table appears exactly once in the static
ownership matrix. `backend.app.db.models.migration_plan` is a plan registry,
not an Alembic implementation.

## R6 — Attempt identity and candidate evidence

`execution_attempt_id` is the stable identity of one submission attempt and
is not unique on the append-only event history. Each row has a unique
`attempt_event_id` and per-attempt `(execution_attempt_id,
attempt_event_sequence)`.

Before `submitted`, `commit_unknown` or `committed`, the event must carry the
candidate Fill ID, canonical candidate digest, full `candidate_payload`, its
schema version, execution-policy identity, slippage identity, commission
identity and accounting-precision policy version. `committed` additionally
requires Fill, Ledger, Account Version and commit evidence. Earlier phases may
leave these fields NULL. JSONB is an evidence envelope; the canonical payload
contract must preserve Decimal values as the versioned representation chosen by
the service layer.

## R7 — Runtime checkpoint mapping

`StrategyRuntimeCheckpoint` contains the complete TD-P5-033 mapping:
`account_id`, `account_version`, `strategy_run_id`, `strategy_version`,
`last_event_id`, `last_event_source`, `last_event_instrument_id`,
`last_market_event_id`, `source_sequence`, `available_watermark`,
`processing_watermark`, `session_id`, `context_hash`, and
`checkpoint_version`. Provider/source event identity is `last_event_id` plus
source/instrument; `last_market_event_id` is the internal
`market_data_events` identity. `available_watermark <= processing_watermark` is
enforced in metadata. `checkpoint_version` is the approved text identity, not
an invented independent numeric sequence.

## R8 — Account scope and nullable references

Account-owned entities have a direct `paper_accounts.account_id` foreign key.
Where an optional order, strategy run, command, Fill or Ledger reference may
otherwise cross accounts, the model also uses a composite account-plus-ID
foreign key. Nullable global `RiskEvent` and `SystemEvent` rows fail closed:
an event without an account cannot carry account-owned child identities.

## R9 — Row-level financial constraints

The metadata includes cash and reserved-cash bounds, non-negative holdings and
cost basis, reserved quantity bounds, and zero-quantity/zero-cost-basis
cleanup. Ledger semantics distinguish `buy`, `sell`, `opening_cash` and
`opening_position`; BUY quantity is positive, SELL quantity is negative, and
opening cash is positive with no trading references. A partial unique index
allows at most one opening-cash fact per account. Account-wide totals,
FIFO, reservation mutual exclusion and monotonic versions remain locked
service-transaction checks.

## R10 — Risk input evidence

`RiskDecision` now binds `account_id`, `command_id`, requested order identity,
account version, session, input event, optional snapshot ID and full input
snapshot, quote identity, quantity, execution price, notional, policy version
and processing time. An APPROVED row requires the complete live-input subset;
rejected or unknown decisions remain auditable without an accepted order.

## R11 — Order, Fill and reservation boundaries

Paper orders are market-only and do not introduce a `time_in_force`, GTC or
DAY column. Accepted/pending/filled/cancelled/expired statuses require
accepted timestamp and positive accepted sequence; pre-acceptance statuses
must not carry them. Fill rows retain quote source/payload identity, side,
accepted time and executed time. Quote event time precedes availability,
availability precedes acceptance, and acceptance precedes execution. One v1
successful Fill is allowed per order. Reservations retain
`reconciliation_required` resources until an explicit terminal transition;
terminal status, terminal time and remaining amount/quantity must agree.

## R12 — Static validation

The original 10 model tests remain. The review adds coverage for migration
ownership and parent ordering, candidate payload/phase evidence, runtime
checkpoint mapping, direct account scope, nullable-event fail-closed rules,
ledger/opening-cash constraints, projection constraints, RiskDecision input
evidence, no-TIF order semantics, Fill causality, reservation terminal state,
and PostgreSQL partial-index compilation.

The following remain future gates: Alembic upgrade/downgrade, real PostgreSQL
constraint enforcement, Repository locking and transaction behavior,
append-only database permissions, Decimal overflow handling at the database
boundary, and durable UNKNOWN reconciliation. PostgreSQL integration is
`NOT_VERIFIED`; Live Trading remains `DISABLED`.
