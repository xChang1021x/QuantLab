# P5 Paper Trading Acceptance Criteria

## Status

This is the P5 frozen design baseline. Checked items are approved design
constraints, not evidence that the corresponding implementation exists.
Implementation criteria are intentionally unchecked until their work package
runs.

## Safety and boundary

- [x] Paper mode is distinct from Backtest and Live Trading.
- [x] No real broker, real credentials or real-money path is allowed.
- [x] `LIVE_TRADING_ENABLED` remains false by default.
- [x] `quant_core` remains independent of FastAPI, SQLAlchemy, React and SDKs.
- [x] P4 modules are reused only through explicit compatibility boundaries.
- [x] TD-P5-001 through TD-P5-012, TD-P5-014 through TD-P5-015, and TD-P5-018
  through TD-P5-033 are approved and frozen in `docs/p5_technical_decisions.md`.
- [x] TD-P5-019 approves Unlimited Simulated Liquidity without consuming quote
  size, simulating depth or bypassing quote, account or risk checks.
- [x] TD-P5-030 freezes Single Account Writer plus PostgreSQL row-lock/version
  protection; TD-P5-031 freezes State-only Replay; TD-P5-032 freezes the
  Append-only Durable Ledger plus Verified Projections.
- [x] Quote freshness is 3 seconds, execution delay is 0 ms, slippage is 10
  bps adverse, commission defaults to 0 USD, FIFO uses accepted sequence then
  order ID, reservations occur at acceptance, and regular session execution is
  09:30–16:00 `America/New_York`.
- [ ] TD-P5-013 REST and WebSocket API Contract remains proposed.

## P5-01-03 engineering skeleton

- [x] `quant_core.paper` contains only pure-Python contracts, ports, validation
  helpers, error categories and logging boundaries.
- [x] Paper imports do not load FastAPI, SQLAlchemy, Pydantic Web/API models,
  provider SDKs or broker SDKs.
- [x] Paper imports do not start threads, open databases, access networks,
  install logging handlers or create global account state.
- [x] UTC-aware timestamps and finite Decimal values are enforced at the
  skeleton boundary.
- [x] Structural Protocol tests cover the provider, clock, writer, execution,
  risk, recovery and operational audit ports.
- [x] P4 behavior remains covered by the existing unchanged test suite.

## Market data and clock

- [x] P5-01-03 defines the provider-neutral Market Data Provider port; P5-02
  implements deterministic Fake Provider behavior.
- [x] Quote, Trade and Market Event contracts implemented with event,
  received, available and processing time semantics.
- [x] Duplicate, ordering, gap, quality, crossed-book and stale-quote handling
  tested, including preservation of the first duplicate result.
- [x] Fake Provider supports deterministic subscription and recovery tests.
- [x] Regular-session policy, DST, early close and halt behavior tested.
- [x] Disconnect/reconnect requires a stream-local recovery watermark; sequence
  baselines do not assume the first source sequence is 1.
- [ ] Completed bars and in-progress bars are never confused.
- [ ] Multi-timeframe contexts align by availability without look-ahead.

## Orders and execution

- [x] P5-03-01 implements immutable Paper Order Intent and Paper Order
  contracts with normalized identities, Decimal quantity and UTC validation.
- [x] P5-03-01 defines lifecycle status, append-only status-event and cancel
  command contracts; it does not implement an Order Manager or Account Writer.
- [x] `RECONCILIATION_REQUIRED` is distinct from success and rejection, and
  `PARTIALLY_FILLED` is not a reachable first-version status.
- [x] Pre-acceptance reconciliation can omit acceptance metadata; post-
  acceptance reconciliation preserves both `accepted_at` and
  `accepted_sequence`.
- [x] `RECONCILIATION_REQUIRED` cannot automatically transition back to
  `PENDING` or `FILLED`.
- [x] P5-03-02 provides a pure-Python Paper Order Manager and single-account
  Account Writer submission boundary.
- [x] Risk approval is injected, accepted sequences are account-assigned only
  after approval, and append-only lifecycle history is retained.
- [x] Command, order and client-order identities are idempotent for identical
  content and conflict-detecting for different content.
- [x] Unknown submission outcomes enter explicit reconciliation states; before
  acceptance they have no acceptance metadata, while after acceptance they
  preserve the real acceptance metadata.
