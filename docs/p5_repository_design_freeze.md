# P5-05-05-01-A — Repository Design Freeze

Status: `COMPLETED_FOR_DESIGN_FREEZE_SCOPE`
Approval baseline: `322b0b4 docs: design p5 persistence repository architecture and contracts`
Approval date: 2026-12-09 (project-owner authorization in the P5-05-05-01-A task)
Scope: documentation-only. No Repository package, ORM change, migration, SQL,
database write, Docker operation, or runtime trading change is authorized here.

This document is the current freeze record. Earlier design documents remain
historical evidence; where wording differs, this document and the explicit
amendments below supersede the earlier proposal status.

## 1. Human approval evidence

The project owner explicitly approved R-REPO-001 through R-REPO-009 for the
limited scopes in Section 2. The approval is not a blanket authorization to
implement all persistence or account-runtime behavior. The P5 technical
decision registry remains separate and unchanged: 41 entries, with TD-P5-013
`PROPOSED`, TD-P5-016 and TD-P5-017 `DEFERRED`, and the remaining 38
`APPROVED`.

## 2. Final approval matrix

| ID | Frozen status | Approved scope and limit |
| --- | --- | --- |
| R-REPO-001 | `APPROVED` | `backend/app/persistence/` boundary and dependency direction; no skeleton is created by this task. |
| R-REPO-002 | `APPROVED_WITH_LIFECYCLE_CONSTRAINTS` | Explicit UoW lifecycle, no implicit commit, and durable `UNKNOWN` propagation. |
| R-REPO-003 | `APPROVED_WITH_COMPATIBILITY_CONSTRAINTS` | Versioned persistence Decimal identity and exact representability; existing P4/P5 digests are protected. |
| R-REPO-004 | `APPROVED_FOR_EVIDENCE_REVIEW_ONLY` | Command evidence sufficiency review only; no durable command-acceptance implementation. |
| R-REPO-005 | `APPROVED_DIRECTION_ONLY` | Separate application/migration privileges and targeted append-only protection direction; no role, grant, trigger or migration change. |
| R-REPO-006 | `APPROVED_INTERFACE_DIRECTION` | Explicit UNKNOWN receipt and original-identity reconciliation direction; Durable Commit Handoff remains a gate. |
| R-REPO-007 | `APPROVED_FOR_FIXTURE_DESIGN` | Separate identity-guarded PostgreSQL runtime fixture design; no runtime fixture implementation in this task. |
| R-REPO-008 | `APPROVED_FOR_JOINT_EVIDENCE_REVIEW_ONLY` | Rejected-command and first-result evidence review with R-REPO-004; no schema change. |
| R-REPO-009 | `APPROVED` | Recovery Service owns projection-rebuild orchestration; repositories expose evidence and controlled projection primitives only. |

The nine items are recorded with their scope, not as unconditional approval of
future implementation choices.

## 3. Repository architecture freeze

The future boundary is:

```text
backend/app/
├── db/{base.py,session.py,models/}
└── persistence/
    ├── contracts/       # Protocols, immutable DTOs, outcomes
    ├── errors/          # typed errors and SQLSTATE classification
    ├── identity/        # versioned persistence identities and digests
    ├── mappers/         # explicit Domain ↔ ORM conversion
    ├── repositories/    # SQLAlchemy repository implementations
    ├── serialization/   # versioned canonical persistence serialization
    ├── validation/      # Decimal, timestamp, scope and read-back checks
    └── unit_of_work.py  # transaction ownership and result propagation
```

`quant_core` remains pure Python and does not import SQLAlchemy, Psycopg,
FastAPI or `backend.app`. ORM models do not import repositories or application
services. Repositories do not call providers, brokers, strategies or API
routes, and do not create their own sessions or commit external transactions.
Application services own business sequencing; the UoW owns one session and
one transaction.

## 4. UoW API and lifecycle matrix

