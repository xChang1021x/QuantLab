# P5-05-05 Repository Architecture

## P5-05-05-04-02 reference repositories

PARTIALLY_IMPLEMENTED / PARTIALLY_VERIFIED / PENDING_HUMAN_DECISION

Three global ports share one caller-owned transaction. Only the reference API is insert-only.
See [reference design](p5_reference_repositories_design.md) and
[verification evidence](p5_reference_repositories_verification_report.md).
Earlier status entries below retain their historical scope.

Status: `DESIGN_ONLY — READY_FOR_HUMAN_REVIEW`
Baseline: `d67e682 test: verify p5 corrective migrations against postgresql 17`
Scope: repository architecture, mapping, ownership and transaction boundaries.

This document does not authorize Repository code, Unit of Work code, schema
changes, database writes or runtime trading enablement. The frozen decisions
remain in `docs/p5_technical_decisions.md` and
`docs/p5_persistence_final_freeze.md`.

## 1. Dependency graph

```text
quant_core/paper domain contracts
        │  (immutable values, Protocol ports, no SQLAlchemy)
        ▼
application services / Single Account Writer orchestration
        │  (business transaction selection and risk/account rules)
        ▼
backend/app/persistence contracts + mappers + validators
        │
        ▼
SQLAlchemy repositories + Unit of Work
        │
        ▼
backend/app/db/session.py → PostgreSQL 17
```

The dependency direction is one-way. `quant_core` must not import
`backend.app`, SQLAlchemy, Psycopg, FastAPI or a PostgreSQL-specific type.
Repositories must not call API routes, WebSocket handlers, Broker adapters or
Market Provider adapters. A Repository persists facts and projections; it does
not start an order, select a quote, run a strategy or decide whether a trade
is financially allowed.

## 2. Recommended future layout

No directory or code skeleton is created by this review. When implementation is
approved, use a backend-only boundary:

```text
backend/app/persistence/
├── contracts/       # Repository and UnitOfWork Protocols, immutable DTOs
├── errors/          # SQLSTATE and commit-outcome error taxonomy
├── identity/        # versioned persistence identity adapters
├── mappers/         # Domain ↔ ORM conversion, no business decisions
├── repositories/    # SQLAlchemy implementations, account-scoped queries
├── serialization/   # persistence canonical payload contracts
├── validation/      # Decimal, timestamp, identity and read-back checks
└── unit_of_work.py  # Session/transaction owner; never in quant_core
```

`backend/app/db/models/` remains the ORM mapping layer. `backend/app/db/session.py`
remains the session factory. The new persistence layer may depend on those
modules, but the ORM models must not import repositories or application
services.

## 3. Layer responsibilities

| Layer | Owns | Must not own |
| --- | --- | --- |
| Domain | Immutable order, Fill, risk, reservation, account and checkpoint contracts | SQLAlchemy, SQL text, commits, provider calls |
| Application service | Transaction A/B selection, account rules, FIFO, risk binding, reconciliation policy | ORM object leakage, independent commits |
| Mapper | Explicit field-by-field conversion and immutable DTO creation | Identity generation, silent rounding, business transitions |
| Validator | Finite Decimal, exact representability, UTC, account scope, read-back integrity | Financial calculations or correction of invalid data |
| Repository | Account-scoped query, append, controlled projection mutation and flush | Commit, hidden retry, external calls, arbitrary CRUD |
| Unit of Work | Session lifetime, transaction, commit/rollback/unknown propagation | Quote acquisition, business approval, automatic recovery |
| ORM/DB | FK, unique, CHECK, type and lock enforcement | Complete cross-row business policy by itself |

## 4. Domain-to-ORM mapping policy

Mapping is explicit and versioned. Public methods return immutable domain values
or read-only DTOs, never live ORM instances. `expire_on_commit=False` is not a
license to leak ORM objects; the mapper must complete conversion before the
Unit of Work closes.