- [x] Pending cancellation is idempotent and cannot create a Fill, reservation
  or ledger mutation in this stage.
- [x] Terminal-order duplicate submissions return explicit non-success
  outcomes, preserve acceptance metadata, and do not reactivate or append
  status history.
- [x] Account-writer command/order identity checks occur before injected risk
  evaluation; identical concurrent command submissions evaluate risk once.
- [ ] Durable Paper-specific order lifecycle manager is implemented.
- [x] First-version order scope is frozen to BUY/SELL Market, Full Fill or
  Reject, Pending Cancellation, Commission and Slippage.
- [x] Limit, Partial Fill, Stop, Stop Limit, complex Time in Force and depth
  simulation are deferred; `PARTIALLY_FILLED` is not reachable in v1.
- [x] P5-03-03 policy-level BUY uses valid Ask and SELL uses valid Bid.
- [x] P5-03-03 policy-level Unlimited Simulated Liquidity ignores displayed
  Bid/Ask size without consuming it or preventing repeated Quote ID references.
- [x] P5-03-03 accepts quote age at or below 3 seconds and rejects older,
  future, missing, crossed or non-ACTIVE-source quotes.
- [x] P5-03-03 applies exactly 10 bps adverse Decimal slippage and the default
  commission is 0 USD once per candidate decision.
- [x] P5-03-03 never substitutes Last Trade for missing Bid/Ask.
- [x] P5-03-03 enforces quote freshness, availability and causal ordering at
  the policy boundary.
- [x] P5-03-03 records model identities and candidate costs in an immutable
  decision without creating a Fill.
- [x] P5-03-04 converts only complete eligible decisions into immutable
  PaperFill Candidates without reapplying slippage or commission.
- [x] P5-03-04 validates full-fill quantity, UTC time causality and the
  three-second quote freshness boundary.
- [x] P5-03-04 provides deterministic complete-context Fill IDs and detects
  duplicate/conflicting Fill identities plus duplicate fills per order.
- [x] P5-03-04 permits different orders to reference the same Quote ID.
- [x] P5-03-05-01 documents the execution integration graph, coordinator
  boundary, candidate/fact distinction, atomic transaction target, idempotency
  and unknown-commit recovery without adding business code.
- [x] P5-03-05-02 implements a pure coordinator that connects accepted
  `PENDING` orders, quality-gated quote snapshots, existing execution policy,
  PaperFill contracts and an explicit Account Execution Port without account
  mutation or a false `FILLED` state.
- [x] P5-03-05-02 treats unknown account-port outcomes as
  `RECONCILIATION_REQUIRED`, preserves the original identity and does not
  automatically retry.
- [x] P5-03-05-02 queries quotes as of order acceptance, rejects future
  availability, and rechecks freshness/session eligibility at execution
  without recalculating costs.
- [x] P5-03-05-02 requires an explicit exchange calendar and fails closed for
  missing, pre-market, post-market, holiday, early-close, DST or halted
  execution contexts.
- [x] P5-03-05-02 records the first formal rejection and returns it
  idempotently without rereading quotes or resubmitting the account attempt.
- [x] P5-03-05-02 records in-flight, unknown and cancelled account attempts;
  cancellation propagates and no automatic retry or new Fill ID is created.
- [x] P5-03-05-02 distinguishes Fill Registry presence from account
  submission evidence and requires reconciliation when evidence is absent.
- [x] P5-03-05-02 blocks later FIFO orders behind an earlier unattempted or
  unresolved pending order; blocked requests do not consume an attempt.
- [x] P5-03-05-02 validates QuoteSnapshot source, instrument, payload and
  Quote ID identity and requires USD commission currency for the paper account.
- [x] P5-03-05-02 preserves the original Fill identity when a shared attempt
  store detects a cross-coordinator Fill ID conflict; the conflict request is
  not recorded or submitted again.
- [x] P5-03-05-02 blocks later FIFO orders after account-reported or returned
  result identity conflicts and exposes the original conflict diagnostic.
- [ ] No automatic identity-conflict release exists; a future reconciliation
  operation must be explicitly approved and must revalidate current state.
- [ ] Durable PaperFill submission and atomic order/account/ledger integration
  are implemented.