The public lifecycle is `begin()`, `flush()`, `commit()`, `rollback()` and
`close()`, plus context-manager cleanup. Context exit never implicitly commits.
Resource lifecycle and transaction outcome are separate:

| Resource lifecycle | Transaction outcome |
| --- | --- |
| `NEW`, `ACTIVE`, `CLOSED` | `NOT_STARTED`, `IN_PROGRESS`, `COMMITTED`, `ROLLED_BACK`, `FAILED`, `UNKNOWN` |

`CLOSED + UNKNOWN` is valid and means local resources were released while the
database result remains unresolved. Repository handles are invalid after
close. `begin` is valid only from `NEW`; `flush` and `commit` require an active
transaction; duplicate begin/commit and operations after close are typed
state errors. Rollback is valid for an uncommitted active transaction. A
rollback after UNKNOWN may clean local resources but cannot rewrite the outcome
to `ROLLED_BACK` or release unknown reservations.

| Scenario | Allowed result | Continue/retry rule |
| --- | --- | --- |
| NEW.begin() | ACTIVE / IN_PROGRESS | Repository use allowed after successful begin. |
| NEW.flush() or NEW.commit() | State error | No transaction exists; no retry as a commit. |
| NEW.rollback() or NEW.close() | Local cleanup | No financial effect; close is idempotent. |
| ACTIVE.begin() | State error | Do not open a nested business transaction. |
| ACTIVE.flush() | IN_PROGRESS or typed failure | Failure is rolled back/classified by the UoW; no silent full-operation retry. |
| ACTIVE.commit() | COMMITTED, DEFINITELY_NOT_COMMITTED or UNKNOWN | Commit is single-shot; UNKNOWN requires reconciliation. |
| ACTIVE.rollback() | ROLLED_BACK or cleanup failure | Allowed before commit; no business result is claimed on cleanup failure. |
| ACTIVE.close() | CLOSED | Cleanup only; outcome is retained. |
| COMMITTED.commit() / ROLLED_BACK.commit() | State error | Never issue a second commit. |
| UNKNOWN.rollback() | Cleanup attempt only | Outcome remains UNKNOWN; no release, rejection or retry. |
| UNKNOWN.close() | CLOSED + UNKNOWN | Reconciliation remains mandatory. |
| Any operation after CLOSED | State error | Repository handles are unusable. |
| Context exit without explicit commit | Rollback active work | No implicit commit; UNKNOWN remains UNKNOWN. |
| Context exit after explicit commit | Close resources | Preserve the receipt. |
| Context exit after exception | Rollback attempt | Preserve primary error and any cleanup error separately. |

Context-manager rules are explicit: normal exit without explicit commit rolls
back an uncommitted active transaction; exception exit attempts rollback;
explicitly committed exit only closes resources; UNKNOWN exit preserves the
UNKNOWN gate and performs cleanup without claiming rollback. Cleanup errors do
not overwrite the primary business or commit-uncertainty error.

Commit is issued at most once and returns a receipt classified as:
`COMMITTED`, `DEFINITELY_NOT_COMMITTED`, or `UNKNOWN`. Exception type,
SQLSTATE, connection closure, local rollback success, or local session state
alone cannot prove non-commit. A receipt carries transaction phase, reconciliation
requirement, correlation identity supplied by the application service, and
sanitized diagnostics. It does not grant order execution permission.

## 5. Transaction A/B, commit, rollback and recovery semantics

Transaction A is Durable Attempt Preparation. Transaction B is Financial
Commit. They use separate UoWs. A must be confirmed before B; A UNKNOWN cannot
enter B. B UNKNOWN keeps the original Fill/Ledger identities and prevents blind
retry, duplicate fees, duplicate slippage or automatic gate release.

The Repository may return `STAGED`/`INSERTED_IN_TRANSACTION`, but that is not
`COMMITTED`. `DUPLICATE_SAME_CONTENT`, `IDENTITY_CONFLICT`, `NOT_FOUND`,
`VERSION_CONFLICT`, `INTEGRITY_FAILURE`, `RECONCILIATION_REQUIRED` and
`UNKNOWN_COMMIT` remain distinct outcomes. Reconciliation queries original
command, order, attempt, Fill, ledger and account-version identities and never
create a new business side effect.

