# P5-05-05 Repository Acceptance Criteria

## P5-05-05-04-02 reference repositories

PARTIALLY_IMPLEMENTED / PARTIALLY_VERIFIED / PENDING_HUMAN_DECISION

40 focused unit cases and 34 required runtime nodes passed. Calendar natural-key concurrency remains open.
See [reference design](p5_reference_repositories_design.md) and
[verification evidence](p5_reference_repositories_verification_report.md).
Earlier status entries below retain their historical scope.

Status: `DESIGN_ONLY — TESTS NOT IMPLEMENTED OR RUN`
This is an acceptance design for future Repository packages. It is not
evidence that Repository or durable account behavior exists.

## 1. Scope gate

- [x] 22-table ownership and mutability design is documented.
- [x] Domain-to-ORM mapping boundary is documented.
- [x] Unit of Work and Transaction A/B ownership is documented.
- [x] Decimal and canonical serialization policy is documented.
- [x] Identity/idempotency and append-only boundaries are documented.
- [x] Existing runtime blockers and schema gaps are recorded.
- [ ] Repository code exists.
- [ ] Durable ledger/account transaction exists.
- [ ] UNKNOWN recovery exists.
- [ ] Live Trading is enabled; it must remain disabled.

## 2. Unit acceptance matrix

| Area | Required scenarios | Pass evidence |
| --- | --- | --- |
| Domain mapper | Every supported Domain ↔ ORM mapping round-trips without identity loss; ORM instances do not escape | Immutable value equality and explicit field audit |
| Decimal validation | All 28 fields reject NaN, sNaN, infinities, float/bool, excess scale, overflow and invalid sign | Focused field-policy matrix; no silent quantization |
| Decimal read-back | Valid values survive round trip; unexpected scale/range/non-finite value raises integrity failure | Read validator tests |
| Canonical serialization | Sorted keys, UTC times, enums, nulls, Unicode, arrays, Decimal strings and version are stable | Same input digest across processes; unsupported values rejected |
| Identity | Same identity/content returns original; same identity/different content raises `IDENTITY_CONFLICT` | Identity matrix for command/order/Fill/ledger/attempt/checkpoint |
| Account scope | Global IDs cannot mutate a different account; composite scope mismatch fails closed | Negative account-scope tests |
| Not found | Missing account/order/reservation/fact returns typed `NOT_FOUND` without mutation | No staged writes after failure |
| UoW lifecycle | Commit, rollback, close, double commit, post-close use, savepoint and exception exit | Repository never commits; UoW owns transaction |
| UNKNOWN | Lost commit response is not converted to rollback/rejection; original identity is retained | Explicit `UNKNOWN` state and reconciliation receipt |
| Append-only | Fill, Ledger, status, risk, event, Attempt and checkpoint repositories do not expose update/delete/replace/upsert | API inspection plus attempted mutation tests |
| Expected version | Stale account/order/reservation/projection version aborts without partial mutation | Version conflict and rollback tests |
| Error mapping | SQLSTATE and constraint identity are preserved and sensitive values are redacted | Typed error assertions and log inspection |

## 3. PostgreSQL acceptance matrix

These tests require a dedicated PostgreSQL 17 runtime fixture. The migration
Harness Fixture cannot be reused as an implicit initial state; Repository tests
must prepare their own verified schema/data and clean only owned resources.

| Area | Required scenarios | Evidence requirement |
| --- | --- | --- |
| Round-trip | Actual INSERT/SELECT for every immutable fact and projection DTO | PostgreSQL 17 output and read-back comparison |
| Duplicate command | Same `(account_id,command_id)` and digest returns original first result | Two independent connections |
| Conflicting command | Same command identity with different digest is rejected and original remains | SQLSTATE/result plus unchanged row |
| Account isolation | Same global child ID with wrong account is rejected | Composite FK and service check evidence |
| Fill identity | Same Fill/content is idempotent; different content or second order Fill conflicts | Unique identities and query result |
| Ledger identity | Same Fill/idempotency key cannot create a second financial effect | Unique violation classification and unchanged account |
| Locking | Concurrent BUY and SELL serialize on Account row | Two connections, lock order and final version |
| Expected version | Stale update fails without overwriting projection | Rowcount/version evidence |
| Append-only protection | Application role cannot update/delete immutable facts after insert | Role/privilege/trigger evidence; currently not implemented |
| Reservation | Acceptance, consumption, release and terminal state are atomic | Same transaction visibility and rollback |
| Transaction rollback | Constraint failure rolls back all rows in one business transaction | Independent connection confirms no partial state |
| Savepoint | Local duplicate/constraint probe does not poison outer transaction | Commit/rollback evidence |
| Cross-process idempotency | Same command/Fill/ledger effect submitted concurrently | Actual multi-connection result; no duplicate effect |
| Lost response | Connection loss after commit is classified UNKNOWN and reconciled by original identity | Server-side evidence plus client classification |
| Recovery | State-only replay rebuilds projections without new Fill/commission/slippage | Ledger/projection digest and event evidence |