- [ ] Full Paper execution integration applies these rules atomically with
  risk, reservations, Fill and ledger accounting.
- [ ] Cancel is idempotent and releases remaining reservation (reservation
  release is deferred because P5-03-02 has no reservations).
- [ ] Fill identity is unique, idempotent and conflict-detecting.
- [ ] Partial fills are either explicitly approved and implemented or remain
  clearly unavailable; no accidental partial-fill behavior.

## Account and risk

- [x] P5-03-02 fails closed when no valid risk decision is supplied and does
  not perform account or reservation checks prematurely.

- [ ] One shared USD account serializes cash and position reservations.
- [ ] Active reservations never exceed available cash or position quantity.
- [ ] Strategy attribution prevents unauthorized cross-strategy liquidation.
- [ ] FIFO uses account-assigned `accepted_sequence`, then `order_id`.
- [ ] Cash and position reservations occur at acceptance and release on fill or
  cancellation.
- [ ] Minimum pre-trade risk checks are independent and auditable.
- [ ] Kill switch fails closed and does not force liquidation implicitly.
- [ ] Account, reservation, fill and ledger updates are atomic.

## Persistence and recovery

- [x] P5-03-02 documents that its in-memory writer is not restart durable and
  never auto-resumes or blindly resubmits reconciliation-required commands.

- [ ] PostgreSQL business models are approved before implementation.
- [ ] Schema changes use Alembic only.
- [ ] Append-only orders, fills, ledger, status and risk history are queryable.
- [ ] Transaction failure cannot report false execution success.
- [ ] Restart restores orders, reservations, ledger and checkpoints once.
- [ ] Gap recovery never creates retroactive fills.
- [ ] Inconsistent state remains paused pending reconciliation.
- [ ] Unknown database commit outcomes enter `RECONCILIATION_REQUIRED` and never
  create a new Fill ID to bypass uncertainty.

## API and frontend

- [ ] REST commands use application services, idempotency and audit records.
- [ ] WebSocket provides versioned snapshot/delta synchronization only.
- [ ] Reconnect handles sequence gaps with a fresh snapshot.
- [ ] UI labels PAPER TRADING, data freshness, connection, risk and strategy
  state clearly.
- [ ] UI cannot enable Live Trading or bypass risk/order services.

## Regression and final acceptance

- [ ] P4 Golden Tests pass after every shared-domain change.
- [ ] P4 Runner Tests pass after every shared-domain change.
- [ ] P4 cross-process reproducibility passes after every shared-domain change.
- [ ] Cash competition, stale quote, missing quote, duplicate fill, commit
  failure, restart, strategy conflict, gap recovery and cancel scenarios pass.
- [ ] Long-running Paper Trading acceptance passes without real broker access.
- [ ] Backup/restore and PostgreSQL integration are verified.
- [ ] Human approval confirms no live order path exists.

## P5-03-05-03 shared-account acceptance

The following pure-Python boundary criteria are implemented and covered by
unit tests:

- one positive-balance USD long-only account exposes cash, reserved cash and
  available cash separately;
- BUY reservations include the validated execution price and configured
  maximum commission, compete atomically and release on cancel;
- SELL reservations include account and strategy available quantities and
  prevent cross-strategy selling;
- attribution totals equal account positions and duplicate Fill requests do
  not duplicate financial effects;
- complete audited minimum-risk approvals are required; missing or failed
  risk inputs fail closed;
- Kill Switch blocks new orders, cancels pending orders, releases reservations
  and requires manual state recheck to resume;
- in-memory update failures do not publish partial account state;
- the account execution port remains distinct from durable settlement and does
  not mark an order `FILLED`.

The following remain unverified until P5-05: PostgreSQL concurrency, durable
append-only ledger atomicity, restart recovery and unknown database commit
reconciliation.

## P5-05 persistence design and implementation gate — historical pre-model record

The following checklist records the design and durable-implementation gates
before the P5-05-03 static ORM task. Static ORM evidence is recorded in the
P5-05-03 section below; Alembic, PostgreSQL and transaction evidence remain
open:

- [ ] The empty `0001_baseline` remains unchanged and the business schema is
  added only through ordered Alembic revisions.
- [ ] All 22 reviewed entities have explicit identity, foreign-key,
  uniqueness, check, index and retention policies.
