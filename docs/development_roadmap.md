# QuantLab Development Roadmap

## P5-05-05-04-02 reference repositories

PARTIALLY_IMPLEMENTED / PARTIALLY_VERIFIED / PENDING_HUMAN_DECISION

Pause for owner review of three identity decisions and runtime evidence. No strategy-run or market-event work started.
See [reference design](p5_reference_repositories_design.md) and
[verification evidence](p5_reference_repositories_verification_report.md).
Earlier status entries below retain their historical scope.

## Product scope

QuantLab is a local quantitative trading platform for US stocks and ETFs. The
delivery path is Research → Backtest → Paper Trading → Live Trading. Live
trading remains disabled by default and requires explicit human approval.

## Phase plan

| Phase | Focus | Status |
| --- | --- | --- |
| P1 | Engineering and database infrastructure | Complete |
| P2 | Market data providers, normalization, and validation | Complete |
| P3 | Research datasets, indicators, and strategy interfaces | Complete |
| P4 | Reproducible backtesting with costs and slippage | Complete |
| P5 | Paper trading and broker simulation | In progress |
| P6 | Independent risk controls and reconciliation | Planned |
| P7 | Live-trading readiness review, without enabling live orders | Planned |
| P8 | Frontend integration, operations, backup, and MVP acceptance | Planned |

## P1 work packages

| ID | Work package | Status |
| --- | --- | --- |
| P1-01 | Monorepo, Python tooling, and project rules | Complete |
| P1-02 | FastAPI application foundation and health endpoint | Complete |
| P1-03-01 | PostgreSQL 17 Docker infrastructure | Complete |
| P1-03-02 | SQLAlchemy database connection layer | Complete |
| P1-03-03 | Alembic baseline and migration workflow | Complete |
| P1-03-04 | Database integration test harness | Complete |

## P2 work packages

| ID | Work package | Status |
| --- | --- | --- |
| P2-01 | Provider-neutral market data contracts and metadata | Complete |
| P2-02 | Historical data provider adapter and ingestion boundary | Complete |
| P2-03 | Market data validation, quality reports, and provenance persistence | Complete |
| P2-04 | Multi-timeframe alignment and availability-time utilities | Complete |

## P3 work packages

| ID | Work package | Status |
| --- | --- | --- |
| P3-01 | Research dataset and strategy interface foundation | Complete |
| P3-02 | Indicator calculation contracts and look-ahead tests | Complete |
| P3-03 | Strategy versioning and parameter records | Complete |

## P4 work packages

| ID | Work package | Status |
| --- | --- | --- |
| P4-01 | Backtest simulation contracts and configuration | Complete |
| P4-02 | Event-driven backtest clock and event loop | Complete |
| P4-03 | Order fills, commissions, and slippage | Complete |
| P4-04 | Account, positions, and portfolio ledger | Complete |
| P4-05 | Backtest results and performance metrics | Complete |
| P4-06 | End-to-end validation and reproducibility | Complete |

## Dependency order

P1-03-02 must provide the engine, declarative base, session factory, and
request-scoped session dependency before Alembic or business models are added.
P1-03-03 must be completed before any database schema changes. Market data and
trading modules must not bypass the database/session boundary.

P4-01 freezes and expresses the approved event-clock, cost, intrabar
uncertainty, and result-identity contracts. The approved decisions are recorded
in `docs/backtesting_contracts.md` as TD-017 through TD-020. P4-01 does not
build the complete backtest engine. P4-02 through P4-05 implement the
framework-independent simulation and result contracts in dependency order.
P4-06-01 completed the planning gate. P4-06 implementation now proceeds in
small independently verifiable contracts, with the final engine and
reproducibility evidence still pending.

P4-06-01 completed the read-only integration audit and recorded the proposed
implementation sequence, gaps, risks, and Golden Test in
`docs/p4_end_to_end_validation_plan.md`. The execution-opportunity and sizing
policies were approved for P4-06-02 and are now represented by contracts;
P4-06-03 must still enforce them without introducing a weekday-only calendar.

P4-06-02 defines fixed-quantity signal mapping, long-only target resolution,
compatible order lifecycle fields, independent opening events, and the
America/New_York exchange-calendar Protocol. P4-06-03 adds the pending-order
queue and opening-event execution bridge. P4-06-04 adds snapshot-based
valuation and event/session-close equity recording. P4-06-05 now connects
those components through a pure-Python runner. P4-06-06 added independent
Golden Test evidence; P4-06-07 adds cross-process identity and result-integrity
verification without changing trading behavior. P4-06-08 completed the final
acceptance matrix and formally closed P4 for the approved pure-Python scope.