| Domain boundary | ORM source | Mapping rule |
| --- | --- | --- |
| `PaperOrderIntent` / `PaperOrder` | `paper_orders` plus status history | Identity and immutable intent fields are copied; status transitions require an append-only event and expected status version. |
| `PaperOrderStatusEvent` | `paper_order_status_history` | Insert-only event; duplicate identity compares canonical payload. |
| `PaperFillCandidate` / `PaperFill` | `paper_fills` | Candidate is validated before insert; no second slippage or commission calculation. |
| `PaperAccountSnapshot` | `paper_accounts`, positions and snapshots | Snapshot is a verified projection, not a Ledger substitute. |
| `Reservation` | cash/position reservation table | Resource type selects exactly one table; lifecycle mutation is account-transaction-owned. |
| P4 ledger semantics | `paper_ledger_entries` | One Fill creates one financial effect row in v1; signed Decimal deltas are copied, not recomputed by a mapper. |
| `RiskDecision` | `risk_decisions` | Persist complete identity and input evidence; decision is immutable. |
| `RuntimeCheckpoint` | `strategy_runtime_checkpoints` | Persist source identity, internal event identity, watermarks, session and context hash. |
| Attempt evidence | `paper_command_records` and `paper_command_attempt_events` | Transaction A records original candidate and phase before Transaction B. |

## 5. Ownership and mutability matrix

The table below assigns one primary Repository owner to every current ORM
table. Query-only cross-repository reads are allowed, but no second owner may
mutate the same authoritative object.

| Table | ORM model | Primary owner | Identity / account scope | Mutability | Allowed writes | Lock/version and transaction owner | Idempotency/audit/retention | Future package |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `instruments` | `Instrument` | `InstrumentRepository` | `instrument_id`; global reference | Reference | Insert new canonical identity; no delete of referenced row | No account lock; reference transaction | `(exchange,symbol)` conflict; retain while referenced | P5-05-04 |
| `strategies` | `Strategy` | `StrategyRepository` | `strategy_id`; global version | Reference | Insert new version | No account lock | Version/fingerprint conflict; retain referenced versions | P5-05-04 |
| `trading_sessions` | `TradingSession` | `TradingSessionRepository` | `session_id`; global calendar evidence | Reference fact | Insert immutable session | No account lock | Same ID/payload duplicate; no rewrite | P5-05-04 |
| `market_data_events` | `MarketDataEvent` | `MarketDataEventRepository` | `market_event_id`; instrument scope | Immutable fact | Insert only | No financial lock; source/sequence uniqueness | Payload digest conflict; retain Fill-referenced evidence | P5-05-04 |
| `strategy_runs` | `StrategyRun` | `StrategyRunRepository` | `strategy_run_id`; account-scoped FK | Lifecycle record | Insert; controlled status transition | Account first for account-owned transition; version check | Same run identity conflict; audit status changes | P5-05-04 |
| `paper_accounts` | `PaperAccount` | `PaperAccountRepository` | `account_id`; account scope | Mutable aggregate/gate | Controlled state/version update only | `SELECT FOR UPDATE`; Account Writer owns transaction | Expected version; all gate changes audited | P5-05-05-02/07 |
| `paper_orders` | `PaperOrder` | `PaperOrderRepository` | `order_id`; composite account FKs | Mutable lifecycle | Insert intent; status/accepted metadata only via service event | Account → order; status version and account version | Command/client/order identity; history retained | P5-05-05-05 |
| `paper_order_status_history` | `PaperOrderStatusHistory` | `OrderStatusHistoryRepository` | `status_event_id`; order/account | Append-only history | Insert only | Account/order transaction | Same event payload idempotent; retain indefinitely | P5-05-05-05 |
| `paper_command_records` | `PaperCommandRecord` | `CommandRepository` | `(account_id,command_id)`; account-scoped | Immutable command fact with reconciliation state | Insert once; controlled reconciliation state transition | Account first; record version | Content digest and first result; retain indefinitely | P5-05-05-05 |
| `paper_cash_reservations` | `PaperCashReservation` | `CashReservationRepository` | `reservation_id`; account/order | Lifecycle projection/history | Insert; consume/release with expected version | Account → order → reservation | Same reservation payload; terminal history retained | P5-05-05-05 |
| `paper_position_reservations` | `PaperPositionReservation` | `PositionReservationRepository` | `reservation_id`; account/order/instrument | Lifecycle projection/history | Insert; consume/release with expected version | Account → order → reservation → position | Same reservation payload; attribution retained | P5-05-05-05 |
| `paper_fills` | `PaperFill` | `FillRepository` | `fill_id`; global plus account FK | Immutable fact | Insert only | Account first in Transaction B | Fill/order identity conflict; retain indefinitely | P5-05-05-06 |
| `paper_ledger_entries` | `PaperLedgerEntry` | `LedgerRepository` | `ledger_entry_id`; account sequence | Append-only financial fact | Insert only | Account first; expected ledger/account version | One Fill/one effect and idempotency key; indefinite | P5-05-05-06 |
| `paper_account_snapshots` | `PaperAccountSnapshot` | `AccountSnapshotRepository` | `snapshot_id`; account/version | Verified immutable projection | Insert only | Account version check | Snapshot hash; retain verification history | P5-05-05-06 |
| `paper_positions` | `PaperPosition` | `PositionProjectionRepository` | `(account_id,instrument_id)` | Mutable verified projection | Update only inside Transaction B/rebuild | Account → positions; expected account version | Rebuild/hash verification; no independent authority | P5-05-05-06 |
| `paper_strategy_positions` | `PaperStrategyPosition` | `StrategyPositionProjectionRepository` | `(account_id,strategy_run_id,instrument_id)` | Mutable verified projection | Update only inside Transaction B/rebuild | Account → strategy positions; expected account version | Attribution totals checked against account positions | P5-05-05-06 |
| `risk_decisions` | `RiskDecision` | `RiskDecisionRepository` | `decision_id`; account/order/run | Immutable fact | Insert only | Account scope validated; no rewrite | Decision digest and identity conflict; indefinite | P5-05-05-07 |
| `risk_events` | `RiskEvent` | `RiskEventRepository` | `risk_event_id`; optional account scope | Append-only audit | Insert only | Account lock for account events | Same event payload; indefinite | P5-05-05-07 |
| `system_events` | `SystemEvent` | `SystemEventRepository` | `system_event_id`; optional account/instrument | Append-only audit | Insert only | Account lock when account-owned | Payload identity; retain recovery evidence | P5-05-05-07 |
| `paper_command_attempt_events` | `PaperCommandAttemptEvent` | `AttemptEvidenceRepository` | `attempt_event_id`; account/attempt | Append-only evidence | Insert only | Account first; attempt sequence check | Same event identity/payload; indefinite | P5-05-05-07/08 |
| `recovery_checkpoints` | `RecoveryCheckpoint` | `RecoveryCheckpointRepository` | `recovery_checkpoint_id`; account/run | Append-only recovery history | Insert only | Account lock for verification state | Digest and verification result; retain unresolved/resolved history | P5-05-05-07/08 |
| `strategy_runtime_checkpoints` | `StrategyRuntimeCheckpoint` | `RuntimeCheckpointRepository` | `checkpoint_id`; account/run | Append-only cursor history | Insert only | Account/run lock and ordered history | `(run,history_sequence)` conflict; retain recovery history | P5-05-05-07/08 |