- [ ] PostgreSQL `NUMERIC` precision/scale, final quantization and overflow
  handling are approved before models are created.
- [ ] The append-only ledger is the sole durable financial fact source and each
  v1 Fill has at most one financial ledger effect.
- [ ] Account row locking and version checks prevent over-reservation and
  serialize BUY, SELL, Fill, Cancel and Kill Switch races.
- [ ] Fill, ledger, reservation, account projection and durable `FILLED`
  status commit atomically.
- [ ] Unknown commit reconciliation uses original identities only and
  State-only Replay never re-executes historical effects.
- [ ] PostgreSQL migration, concurrency, restart and reconciliation tests pass
  without deleting the existing Volume or data.

## P5-03/P5-04 implementation gap gate

The following are not marked complete by the pure-Python tests and must be
resolved or explicitly accepted before durable Fill integration:

- [ ] A Fill cannot leave financial effects in memory while the order remains
  cancellable `PENDING`.
- [ ] SELL settlement credits proceeds and deducts commission exactly once.
- [ ] Fill submission rechecks account enabled/halted and Kill Switch state.
- [ ] Unresolved UNKNOWN/IDENTITY_CONFLICT execution attempts block the
  durable Account Writer.
- [ ] MinimumRiskChecker is transactionally bound to the live account/session/
  quote context rather than trusting an external APPROVED object alone.
- [ ] Fill, reservation, projection and order lifecycle mutation are atomic
  across failure and restart boundaries.

## P5-03-05-03 final review fixes

- [x] Acceptance-unknown BUY retains its complete cash reservation and blocks
  other orders from using that cash.
- [x] Acceptance-unknown SELL retains account position and strategy attribution
  reservations and blocks over-selling.
- [x] Acceptance-unknown orders remain `RECONCILIATION_REQUIRED`, cannot be
  executed, and duplicate submission returns the original result without a new
  reservation.
- [x] Approved RiskDecision account, strategy-run and order identities match
  the current order intent.
- [x] MinimumRiskChecker rejects mismatched EvaluationContext identities before
  approval, acceptance or reservation.
## P5-05-02 technical decision freeze preparation — historical pre-approval record

The following checklist records the pre-freeze design gate as it existed
before the owner approval on 2026-12-08. It is retained for audit history and
is superseded by the final-freeze acceptance section below; it must not be
read as the current TD registry.

- [ ] Financial fields have approved PostgreSQL precision/scale, a local
  Decimal context, field-specific quantization, overflow and round-trip rules;
  PostgreSQL implicit rounding is rejected.
- [ ] The account-event ledger and its `OPENING_CASH`, `OPENING_POSITION`,
  `BUY` and `SELL` semantics are approved, including nullable initialization
  Fill/order references and one financial effect per Fill.
- [ ] All 22 entities have final identity scope, composite account FKs,
  row-local checks, account-wide service checks and migration ownership.
- [ ] Command/client-order scope, accepted/ledger sequence uniqueness and
  one-order/one-Fill constraints are approved.
- [ ] Retention of financial/order/risk/recovery facts and Fill-referenced
  quote evidence is approved; no unapproved deletion or archive exists.
- [ ] Lock order, isolation, timeout, SQLSTATE handling and retry budget are
  approved; UNKNOWN Commit is never blindly retried.
- [ ] The Alembic chain preserves `0001_baseline` and has disposable database
  upgrade/downgrade evidence without Volume deletion.
- [ ] Verified projection rebuild includes non-financial lifecycle evidence;
  ledger/projection mismatch pauses the account.
- [ ] Attempt evidence is persisted before financial submission and unresolved
  UNKNOWN or identity conflict blocks all later account financial operations.

## P5-05-02 known blockers

The following remain unchecked and block durable paper-account enablement:

- [ ] Fill settlement atomically transitions the order to `FILLED` and cannot
  be followed by a cancellation that releases or reuses the same reservation.
- [ ] P5 SELL cash proceeds and commission are applied exactly once.
- [ ] Fill-time account enabled/halted/Kill Switch checks are performed inside
  the durable account transaction.
- [ ] Risk quantity, execution price, reservation and Fill Candidate are bound
  to the same accepted Intent and live context.
- [ ] Account-wide reconciliation cannot be bypassed by a new command ID or a
  direct Account Execution Port call.
