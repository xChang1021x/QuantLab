# P5-05 Persistence Schema Design

This is the expanded logical schema and P5-05-03 ORM companion to
`docs/p5_persistence_implementation_plan.md`. The SQLAlchemy mappings are
static metadata only: they do not execute DDL or approve a migration. The
Alembic chain remains the empty `0001_baseline`.

## Disposition vocabulary

- **MUST**: required for the first durable Paper Account and audit boundary.
- **DEFERRED**: useful but can be added after the first durable transaction;
  no current P5-05-02 model should depend on it.
- **NOT NEEDED**: no separate table in v1; the responsibility belongs to
  another entity or an immutable event field.

## Entity catalog

All identifiers use the existing application string identities unless the
precision/naming approval changes that choice. `TIMESTAMPTZ` values are stored
as UTC-aware instants. Every `MUST` financial/audit table has `created_at` or
`recorded_at` as appropriate and has no hard-delete path.

| Entity / disposition | Responsibility and important fields | PostgreSQL type, PK and FK | NOT NULL / unique / check constraints | Indexes | Append/update, source, retention, phase |
| --- | --- | --- | --- | --- | --- |
| `instruments` — MUST | Canonical exchange/symbol identity. | `instrument_id TEXT` PK; no FK. | `instrument_id`, `exchange`, `symbol` NOT NULL; unique `(exchange, symbol)`; non-empty check. | `(exchange, symbol)`. | Versioned reference identity; source `Instrument`; retain while referenced; P5-05-03. |
| `strategies` — MUST | Strategy version and parameter/data identity. | `strategy_id TEXT` PK. | Identity/version/fingerprint NOT NULL; unique `(strategy_name, strategy_version, parameter_fingerprint)`. | name/version. | New versions INSERT; no destructive overwrite; source future strategy registry; P5-05-03. |
| `strategy_runs` — MUST | Runtime ownership of an account and strategy version. | `strategy_run_id TEXT` PK; FKs `account_id`, `strategy_id`. | Account, strategy, status and start time NOT NULL; account ownership immutable; allowed lifecycle status. | `(account_id, status, started_at)`, strategy/time. | Lifecycle updates audited; source `StrategyRunId`; retain all referenced runs; P5-05-03. |
| `trading_sessions` — MUST | Durable session/calendar evidence used by risk and Fill audit. | `session_id TEXT` PK; optional instrument/calendar FK. | Trading day, timezone, open/close, policy version NOT NULL; close > open; UTC/local conversion consistency. | trading day, session state. | Calendar version rows immutable; source `ExchangeSession`/`ExplicitExchangeCalendar`; retain referenced sessions; P5-05-03. |
| `market_data_events` — MUST | Quote/Trade/Bar provenance and availability-time evidence. | `market_event_id TEXT` PK; FK instrument. | Source, event/received/available time, sequence, payload identity NOT NULL; `available_at >= event_time` and `received_at`; unique `(source,event_id)` and `(source,instrument_id,source_sequence)`. | instrument/available time; source/sequence; quote ID. | INSERT only; source `MarketEvent`/`PaperQuote`; retain all Fill-referenced data and recovery watermarks; P5-05-03. |
| `market_data_subscriptions` — DEFERRED | Desired provider subscription lifecycle. | `subscription_id TEXT` PK; FK instrument. | Provider/instrument/state NOT NULL; unique active subscription identity. | provider/state/instrument. | Mutable operational projection; source future provider runtime; P5-06 or later. |
| `paper_accounts` — MUST | One shared USD account, state flags and version gate. | `account_id TEXT` PK. | Currency USD, enabled/halted, Kill Switch state, `account_version`, cash NOT NULL; cash/position non-negative; version >= 0. | state; version. | Current projection update under row lock; source `PaperAccountSnapshot`/writer; retain while account exists; P5-05-03. |
| `paper_orders` — MUST | Order identity, intent and current lifecycle state. | `order_id TEXT` PK; FKs account, strategy run, instrument. | IDs, side/type, positive quantity, created time/status NOT NULL; unique `(account_id, client_order_id)`; unique `(account_id, command_id)`; accepted fields paired; market-only/full-fill checks. | account/status/sequence; client ID; strategy/time. | Identity immutable; current status update only with history event; source `PaperOrderIntent`/`PaperOrder`; indefinite; P5-05-03. |
| `paper_order_status_history` — MUST | Append-only lifecycle and reconciliation history. | `status_event_id TEXT` PK; FK order/account. | Previous/new status, occurrence, command and reason NOT NULL; valid transition check-compatible values. | order/time; account/time. | INSERT only; source `PaperOrderStatusEvent`; indefinite; P5-05-03. |
| `paper_fills` — MUST | Immutable durable Fill fact. | `fill_id TEXT` PK; FKs order/account/strategy/instrument/market event. | All identity, price, quantity, quote/model/time fields NOT NULL; USD commission; positive qty/price; `executed_at >= accepted_at`; unique successful order in v1. | order; account/time; quote event. | INSERT only; source `PaperFillCandidate` after durable validation; indefinite; P5-05-03. |
| `paper_cash_reservations` — MUST | BUY resource hold and lifecycle. | `reservation_id TEXT` PK; FKs account/order/strategy. | Original/remaining amount, status and timestamps NOT NULL; unique order; `0 <= remaining <= original`; one active per order. | account/status; order. | Controlled transition in account transaction; source `ReservationKind.CASH`; retain terminal rows; P5-05-03. |
| `paper_position_reservations` — MUST | SELL quantity and strategy ownership hold. | `reservation_id TEXT` PK; FKs account/order/strategy/instrument. | Original/remaining quantity, status NOT NULL; unique order; bounds and positive original; one active per order. | account/instrument/status; strategy/time. | Controlled transition in account transaction; source `ReservationKind.POSITION`; retain terminal rows; P5-05-03. |
| `paper_command_records` — MUST | Cross-process command idempotency and original outcome. | Composite PK `(account_id, command_id)`; optional FK order. | Content digest, command type, first result, timestamps NOT NULL; content immutable. | account/created time; order. | INSERT once; source command boundary; indefinite while command is auditable; P5-05-03. |
| `paper_ledger_entries` — MUST | Sole durable financial fact source. | `ledger_entry_id TEXT` PK; FKs account/fill/order/strategy/instrument. | Entry type, signed deltas, event/recorded time, account and ledger sequence NOT NULL; unique fill/idempotency key; no-all-zero; account sequence monotonic. | account/sequence; fill; order/time. | INSERT only; source durable Fill/account transaction; indefinite or approved archive; P5-05-06. |
| `paper_account_snapshots` — MUST | Rebuild-verifiable account projection snapshot. | `snapshot_id TEXT` PK; FK account/checkpoint. | Account version, cash, hash, timestamp NOT NULL; unique `(account_id, account_version)`; non-negative values. | account/version/time. | INSERT only; source ledger replay/projection; retain verification history; P5-05-06. |
| `paper_positions` — MUST | Normalized account-level position projection. | `(account_id, instrument_id)` composite PK; FKs account/instrument. | Quantity/reserved quantity/version NOT NULL; non-negative and reserved <= quantity. | account/version; instrument. | Update only as projection in same ledger transaction; source ledger replay; current row plus snapshot history; P5-05-06. |
| `paper_strategy_positions` — MUST | Normalized virtual strategy ownership projection. | `(account_id, strategy_run_id, instrument_id)` composite PK; FKs account/run/instrument. | Quantity/reserved quantity/version NOT NULL; non-negative and reserved <= quantity; account total equals attribution total. | strategy/account/instrument. | Update only as verified projection; source ledger attribution; snapshot/rebuild history; P5-05-06. |
| `risk_decisions` — MUST | Immutable pre-trade rule result. | `decision_id TEXT` PK; FKs account/order/strategy run, optional input event/snapshot. | Rule, result, reason, input snapshot and event time NOT NULL; decision identity matches order; unique original decision identity. | account/order/time; result. | INSERT only; source `RiskDecision`/`MinimumRiskChecker`; indefinite; P5-05-03. |
| `risk_events` — MUST | Kill Switch, halt, stale data and risk gate audit. | `risk_event_id TEXT` PK; optional FKs account/order/run. | Event type, result, event time and diagnostic NOT NULL. | account/type/time. | INSERT only; source risk/kill-switch diagnostics; indefinite; P5-05-08. |
| `system_events` — MUST | Provider disconnect, gap, recovery and operator events. | `system_event_id TEXT` PK; optional FKs account/instrument/run. | Source/type/time/payload identity NOT NULL; immutable event identity. | source/type/time; account/time. | INSERT only; source quality/recovery/system boundary; indefinite; P5-05-08. |
| `recovery_checkpoints` — MUST | Account/application recovery phase and verification result. | `recovery_checkpoint_id TEXT` PK; FK account, optional run. | Phase/status, account version, verification and diagnostic NOT NULL; unresolved cannot be resumed. | account/status/time. | INSERT-only attempt history; source `RecoveryResult`; indefinite while unresolved and retained after resolution; P5-05-08. |
| `strategy_runtime_checkpoints` — MUST | Strategy event cursor, watermarks and context hash. | `checkpoint_id TEXT` PK; FKs account/run/event. | Version, event/sequence/watermarks/session/context hash NOT NULL; watermark ordering; unique `(strategy_run_id, checkpoint_version)`. | run/version; source/sequence. | INSERT-only history; source `RuntimeCheckpoint`; retain recovery history; P5-05-08. |

