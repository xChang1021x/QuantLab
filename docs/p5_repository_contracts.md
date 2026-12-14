# P5-05-05 Repository Contracts

## P5-05-05-04-02 reference repositories

PARTIALLY_IMPLEMENTED / PARTIALLY_VERIFIED / PENDING_HUMAN_DECISION

Typed record reads return a record or None. Writes return PersistenceOperationResult. The generic port is unchanged.
See [reference design](p5_reference_repositories_design.md) and
[verification evidence](p5_reference_repositories_verification_report.md).
Earlier status entries below retain their historical scope.

Status: `DESIGN_ONLY — CONTRACTS NOT IMPLEMENTED`
The contracts below are proposed public boundaries for human review. They are
not Python code and do not authorize a repository implementation.

## 1. Contract rules

1. Public methods accept immutable Domain values or explicit command/identity
   values and return immutable Domain values, read-only DTOs or typed outcomes.
2. No public method returns a live SQLAlchemy ORM instance.
3. Repositories never call `commit()` or `rollback()` on the Unit of Work and
   never create an independent business transaction.
4. Account-owned methods require `account_id` even when the database key is
   globally unique. A global ID lookup is read-only until account ownership is
   verified.
5. Append-only facts expose append/query operations only. A duplicate with the
   same canonical content returns the original fact; different content raises
   `IdentityConflict`.
6. `flush()` makes database constraints observable inside the current Unit of
   Work; it is not a successful business commit.

## 2. Shared result vocabulary

| Outcome | Meaning | Financial side effect |
| --- | --- | --- |
| `CREATED` / `INSERTED` | New durable row is staged in the current transaction | Not externally successful until commit |
| `DUPLICATE_SAME_CONTENT` | Existing identity has identical canonical payload | Return original fact/result; no new effect |
| `IDENTITY_CONFLICT` | Same identity has different payload or account scope | Abort current operation; preserve original |
| `NOT_FOUND` | Required identity does not exist | No mutation |
| `VERSION_CONFLICT` | Expected account/row version is stale | Roll back current transaction; no business retry here |
| `RECONCILIATION_REQUIRED` | Existing outcome cannot safely be inferred | Block financial mutation; query-only reconciliation |
| `UNKNOWN_COMMIT` | Commit response was lost or outcome is indeterminate | Never blind retry or release resources |

## 3. Unit of Work contract

Proposed shape:

```text
UnitOfWork.begin() -> ActiveUnitOfWork
ActiveUnitOfWork.repositories -> RepositoryBundle
ActiveUnitOfWork.flush() -> None
ActiveUnitOfWork.commit() -> CommitReceipt | raises CommitResponseLost
ActiveUnitOfWork.rollback() -> None
ActiveUnitOfWork.close() -> None
```

`commit()` is callable once. A `CommitResponseLost` outcome transitions the
Unit of Work to `UNKNOWN`; calling `rollback()` afterward may release local
resources but cannot claim the database transaction did not commit. The
application service must use original identities to reconcile. A Repository
cannot catch and convert this outcome to `NOT_COMMITTED`.

Two bundles are required: `PreparationUnitOfWork` for Transaction A and
`FinancialUnitOfWork` for Transaction B. They must not share a final commit.

## 4. Repository contract matrix

The following method names are intentionally narrow. `load_for_update` and
`update_with_expected_version` are mutation-boundary methods, not general ORM
CRUD.