## 6. Decimal and identity policy (DR-01)

The current financial storage contract remains `NUMERIC(38,10)`: at most 28
integer digits and exact scale-10 representability, with no non-zero rounding,
overflow, or finite-value violation. Python `Decimal` and local calculation
context precision 80 remain the business calculation rules. Validation must
inspect the Decimal tuple/value rather than rely on ambient context or a
rounding quantize operation. Storage precision is not a license to silently
change a fact.

The persistence identity adapter is versioned and separate from P4 canonical
serialization and existing P4/P5 IDs. Numeric identity may normalize numeric
trailing zeros and signed zero; original evidence representation is retained
only in an explicit versioned payload when required. PostgreSQL NUMERIC alone
cannot recover an input's original exponent, trailing zeros or signed-zero
spelling. No old digest is rewritten or compared across versions without an
approved compatibility mapping.

Persistence serialization is UTF-8, version-tagged, key-sorted, array-order
preserving, UTC-aware and deterministic. Decimal values are canonical strings;
floats, `hash()`, `repr()`, random values, current time and unsupported silent
coercions are forbidden.

## 7. Ledger financial field policy

`paper_ledger_entries` is the sole durable financial authority. It is a
single-account event ledger, not a v1 double-entry ledger. It is INSERT-only;
projections and snapshots are verified rebuildable views.

| Entry type | Quantity / cash / fee policy | P&L / cost-basis policy | References |
| --- | --- | --- | --- |
| `OPENING_CASH` | Opening cash is represented by the approved opening contract; do not describe it as a position quantity or invent an order/Fill. | Opening cost/P&L fields follow the frozen zero/opening rules. | Account and audit identity; no fictitious trade identity. |
| `OPENING_POSITION` | Positive opening quantity; cash and fee effects follow the approved opening-position contract. | Opening cost basis is recorded even when the approved zero-basis case applies; no fabricated Fill. | Account, instrument, strategy attribution. |
| `BUY` | `cash_delta = -(quantity × execution_price + commission)`; quantity is positive and fee is applied once. | Buy commission is included in cost basis; no new price/slippage calculation in the Repository. | Original Fill/order/strategy/instrument identities. |
| `SELL` | `cash_delta = quantity × execution_price - commission`; quantity is positive and proceeds are validated by the account policy. | `realized_pnl_delta = cash_delta - sold_cost_basis`; sold cost basis reduces the position basis and full close writes exact zero. | Original Fill/order/strategy/instrument identities. |

The complete 28-field NUMERIC matrix remains in
`p5_repository_financial_validation.md`; field sign/nullability is interpreted
by entry type and the approved TD-P5-034/035 formulas, not by one broad sign
rule for every column. Repository code stores validated results and does not
calculate a second commission, slippage or financial effect.

## 8. Ownership and responsibility resolution

The existing 22-table ownership matrix in
`p5_repository_architecture.md` remains authoritative. Each table has one
mutation owner; cross-repository reads do not create a second owner. Ledger
owns financial facts, projection repositories own only controlled projections,
and Recovery Service owns rebuild orchestration. No generic CRUD, update,
delete, merge or upsert is frozen for immutable facts.

## 9. Actual schema version support matrix

This matrix records what the reviewed ORM actually supports; it does not add
columns or claim runtime implementation.