`paper_positions` and `paper_strategy_positions` are normalized projections,
not competing financial sources. `paper_command_records` is required for
restart-safe idempotency; an in-memory command dictionary is insufficient.
`market_data_subscriptions` remains deferred because it is provider-runtime
infrastructure outside the approved P5-05 persistence scope. No separate `double_entry_lines` table is
needed for the current one-account USD/no-financing scope.

## Complete logical field dictionary

`N` means NOT NULL and `Y` means nullable. PostgreSQL types follow the frozen
P5-05-02 precision and identity decisions; they are not migration
authorization. JSONB fields are diagnostic or versioned provider payloads and
are not a substitute for the identity columns listed here.

| Entity | Field dictionary: field : type / nullability / meaning |
| --- | --- |
| `instruments` | `instrument_id: TEXT/N/stable key`; `exchange: TEXT/N`; `symbol: TEXT/N`; `asset_class: TEXT/N`; `currency: CHAR(3)/N`; `identity_version: TEXT/N`; `created_at: TIMESTAMPTZ/N`. |
| `strategies` | `strategy_id: TEXT/N`; `strategy_name: TEXT/N`; `strategy_version: TEXT/N`; `parameter_fingerprint: TEXT/N`; `data_version: TEXT/N`; `created_at: TIMESTAMPTZ/N`. |
| `strategy_runs` | `strategy_run_id: TEXT/N`; `account_id: TEXT/N/FK`; `strategy_id: TEXT/N/FK`; `config_fingerprint: TEXT/N`; `status: TEXT/N`; `started_at: TIMESTAMPTZ/N`; `ended_at: TIMESTAMPTZ/Y`; `created_at: TIMESTAMPTZ/N`. |
| `trading_sessions` | `session_id: TEXT/N`; `exchange: TEXT/N`; `trading_day: DATE/N`; `timezone: TEXT/N`; `opened_at: TIMESTAMPTZ/N`; `closed_at: TIMESTAMPTZ/N`; `session_state: TEXT/N`; `policy_version: TEXT/N`; `created_at: TIMESTAMPTZ/N`. |
| `market_data_events` | `market_event_id: TEXT/N`; `source: TEXT/N`; `source_event_id: TEXT/N`; `instrument_id: TEXT/N/FK`; `event_type: TEXT/N`; `event_time: TIMESTAMPTZ/N`; `received_at: TIMESTAMPTZ/N`; `available_at: TIMESTAMPTZ/N`; `source_sequence: BIGINT/N`; `payload_identity: TEXT/N`; `price_type: TEXT/N`; `payload: JSONB/N`. |
| `market_data_subscriptions` (DEFERRED) | `subscription_id: TEXT/N`; `provider: TEXT/N`; `instrument_id: TEXT/N/FK`; `timeframe: TEXT/N`; `status: TEXT/N`; `created_at: TIMESTAMPTZ/N`; `updated_at: TIMESTAMPTZ/N`. |
| `paper_accounts` | `account_id: TEXT/N`; `currency: CHAR(3)/N`; `cash_balance: NUMERIC(38,10)/N`; `enabled: BOOLEAN/N`; `halted: BOOLEAN/N`; `kill_switch_state: TEXT/N`; `account_version: BIGINT/N`; `ledger_sequence: BIGINT/N`; `created_at: TIMESTAMPTZ/N`; `updated_at: TIMESTAMPTZ/N`. |
| `paper_orders` | `order_id: TEXT/N`; `account_id: TEXT/N/FK`; `command_id: TEXT/N`; `client_order_id: TEXT/N`; `strategy_run_id: TEXT/N/FK`; `instrument_id: TEXT/N/FK`; `side: TEXT/N`; `order_type: TEXT/N`; `quantity: NUMERIC(38,10)/N`; `created_at: TIMESTAMPTZ/N`; `accepted_at: TIMESTAMPTZ/Y`; `accepted_sequence: BIGINT/Y`; `status: TEXT/N`; `status_version: BIGINT/N`; `updated_at: TIMESTAMPTZ/N`. No TIF/GTC column is introduced in v1. |
| `paper_order_status_history` | `status_event_id: TEXT/N`; `account_id: TEXT/N/FK`; `order_id: TEXT/N/FK`; `command_id: TEXT/N`; `previous_status: TEXT/Y`; `new_status: TEXT/N`; `event_time: TIMESTAMPTZ/N`; `recorded_at: TIMESTAMPTZ/N`; `reason_code: TEXT/N`; `diagnostic: JSONB/N`. |
| `paper_fills` | `fill_id: TEXT/N`; `account_id: TEXT/N/FK`; `order_id: TEXT/N/FK`; `strategy_run_id: TEXT/N/FK`; `instrument_id: TEXT/N/FK`; `market_event_id: TEXT/N/FK`; `quote_source: TEXT/N`; `quote_payload_identity: TEXT/N`; `quote_id: TEXT/N`; `quote_event_time: TIMESTAMPTZ/N`; `quote_available_at: TIMESTAMPTZ/N`; `reference_price: NUMERIC(38,10)/N`; `execution_price: NUMERIC(38,10)/N`; `quantity: NUMERIC(38,10)/N`; `side: TEXT/N`; `commission: NUMERIC(38,10)/N`; `commission_currency: CHAR(3)/N`; `slippage_model_identity: JSONB/N`; `commission_model_identity: JSONB/N`; `execution_policy_version: TEXT/N`; `accounting_precision_policy_version: TEXT/N`; `accepted_at: TIMESTAMPTZ/N`; `executed_at: TIMESTAMPTZ/N`; `candidate_digest: TEXT/N`. |
| `paper_cash_reservations` | `reservation_id: TEXT/N`; `account_id: TEXT/N/FK`; `order_id: TEXT/N/FK`; `strategy_run_id: TEXT/N/FK`; `original_amount: NUMERIC(38,10)/N`; `remaining_amount: NUMERIC(38,10)/N`; `status: TEXT/N`; `created_at: TIMESTAMPTZ/N`; `terminal_at: TIMESTAMPTZ/Y`; `version: BIGINT/N`. |
| `paper_position_reservations` | `reservation_id: TEXT/N`; `account_id: TEXT/N/FK`; `order_id: TEXT/N/FK`; `strategy_run_id: TEXT/N/FK`; `instrument_id: TEXT/N/FK`; `original_quantity: NUMERIC(38,10)/N`; `remaining_quantity: NUMERIC(38,10)/N`; `status: TEXT/N`; `created_at: TIMESTAMPTZ/N`; `terminal_at: TIMESTAMPTZ/Y`; `version: BIGINT/N`. |
| `paper_command_records` | `account_id: TEXT/N/FK`; `command_id: TEXT/N`; `content_digest: TEXT/N`; `command_type: TEXT/N`; `order_id: TEXT/Y/FK`; `execution_attempt_id: TEXT/Y`; `first_result: TEXT/N`; `reconciliation_state: TEXT/N`; `created_at: TIMESTAMPTZ/N`; `completed_at: TIMESTAMPTZ/Y`; `record_version: BIGINT/N`. |
| `paper_command_attempt_events` | `attempt_event_id: TEXT/N`; `execution_attempt_id: TEXT/N`; `attempt_event_sequence: BIGINT/N`; `account_id: TEXT/N/FK`; `command_id: TEXT/N/FK`; `order_id: TEXT/Y/FK`; `candidate_fill_id: TEXT/Y`; `fill_id: TEXT/Y/FK`; `candidate_digest: TEXT/Y`; `candidate_payload: JSONB/Y`; `candidate_payload_schema_version: TEXT/Y`; `execution_policy_version: TEXT/Y`; `slippage_model_identity: JSONB/Y`; `commission_model_identity: JSONB/Y`; `accounting_precision_policy_version: TEXT/Y`; `market_event_id: TEXT/Y/FK`; `session_id: TEXT/Y/FK`; `accepted_at: TIMESTAMPTZ/Y`; `executed_at: TIMESTAMPTZ/Y`; `attempt_phase: TEXT/N`; `commit_evidence: JSONB/Y`; `account_version: BIGINT/Y`; `ledger_entry_id: TEXT/Y/FK`; `event_time: TIMESTAMPTZ/N`; `recorded_at: TIMESTAMPTZ/N`; `diagnostic: JSONB/N`. |
| `paper_ledger_entries` | `ledger_entry_id: TEXT/N`; `account_id: TEXT/N/FK`; `entry_type: TEXT/N`; `fill_id: TEXT/Y/FK`; `order_id: TEXT/Y/FK`; `strategy_run_id: TEXT/Y/FK`; `instrument_id: TEXT/Y/FK`; `quantity_delta: NUMERIC(38,10)/N`; `cash_delta: NUMERIC(38,10)/N`; `fee_delta: NUMERIC(38,10)/N`; `realized_pnl_delta: NUMERIC(38,10)/N`; `cost_basis_delta: NUMERIC(38,10)/N`; `sold_cost_basis: NUMERIC(38,10)/Y`; `accounting_precision_policy_version: TEXT/N`; `event_time: TIMESTAMPTZ/N`; `recorded_at: TIMESTAMPTZ/N`; `account_version: BIGINT/N`; `ledger_sequence: BIGINT/N`; `idempotency_key: TEXT/N`. |
| `paper_account_snapshots` | `snapshot_id: TEXT/N`; `account_id: TEXT/N/FK`; `account_version: BIGINT/N`; `ledger_sequence: BIGINT/N`; `cash_balance: NUMERIC(38,10)/N`; `total_reserved_cash: NUMERIC(38,10)/N`; `position_digest: TEXT/N`; `strategy_attribution_digest: TEXT/N`; `snapshot_hash: TEXT/N`; `created_at: TIMESTAMPTZ/N`. |
| `paper_positions` | `account_id: TEXT/N/FK`; `instrument_id: TEXT/N/FK`; `quantity: NUMERIC(38,10)/N`; `reserved_quantity: NUMERIC(38,10)/N`; `cost_basis: NUMERIC(38,10)/N`; `account_version: BIGINT/N`; `updated_at: TIMESTAMPTZ/N`. Average Cost is derived as Cost Basis / Quantity and is not stored. |
| `paper_strategy_positions` | `account_id: TEXT/N/FK`; `strategy_run_id: TEXT/N/FK`; `instrument_id: TEXT/N/FK`; `quantity: NUMERIC(38,10)/N`; `reserved_quantity: NUMERIC(38,10)/N`; `cost_basis: NUMERIC(38,10)/N`; `account_version: BIGINT/N`; `updated_at: TIMESTAMPTZ/N`. Average Cost is derived and is not stored. |
| `risk_decisions` | `decision_id: TEXT/N`; `account_id: TEXT/N/FK`; `command_id: TEXT/N/FK`; `requested_order_identity: JSONB/N`; `order_id: TEXT/Y/FK`; `strategy_run_id: TEXT/Y/FK`; `account_version: BIGINT/N`; `session_id: TEXT/N/FK`; `rule_id: TEXT/N`; `status: TEXT/N`; `reason_code: TEXT/N`; `input_snapshot_id: TEXT/Y`; `input_snapshot: JSONB/Y`; `input_event_id: TEXT/Y/FK`; `quantity: NUMERIC(38,10)/Y`; `execution_price: NUMERIC(38,10)/Y`; `notional: NUMERIC(38,10)/Y`; `quote_id: TEXT/Y`; `risk_policy_version: TEXT/N`; `processing_time: TIMESTAMPTZ/N`; `decision_digest: TEXT/N`; `event_time: TIMESTAMPTZ/N`; `recorded_at: TIMESTAMPTZ/N`. |
| `risk_events` | `risk_event_id: TEXT/N`; `account_id: TEXT/Y/FK`; `order_id: TEXT/Y/FK`; `strategy_run_id: TEXT/Y/FK`; `event_type: TEXT/N`; `result: TEXT/N`; `event_time: TIMESTAMPTZ/N`; `source: TEXT/N`; `diagnostic: JSONB/N`. |
| `system_events` | `system_event_id: TEXT/N`; `source: TEXT/N`; `event_type: TEXT/N`; `account_id: TEXT/Y/FK`; `instrument_id: TEXT/Y/FK`; `strategy_run_id: TEXT/Y/FK`; `event_time: TIMESTAMPTZ/N`; `source_sequence: BIGINT/Y`; `payload_identity: TEXT/N`; `payload: JSONB/N`; `diagnostic: JSONB/N`. |
| `recovery_checkpoints` | `recovery_checkpoint_id: TEXT/N`; `account_id: TEXT/N/FK`; `strategy_run_id: TEXT/Y/FK`; `phase: TEXT/N`; `status: TEXT/N`; `account_version: BIGINT/N`; `ledger_sequence: BIGINT/N`; `verified: BOOLEAN/N`; `verification_digest: TEXT/Y`; `event_time: TIMESTAMPTZ/N`; `recorded_at: TIMESTAMPTZ/N`; `diagnostic: JSONB/N`. |
| `strategy_runtime_checkpoints` | `checkpoint_id: TEXT/N`; `account_id: TEXT/N/FK`; `strategy_run_id: TEXT/N/FK`; `strategy_version: TEXT/N`; `checkpoint_version: TEXT/N`; `last_event_id: TEXT/N` (source identity); `last_event_source: TEXT/N`; `last_event_instrument_id: TEXT/N/FK`; `last_market_event_id: TEXT/N/FK` (database identity); `source_sequence: BIGINT/N`; `available_watermark: TIMESTAMPTZ/N`; `processing_watermark: TIMESTAMPTZ/N`; `session_id: TEXT/N/FK`; `context_hash: TEXT/N`; `account_version: BIGINT/N`; `recorded_at: TIMESTAMPTZ/N`. |

