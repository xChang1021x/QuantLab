# P5-05-05 Repository Implementation Plan

## P5-05-05-04-02 reference repositories

PARTIALLY_IMPLEMENTED / PARTIALLY_VERIFIED / PENDING_HUMAN_DECISION

Hold 04-03. Review creation evidence, strategy identity, calendar collisions and the PostgreSQL report first.
See [reference design](p5_reference_repositories_design.md) and
[verification evidence](p5_reference_repositories_verification_report.md).
Earlier status entries below retain their historical scope.

Status: `DESIGN_COMPLETED_PENDING_HUMAN_REVIEW`
P5-05-05-01: `COMPLETED_FOR_DESIGN_SCOPE`
P5-05-05-02: `NOT_STARTED`
Repository implementation: `NOT_IMPLEMENTED`

This plan refines, but does not replace, the historical P5-05 plan. It does
not authorize Python implementation, DDL/DML, a new Alembic revision or
runtime account enablement.

## 1. Recommended dependency order

```text
Human review of P5-05-05-01
        │
        ▼
05-02 contracts + UoW + error taxonomy
        │
        ├── 05-03 Decimal + serialization + identity adapters
        │
        ▼
05-04 reference/session/market repositories
        │
        ▼
05-05 order/command/reservation repositories
        │
        ├── 05-07 risk/audit/attempt/checkpoint repositories
        ▼
05-06 Fill/Ledger/account projection repositories
        │
        ▼
05-08 durable identity, append-only and reconciliation protection
        │
        ▼
05-09 PostgreSQL integration/concurrency tests
        │
        ▼
05-10 final acceptance
```

05-03 is intentionally before broad Repository implementation so every first
write path uses finite Decimal, canonical identity and account-scope rules.
05-06 is not merged into generic CRUD: it is the first package allowed to
persist financial effects and must remain separate from 05-05 lifecycle
repositories.

## 2. Work package matrix

| Package | Objective / dependencies | Allowed deliverables | Tests and acceptance | Human gate / not included |
| --- | --- | --- | --- | --- |
| 05-05-01 | Existing code/schema review; no dependency beyond P5-05-04 | Six design docs plus status records | 22-table and 28-field coverage; static cross-reference review | Current task; no code, DB, Docker or migrations |
| 05-05-02 | Freeze reviewed Repository Protocols, UoW states, transaction ownership and error taxonomy; depends on 05-05-01 review | `backend/app/persistence/contracts`, `unit_of_work.py` only after approval | Contract tests prove no Repository commit, UoW lifecycle and UNKNOWN propagation | Approval of public interfaces; no SQLAlchemy implementation yet |
| 05-05-03 | Implement validation, serialization and identity adapters; depends on approved 05-02 | `validation/`, `serialization/`, `identity/`, mapper unit tests | 28-field matrix, finite values, exact representability, deterministic digest and P4 compatibility | Decimal trailing-zero and persistence serialization policy approval; no DB writes |
| 05-05-04 | Reference, session and market immutable facts; depends on 05-02/03 | repositories/mappers for instruments, strategies, sessions, market events | Round-trip, duplicate/conflict, source sequence and account-independent reads | Dedicated PostgreSQL fixture required; no order/account mutation |
| 05-05-05 | Order, command, status history and reservation lifecycle; depends on 05-04 and account UoW | Account-scoped lifecycle repositories | FIFO, command replay, identity conflict, reservation versioning and UNKNOWN blocking | Must not implement financial Fill/Ledger settlement |
| 05-05-06 | Fill, one-effect Ledger and verified account/position projections; depends on 05-05 and approved durable settlement preconditions | Financial repositories and projection rebuild primitives | BUY/SELL formulas, one Fill/effect, PnL, attribution, rollback and rebuild | Explicit gate because current in-memory SELL cash behavior is incomplete |
| 05-05-07 | Risk, events, Attempt Evidence and runtime/recovery checkpoint repositories; depends on 05-02/03/05 | Immutable audit/recovery repositories | Identity binding, phase requirements, watermark monotonicity and gate evidence | No automatic recovery or new business rule |
| 05-05-08 | Cross-process identity, append-only database enforcement and reconciliation query boundary; depends on 05-05/06/07 | Conflict adapters, role/privilege design if separately approved, reconciliation read service | Duplicate same-content, conflict, lost response and no blind retry | Database Role/Grant/trigger choice requires approval; no 0012 in this plan |
| 05-05-09 | Actual PostgreSQL 17 repository/concurrency verification; depends on all prior packages | Dedicated runtime fixtures and integration tests | Account lock, concurrent BUY/SELL, Fill/Cancel/Kill Switch, rollback, savepoints, lost commit classification | Must not reuse migration Fixture as a runtime Fixture; no widening skips |
| 05-05-10 | Final persistence acceptance; depends on 05-09 | Reports, regression evidence and safety review | Full P4/P5 regression, migration integrity, repository matrix and human review | Does not enable Live Trading or deploy |