## 4. Financial and accounting gate

Before durable Fill is enabled, tests must prove:

- BUY cash delta is `-(quantity × execution_price + commission)`.
- SELL cash delta is `(quantity × execution_price - commission)`.
- SELL realized PnL is `cash_delta - sold_cost_basis`.
- Commission and slippage are applied exactly once.
- Partial SELL uses residual-preserving `ROUND_HALF_EVEN` policy.
- Full close writes exact zero quantity and cost basis.
- Reservation consumption, projection update, ledger and `FILLED` are atomic.
- A pending order cannot be cancelled after its financial effect is committed.

The current in-memory SELL branch and pending-order Fill boundary do not satisfy
this gate; they are documented blockers, not acceptance evidence.

## 5. Safety and regression gate

Every implementation package must also run the existing P4 Golden, Runner,
Cross-process Reproducibility and Canonical Serialization suites, P5 skeleton,
market-data, order, coordinator and account tests, plus the migration/schema
suite. Unavailable PostgreSQL must be reported `SKIPPED / NOT_VERIFIED`.

No test may weaken an existing P4 or P5 assertion, widen skip scope, use a
real broker, enable Live Trading, alter `.env`, delete a Volume or create a
new migration without approval.

## 6. Current acceptance status

- Repository Architecture: `DESIGN_READY_FOR_REVIEW`.
- Repository Contracts: `NOT_IMPLEMENTED`.
- Repository Integration: `NOT_VERIFIED`.
- Durable Ledger Runtime: `NOT_IMPLEMENTED`.
- Durable Account Transaction Integration: `NOT_VERIFIED`.
- PostgreSQL Migration Integration: `VERIFIED_FOR_RETRY_3_SCOPE`.
- Alembic Head: `0011_numeric_finite_checks`.
- Live Trading: `DISABLED`.

## 7. P5-05-05-01-A design-freeze acceptance

- [x] R-REPO-001 through R-REPO-009 are recorded with scoped approval states.
- [x] Repository layout, ownership, dependency direction and UoW semantics are frozen for design.
- [x] DR-01 exact Decimal representability and versioned identity compatibility are resolved for design scope.
- [x] Ledger policy is separated by entry type and remains an append-only financial authority.
- [x] Actual schema version support and unsupported mutation interfaces are recorded without invented columns.
- [x] P5-05-05-02 scope and the Runtime Fixture, Command Evidence, Append-only and Durable Commit Handoff gates are explicit.
- [ ] Repository implementation, Repository tests and PostgreSQL Repository integration remain not implemented/not verified.
- [ ] Durable Ledger Runtime and Atomic Account Transactions remain later work packages.

This package passes the Design Freeze gate only. It does not close any runtime
financial or recovery acceptance gate.

## 8. P5-05-05-02 Contracts and UoW acceptance

- [x] Database-independent Repository Protocols and immutable DTOs implemented.
- [x] Explicit begin/flush/commit/rollback/close lifecycle implemented.
- [x] Resource lifecycle and transaction outcome remain separate.
- [x] Commit success, definite non-commit and UNKNOWN are distinct.
- [x] UNKNOWN survives rollback cleanup and close.
- [x] Context manager never implicitly commits.
- [x] Repository access is rejected outside an active UoW.
- [x] Fake Backend tests cover lifecycle ordering and UoW isolation.
- [ ] SQLAlchemy Repository implementation remains not started.
- [ ] PostgreSQL Repository integration remains not verified.
- [ ] Durable Ledger and Atomic Account Transaction remain later packages.

## 9. P5-05-05-02-A final review acceptance