- [ ] Invalid recovery watermarks and previously invalid quality events cannot
  create a new execution opportunity.

The complete scenarios, repair packages and Decimal examples are recorded in
`docs/p5_persistence_decision_review.md`. This review does not mark P5-03 or
P5-04 as complete financial persistence phases.

## P5-05-02 final decision-review fixes — historical pre-freeze record

The following checklist records the final pre-freeze implementation and fault
injection gates. The design decisions are now approved, but implementation
evidence remains intentionally unchecked until the corresponding P5-05 work
packages are implemented and verified:

- [ ] Partial SELL uses versioned ten-place `ROUND_HALF_EVEN` allocation for
  sold Cost Basis, assigns the residual by subtraction to remaining Cost Basis,
  and zeroes the final full close exactly.
- [ ] Cost Basis conservation holds across repeated partial sales, including
  commission-bearing Realized PnL and duplicate replay without repeated fees.
- [ ] Decimal local context is application-owned; NUMERIC overflow, tiny values
  that would quantize to zero and implicit PostgreSQL rounding fail closed.
- [ ] UNKNOWN blocks new financial operations but permits emergency Kill Switch
  activation; activation is durable and audited without clearing the gate or
  releasing an UNKNOWN Reservation.
- [ ] Transaction A commits Attempt Evidence before Transaction B begins.
- [ ] Transaction B atomically commits Fill, exactly one Ledger Entry, cash,
  positions, attribution, Reservation consumption, `FILLED`, Attempt
  `COMMITTED` and gate transition.
- [ ] A lost Transaction A or B commit response never creates a new identity,
  repeats commission/slippage or resumes execution without reconciliation.
- [ ] Kill Switch release, account resume, ordinary unknown cancellation and
  historical re-execution remain blocked until reconciliation.
- [ ] PostgreSQL candidate parameters are reviewed: READ COMMITTED,
  `lock_timeout=2000ms`, `statement_timeout=10000ms`, and at most two
  additional retries for approved concurrency SQLSTATEs.

Required future fault-injection coverage includes Transaction A failure/
UNKNOWN, every partial-write point in Transaction B, complete commit with lost
response, restart, same-Attempt multi-process handling, new-command bypass,
direct-port bypass, concurrent Kill Switch and database outage. This task adds
the acceptance design only; it does not implement or run these scenarios.

## P5-05-02 Final Freeze acceptance

Approved design criteria completed by the owner approval recorded in
`docs/p5_persistence_final_freeze.md`:

- [x] TD-P5-034 through TD-P5-041 are each present exactly once and are
  `APPROVED`; the complete 41-decision registry is 38 `APPROVED`, 1
  `PROPOSED` (TD-P5-013) and 2 `DEFERRED` (TD-P5-016/017).
- [x] Decimal precision, `ROUND_HALF_EVEN` cost-basis allocation, overflow
  rejection, no implicit PostgreSQL rounding and exact full-close behavior are
  frozen.
- [x] The single-event Long-only Cash Account ledger, identity scope,
  retention policy, PostgreSQL lock/retry parameters, projection rebuild rules
  and migration dependency order are frozen.
- [x] Attempt Evidence, the Transaction A/B boundary, UNKNOWN handling and
  the Kill Switch emergency exception are frozen without authorizing runtime
  implementation.
- [x] No SQLAlchemy business models, Alembic revisions, database writes or
  runtime trading changes were made by this freeze task.

The following implementation and verification gates remain open:

- [ ] P5-05-03 SQLAlchemy domain models were not yet implemented at the time
  of this freeze record; current static ORM evidence is recorded below.
- [ ] PostgreSQL integration and migration tests provide evidence; current
  PostgreSQL integration status remains `NOT_VERIFIED`.
- [ ] P5-03/P5-04 financial and reconciliation blockers listed above are
  resolved before durable paper-account enablement.

## P5-05-03 SQLAlchemy Domain Models static scope

- [x] All 22 MUST entities are registered on the existing single Declarative
  Base; `market_data_subscriptions` remains absent as DEFERRED.
- [x] SQLAlchemy 2 typed mappings use the approved TEXT, BIGINT, TIMESTAMPTZ,
  NUMERIC(38,10), NUMERIC(12,6) and JSONB types without Float financial fields.