## 3. Safety boundaries for implementation

- No Repository may replace `SharedPaperAccountWriter` in place until the
  durable service is proven equivalent and all current blockers are addressed.
- No code may import SQLAlchemy into `quant_core`.
- No Repository may call an external Provider/Broker while holding a DB
  transaction.
- Transaction A and B remain separate; a lost commit response is UNKNOWN.
- No new command, Fill, ledger entry, commission, slippage or reservation
  release is generated during UNKNOWN reconciliation.
- `paper_ledger_entries` remains the financial authority; projections are
  verified and rebuildable.
- No `ON CONFLICT DO UPDATE` for immutable facts.
- No migration, Role/Grant, trigger, `.env`, Volume or live configuration
  change is included in the Repository packages without a separate approval.

## 4. Acceptance evidence plan

Each package must provide:

1. focused unit tests for pure mapping/validation/identity behavior;
2. a PostgreSQL 17 test report when the package touches persistence;
3. explicit SQLSTATE and constraint evidence for rejected operations;
4. cross-process evidence for identities and account locks where applicable;
5. `pytest`, Ruff, Mypy and `git diff --check` results;
6. a changed-path review proving no forbidden P4/live/credential path changed.

Tests that cannot reach PostgreSQL must be marked `SKIPPED / NOT_VERIFIED` and
must not be counted as integration passes. Mock tests cannot prove row locks,
commit uncertainty or database append-only enforcement.

## 5. Proposed P5-05-05-02 scope

The next package should be limited to:

- reviewed Protocol definitions for the Repository groups;
- immutable result/error types;
- Unit of Work lifecycle and explicit commit/rollback/UNKNOWN semantics;
- account-scope and expected-version method signatures;
- no SQLAlchemy Repository implementation;
- no database writes, migration or runtime wiring.

Its acceptance gate is human approval of the contracts and this transaction
boundary. It must not begin automatically after this document is committed.

## 6. Human approval registry

The separate registry is `docs/p5_repository_human_approval_registry.md`.
Only the listed new interface/semantic choices require approval. The frozen
TD-P5-001 through TD-P5-041 rules are constraints, not open design options.

## 7. P5-05-05-01-A final dependency correction

R-REPO-001 through R-REPO-009 are now recorded as scoped approvals. The next
authorized package is P5-05-05-02: offline Protocols, immutable DTOs, typed
outcomes/errors, injected transaction ports, UoW lifecycle guards and fake
tests. It excludes SQLAlchemy repositories, PostgreSQL wiring, DDL/DML, ORM or
migration changes, full Decimal validation/serialization, durable command
evidence, roles/triggers, ledger runtime, account runtime and UNKNOWN recovery.

The later packages are split so Repository primitives cannot be mistaken for
financial runtime completion: P5-05-06 owns durable Ledger behavior; P5-05-07
owns atomic account transactions; P5-05-08 owns UNKNOWN reconciliation and
State-only recovery; and P5-05-09 owns cross-process PostgreSQL business races.
The runtime fixture, command-evidence, append-only and Durable Commit Handoff
gates must be satisfied at their stated boundaries.

## 8. P5-05-05-02 result

The approved offline scope is complete: Repository Protocols, immutable DTOs,
typed persistence errors, an injected transaction backend and UoW lifecycle
tests are implemented. No concrete SQLAlchemy Repository, PostgreSQL wiring,
DDL/DML, Decimal Validator or Canonical Serializer was included. The next
package is P5-05-05-03, pending the normal implementation gate.