## P4-06 subtask status

| ID | Work package | Status |
| --- | --- | --- |
| P4-06-01 | End-to-end integration audit and gap plan | Complete |
| P4-06-02 | Signal, order, opening-event, and calendar contracts | Complete |
| P4-06-03 | Pending-order execution bridge | Complete |
| P4-06-04 | Ledger valuation and equity-curve recording | Complete |
| P4-06-05 | Pure-Python end-to-end runner | Complete |
| P4-06-06 | Golden and end-to-end integration tests | Complete |
| P4-06-07 | Reproducibility and digest evidence | Complete |
| P4-06-08 | Final acceptance and phase closure | Complete |

## P5 work packages

| ID | Work package | Status |
| --- | --- | --- |
| P5-01-01 | Paper trading architecture review and technical design | Complete |
| P5-01-02 | Technical decision review and approval gate | Complete |
| P5-01-03 | Module infrastructure and engineering skeleton | Complete |
| P5-02 | Real-time market-data infrastructure | Complete |
| P5-03-01 | Paper order domain contracts | Complete |
| P5-03-02 | Order Manager and account-writer submission boundary | Complete |
| P5-03-03 | Quote validation and paper execution policy | Complete |
| P5-03-04 | Paper Fill contracts and idempotency | Complete |
| P5-03-05-01 | Execution integration design and transaction-boundary review | Complete |
| P5-03-05-02 | Pure-Python execution coordinator boundary | Complete |
| P5-03-05-03 | Shared-account execution boundary | Complete for pure-Python account/risk boundary; P5-05 durable commit remains |
| P5-03 | Quote-driven Paper Trading Engine | Pure-Python execution boundary complete; durable settlement remains P5-05 |
| P5-04 | Shared paper account and risk controls | Pure-Python boundary complete; durable persistence is P5-05 |
| P5-05-01 | PostgreSQL persistence design review | Complete as documentation; implementation blockers remain |
| P5-05-02 | Technical decision approval and schema/precision freeze | Complete; TD-P5-034 through TD-P5-041 APPROVED; implementation not started |
| P5-05-03 | SQLAlchemy domain models and mappings | Static ORM plus R5–R12 review fixes complete; Alembic and PostgreSQL verification remain |
| P5-05-04 | Ordered Alembic migrations | Closed for approved migration-verification scope after P5-05-04-02-B Retry 3 PostgreSQL 17 verification; durable persistence remains separate |
| P5-05-04-02-D | PostgreSQL failure evidence classification and corrective migration design | Complete for analysis/design; 0011 implementation awaiting human approval |
| P5-05-05 | Persistence repositories and identity queries | In progress — P5-05-05-01 design complete, pending human review; implementation not started |
| P5-05-06 | Durable ledger and normalized projections | Pending P5-05-05 |
| P5-05-07 | Atomic account transactions | Pending P5-05-06 |
| P5-05-08 | UNKNOWN reconciliation and State-only recovery | Pending P5-05-07 |
| P5-05-09 | PostgreSQL integration and concurrency tests | Pending P5-05-08 |
| P5-05-10 | Final persistence acceptance | Pending P5-05-09 |

P5-05-04-02-E corrective migration and fixture fixes are complete for offline
scope. The Alembic head is `0011_numeric_finite_checks`; PostgreSQL 17
enforcement and corrected schema parity remain `NOT_VERIFIED`. P5-05-04 is not
closed and P5-05-05 must not start until the separately authorized integration
gate is completed.
| P5-06 | Continuous strategy runtime and recovery | Planned |
| P5-07 | API, WebSocket and paper workbench | Planned |
| P5-08 | End-to-end Paper Trading acceptance | Planned |

## MVP sequence after P1

1. Establish provider-neutral market data contracts.
2. Add historical data ingestion, provenance, availability timestamps, and
   validation.
3. Define reusable strategy interfaces shared by backtest and paper trading.
4. Build a reproducible backtest engine with commissions, slippage, and
   anti-lookahead tests. **Complete for the approved pure-Python P4 scope.**
5. Add paper trading, risk checks, order identity, and reconciliation.
6. Integrate the frontend and operational workflows.
7. Complete backup/restore and acceptance tests before any live-trading review.