## ER diagram

```mermaid
erDiagram
    INSTRUMENTS ||--o{ STRATEGY_RUNS : references
    STRATEGIES ||--o{ STRATEGY_RUNS : versions
    PAPER_ACCOUNTS ||--o{ STRATEGY_RUNS : hosts
    PAPER_ACCOUNTS ||--o{ PAPER_ORDERS : owns
    STRATEGY_RUNS ||--o{ PAPER_ORDERS : attributes
    INSTRUMENTS ||--o{ PAPER_ORDERS : targets
    PAPER_ORDERS ||--o{ PAPER_ORDER_STATUS_HISTORY : records
    PAPER_ORDERS ||--o{ PAPER_FILLS : produces
    PAPER_ORDERS ||--o{ PAPER_CASH_RESERVATIONS : holds
    PAPER_ORDERS ||--o{ PAPER_POSITION_RESERVATIONS : holds
    PAPER_ACCOUNTS ||--o{ PAPER_COMMAND_RECORDS : deduplicates
    PAPER_COMMAND_RECORDS ||--o{ PAPER_COMMAND_ATTEMPT_EVENTS : evidences
    PAPER_FILLS ||--o| PAPER_LEDGER_ENTRIES : books
    PAPER_ACCOUNTS ||--o{ PAPER_LEDGER_ENTRIES : owns
    PAPER_ACCOUNTS ||--o{ PAPER_POSITIONS : projects
    PAPER_ACCOUNTS ||--o{ PAPER_STRATEGY_POSITIONS : attributes
    STRATEGY_RUNS ||--o{ PAPER_STRATEGY_POSITIONS : owns
    MARKET_DATA_EVENTS ||--o{ PAPER_FILLS : evidences
    PAPER_ACCOUNTS ||--o{ PAPER_ACCOUNT_SNAPSHOTS : snapshots
    PAPER_ACCOUNTS ||--o{ RISK_DECISIONS : evaluates
    PAPER_ACCOUNTS ||--o{ RISK_EVENTS : audits
    PAPER_ACCOUNTS ||--o{ SYSTEM_EVENTS : records
    PAPER_ACCOUNTS ||--o{ RECOVERY_CHECKPOINTS : recovers
    STRATEGY_RUNS ||--o{ STRATEGY_RUNTIME_CHECKPOINTS : checkpoints
```