| Table | Durable ordering/version evidence | Result |
| --- | --- | --- |
| `instruments` | Stable global identity; no generic row version | INSERT/identity checks only; lifecycle CAS not supported. |
| `strategies` | Stable version/fingerprint identity; no generic row version | Insert new version; no lifecycle CAS. |
| `trading_sessions` | Immutable session identity/evidence; no generic row version | Insert-only identity check. |
| `market_data_events` | Immutable event identity and source sequence; no generic row version | Insert-only payload/sequence check. |
| `strategy_runs` | Account scope and lifecycle evidence; no assumed universal version column | Expected-state/account transaction guard required; interface blocked until verified. |
| `paper_accounts` | `account_version`, account gate and row-lock boundary | Supported primitive for account-scoped version checks. |
| `paper_orders` | Accepted/order identity and lifecycle fields; no invented generic version | Use account lock, expected current state and immutable status history; no unverified `version` argument. |
| `paper_order_status_history` | Immutable event identity and append order | Append-only sequence/content checks; no update CAS. |
| `paper_command_records` | Account/command identity, digest, first-result and reconciliation state | Identity/idempotency checks; evidence sufficiency remains gated. |
| `paper_cash_reservations` | Lifecycle status, remaining values and existing version/evidence fields | Controlled transition only after field-level verification; no silent release. |
| `paper_position_reservations` | Lifecycle status, remaining values and existing version/evidence fields | Controlled transition only after field-level verification; no silent release. |
| `paper_fills` | Immutable Fill identity and account ownership | Insert-if-absent/content conflict; no update. |
| `paper_ledger_entries` | Account `ledger_sequence`/version evidence and immutable identity | Append-only effect primitive; financial runtime is P5-05-06. |
| `paper_account_snapshots` | Account version/hash identity | Append-only verified projection checkpoint. |
| `paper_positions` | Composite account/instrument projection; no independent financial authority | Account-first controlled projection write only; rebuild/runtime gap remains. |
| `paper_strategy_positions` | Composite account/run/instrument attribution projection; no independent financial authority | Account-first controlled projection write only; rebuild/runtime gap remains. |
| `risk_decisions` | Immutable decision identity and payload evidence | Append-only evidence; no lifecycle mutation. |
| `risk_events` | Immutable risk-event identity and payload evidence | Append-only evidence; no lifecycle mutation. |
| `system_events` | Immutable system-event identity and payload evidence | Append-only evidence; no lifecycle mutation. |
| `paper_command_attempt_events` | Attempt identity and event sequence | Append-only ordered evidence; unresolved conflict remains blocking. |
| `recovery_checkpoints` | Immutable recovery identity/digest | Append-only recovery history; mismatch pauses. |
| `strategy_runtime_checkpoints` | Run/history sequence and watermark evidence | Append-only monotonic cursor; no watermark regression. |

Where a contract previously named `update_status_with_expected_version`, the
implementation must first prove an actual version column or use an existing
account lock, expected-state predicate, row-count check or immutable event
sequence. `updated_at`, PostgreSQL `xmin` and process counters are not business
versions. Unsupported mutation interfaces are `BLOCKED_PENDING_REQUIRED_DECISION`.

## 10. Repository contract corrections and error taxonomy

Contract methods return immutable domain DTOs, never ORM instances. Account-owned
mutations require `account_id`, ownership validation and the applicable lock or
state/version precondition. Global IDs are not an account-scope bypass.

Typed persistence errors preserve SQLSTATE, constraint/table/schema identity,
transaction phase, original business identity, rollback evidence, commit
uncertainty and sanitized diagnostics. The taxonomy includes validation,
integrity, identity conflict, not found, version conflict, transaction state,
commit response lost, unknown commit and reconciliation-required errors. The
known SQLSTATE classes remain 23502, 23503, 23505, 23514, 22001, 22003, 40P01,
40001, 55P03 and 57014. Repository code does not decide business retryability.

## 11. Evidence and enforcement gates

- **Command evidence gate:** R-REPO-004 and R-REPO-008 remain specialist review
  gates before durable command acceptance; digest alone must not be described
  as a complete original payload/result record.
- **Physical append-only gate:** R-REPO-005 approves direction only. Role,
  grant and trigger design needs a separate implementation approval; no 0012.
- **Durable Commit Handoff gate:** R-REPO-006 approves receipt/interface
  direction only. Ownership transfer and first-result semantics remain open.