P5-01-01 completed the read-only architecture review and design baseline in
`docs/p5_architecture.md`, `docs/p5_market_data_design.md`,
`docs/p5_execution_design.md`, `docs/p5_accounting_and_risk.md`,
`docs/p5_database_design.md`, `docs/p5_recovery_design.md`,
`docs/p5_api_frontend_design.md`, `docs/p5_development_plan.md`,
`docs/p5_technical_decisions.md`, and `docs/p5_acceptance_criteria.md`.
P5-01-02 final freeze completed the full v1 transaction, execution, account,
recovery, reservation, session, Kill Switch and checkpoint rule set. P5-01-03
completed the pure-Python contracts, Protocol ports, validation, error and
logging skeleton documented in `docs/p5_engineering_skeleton.md`. P5-02
completed the deterministic market-event, Fake Provider, quality, gap and
session infrastructure. P5-03-01 completed immutable Paper Order, status-event
and cancellation-command contracts without execution behavior. P5-03-02
completed the pure-Python Order Manager and Account Writer submission boundary
with risk injection, accepted-sequence ordering, idempotency, append-only
status history, cancellation and explicit commit uncertainty. At that
historical checkpoint it did not implement quote-driven execution, fills,
reservations, accounting or persistence. The later P5-03 packages completed
the pure-Python execution boundary; TD-P5-013 API contract review is still
required before API implementation, while TD-P5-016/017 remain deferred.
P5-03-03 completed the pure-Python quote qualification and candidate pricing
policy; it does not submit orders, create fills or mutate account state.
P5-03-04 completed the immutable PaperFill Candidate/PaperFill contract and
process-local identity registry; it does not mark orders filled or update an
account. P5-03-05-01 completed the read-only execution integration and
transaction-boundary design. P5-03-05-02 completed the pure coordinator and
Account Execution Port boundary without account mutation. P5-03-05-03 completed
the process-local shared account boundary for cash/position reservations,
strategy attribution, minimum risk and Kill Switch behavior. It does not absorb
P5-05 durable transactions. P5-05 is the next implementation gate for
PostgreSQL persistence and atomic durable settlement.

P5-05-01 completed the PostgreSQL persistence design review. P5-05-02 Final
Freeze approved TD-P5-034 through TD-P5-041 and froze precision, ledger,
identity, retention, locking, migration, projection and Attempt transaction
semantics. No database table, SQLAlchemy model or migration has been created.
P5-05-03 completed the static SQLAlchemy domain-model scope: 22 MUST tables
are registered on the single Declarative Base without DDL or database writes.
P5-05-04 Alembic revisions and the offline validation package are complete.
The P5-05-04-02 online PostgreSQL Harness is implemented but actual
verification is `NOT_VERIFIED` until an owned PostgreSQL 17 Docker test
resource is available. The durable account path remains disabled and the
recorded P5-03/P5-04 blockers remain open.

P5-05-04-02-C implements the approved Revision ID-only correction:
`0006_p5_commands` replaces the overlength identifier, the 0007 parent and
online revision-chain test are synchronized, and a VARCHAR(32) regression
guard is added. The 0006/0007 business migration operations and 0001 baseline
are unchanged. Offline/full validation and the PostgreSQL 17 rerun remain
pending; P5-05-04 is not closed.

## P5-05-04-02-E Final Review Fixes

R27–R31 are complete for offline scope: safe schema normalization, complete
catalog parity, the 28-field finite-NUMERIC matrix, nullable regressions, and
atomic 0011 migration-boundary tests. PostgreSQL 17 verification remains
`NOT_VERIFIED`; P5-05-04 remains open. The next authorized action is a human-
approved PostgreSQL verification retry, not P5-05-05 implementation.

## P5-05-04-02-F Final Review Fixes

R31 Fixture lifecycle isolation and complete atomicity Schema Snapshot checks
are complete for offline scope. PostgreSQL Retry 3 remains `NOT_VERIFIED` and
requires human authorization. P5-05-04 remains open; do not begin P5-05-05.

## P5-05-04-02-B Retry 3

The authorized PostgreSQL 17 Retry 3 completed successfully for the approved
integration Harness scope: `54 passed, 443 deselected, 2 warnings`. Migration
lifecycle, schema parity, constraints, NUMERIC finite checks, R31 atomicity,
fresh-connection evidence and cleanup passed. P5-05-04 is closed for this
verification scope. P5-05-05 remains `NOT_STARTED` and requires a separate
human-approved persistence implementation task.

## P5-05-05-01 Repository Architecture & Existing Code Review

Completed for design scope. The review covers the actual 22-table ORM metadata,
pure-Python Paper components, Repository ownership, Domain mapping, Unit of
Work/Transaction A-B boundaries, 28-field Decimal policy, canonical
serialization, identity/idempotency, append-only enforcement, schema gaps and
future acceptance tests.