- [x] Begin failure is terminal and cannot be retried.
- [x] Commit RuntimeError, KeyboardInterrupt and SystemExit preserve UNKNOWN.
- [x] Primary and cleanup diagnostics are independently queryable.
- [x] SQLSTATE classification and required typed errors are covered offline.
- [x] All 22 tables have an explicit Protocol coverage owner or documented gate.
- [x] One TransactionBackend cannot be claimed by multiple UoWs.
- [x] Persistence identities reject unauthorized whitespace normalization and mutable history.
- [ ] SQLAlchemy Repository, PostgreSQL integration, Decimal Validator and Canonical Serializer remain unimplemented.

## 10. P5-05-05-03-01 design-review acceptance

- [x] Existing P4 Decimal and SHA-256 Digest behavior was inspected and
  explicitly protected.
- [x] P5 `NUMERIC(38,10)`, `NUMERIC(12,6)` BPS and precision-80 calculation
  constraints are documented without changing frozen TD-P5 decisions.
- [x] Exact representability, business calculation and explicit persistence
  quantization are separate contracts.
- [x] A versioned persistence Decimal identity and canonical byte contract is
  documented without redefining existing P4/P5 identities.
- [x] Compatibility matrix, Golden tests, cross-process tests and read-back
  integrity tests are specified.
- [ ] Decimal Validator implementation is not started.
- [ ] Canonical Persistence Serializer implementation is not started.
- [ ] PostgreSQL round-trip verification is not performed.

The detailed design and open implementation questions are recorded in
`docs/p5_decimal_canonicalization_design.md`. This acceptance section closes
design review scope only; it does not authorize P5-05-05-03-02 automatically.

## 11. P5-05-05-03-02 offline implementation acceptance

- [x] Strict Decimal validation and exact `NUMERIC(38,10)` representability
  are implemented and unit verified.
- [x] Independent `NUMERIC(12,6)` BPS policy is implemented and tested.
- [x] Immutable 28-field Registry covers 24 non-nullable and 4 nullable
  fields and matches static ORM Metadata.
- [x] Read-back validation distinguishes validation failure from integrity
  failure.
- [x] Typed `persistence-canonical-v1` envelope and deterministic bytes are
  implemented and Golden-tested.
- [x] `persistence-identity-v1` domain-separated SHA-256 digest is implemented.
- [x] Cross-process persistence reproducibility is verified.
- [x] Existing P4/P5 regression and identity paths remain unchanged.
- [ ] PostgreSQL Decimal round-trip is not verified.
- [ ] SQLAlchemy Repository remains not started.

## 12. P5-05-05-03-02-A final review acceptance

- [x] R39 omitted expected value, explicit NULL and expected Decimal are
  distinct read-back cases.
- [x] R40 all 28 financial fields have matrix coverage and explicit context
  metadata where scalar sign checks are insufficient.
- [x] R41 storage and field policy constructors reject malformed metadata and
  unsupported policy versions.
- [x] R42 Decimal identity policy evidence is version-bound without changing
  the existing v1 digest input or Golden output.
- [x] R43 unstable Enum namespaces, duplicate mappings and invalid timezone
  behavior fail closed with typed errors.
- [x] R44 canonical payload bytes and complete digest input are independently
  asserted, including length prefixes and domain separation.
- [x] R45 independent processes verify equivalent and intentionally different
  content/order/domain cases.
- [ ] PostgreSQL Decimal round-trip and SQLAlchemy Repository integration
  remain not verified/not started.

## 13. P5-05-05-04-00 runtime fixture acceptance

- [x] Default pytest does not start Docker and reports the runtime tests as
  `SKIPPED / NOT_VERIFIED` without the dedicated runtime environment.
- [x] The explicit fixture uses a random PostgreSQL 17 container, random
  credentials, a loopback-only random host port and tmpfs storage.
- [x] Runtime identity checks cover Docker resource, image, labels, mapping,
  database, role, cluster and database OID before SQL execution.
- [x] Existing Alembic migrations run normally through `0011_numeric_finite_checks`.
- [x] Runtime schema verification compares normalized live PostgreSQL metadata
  with ORM metadata rather than checking names only.
- [x] Real PostgreSQL transaction, locking, Decimal, timestamp, JSONB and
  cross-process visibility tests are implemented.
- [x] Cleanup revalidates ownership, checks the removal exit code and confirms
  the owned container is absent without deleting volumes.
