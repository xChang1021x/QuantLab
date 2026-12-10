# P5-05-05-02-A — Repository Contracts & UoW Final Review

Status: COMPLETED_FOR_OFFLINE_REVIEW_SCOPE
Baseline: a23ffd5 feat: add persistence contracts and unit of work lifecycle
Branch: codex/p5-01-paper-trading-architecture

This review fixes R32–R38 within the approved pure-Python boundary. It does not
implement SQLAlchemy repositories, PostgreSQL integration, Decimal validation,
canonical serialization, durable ledger settlement, account transactions or
UNKNOWN recovery.

## 1. R32 — Begin failure lifecycle

UnitOfWork now records a single begin attempt separately from the resource
state. A failed begin remains NEW + FAILED, cannot be retried, and can still be
closed for safe cleanup. A second begin is rejected without calling the
backend. Begin and close failures are both exposed through primary error and
cleanup diagnostics; a close failure does not erase the begin failure.

## 2. R33 — Commit interruption and UNKNOWN

Once commit is issued, RuntimeError, connection-like exceptions,
KeyboardInterrupt, SystemExit and other BaseException interruptions are
fail-closed as UNKNOWN. Ordinary exceptions become typed CommitUnknownError;
control-flow exceptions are re-propagated unchanged. The immutable receipt
retains correlation identity, UNKNOWN outcome and reconciliation_required=True.
Flush, Repository use and automatic retry are blocked. Rollback and close do
not rewrite UNKNOWN.

CommitNotAppliedError is definitely-not-committed only when its explicit
evidence_confirmed=True contract is supplied. An exception class name or
diagnostic flag alone is insufficient.

## 3. R34 — Cleanup diagnostics and priority

The UoW exposes immutable ErrorEvidence and a tuple of CleanupDiagnostic
values. Rollback and close cleanup attempts are recorded as successful or
failed, with operation, exception type and sanitized diagnostic fields. CLOSED
means the UoW rejects further use; it does not claim that backend release
succeeded. resource_release_confirmed reports that separate fact.

The first transaction/commit error remains primary. Rollback and close errors
are retained and cannot replace it. Close is idempotent and does not retry a
failed rollback or close operation. A committed receipt remains committed even
when later local cleanup fails.

## 4. R35 — Error taxonomy and SQLSTATE contract

The taxonomy includes:

- PersistenceValidationError
- PersistenceIntegrityError
- IdentityConflictError
- NotFoundError
- VersionConflictError
- ConstraintViolationError
- TransactionFailureError
- CommitNotAppliedError
- CommitUnknownError
- ReconciliationRequiredError
- PersistenceUnavailableError
- InvalidLifecycleError
- RepositoryClosedError

error_type_for_sqlstate() and build_sqlstate_error() provide an offline
driver-independent classification for SQLSTATE 23502, 23503, 23505, 23514,
22001, 22003, 40P01, 40001, 55P03 and 57014. They preserve supplied
structured diagnostics without inventing SQLSTATE, constraint or table data.
The actual SQLAlchemy/Psycopg adapter is deferred.

## 5. R36 — Contract coverage matrix

The Protocols use PersistenceRecord, an immutable adapter DTO containing
record type, immutable identity, content digest and optional account scope.
They do not return ORM instances or mutable list/dict history. The following
matrix records the single write owner and current offline coverage.

| Table | Protocol owner | Account scope | Mutability | Version/expected-state rule | Status/gate |
| --- | --- | --- | --- | --- | --- |
| instruments | ReferenceRepository | Global | Insert-only reference | Identity conflict; no invented version | Protocol implemented |
| strategies | ReferenceRepository | Global | Insert-only version | Identity/fingerprint conflict | Protocol implemented |
| trading_sessions | ReferenceRepository | Global | Append-only fact | Identity/payload check | Protocol implemented |
| market_data_events | ReferenceRepository | Instrument/source | Append-only fact | Source sequence/payload check | Protocol implemented |
| strategy_runs | StrategyRunRepository | Account | Controlled lifecycle | Expected current state; no generic version | Protocol implemented; runtime gate |
| paper_accounts | AccountRepository | Account | Controlled aggregate | Account lock/account_version | Protocol implemented |
| paper_orders | OrderRepository | Account | Controlled lifecycle | Account lock/current state/history | Protocol implemented |
| paper_order_status_history | OrderStatusHistoryRepository | Account/order | Append-only | Event identity/order sequence | Protocol implemented |
| paper_command_records | CommandEvidenceRepository | Account/command | Insert plus controlled reconciliation | Identity/digest; evidence sufficiency | BLOCKED_PENDING_REQUIRED_DECISION |
| paper_cash_reservations | ReservationRepository | Account/order | Controlled lifecycle | Existing row evidence/version | Protocol implemented; Transaction B later |
| paper_position_reservations | ReservationRepository | Account/order/instrument | Controlled lifecycle | Existing row evidence/version | Protocol implemented; Transaction B later |
| paper_fills | FillRepository | Account/order | Insert-only fact | Fill identity/content | Protocol implemented |
| paper_ledger_entries | LedgerRepository | Account/sequence | Insert-only financial fact | Ledger/account sequence | Protocol implemented; Durable Ledger later |
| paper_account_snapshots | AccountSnapshotRepository | Account/version | Insert-only projection | Account version/hash | Protocol implemented |
| paper_positions | PositionProjectionRepository | Account/instrument | Controlled projection | Account lock/expected state | Protocol implemented; rebuild later |
| paper_strategy_positions | StrategyPositionProjectionRepository | Account/run/instrument | Controlled projection | Account lock/expected state | Protocol implemented; attribution later |
| risk_decisions | RiskRepository | Account/order/run | Append-only | Identity/digest | Protocol implemented |
| risk_events | RiskRepository | Account | Append-only | Event identity | Protocol implemented |
| system_events | SystemEventRepository | Optional account/source | Append-only | Payload identity | Protocol implemented |
| paper_command_attempt_events | ExecutionAttemptRepository | Account/attempt | Append-only | Attempt event sequence | Protocol implemented; UNKNOWN gate |
| recovery_checkpoints | RecoveryRepository | Account/run | Append-only | Digest/verification | Protocol implemented; Recovery later |
| strategy_runtime_checkpoints | RecoveryRepository | Account/run | Append-only | Monotonic history/watermark | Protocol implemented; Recovery later |

