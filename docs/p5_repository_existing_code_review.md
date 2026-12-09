# P5-05-05-01 Existing Code Review

Status: `DESIGN_ONLY — REVIEW COMPLETE FOR CURRENT BASELINE`
Baseline: `d67e682`
Reviewed branch: `codex/p5-01-paper-trading-architecture`

## 1. Review scope and evidence

The review inspected the actual files under `quant_core/paper/`,
`backend/app/db/`, `backend/app/db/models/`, `migrations/env.py`, revisions
`0001`–`0011`, unit tests and PostgreSQL integration Harness tests. The ORM
Metadata contains exactly 22 tables and 28 `NUMERIC(38,10)` columns. No
Repository, Unit of Work, domain mapper, persistence Decimal validator,
durable identity adapter or durable recovery store exists.

The PostgreSQL 17 migration Harness is verified for its approved Retry 3
scope, but that evidence proves migrations and schema behavior only. It does
not prove Repository concurrency, durable settlement, projection rebuild or
UNKNOWN recovery.

## 2. Component inventory

| Actual component | Current responsibility / input-output | SQLAlchemy / commit behavior | Reuse classification and reason |
| --- | --- | --- | --- |
| `quant_core/paper/orders.py` `PaperOrderIntent`, `PaperOrder`, status events | Frozen order identity, lifecycle and UTC/Decimal validation | No SQLAlchemy; no commit | `REUSE_WITH_ADAPTER`; mapper must preserve identity and append-only status semantics |
| `quant_core/paper/account.py` snapshots | Immutable account/position/attribution value snapshots and invariant checks | No SQLAlchemy; no commit | `REUSE_WITH_ADAPTER`; durable projections need read-only mapping |
| `quant_core/paper/account_writer.py` `InMemoryAccountWriter` | Process-local order command idempotency, status history and FIFO | No SQLAlchemy; internal async lock; no durable commit | `TEST_FIXTURE_ONLY`; not restart-safe |
| `quant_core/paper/account_writer.py` `SharedPaperAccountWriter` | In-memory cash, positions, reservations, attribution, Kill Switch and fill port | No SQLAlchemy; one `asyncio.Lock`; no cross-process transaction | `REPLACE_FOR_DURABILITY`; keep as pure-Python contract/reference only |
| `quant_core/paper/reservations.py` `ReservationBook` | In-memory reservation identities and controlled transitions | No SQLAlchemy; no commit | `REUSE_WITH_ADAPTER`; durable lifecycle adapter required |
| `quant_core/paper/attribution.py` `StrategyAttributionBook` | In-memory strategy virtual positions and reservation consumption | No SQLAlchemy; no commit | `REUSE_WITH_ADAPTER`; projection service must verify totals |
| `quant_core/paper/fills.py` `PaperFillCandidate`, `PaperFill` | Immutable Fill facts, candidate materialization and deterministic Fill ID | No SQLAlchemy; no commit | `REUSE_WITH_ADAPTER`; do not alter P4/P5 identity behavior |
| `quant_core/paper/fills.py` `InMemoryFillRegistry` | Process-local duplicate/conflict registry | No SQLAlchemy; no commit | `TEST_FIXTURE_ONLY`; durable Fill table is authoritative |
| `quant_core/paper/execution.py` `QuoteExecutionPolicy` | Quote eligibility, Bid/Ask price, one-time slippage/commission | No SQLAlchemy; no commit | `REUSE_AS_IS` for candidate creation; persistence only records output |
| `quant_core/paper/execution_coordinator.py` | FIFO quote-driven candidate orchestration and Account Execution Port boundary | No SQLAlchemy; attempt store is in-memory | `REUSE_WITH_ADAPTER`; durable Attempt/Account port must replace process-local store |
| `quant_core/paper/order_manager.py` | Risk evaluation injection and order-manager submission boundary | No SQLAlchemy; no commit | `REUSE_WITH_ADAPTER`; application service must own durable UoW |
| `quant_core/paper/risk.py` `MinimumRiskChecker` | Pure risk decision from evaluation context | No SQLAlchemy; no commit | `REUSE_WITH_ADAPTER`; persist complete decision and bind current identity/version |
| `quant_core/paper/quality.py` `MarketDataQualityGate` | Duplicate, sequence, connection/recovery and quality eligibility state | No SQLAlchemy; no commit | `REUSE_WITH_ADAPTER`; persist event/system/checkpoint evidence, not in-memory state alone |
| `quant_core/paper/fake_provider.py` | Deterministic test market event stream | No SQLAlchemy; no commit | `TEST_FIXTURE_ONLY`; never production persistence source |
| `quant_core/paper/recovery.py` `RuntimeCheckpoint`, `RecoveryResult` | Pure checkpoint and recovery result contracts | No SQLAlchemy; no commit | `REUSE_WITH_ADAPTER`; map to append-only checkpoint repositories |
| `quant_core/paper/kill_switch.py` | In-memory Kill Switch state transitions | No SQLAlchemy; no commit | `REFACTOR_REQUIRED`; durable account gate and audit must be transaction-owned |
| `backend/app/db/base.py` `Base` | SQLAlchemy Declarative Base | SQLAlchemy metadata only | `REUSE_AS_IS` as ORM base; no domain imports |
| `backend/app/db/session.py` | Engine, sessionmaker, FastAPI generator and SELECT 1 check | SQLAlchemy Session; request dependency closes session; no Repository UoW | `REUSE_WITH_ADAPTER`; UoW must own business transaction independently of route dependency |
| `backend/app/db/models/*.py` | 22 static ORM mappings, FK/unique/check/index metadata | ORM models; no business commits | `REUSE_WITH_ADAPTER`; Repository mappers must enforce immutable/projection boundaries |
| `backend/app/db/models/migration_plan.py` | Table/revision ownership and migration metadata | No runtime writes | `REUSE_AS_IS` for planning checks; not a Repository |
| `migrations/env.py`, `0001`–`0011` | Alembic schema lifecycle | DDL only under migration command | `OUT_OF_SCOPE` for Repository implementation; preserve hashes |
| `tests/integration/p5_postgresql_support.py` | Identity-guarded temporary PostgreSQL Harness and schema comparison | Test-only connections and migrations | `TEST_FIXTURE_ONLY`; Repository tests need separate runtime fixtures |
| `tests/unit/*paper*`, `test_p5_sqlalchemy_models.py` | Pure contracts and metadata assertions | No durable Repository evidence | `REUSE_WITH_ADAPTER`; expand for new implementation packages |