- [x] Final PostgreSQL 17 run: eight runtime tests passed and cleanup was
  verified.
- [ ] SQLAlchemy Repository implementation remains not started.
- [ ] Durable account transaction and UNKNOWN recovery remain not verified.

## 14. R46-R53 final runtime fixture review

- [x] Runtime Docker and PostgreSQL identity are revalidated before connection,
  initialization and cleanup operations.
- [x] The child environment rejects implicit PG/Docker redirection and the
  runner uses the pinned Docker Desktop Linux endpoint and image identity.
- [x] Empty-schema preparation fails closed and invokes Alembic only after
  identity and schema guards pass.
- [x] The required runtime set is independently verified from a fresh JUnit
  report; all 13 required tests passed in the final PostgreSQL 17 run.
- [x] Transaction, lock, timeout, Decimal, SQLSTATE, timestamp, JSONB,
  session-close and cross-process behaviors are covered.
- [x] Cleanup checks full ownership, command exit code and post-delete absence;
  no volume or existing application container is deleted.
- [ ] SQLAlchemy Repository, Durable Ledger and durable account transaction
  implementation remain outside this package.

## 15. P5-05-05-04-01 adapter acceptance

- [x] Fresh injected Session/UoW resources are exclusive and not retained by an
  unbounded strong ownership registry.
- [x] UoW lifecycle, explicit transaction outcome and UNKNOWN commit semantics
  are preserved; context exit does not commit.
- [x] PostgreSQL transaction settings and structured SQLSTATE error mapping are
  verified without exposing credentials.
- [x] Repository operation failure poisons the UoW and blocks follow-up SQL or
  commit while rollback/close remain safe.
- [x] Exact Decimal bind preparation uses the formal field registry without
  float conversion, implicit rounding or domain-digest changes.
- [x] Stage B isolated PostgreSQL 17 runtime registry verifies 18/18 required
  cases and identity-checked cleanup.
- [ ] Business SQLAlchemy Repositories, Durable Ledger and durable account
  transactions remain not started/not verified.

## 16. P5-05-05-04-01-A final adapter review acceptance

- [x] R61–R68 adapter safety fixes are implemented and unit-tested.
- [x] Control-flow exceptions remain distinguishable from ordinary persistence
  errors, including commit-phase UNKNOWN classification.
- [x] Actual Session/transaction ownership and connection invalidation fail
  closed for the tested adapter paths.
- [x] Final pre-commit flush is always attempted; earlier flush success does
  not suppress later pending changes.
- [x] Raw SQLAlchemy results remain internal and are materialized before the
  Repository boundary returns values.
- [x] Terminal UoW outcomes and cleanup evidence are preserved.
- [x] Deep immutable DTO and PersistenceIdentity boundaries reject mutable or
  opaque values.
- [x] PostgreSQL diagnostic adaptation validates SQLSTATE and safe identity
  evidence without exposing credentials or raw payloads.
- [x] Isolated PostgreSQL 17 runtime registry verifies `25/25` required cases.
- [x] New adapter exact Decimal coverage is `28/28` financial fields and
  `4/4` nullable fields with immediate read-back.
- [x] Simulated commit response-loss is verified; real network commit-loss
  recovery remains `NOT_VERIFIED`.
- [ ] SQLAlchemy business Repositories, Durable Ledger and durable account
  transactions remain not started/not verified.

## 17. P5-05-05-04-01-B transaction outcome closure

- [x] External transaction commit, rollback, close and replacement are not
  classified as a definite local rollback.
- [x] Loss of transaction ownership produces UNKNOWN evidence and preserves
  correlation identity.
- [x] Direct local rollback after ownership loss is blocked and cannot create
  a replacement transaction.
- [x] UoW flush/execute/rollback/close paths preserve UNKNOWN semantics.
- [x] Context exit does not retry an already attempted rollback.
- [x] Repository `run()` rejects mutable and SQLAlchemy resource results.
- [x] SQLAlchemy Session admission rejects Connection binds, multi-binds and
  AUTOCOMMIT Engines for the supported adapter contract.
- [x] Isolated PostgreSQL 17 runtime registry verifies `27/27` required cases.
- [ ] Real network commit-loss recovery and durable UNKNOWN reconciliation
  remain not verified/not implemented.