| Repository | Proposed methods | Scope / return | Duplicate, missing and conflict behavior |
| --- | --- | --- | --- |
| `InstrumentRepository` | `insert_if_absent(instrument)`; `get_by_id(instrument_id)`; `get_by_exchange_symbol(exchange,symbol)` | Global reference; immutable `Instrument` | Same canonical identity returns original; different canonical identity is conflict; missing is `None` |
| `StrategyRepository` | `insert_version(strategy)`; `get_by_id(strategy_id)`; `get_by_version(name,version,fingerprint)` | Global immutable strategy version | Fingerprint mismatch is conflict; no update/delete |
| `TradingSessionRepository` | `insert_if_absent(session)`; `get_by_id(session_id)`; `get_for_exchange_day(exchange,day)` | Read-only session evidence | Same ID/payload duplicate; calendar collision is conflict |
| `MarketDataEventRepository` | `append_event(event)`; `get_by_id(event_id)`; `get_by_source_identity(source,source_event_id)`; `get_by_source_sequence(source,instrument,sequence)` | Immutable provider evidence | Same payload duplicate; source identity or sequence payload mismatch is conflict; no delete |
| `StrategyRunRepository` | `insert_run(run)`; `get_by_account_and_id(account_id,run_id)`; `update_status_with_expected_version(...)` | Account-scoped immutable ownership plus controlled lifecycle | Account mismatch is conflict; stale version is `VERSION_CONFLICT`; no arbitrary field update |
| `AccountRepository` | `load_for_update(account_id)`; `update_gate_with_expected_version(...)`; `allocate_accepted_sequence(...)`; `allocate_ledger_sequence(...)`; `read_projection(account_id)` | Account aggregate; locked mutable projection | Missing account is `NOT_FOUND`; stale version aborts; commit belongs to UoW |
| `OrderRepository` | `insert_intent(order)`; `get_by_account_and_id(account_id,order_id)`; `get_by_client_order_id(account_id,client_order_id)`; `list_pending_fifo(account_id)`; `transition_with_expected_status_version(...)` | Account-scoped immutable intent/current lifecycle | Same identity/content returns original; content mismatch conflict; terminal order cannot reactivate |
| `OrderStatusHistoryRepository` | `append_event(event)`; `list_for_order(account_id,order_id)`; `get_event(status_event_id)` | Append-only immutable history | Same event/payload duplicate; different payload conflict; no update/delete |
| `CommandRepository` | `insert_or_load(command_record)`; `get_by_identity(account_id,command_id)`; `get_by_order(account_id,order_id)`; `set_reconciliation_state_with_version(...)` | Account command identity and first result | Existing digest same returns original; different digest conflict; unresolved state cannot be cleared implicitly |
| `CashReservationRepository` | `insert(reservation)`; `get_for_update(account_id,reservation_id)`; `get_for_order(account_id,order_id)`; `consume_with_expected_version(...)`; `release_with_expected_version(...)` | Account/order resource lifecycle | Duplicate order reservation conflict; inactive or unknown reservation rejects; no release of UNKNOWN resource |
| `PositionReservationRepository` | `insert(reservation)`; `get_for_update(account_id,reservation_id)`; `get_for_order(...)`; `consume_with_expected_version(...)`; `release_with_expected_version(...)` | Account/order/instrument/strategy resource lifecycle | Ownership and quantity mismatch conflict; terminal rows immutable |
| `FillRepository` | `insert_if_absent(fill)`; `get_by_id(fill_id)`; `get_by_account_and_id(account_id,fill_id)`; `get_by_order(account_id,order_id)` | Immutable Fill fact | Same content returns original; another Fill for order is conflict; no update/delete |
| `LedgerRepository` | `append_effect(entry)`; `get_by_id(account_id,entry_id)`; `get_by_fill(account_id,fill_id)`; `get_by_idempotency_key(account_id,key)`; `list_after_sequence(account_id,sequence)` | Append-only financial facts | Unique Fill/effect/idempotency conflict; no update/delete; sequence allocated by Account |
| `AccountSnapshotRepository` | `append(snapshot)`; `get_by_account_version(account_id,version)`; `latest(account_id)` | Immutable verified projection checkpoints | Same hash duplicate; same version different hash is integrity failure |
| `PositionProjectionRepository` | `load_for_update(account_id,instrument_id)`; `apply_expected_version(...)`; `list_account(account_id)` | Account projection only | Account first and expected version required; no standalone financial mutation |
| `StrategyPositionProjectionRepository` | `load_for_update(account_id,run_id,instrument_id)`; `apply_expected_version(...)`; `list_for_account(account_id)` | Attribution projection only | Cross-owner mismatch is conflict; mutation only in Transaction B/rebuild |
| `RiskDecisionRepository` | `append(decision)`; `get_by_id(decision_id)`; `get_for_command(account_id,command_id)`; `get_for_order(account_id,order_id)` | Immutable decision audit | Identity/digest mismatch conflict; no update/delete |
| `RiskEventRepository` | `append(event)`; `list_account(account_id,after_time)`; `get_by_id(event_id)` | Append-only risk evidence | Same event duplicate; no update/delete |
| `SystemEventRepository` | `append(event)`; `list_account(account_id,after_time)`; `list_source(source,after_sequence)`; `get_by_id(event_id)` | Append-only system/provider evidence | Payload identity conflict; no update/delete |
| `AttemptEvidenceRepository` | `insert_command_attempt(record)`; `append_event(event)`; `get_attempt(account_id,attempt_id)`; `get_latest_for_command(account_id,command_id)`; `get_for_order(account_id,order_id)` | Append-only attempt evidence | Sequence/content conflict; no overwrite; unresolved attempt remains blocking |
| `RecoveryCheckpointRepository` | `append(checkpoint)`; `latest_for_account(account_id)`; `get_by_id(checkpoint_id)` | Append-only recovery evidence | Same digest duplicate; mismatch keeps account paused |
| `RuntimeCheckpointRepository` | `append(checkpoint)`; `latest_for_run(account_id,run_id)`; `get_by_history_sequence(...)` | Append-only strategy cursor | Duplicate sequence conflict; never move watermark backwards |