- [x] Attempt Event identity distinguishes execution attempt, event identity
  and per-attempt event sequence; multiple events per attempt are supported.
- [x] Account gate ownership, Account Version, accepted/ledger sequence,
  reservation, Cost Basis and runtime checkpoint fields are represented.
- [x] Composite account foreign keys and row-level identity, status, quantity,
  reservation and causal-time constraints are present in metadata.
- [x] Static PostgreSQL DDL compilation and metadata tests pass without
  `create_all()`, DDL, DML or PostgreSQL connections.
- [ ] Alembic migrations, real PostgreSQL constraint behavior, repositories,
  durable transactions and restart reconciliation remain unverified.

## P5-05-03 Final Review Fixes R5–R12

- [x] The 22-table migration ownership matrix is complete; actual FK parents
  precede children and no current FK is deferred.
- [x] Attempt events preserve stable Attempt identity, full candidate payload,
  policy/model identities and phase-specific financial commit evidence.
- [x] Runtime checkpoints map TD-P5-033 source/database event identities,
  instrument, session, strategy version, context hash and ordered watermarks.
- [x] Account-owned entities have direct account FKs; nullable global events
  fail closed; composite account identity guards are present.
- [x] Account, reservation, projection and strict ledger type constraints,
  including Opening Cash uniqueness, are represented in metadata.
- [x] RiskDecision input evidence is bound to command, requested order,
  account, session, quote, input snapshot and policy/time identity.
- [x] Market-only order and Fill causality constraints exclude unapproved TIF
  semantics and enforce quote availability/acceptance/execution ordering.
- [x] The original model tests remain and R5–R12 static tests cover the new
  evidence, constraints and partial-index compilation.
- [ ] Alembic execution, PostgreSQL enforcement, Repository transactions,
  append-only permissions and durable UNKNOWN recovery remain NOT_VERIFIED.

## P5-05-04-01 Alembic Migration and Offline Validation

- [x] The unchanged `0001_baseline` is followed by one linear head through
  explicit revisions `0002`–`0010`.
- [x] All 22 MUST tables and the reviewed operational indexes are owned once;
  `market_data_subscriptions` remains absent.
- [x] Offline upgrade and downgrade SQL generate successfully without a
  PostgreSQL connection, database write, role change or destructive DDL.
- [x] Static migration tests verify table/column coverage, types, FK ordering,
  identity/unique/check constraints, Opening Cash partial uniqueness and
  reverse downgrade order.
- [ ] PostgreSQL execution, actual schema introspection, append-only grants,
  Repository validation and transaction behavior remain NOT_VERIFIED.

## P5-05-04-02 PostgreSQL Migration Integration

- [x] An opt-in Harness requires a process-local test URL, the approved scope,
  a loopback host, a dedicated database prefix and a running Docker container
  with the matching ownership label.
- [x] Online Alembic commands accept an explicitly injected verified
  SQLAlchemy Connection; the Harness does not fall back to the project `.env`.
- [x] Integration tests cover revision-by-revision upgrade, schema inventory,
  key constraints, partial-index evidence, numeric/rollback scenarios and
  controlled cleanup when PostgreSQL is available.
- [ ] PostgreSQL 17 was not available in this environment. Actual migration,
  ORM parity, SQLSTATE, NUMERIC special-value, downgrade and re-upgrade
  evidence are `NOT_VERIFIED`.
- [ ] PostgreSQL repository, durable ledger/account transactions, append-only
  database enforcement and UNKNOWN recovery remain outside this package.

## P5-05-04-02-A Harness Review Fixes

- [x] Database target identity checks compare URL, expected database/user,
  PostgreSQL 17 topology, Docker container ID, random resource ID, labels,
  running state and loopback port mapping.
- [x] URL redirection parameters are rejected and no default business database
  fallback exists.
- [x] Upgrade and downgrade dispatch are separate; cleanup uses explicit
  downgrade and fails closed on identity or version ambiguity.
- [x] Alembic receives a caller-owned `engine.begin()` Connection with clear
  commit/rollback ownership and fresh post-command verification connections.
- [x] Lifecycle fixtures independently prepare baseline, head, constraints and
  direct-upgrade databases without collection-order dependence.