## 9. P5-05-05-02-A final review result

R32–R38 final review fixes are included in the offline contract package:
terminal begin failure, BaseException commit classification, cleanup evidence,
typed SQLSTATE taxonomy, immutable DTO coverage and exclusive backend ownership.
The package remains limited to pure Python. P5-05-05-03 is not started.

## 10. P5-05-05-03-01 design-review position

The Decimal Validator and Canonical Persistence Serializer have been designed
but not implemented. The authoritative design is
`docs/p5_decimal_canonicalization_design.md`. The next implementation package
must preserve P4/P5 Digest inputs, use exact pre-bind representability checks,
keep Decimal calculation separate from persistence quantization, and add
cross-process Golden tests before any Repository package consumes the adapters.
The exact typed envelope and datetime precision remain open implementation-gate
questions. No ORM, migration, database or SQLAlchemy Repository work is part
of this package.

## 11. P5-05-05-03-02 implementation result

The pure-Python Decimal Validator, field-policy Registry, typed canonical
serializer and domain-separated persistence digest are implemented and
offline-tested. No SQLAlchemy Repository, ORM change, Migration, PostgreSQL
connection or durable financial runtime was included. The next package still
requires its separate implementation gate and PostgreSQL verification.

## 12. P5-05-05-03-02-A final review result

The final review package hardens the offline boundary only: explicit
read-back expectation semantics, constructor validation for policy metadata,
28-field context coverage, stable Enum and Mapping handling, timezone failure
classification and independent digest evidence tests. It does not authorize
Repository implementation or PostgreSQL runtime verification. The next gate
must retain the distinction between canonical payload bytes and the complete
digest input envelope.

## 13. P5-05-05-04-00 runtime fixture result

The approved PostgreSQL runtime fixture is implemented in the integration
support module and explicit Windows runner. It is identity-guarded, opt-in,
volume-free and independent from the migration harness. The final PostgreSQL
17 run upgraded the existing migration chain through `0011_numeric_finite_checks`
and completed eight runtime tests with identity-verified cleanup.

This result verifies the runtime fixture and persistence primitives only. It
does not start SQLAlchemy Repository implementation, Durable Ledger runtime,
account transactions or UNKNOWN recovery. The next package must retain the
fixture's fail-closed target and cleanup rules.

## 14. Final review amendment

R46-R53 are complete for the approved runtime-fixture scope. The fixture now
requires 13 structured runtime cases, uses independent temporary PostgreSQL
resources, and records explicit cleanup and evidence status. This does not
change the implementation order: SQLAlchemy Repository implementation,
Durable Ledger behavior and durable account transactions remain separate and
not started/not verified work packages.

## P5-05-05-04-01 implementation amendment

The SQLAlchemy transaction adapter, injected UoW factory, repository lifecycle
guard, PostgreSQL error adapter and mapper foundation are complete for this
package. Offline Stage A and an isolated PostgreSQL 17 Stage B verified the
adapter boundary and five new runtime cases, bringing the required runtime
registry to 18 cases. The next package remains separately gated; business
Repositories, Durable Ledger and durable account transactions are not started.

## 15. P5-05-05-04-01-A final review result

R61–R68 are complete for the approved SQLAlchemy adapter scope. The adapter
and mapper foundation passed the offline regression suite and an isolated
PostgreSQL 17 run with `25/25` required cases. The new runtime cases cover
transaction ownership, final flush, terminal state, connection safety,
simulated commit response loss, 28/28 exact Decimal fields and 4/4 nullable
fields with immediate read-back.

The next package remains separately gated. No business Repository, Durable
Ledger, durable account transaction, UNKNOWN recovery runtime or automatic
business retry was implemented.

## 16. P5-05-05-04-01-B transaction outcome closure result

R69–R72 are complete for the approved adapter foundation. Transaction
ownership loss now fails closed as UNKNOWN, cleanup does not retry a failed
rollback, Repository operation results remain immutable, and the frozen
Decimal/canonical/Repository contract diff was verified as non-semantic.

The isolated PostgreSQL 17 registry verified `27/27` required cases. No
business Repository, Durable Ledger, durable account transaction, UNKNOWN
recovery runtime or automatic business retry was implemented. P5-05-05-04-02
remains separately gated.