## 5. Transaction requirements by operation

| Operation | Required repositories in one UoW | Lock order | Commit meaning |
| --- | --- | --- | --- |
| Submit + reservation | Account, Command, RiskDecision, Order, StatusHistory, Cash/Position Reservation, Attempt if submission boundary requires it | Account → command/order → reservations → projections | Acceptance and reservation are both durable or neither is visible |
| Cancel + release | Account, Command, Order, StatusHistory, Reservation, Strategy Position | Account → order → reservation → attribution | `CANCELLED` and resource release commit together |
| Financial Fill | Account, Attempt, Order, Reservation, Fill, Ledger, Position, Strategy Position, StatusHistory, Snapshot | Account → attempt/order → reservations → Fill/Ledger identity → projections | One Fill, one ledger effect and `FILLED` are one confirmed commit |
| Kill Switch | Account, Command, Risk/System Event, pending orders/status, confirmed releasable reservations | Account → pending orders in FIFO → reservations | Activation remains durable even when ordinary financial operations are gated |
| Reconciliation | Account, Command, Attempt, Order, Fill, Ledger, Reservation, projections, Recovery/System Event | Account → evidence in stable identity order | Only verified original outcome may clear a gate; no automatic side effect replay |

## 6. Mapper and serialization contract

Mappers must reject naive datetimes, non-finite Decimal values, float money,
bool-as-integer, invalid enum values, blank identities and account-scope
mismatches before `flush()`. Read mappers validate PostgreSQL values again and
raise `PersistenceIntegrityError` on unexpected NaN, infinity, scale/range or
identity mismatch. They never replace invalid data with zero or silently round.

Persistence canonical JSON is a versioned adapter around the existing P4
canonical serializer. It uses sorted object keys, UTF-8 JSON, UTC RFC3339
timestamps, explicit enum values, JSON `null`, integers as integers and
Decimals as validated strings. It must not alter P4 Fill IDs or Candidate
Digests. The Decimal scale-equivalence decision is listed for human approval.

## 7. Explicit non-contracts

There is no `Repository.update(any_fields)`, `delete()`, `merge()` or
`upsert()` for append-only facts. There is no repository method that calls a
Provider, Broker, strategy, clock wait, Kill Switch workflow or external API.
P5-05-05-02 must first receive human review of these contracts.

## 8. P5-05-05-01-A contract freeze amendment