Current status: `P5-05-05 IN_PROGRESS — DESIGN ONLY`; `P5-05-05-01
COMPLETED_FOR_DESIGN_SCOPE`; Repository Design `READY_FOR_HUMAN_REVIEW`;
P5-05-05-02 `NOT_STARTED`; Repository Implementation `NOT_IMPLEMENTED`;
Durable Ledger Runtime `NOT_IMPLEMENTED`; Durable Account Transaction
Integration `NOT_VERIFIED`; PostgreSQL Migration Integration
`VERIFIED_FOR_RETRY_3_SCOPE`; Alembic Head `0011_numeric_finite_checks`; Live
Trading `DISABLED`.

Do not begin Repository implementation until the Architecture, Contracts and
Human Approval Registry are reviewed.

## P5-05-05-01-A design-freeze position

The owner-approved Repository design freeze is recorded in
docs/p5_repository_design_freeze.md. R-REPO-001 through R-REPO-009 are scoped
approvals, not blanket runtime authorization. The next planned package is
P5-05-05-02 (offline contracts/UoW lifecycle and fake tests), pending a
separate human implementation approval. Command evidence, physical
append-only protection, Durable Commit Handoff and PostgreSQL runtime fixture
remain gates. No Repository code, ORM change, migration, SQL, Docker operation
or database write is part of the freeze.

## P5-05-05-02 completion position

P5-05-05-02 completed its approved offline scope: Persistence Contracts,
immutable DTOs, typed Error Taxonomy and UoW lifecycle with Fake Backend tests.
SQLAlchemy Repository, Decimal/Canonical serialization, PostgreSQL runtime
fixture, Durable Ledger, Atomic Account Transactions and UNKNOWN Recovery are
not implemented. The next planned package is P5-05-05-03, subject to the
normal implementation gate; no automatic transition is performed.

## P5-05-05-02-A final review position

R32–R38 final review fixes are complete for offline scope. Contracts and UoW
lifecycle remain implemented for the approved boundary; SQLAlchemy Repository,
Decimal/Canonical serialization, PostgreSQL integration, Durable Ledger,
Durable Account Transactions and UNKNOWN Recovery remain later work. P5-05-05-03
has not started.

## P5-05-05-03-01 Decimal and canonicalization design review

The design-only review is complete for its authorized scope. The detailed
baseline is `docs/p5_decimal_canonicalization_design.md`; it preserves the
existing P4/P5 Digest contracts and records the proposed versioned persistence
Decimal and serializer policies.

- `P5-05-05-03-01`: COMPLETED_FOR_DESIGN_REVIEW_SCOPE
- Decimal Validation Implementation: NOT_STARTED
- Canonical Persistence Serializer: NOT_IMPLEMENTED
- P4/P5 Digest Compatibility: PRESERVED / NOT_VERIFIED
- `P5-05-05-03-02`: NOT_STARTED
- Durable Repository: NOT_IMPLEMENTED
- Live Trading: DISABLED

No Python, ORM, migration, SQL, Docker, database or `.env` change was made.
The exact typed envelope, datetime precision and original lexical evidence
retention remain open questions for the next separately authorized package.

## P5-05-05-03-02 Decimal validator and persistence serialization

The approved offline implementation is complete. It adds strict Decimal
validation, the 28-field Registry, read-back validation, the versioned typed
canonical serializer, a domain-separated SHA-256 digest adapter and a
Windows-compatible cross-process verification script.

- `P5-05-05-03-02`: COMPLETED_FOR_OFFLINE_IMPLEMENTATION_SCOPE
- Decimal Validation: IMPLEMENTED_AND_UNIT_VERIFIED
- Financial Field Policy Coverage: 28/28
- Canonical Persistence Serializer: IMPLEMENTED_AND_UNIT_VERIFIED
- Persistence Identity Digest: IMPLEMENTED
- Persistence Cross-process Reproducibility: VERIFIED
- P4/P5 Digest Compatibility: VERIFIED_FOR_EXISTING_REGRESSION_SCOPE
- PostgreSQL Decimal Round-trip: NOT_VERIFIED
- SQLAlchemy Repository: NOT_STARTED
- Live Trading: DISABLED

No ORM, Migration, PostgreSQL, Docker, `.env`, P4 business or existing P5
identity path was modified.

## P5-05-05-03-02-A final review position

R39–R45 final review fixes are complete for offline scope. The next roadmap
step remains separately gated Repository/runtime work; no automatic transition
is made from this review.