The matrix is based on the actual 22-table ORM metadata. No generic
`update/delete/replace/upsert` interface is authorized for append-only tables.
Projection updates are narrowly named operations and are legal only inside the
owning service transaction.

For every row, the allowed mutation interpretation is explicit: immutable
facts, append-only history, reference facts and snapshots allow INSERT only
(plus idempotent read); lifecycle records allow only named status/state
transitions with an expected version; account and position projections allow
only named service operations inside Transaction B or verified rebuild; no row
has a business DELETE path. A future physical database role/trigger policy is
separate and remains an open approval item.

## 6. Unit of Work and transaction ownership

The Unit of Work owns one SQLAlchemy Session and one database transaction. A
Repository may `add`, execute account-scoped SQL and `flush`; it never commits,
opens a second business transaction, swallows an exception, or silently retries
the full operation.

Candidate states are `NEW → ACTIVE → COMMITTED | ROLLED_BACK | FAILED | UNKNOWN
→ CLOSED`. `UNKNOWN` is distinct from `FAILED`: a lost commit response is not
proof that PostgreSQL rolled back. After commit, rollback and close, public
Repository use is rejected. Savepoints are only for local constraint probes or
explicitly bounded sub-operations; they cannot turn a partially committed
business transaction into a safe result.

Transaction A (Attempt Preparation) and Transaction B (Financial Commit) use
separate Unit of Work instances. A is committed and verified before B starts.
Transaction B locks Account first, then command/attempt, order, reservations,
and projection rows in deterministic order. It atomically writes Fill, Ledger,
cash, positions, attribution, reservation consumption, account version, order
`FILLED`, Attempt `COMMITTED` and any conditional gate transition.