- [x] Offline unit tests cover Harness security, dispatch, transaction entry,
  failed identity and secret-safe failure paths.
- [x] The automation script is implemented but not executed in this package.
- [ ] Actual PostgreSQL 17 migration, schema, constraint, NUMERIC, rollback,
  downgrade and re-upgrade evidence remains `NOT_VERIFIED`.

## P5-05-04-02-A final Harness review

- [x] Every upgrade, downgrade and baseline reset revalidates the full owned
  Docker identity and PostgreSQL URL target before Alembic.
- [x] Head-prepared Schema fixtures fail closed on an unexpected revision;
  only missing opt-in PostgreSQL configuration is skipped.
- [x] ORM/PostgreSQL parity normalization covers defaults, types, precision,
  nullability, PK/FK actions, unique/check expressions, and explicit index
  keys/order/direction/uniqueness/predicates.
- [x] Cleanup verifies ownership, remove exit status and post-removal absence;
  it never removes Volumes or uses Docker Prune.
- [ ] Actual PostgreSQL 17 verification remains `NOT_VERIFIED`.

## P5-05-04-02-B actual integration gate

- [ ] Docker Engine is available and the isolated PostgreSQL 17 resource can
  be created.
- [ ] Online migrations, downgrade/re-upgrade, direct upgrade, Schema parity,
  SQLSTATE, NUMERIC and transaction evidence are collected.
- [ ] Verified temporary-resource cleanup completes successfully.
- [ ] The earlier offline-only attempt was `NOT_VERIFIED`; no Skip was counted
  as Passed. The retry reached PostgreSQL and is recorded as `FAILED` below.
- [ ] Current actual attempt is `FAILED` at `0005 → 0006` because the
  historical `alembic_version.version_num VARCHAR(32)` cannot store the
  approved revision identifier; no downstream evidence is claimed.
- [ ] Retry remains `FAILED`: Schema parity, NUMERIC NaN behavior and two
  unique-index diagnostic-name assertions require review; no test was changed
  to turn these failures into skips or passes.

## P5-05-04-02-D failure analysis

- [x] All 65 Schema Parity paths are listed and classified; primary count is
  65 normalization defects and 0 confirmed actual Schema Drift paths.
- [x] Financial Numeric inventory covers 28 `NUMERIC(38,10)` fields; no mapped
  `NUMERIC(12,6)` field exists.
- [x] Proposed `0011_numeric_finite_checks` contains 28 checks and preserves
  Repository Decimal validation; no migration was created.
- [x] R25/R26 fixture collisions were isolated and corrected diagnostically;
  intended unique rules returned SQLSTATE `23505` and expected names.
- [ ] Human approval of the 0011 corrective migration and fixture/normalizer
  implementation remains pending.

## P5-05-04-02-C Revision ID length correction

- [x] The 0006 revision ID is shortened to `0006_p5_commands`, within
  PostgreSQL Alembic's existing `version_num VARCHAR(32)` limit.
- [x] The 0007 parent reference and online migration lifecycle revision chain
  use the shortened ID.
- [x] The 0006 and 0007 migration operation bodies remain unchanged; 0001,
  business schema ownership, ORM models, P4 and runtime trading paths remain
  unchanged.
- [x] An offline regression test asserts every revision ID is at most 32
  characters and verifies the 0007 parent reference.
- [ ] Offline and full test/static validation is executed on this updated
  branch.
- [ ] PostgreSQL 17 upgrade through 0010, downgrade/re-upgrade, direct upgrade,
  schema parity, constraints, NUMERIC and verified cleanup are rerun. The
  previous B failure is historical and is not counted as a pass.

## P5-05-04-02-E Corrective Migration

- [x] Historical migrations `0001`–`0010` remain unchanged and the single head
  is `0011_numeric_finite_checks`.
- [x] The fixed financial NUMERIC inventory contains exactly 28 fields and
  ORM metadata contains the same named finite-value checks.
- [x] Four nullable fields preserve NULL while rejecting `NaN` and infinity;
  non-null fields reject all three non-finite numeric sentinels.
- [x] Schema normalization compares semantic types, defaults, CHECK
  expressions, generated PK names, and all explicit index properties.
- [x] Opening Cash and Runtime Checkpoint negative fixtures isolate their
  intended constraints.