## 3. Missing components

The following are confirmed `NOT_IMPLEMENTED`:

- SQLAlchemy Repository implementations and public Repository contracts.
- Domain-to-ORM mappers and read-back integrity validators.
- Persistence canonical serialization/version adapter.
- Durable command/result and Fill/ledger identity queries.
- Unit of Work with `UNKNOWN` commit outcome.
- PostgreSQL account-row locking and expected-version service.
- Durable Attempt, reconciliation and projection rebuild services.
- Database Role/Grant/trigger enforcement for append-only tables.

## 4. Current runtime blockers

These findings are retained from the actual implementation and are not fixed
by this design task:

1. `SharedPaperAccountWriter.submit_fill()` mutates in-memory projections but
   leaves the order `PENDING`; a later cancel can observe an inconsistent state.
2. Its SELL branch reduces position/attribution but does not add sale proceeds
   or subtract commission from cash. Durable settlement must implement the
   frozen TD-P5-035 cash/PnL formulas instead of copying this behavior.
3. Fill submission does not independently recheck account enabled/halted/Kill
   Switch state at the financial commit boundary.
4. `InMemoryExecutionAttemptStore` and `InMemoryFillRegistry` are process-local;
   a restart or second process cannot treat them as authority.
5. `MinimumRiskChecker` is independently testable, but the shared writer
   accepts an externally supplied decision and does not evaluate a live
   account/session/quote context within the durable transaction.
6. A new command ID must not bypass an account-wide unresolved reconciliation
   gate; this is not enforceable by current in-memory dictionaries alone.
7. Cancel, Fill and Kill Switch races are serialized only within one process,
   not across processes.
8. Runtime checkpoint and market-quality state are not durable at the current
   pure-Python boundary.