## Schema implementation gates after final freeze

TD-P5-034 through TD-P5-041 are approved. Before P5-05-03, implement and
verify the frozen identifier representation, NOT NULL behavior, projection
rebuild fields, retention boundary and precision policy. This catalog remains
a design baseline; it is not itself an authorization to create tables.

## P5-05-02 identity and constraint amendments

The proposed identity scope is now explicit:

- `command_id` and `client_order_id` are unique within `(account_id, id)`;
- `order_id`, `status_event_id`, `reservation_id`, `fill_id`,
  `ledger_entry_id`, `decision_id` and `execution_attempt_id` are globally
  unique stable TEXT identities;
- `accepted_sequence` and `ledger_sequence` are unique within an account;
- a v1 order has at most one successful Fill and a Fill has at most one
  financial ledger effect;
- account-owned child references use composite account-plus-identity foreign
  keys where cross-account confusion is possible;
- a `CREATED` status event permits a NULL `previous_status`; later events do
  not;
- rejected commands may retain RiskDecision and status history without an
  accepted order or reservation;
- opening ledger facts may have NULL `fill_id` and `order_id` but require an
  immutable initialization identity and must not create a fictitious order.

The database enforces row-local checks. Account-wide reservation totals,
FIFO, attribution, account version and reconciliation blocking remain service
checks inside the locked account transaction.