- **Runtime fixture gate:** R-REPO-007 approves an identity-guarded,
  disposable PostgreSQL 17 fixture design; its implementation and actual test
  run are separate work.
- **Projection rebuild:** Recovery Service owns orchestration; repositories
  only stream immutable evidence and apply controlled projection writes.

## 12. Corrected implementation dependency plan

| Work package | Frozen scope |
| --- | --- |
| P5-05-05-02 | Offline contracts, DTOs, typed outcomes/errors, injected transaction port, UoW lifecycle and fake tests; no SQLAlchemy or DB. |
| P5-05-05-03 | Exact Decimal validator and versioned persistence serializer; protect existing digests. |
| Runtime Fixture Gate | Independent approval and validation before the first real Repository DB test. |
| P5-05-05-04 | Reference, strategy, session and market-event repositories. |
| Command Evidence Gate | Joint R-REPO-004/R-REPO-008 review before command repository implementation. |
| P5-05-05-05 | Order, command and reservation repositories. |
| P5-05-05-06 | Fill, ledger and projection persistence primitives only. |
| P5-05-05-07 | Risk, audit, attempt and recovery-checkpoint repositories. |
| P5-05-05-08 | Durable identity/idempotency and approved append-only protection. |
| P5-05-05-09 | PostgreSQL repository integration and concurrency tests. |
| P5-05-05-10 | Final persistence acceptance. |
| P5-05-06/07/08/09 | Durable ledger runtime, atomic account transactions, recovery and full cross-process business races; not Repository acceptance. |

## 13. P5-05-05-02 boundary

The next package is `READY_FOR_HUMAN_IMPLEMENTATION_APPROVAL`, not started.
It may create only approved contracts, DTOs, typed outcomes/errors, an
injected fake transaction port, UoW lifecycle guards and offline tests. It may
not create SQLAlchemy repositories, wire PostgreSQL, execute DDL/DML, change
ORM/migrations, implement Decimal validation/serializer fully, create durable
command evidence, roles/triggers, ledger runtime, account writer runtime,
UNKNOWN recovery, API, frontend, provider or broker integration.

## 14. Remaining human gates and final safety boundary

Open gates are: command first-result/rejected-evidence sufficiency; physical
append-only role/grant/trigger enforcement; Durable Commit Handoff and
ownership transfer; PostgreSQL runtime fixture implementation/execution; and
any additive Schema Gap requiring a separately approved migration. No 0012 is
authorized. Live Trading remains disabled. No real provider, broker, credential,
Docker resource, database write or destructive operation is permitted by this
freeze.

## 15. Final status

- `P5-05-05-01-A: COMPLETED_FOR_DESIGN_FREEZE_SCOPE`
- `Repository Architecture: FROZEN`
- `Repository Contracts: FROZEN_FOR_APPROVED_SCOPE`
- `Human Approval Registry: 9/9 DECISIONS RECORDED_WITH_SCOPE`
- `DR-01–DR-04: RESOLVED_FOR_DESIGN_SCOPE`
- `P5-05-05-02: READY_FOR_HUMAN_IMPLEMENTATION_APPROVAL`
- `Repository Implementation: NOT_IMPLEMENTED`
- `Command Evidence Sufficiency: PENDING_SPECIALIST_REVIEW`
- `Physical Append-only Enforcement: NOT_IMPLEMENTED`
- `Durable Commit Handoff: PENDING_SPECIALIST_FREEZE`
- `PostgreSQL Runtime Fixture: DESIGN_APPROVED_NOT_IMPLEMENTED`
- `Durable Ledger Runtime: NOT_IMPLEMENTED`
- `Durable Account Transaction Integration: NOT_VERIFIED`
- `PostgreSQL Migration Integration: VERIFIED_FOR_RETRY_3_SCOPE`
- `P5-05-04: CLOSED_FOR_APPROVED_MIGRATION_VERIFICATION_SCOPE`
- `Alembic Head: 0011_numeric_finite_checks`
- `Live Trading: DISABLED`