## 5. Schema gap review

| Evidence / rule | Classification | Finding and next action |
| --- | --- | --- |
| Original command identity and content digest | `SCHEMA_SUFFICIENT` for identity; `REPOSITORY_VALIDATION_REQUIRED` for canonical payload | `paper_command_records` has account/command/digest/type/first result, but no full original payload column. Do not add 0012 here; define whether digest plus immutable input evidence is sufficient before Repository implementation. |
| Durable first result and rejection evidence | `SCHEMA_CHANGE_PROPOSED` | `first_result` is only TEXT and rejection details are not a dedicated immutable field. Preserve current schema for this task; propose versioned result-evidence representation before implementation. |
| Rejected intent without an accepted order | `REPOSITORY_VALIDATION_REQUIRED` | Command records can have nullable `order_id`; Repository must persist the command/rejection audit without creating a fictitious accepted order. |
| Attempt candidate evidence | `SCHEMA_SUFFICIENT` | `paper_command_attempt_events` contains candidate ID, digest, payload, policy/model identities, phase and commit evidence; Repository must require fields by phase. |
| Attempt event identity/order | `SCHEMA_SUFFICIENT` plus transaction validation | Unique `(execution_attempt_id, attempt_event_sequence)` and immutable payload; service must reject sequence gaps/backtracking where required. |
| Account gate ownership | `SCHEMA_SUFFICIENT` plus transaction validation | Account has gate state and owner IDs; service must lock Account first and keep unresolved Attempt evidence consistent. |
| Reservation lifecycle evidence | `REPOSITORY_VALIDATION_REQUIRED` / `SERVICE_TRANSACTION_REQUIRED` | Current rows retain terminal state/version but not a separate reservation history table. Every transition must be versioned and audited by status/system/attempt evidence; no silent release. |
| Order status ordering | `SERVICE_TRANSACTION_REQUIRED` | History has timestamps and IDs, but transition graph/FIFO sequence must be checked in the account transaction. |
| Cross-row identity consistency | `SERVICE_TRANSACTION_REQUIRED` | Composite FKs cover account ownership; service must compare Fill/order/strategy/instrument/quote/risk identities. |
| Fill ↔ Ledger effect | `SCHEMA_SUFFICIENT` plus Repository uniqueness | `paper_ledger_entries` has unique Fill and idempotency key; Transaction B must insert exactly one effect. |
| Risk decision ↔ order input | `REPOSITORY_VALIDATION_REQUIRED` / `SERVICE_TRANSACTION_REQUIRED` | `requested_order_identity`, order/run/account/version and quote fields exist; service must compare all fields before acceptance and again before Fill. |
| Runtime checkpoint recovery context | `SCHEMA_SUFFICIENT` | Source event, internal event, instrument, sequence, watermarks, session, context hash and account version are present; repository must prevent watermark regression. |
| Physical append-only enforcement | `DATABASE_ENFORCEMENT_REQUIRED` | Repository omission of update/delete is not physical protection. Role separation, privileges or triggers require a later approved design. |
| Durable commit handoff | `SCHEMA_SUFFICIENT` for evidence, `SERVICE_TRANSACTION_REQUIRED` | Attempt phases, account gate and ledger identity support reconciliation; restart service must query original identities and never blind retry. |

No new migration or TD is approved by this review. Potential schema changes are
recorded in the Human Approval Registry.

## 6. Recommended handling

Keep the pure-Python contracts as the domain test/reference boundary. Add
backend persistence adapters only after contracts and Decimal policy are
approved. Do not replace the in-memory writer in place. The first durable
Account Writer must be a separate application service using Transaction A/B,
with integration tests against a dedicated PostgreSQL 17 resource.

## 7. P5-05-05-01-A freeze disposition

The project-owner design approval freezes the Repository boundary and records
the nine R-REPO items with limits; it does not resolve the runtime blockers
listed above. In particular, process-local Attempt/Fill state, incomplete
durable financial settlement, fill-time account gates, and cross-process race
handling remain unimplemented or unverified. These findings are carried into
the corrected P5-05-05-02 through P5-05-09 dependency plan and are not
reclassified as Repository acceptance evidence.