## Durable execution-attempt evidence

TD-P5-041 is `APPROVED`. The frozen logical design is an immutable
attempt-event child history owned by `paper_command_records`. It records the
following fields before financial submission is allowed:

| Field | Type/constraint | Meaning |
| --- | --- | --- |
| `execution_attempt_id` | `TEXT`, globally unique | Stable attempt identity. |
| `account_id`, `command_id`, `order_id` | `TEXT`, NOT NULL, composite FKs | Original account command boundary. |
| `candidate_fill_id` | `TEXT`, nullable until candidate exists | Original deterministic Fill identity. |
| `candidate_digest` | `TEXT`, nullable until candidate exists | Canonical candidate content identity. |
| `candidate_payload`, `candidate_payload_schema_version` | `JSONB` / `TEXT`, required before submission | Complete versioned Candidate payload and representation contract. |
| `execution_policy_version`, `slippage_model_identity`, `commission_model_identity`, `accounting_precision_policy_version` | versioned TEXT/JSONB, required before submission | Exact cost and execution semantics used by the candidate. |
| `attempt_phase` | constrained enum/text, NOT NULL | Created, validated, submitted, unknown, committed, not committed or conflict. |
| `commit_evidence` | versioned JSONB/text, nullable | Durable evidence of commit outcome; absence is not proof of non-commit. |
| `account_version`, `ledger_entry_id` | nullable until committed | Version and financial effect evidence. |
| `event_time`, `recorded_at` | `TIMESTAMPTZ`, NOT NULL | Causal event and persistence times. |
| `diagnostic` | versioned JSONB/text, NOT NULL | Failure, conflict or reconciliation evidence. |