- [ ] Corrected PostgreSQL 17 upgrade, finite-value enforcement and live schema
  parity remain `NOT_VERIFIED`; P5-05-04 is not closed.

## P5-05-04-02-E Final Review Gate

- [x] R27 structured temporal type normalization and symmetric tests.
- [x] R28 bounded SQL canonicalization with positive and negative golden cases.
- [x] R29 primary-key identity and complete catalog-state comparison.
- [x] R30 exactly 28 financial NUMERIC matrix cases and four independent
  nullable-field cases.
- [x] R31 atomic invalid-data migration test is implemented fail-closed.
- [x] Migration files `0001`–`0011` remain hash-identical.
- [ ] Corrected PostgreSQL 17 integration remains `NOT_VERIFIED`; P5-05-04 is
  not closed.

## P5-05-04-02-F Final Review Gate

- [x] Direct-upgrade Fixture is function-scoped and independently prepared at
  empty `0001_baseline`.
- [x] R31 explicitly revalidates identity, revision, and no business tables
  before its upgrade path.
- [x] R31 Schema Snapshot covers all required catalog objects and semantics,
  is deterministic, and excludes business data.
- [x] Failure results are checked through a fresh Connection, including
  revision, SQLSTATE, constraint identity, unchanged schema, and retained
  invalid data.
- [x] Offline unit tests cover preparation, ordering, and catalog drift.
- [ ] PostgreSQL Retry 3 remains `NOT_VERIFIED`; P5-05-04 is not closed.

## P5-05-04-02-B Retry 3 Actual Gate

- [x] PostgreSQL 17 migration/schema Harness completed with `54 passed, 443
  deselected, 2 warnings`.
- [x] Targeted Schema Parity completed independently.
- [x] R31 lifecycle isolation, fresh-connection atomicity evidence and
  complete catalog snapshot passed.
- [x] Temporary container cleanup and migration integrity checks passed.
- [x] Historical migration files `0001`–`0011` remain unchanged.

Retry 3 is `COMPLETED_FOR_ACTUAL_POSTGRESQL_SCOPE`; P5-05-04 is closed only
for this approved migration-verification scope. P5-05-05 remains `NOT_STARTED`
and Live Trading remains `DISABLED`.

## P5-05-05-01 Repository Design Gate

- [x] Existing Domain, ORM, Migration, Paper runtime and test Harness review
  is documented.
- [x] All 22 ORM tables have one primary Repository owner and mutability policy.
- [x] Domain-to-ORM mapping, Repository contracts and Unit of Work ownership
  are documented.
- [x] Transaction A/Transaction B separation and UNKNOWN semantics are
  documented.
- [x] All 28 financial NUMERIC fields have a Decimal persistence policy.
- [x] Canonical serialization, identity/idempotency and append-only gaps are
  documented.
- [x] Future unit/PostgreSQL acceptance scenarios are designed.
- [ ] Repository code is implemented.
- [ ] Repository tests are executed.
- [ ] Durable Ledger Runtime is implemented.
- [ ] Durable Account Transaction Integration is verified.

Current state: `P5-05-05-01 COMPLETED_FOR_DESIGN_SCOPE`; Repository Design
`READY_FOR_HUMAN_REVIEW`; P5-05-05-02 `NOT_STARTED`; Repository Implementation
`NOT_IMPLEMENTED`; Live Trading `DISABLED`.

## P5-05-05-01-A Repository Human Approval & Design Freeze

The owner-approved design freeze is complete for documentation scope. The nine
R-REPO approvals retain their individual limits; this is not Repository
implementation, PostgreSQL integration, Durable Ledger Runtime, Atomic
Account Transactions, UNKNOWN Recovery or Live Trading acceptance.

Current status is: Repository Architecture FROZEN_FOR_APPROVED_SCOPE;
Repository Contracts FROZEN_FOR_APPROVED_SCOPE; P5-05-05-02
READY_FOR_HUMAN_IMPLEMENTATION_APPROVAL and NOT_STARTED; Repository
Implementation NOT_IMPLEMENTED; Durable Ledger Runtime NOT_IMPLEMENTED;
Durable Account Transaction Integration NOT_VERIFIED; PostgreSQL Migration
Integration VERIFIED_FOR_RETRY_3_SCOPE; Live Trading DISABLED.