- `P5-05-05-03-02-A`: `COMPLETED_FOR_OFFLINE_REVIEW_SCOPE`
- Decimal Validation: `VERIFIED_FOR_APPROVED_OFFLINE_SCOPE`
- Canonical Persistence Serializer: `VERIFIED_FOR_APPROVED_OFFLINE_SCOPE`
- Persistence Identity Digest: `VERIFIED_FOR_APPROVED_OFFLINE_SCOPE`
- Persistence Cross-process Reproducibility: `VERIFIED`
- P4/P5 Digest Compatibility: `VERIFIED_FOR_EXISTING_REGRESSION_SCOPE`
- PostgreSQL Decimal Round-trip: `NOT_VERIFIED`
- SQLAlchemy Repository: `NOT_STARTED`
- Durable Ledger: `NOT_IMPLEMENTED`
- Durable Account Transaction: `NOT_VERIFIED`
- Live Trading: `DISABLED`

## P5-05-05-04-00 PostgreSQL Repository runtime fixture

The runtime fixture gate is complete for its approved scope. The explicit
Windows runner creates a separate PostgreSQL 17 tmpfs container, verifies
Docker and database identity, initializes the existing migration chain through
`0011_numeric_finite_checks`, runs real transaction/Decimal/timestamp/JSONB and
cross-process checks, and performs identity-verified cleanup. Default pytest
remains Docker-free and skips these tests as `NOT_VERIFIED` when no dedicated
runtime environment is supplied.

- `P5-05-05-04-00`: `COMPLETED_FOR_APPROVED_RUNTIME_FIXTURE_SCOPE`
- Runtime PostgreSQL verification: `VERIFIED_FOR_APPROVED_RUNTIME_FIXTURE_SCOPE`
- SQLAlchemy Repository: `NOT_STARTED`
- Durable Ledger: `NOT_IMPLEMENTED`
- Durable Account Transaction: `NOT_VERIFIED`
- UNKNOWN Recovery Runtime: `NOT_IMPLEMENTED`
- Live Trading: `DISABLED`

The next repository implementation package remains separately gated and must
not weaken the fixture's identity, isolation or cleanup rules.

### R46-R53 final review amendment

The PostgreSQL runtime fixture final review is complete for the approved scope:
13 required runtime tests passed against a temporary PostgreSQL 17 resource,
Alembic initialization and identity-verified cleanup passed, and Stage C
regression passed. Default pytest still reports unavailable PostgreSQL cases as
`SKIPPED / NOT_VERIFIED`. SQLAlchemy Repository implementation remains
`NOT_STARTED`; Durable Ledger and durable account transactions remain outside
this package; Live Trading remains `DISABLED`.

### P5-05-05-04-01 — SQLAlchemy UoW adapter and mapper foundation

Status: `COMPLETED_FOR_APPROVED_ADAPTER_SCOPE`.

The injected transaction adapter, UoW factory, repository lifecycle guard,
structured PostgreSQL error adapter and exact Decimal bind foundation are
complete. Stage A passed the full offline suite; Stage B passed all 18 required
tests against an isolated PostgreSQL 17 temporary resource with verified
cleanup. Business Repositories, Durable Ledger and durable account
transactions remain separate work packages. P5-05-05-04-02 is not started.

### P5-05-05-04-01-A — SQLAlchemy adapter final review

Status: `COMPLETED_FOR_APPROVED_ADAPTER_REVIEW_SCOPE`.

R61–R68 harden the actual SQLAlchemy transaction ownership boundary, final
flush and commit evidence, Repository result materialization, UoW cleanup,
deep immutable DTOs, PostgreSQL diagnostic safety and exact Decimal binding.
The isolated PostgreSQL 17 registry is `25/25` required cases, including
28/28 financial fields and 4/4 nullable fields with immediate read-back.

Production business Repositories, Durable Ledger, durable account transactions,
durable UNKNOWN recovery and real network commit-loss recovery remain outside
this package. P5-05-05-04-02 remains `NOT_STARTED`; Live Trading remains
`DISABLED`.

### P5-05-05-04-01-B — Transaction outcome boundary closure

Status: `COMPLETED_FOR_TRANSACTION_OUTCOME_CLOSURE_SCOPE`.

R69–R72 complete the approved adapter-foundation boundary. Transaction
ownership loss is UNKNOWN/fail-closed, local rollback cannot manufacture
definite rollback evidence, cleanup is one-shot, Repository results are
immutable, and frozen Decimal/canonical/Repository contracts are preserved.
The isolated runtime registry is `27/27` with verified cleanup.

P5-05-05-04-02 and business Repository implementation remain `NOT_STARTED`;
Durable Ledger and durable account transactions remain outside this package;
Live Trading remains `DISABLED`.