The child history is append-only. If implementation review cannot provide the
required query and locking guarantees, an explicit `paper_execution_attempts`
table remains a future change requiring a new decision review; implementation
must use the frozen child-history design.

The proposed phase graph is:

```text
CREATED -> VALIDATED -> SUBMITTED -> COMMITTED
                                  -> NOT_COMMITTED
                                  -> COMMIT_UNKNOWN -> RECONCILIATION_REQUIRED
                                  -> IDENTITY_CONFLICT
```

Repeated identical phase events are idempotent. A different payload for the
same `(execution_attempt_id, phase, event identity)` is an identity conflict.
`COMMIT_UNKNOWN`, `IDENTITY_CONFLICT` and
`RECONCILIATION_REQUIRED` preserve the account gate; they cannot be silently
converted into success or ordinary rejection. Transaction A commits the
Attempt Evidence before Transaction B begins. Transaction B owns the atomic
PaperFill, ledger, cash, position, attribution, Reservation consumption,
`FILLED`, `COMMITTED` event and conditional gate transition. The account gate
may clear only when no other unresolved Attempt Evidence remains.

## P5-05-03 final ORM review amendments

The static ORM review confirms the corrected dependency topology: command
records and reservations precede risk/system evidence, fills precede ledger
and projections, and Attempt Event history follows the ledger. No current FK
is deferred. Attempt submission phases require the complete candidate payload
and policy/model identities; committed phases additionally require Fill,
Ledger, Account Version and commit evidence.