The Unit of Work must propagate `CommitResponseLost`/`UNKNOWN` without claiming
rollback. Reconciliation queries use the original identities and may not create
new commands, Fill IDs, commissions, slippage or financial effects.

## 7. Error and safety boundary

The persistence error adapter preserves SQLSTATE, constraint/table identity,
business identity and transaction phase while removing passwords, complete
URLs, credentials and raw sensitive JSON. It maps 23502/23503/23505/23514,
22001/22003, 40P01/40001/55P03/57014, connection failure and unknown commit to
typed persistence errors. Retry eligibility is only the frozen TD-P5-038
policy; Repository code does not decide financial retryability.

No durable paper runtime is enabled by this design. PostgreSQL migration
verification is complete for its approved scope, while Repository integration,
durable ledger settlement and UNKNOWN recovery remain unimplemented.

## 8. Human review gate

The open interface and semantic choices are listed in
`docs/p5_repository_human_approval_registry.md`. This review does not approve a
new TD, alter the 41-entry P5 registry, or authorize P5-05-05-02.

## 9. P5-05-05-01-A design-freeze amendment

The project owner approved R-REPO-001 through R-REPO-009 with scoped statuses;
the authoritative matrix is in docs/p5_repository_design_freeze.md. The
layout and dependency direction are frozen for design, but no
backend/app/persistence package is created by the freeze. The UoW must keep
resource lifecycle separate from transaction outcome, preserve UNKNOWN, and
never commit implicitly on context-manager exit.

The actual 22-table ownership matrix in this document remains authoritative.
No contract may assume a generic version column: account locking, existing
account/version fields, expected-state predicates, row-count checks and
immutable event sequences must be selected only where the inspected ORM schema
supports them. Unsupported mutation interfaces are blocked pending evidence.

This amendment supersedes the former READY_FOR_HUMAN_REVIEW wording:
Repository Architecture: FROZEN_FOR_APPROVED_SCOPE. P5-05-05-02 is
READY_FOR_HUMAN_IMPLEMENTATION_APPROVAL, not started. Command evidence,
physical append-only enforcement, Durable Commit Handoff and the runtime
PostgreSQL fixture remain separate gates. TD-P5-001 through TD-P5-041 are
unchanged.

## 10. P5-05-05-02 implementation status

The pure-Python Persistence Contracts and Unit of Work lifecycle are now
implemented under backend/app/persistence. The implementation is limited to
immutable DTOs, Repository Protocols, typed error taxonomy, and an injected
transaction backend. It does not add SQLAlchemy repositories, sessions,
database operations, migrations, or financial runtime behavior.

SQLAlchemy Repository: NOT_STARTED. Durable Ledger: NOT_IMPLEMENTED. Durable
Account Transaction: NOT_VERIFIED. Decimal Validator and Canonical Serializer
remain the next dedicated package.

## 11. P5-05-05-02-A final review amendment

R32–R38 are fixed for the offline scope. Begin is terminal after one failed
attempt; commit interruptions remain UNKNOWN; cleanup diagnostics preserve
primary errors; Backend ownership is exclusive; and the Protocol coverage
matrix is recorded in docs/p5_repository_uow_final_review.md. These changes do
not add a generic version column, SQLAlchemy dependency, or database behavior.

## 12. P5-05-05-04-01 SQLAlchemy adapter amendment

The production transaction adapter and UoW factory are now implemented under
`backend/app/persistence/adapters/` and `factory.py`. They consume only
injected SQLAlchemy Sessions, preserve the frozen lifecycle/UNKNOWN boundary,
and do not implement business repositories. The repository base is a guard and
execution boundary only; SQLAlchemy CRUD remains `NOT_STARTED`.

Session/backend ownership is exclusive and weak-reference based, with locked
claims and no unbounded strong retention. PostgreSQL transaction setup is
`READ COMMITTED` with the frozen local lock and statement timeouts. Structured
SQLSTATE diagnostics and operation poisoning are enforced before any future
repository implementation. See
`docs/p5_sqlalchemy_uow_adapter_design.md` and its verification report.