The matrix is Protocol coverage, not persistence behavior. No append-only
Protocol has update/delete/replace/upsert. Global identity lookup cannot grant
account-scoped mutation permission.

## 6. R37 — Exclusive TransactionBackend ownership

UoW construction claims the exact injected backend object using an identity
registry that retains the resource reference. A second UoW cannot claim the
same backend before begin, while active, after close, or after a failed
transaction. A fresh TransactionBackendFactory resource is required for each
UoW. This is a local injected-resource contract, not a cross-process account
lock or PostgreSQL concurrency claim.

## 7. R38 — Identity and DTO contract

PersistenceIdentity is frozen, deterministic and pair-order independent. It
rejects empty, non-string, duplicate-key and surrounding-whitespace values; it
does not silently strip or merge external Command, Order, Fill, Event,
Attempt or Account identities. Existing domain-specific normalization remains
owned by its domain contract.

PersistenceOperationResult and CommitReceipt are frozen containers whose
approved values are immutable DTOs, tuples, enums or scalar values. They do
not promise arbitrary mutable payload deep immutability; concrete Repository
adapters must use approved immutable DTOs and never return ORM instances.
STAGED is not COMMITTED; DUPLICATE_SAME_CONTENT is not execution permission;
UNKNOWN_COMMIT retains identity and reconciliation requirement.

## 8. UoW state matrix

| Resource / outcome | Allowed operations | Prohibited or required behavior |
| --- | --- | --- |
| NEW + NOT_STARTED | One begin or close | Flush/commit/rollback rejected; begin failure is terminal. |
| ACTIVE + IN_PROGRESS | Flush, one commit, rollback, close | No nested begin; Repository is usable only here. |
| ACTIVE + FAILED | Rollback/close cleanup | Commit and Repository use rejected. |
| ACTIVE + COMMITTED | Close | No rollback, second commit or Repository use. |
| ACTIVE + ROLLED_BACK | Close | No second rollback or commit. |
| ACTIVE + UNKNOWN | Reconciliation-bound close/cleanup | No flush, retry, new commit, release or Repository use. |
| CLOSED + any outcome | Read retained evidence only | All backend and Repository operations rejected; close is idempotent. |

Transaction A and Transaction B remain represented by separate UoWs. This
package does not orchestrate either business transaction.

## 9. Tests and evidence

Offline tests cover begin terminality, BaseException commit interruption,
explicit definite-non-commit evidence, UNKNOWN receipt preservation,
cleanup-error priority, backend ownership, immutable identities, protocol
coverage and SQLSTATE classification. Fake tests do not prove database commit,
rollback, row locks or cross-process behavior.

## 10. Remaining limitations

- SQLAlchemy Repository implementation is NOT_STARTED.
- Decimal Validator and Canonical Serializer are NOT_IMPLEMENTED.
- Command evidence sufficiency and Durable Commit Handoff remain blocked gates.
- Physical append-only enforcement remains unimplemented.
- PostgreSQL Repository Integration is NOT_VERIFIED.
- Durable Ledger is NOT_IMPLEMENTED.
- Durable Account Transaction is NOT_VERIFIED.
- UNKNOWN Recovery Runtime is NOT_IMPLEMENTED.
- Live Trading remains DISABLED.

## 11. Actual validation

- Persistence review tests: 40 passed, 1 existing FastAPI/httpx warning.
- Full Pytest: 488 passed, 54 skipped, 1 existing FastAPI/httpx warning.
- PostgreSQL tests: SKIPPED / NOT_VERIFIED because the dedicated test URL was not configured.
- Ruff: passed.
- Mypy quant_core backend: passed, 95 source files.
- P4 cross-process reproducibility: passed with no failures.
- Alembic Head: 0011_numeric_finite_checks.
- Migration SHA-256 for 0001–0011: unchanged from the recorded inventory.
- git diff --check: passed.
- Docker and PostgreSQL: not started and not executed.