The contracts are frozen only for the scoped design approved in
docs/p5_repository_design_freeze.md. STAGED/INSERTED_IN_TRANSACTION is not
COMMITTED; DUPLICATE_SAME_CONTENT, IDENTITY_CONFLICT, NOT_FOUND,
VERSION_CONFLICT, INTEGRITY_FAILURE, RECONCILIATION_REQUIRED and UNKNOWN_COMMIT
remain distinct. Account-owned mutations require explicit account identity and
ownership validation.

Any method using expected_version must be backed by an actual inspected version
field or an explicitly documented account lock, expected-state or event
sequence mechanism. No updated_at, PostgreSQL xmin or process counter may be
silently substituted. Command first-result evidence, physical append-only
enforcement and Durable Commit Handoff are blocked gates, not complete
contracts. No Repository implementation is authorized by this amendment.

## 9. P5-05-05-02 implementation status

Repository Protocols, immutable identity/result DTOs and the typed persistence
error taxonomy are implemented without a database adapter. The Protocols
remain transaction participants only: they do not create sessions, commit,
rollback, retry, or leak ORM values. SQLAlchemy Repository implementation is
NOT_STARTED.

## 10. P5-05-05-02-A final review amendment

Repository contracts now use immutable PersistenceRecord DTOs instead of object
placeholders, and include explicit coverage for reference facts, strategy runs,
status history, snapshots, projections and system events. Account scope and
append-only boundaries remain explicit. Command evidence and Durable Commit
Handoff remain blocked gates pending specialist review.

## 11. P5-05-05-03-01 serialization boundary

Decimal validation and canonical persistence serialization are a separate
adapter boundary, not Repository behavior. Mappers must validate finite exact
representability before `flush()` and must not silently quantize or recalculate
financial facts. The proposed persistence serializer is versioned and may
normalize numeric identity values only within its own digest domain. P4
`canonical_json()` and existing P5 Fill/command/attempt/ledger identities are
compatibility contracts and must not be replaced. See
`docs/p5_decimal_canonicalization_design.md` for the field, byte and test
contract.

## 12. P5-05-05-03-02 implementation status

The offline Decimal Validator and Canonical Persistence Serializer now exist as
independent adapters. Repository contracts still do not create sessions,
commit, rollback, connect PostgreSQL or import these adapters implicitly.
Financial facts must pass exact validation before a future mapper bind; the
new persistence digest does not replace any P4/P5 domain identity.

## 13. P5-05-05-03-02-A final review result

R39–R45 final review fixes are complete for offline scope. Persistence
validation and canonical identity are verified by the focused unit matrix and
independent child-process checks. Serializer policy/version evidence is
compatible with the existing v1 digest Golden; no historical P4/P5 identity
contract was rewritten. PostgreSQL read-back, SQLAlchemy Repository behavior
and durable financial transactions remain outside this package and are not
verified.

## 14. P5-05-05-04-01 adapter amendment

The frozen Repository Protocols now have a production SQLAlchemy transaction
boundary: `SQLAlchemyUnitOfWorkFactory`, `SQLAlchemyTransactionBackend` and a
lifecycle-guarded repository base. Repository code still cannot commit,
rollback, retry or own a Session. Typed PostgreSQL errors preserve structured
SQLSTATE and commit UNKNOWN, and a database operation failure poisons the UoW.

Exact Decimal bind preparation and immutable mapper primitives are implemented
as separate adapters. No business Repository, Durable Ledger or account
transaction was added, and the existing P4/P5 identity contracts remain
unchanged.

## 15. P5-05-05-04-01-A adapter boundary result

The production adapter boundary is now verified for the approved scope. Its
internal execution helpers materialize scalar, row and write results before a
UoW can close; public Repository Protocols remain unchanged and no business
Repository was added. Session/transaction ownership, terminal UoW states,
commit UNKNOWN and deep immutable DTO output are fail-closed contracts.

The isolated runtime registry has `25/25` required cases, including the new
28-field exact bind and 4-field nullable matrix. This does not change the
status of SQLAlchemy business Repositories (`NOT_STARTED`), Durable Ledger
(`NOT_IMPLEMENTED`) or durable account transactions (`NOT_VERIFIED`).
