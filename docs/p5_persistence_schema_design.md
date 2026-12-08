# P5-05 Persistence Schema Design

This is the expanded logical schema review companion to
`docs/p5_persistence_implementation_plan.md`. It does not create SQLAlchemy
models, execute DDL, or approve a migration. The current Alembic chain remains
the empty `0001_baseline`.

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
| `paper_orders` — MUST | Order identity, intent and current lifecycle state. | `order_id TEXT` PK; FKs account, strategy run, instrument. | IDs, side/type, positive quantity, created time/status NOT NULL; unique client order ID; unique `(account_id, command_id)`; accepted fields paired; market-only/full-fill checks. | account/status/sequence; client ID; strategy/time. | Identity immutable; current status update only with history event; source `PaperOrderIntent`/`PaperOrder`; indefinite; P5-05-03. |
| `paper_order_status_history` — MUST | Append-only lifecycle and reconciliation history. | `status_event_id TEXT` PK; FK order/account. | Previous/new status, occurrence, command and reason NOT NULL; valid transition check-compatible values. | order/time; account/time. | INSERT only; source `PaperOrderStatusEvent`; indefinite; P5-05-03. |
| `paper_fills` — MUST | Immutable durable Fill fact. | `fill_id TEXT` PK; FKs order/account/strategy/instrument/market event. | All identity, price, quantity, quote/model/time fields NOT NULL; USD commission; positive qty/price; `executed_at >= accepted_at`; unique successful order in v1. | order; account/time; quote event. | INSERT only; source `PaperFillCandidate` after durable validation; indefinite; P5-05-03. |
| `paper_cash_reservations` — MUST | BUY resource hold and lifecycle. | `reservation_id TEXT` PK; FKs account/order/strategy. | Original/remaining amount, status and timestamps NOT NULL; unique order; `0 <= remaining <= original`; one active per order. | account/status; order. | Controlled transition in account transaction; source `ReservationKind.CASH`; retain terminal rows; P5-05-03. |
| `paper_position_reservations` — MUST | SELL quantity and strategy ownership hold. | `reservation_id TEXT` PK; FKs account/order/strategy/instrument. | Original/remaining quantity, status NOT NULL; unique order; bounds and positive original; one active per order. | account/instrument/status; strategy/time. | Controlled transition in account transaction; source `ReservationKind.POSITION`; retain terminal rows; P5-05-03. |
| `paper_command_records` — MUST | Cross-process command idempotency and original outcome. | `command_id TEXT` PK; FK account, optional order. | Content digest, command type, first result, timestamps NOT NULL; unique `(account_id, command_id)` if PK representation changes; content immutable. | account/created time; order. | INSERT once; source command boundary; indefinite while command is auditable; P5-05-03. |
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
`market_data_subscriptions` may be deferred because the P5-05-01 task does not
own provider runtime lifecycle. No separate `double_entry_lines` table is
needed for the current one-account USD/no-financing scope.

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

## Schema approval gates

Before P5-05-03, approve identifier representation, exact NOT NULL behavior,
the projection rebuild fields, retention/archival and the proposed precision
policy. This catalog is not an authorization to create tables.