Runtime checkpoints retain provider/source event identity, internal market-event
identity, instrument, strategy version, session, context hash and ordered
available/processing watermarks. Account-owned rows have direct account FKs;
nullable global risk/system events fail closed. RiskDecision stores command,
requested-order, account-version, session, quote, input snapshot/event,
notional, policy and processing-time evidence. PaperOrder remains market-only
without a `time_in_force`/GTC field, and Fill/reservation timestamp and
terminal-state checks are represented in metadata. See
`docs/p5_sqlalchemy_model_review_fixes.md` for the R5–R12 evidence matrix.

## Migration ownership amendments

The first business migration sequence must assign explicit ownership to all
MUST entities: reference/session identity, market evidence, account, command /
order / risk, reservations, Fill and attempt evidence, ledger and projections,
then recovery/event constraints. `market_data_subscriptions` remains deferred
and is not a prerequisite for P5-05. The empty `0001_baseline` remains
unchanged.

## P5-05-04-01 migration implementation

The explicit Alembic chain is recorded in `docs/p5_alembic_migration.md`.
Revision 0009 includes the corrected Attempt evidence and RuntimeCheckpoint
history fields; 0010 owns the operational indexes and Opening Cash partial
unique index. Offline SQL is validated without connecting to PostgreSQL.
