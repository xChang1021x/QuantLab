# P5-05-05-04-01-A — SQLAlchemy Adapter Final Review

Status: `COMPLETED_FOR_APPROVED_ADAPTER_REVIEW_SCOPE`

This review records the R61–R68 safety fixes made on top of
`b951bff`. It is limited to the injected SQLAlchemy transaction adapter,
Unit-of-Work lifecycle, repository boundary, PostgreSQL diagnostics, mapper
foundation and exact Decimal bind adapter. It does not implement business
Repositories, Durable Ledger, durable account transactions or UNKNOWN
recovery.

## Scope protection

- Branch: `codex/p5-01-paper-trading-architecture`.
- Alembic head: `0011_numeric_finite_checks`.
- Migration content identity: `0001`–`0011`, `11/11 MATCH` against the baseline.
- Frozen TD registry: 41 unique identifiers; no TD was added or changed.
- No ORM model, migration, application Session Factory, `.env`, Compose file,
  P4 code, existing application container or Docker Volume was modified.
- Live Trading remains disabled.

## R61–R68 disposition

| Review | Root cause | Actual fix and evidence | Remaining limitation |
| --- | --- | --- | --- |
| R61 | Adapter exception handling could collapse control-flow failures into persistence errors. | `KeyboardInterrupt`/`SystemExit` remain raw and resource/transaction state is recorded. Commit interruption preserves `UNKNOWN`, an UNKNOWN receipt and correlation identity. Unit tests cover RuntimeError, KeyboardInterrupt and SystemExit across lifecycle methods. | No real network fault injection was performed. |
| R62 | Local flags were insufficient to prove ownership of the actual SQLAlchemy transaction. | Session admission rejects active/nested/multi-bind/unsupported sessions; the root transaction and connection identity are captured at `begin()` and checked before operations. External transaction changes and connection invalidation fail closed. Backend ownership is exclusive and one-shot. | The production application Session Factory is intentionally not wired into this adapter package. |
| R63 | A historical `_flushed` flag could hide changes made after an earlier flush. | `commit()` always performs a final explicit flush before invoking `Session.commit()`. Pre-commit failures are classified separately from commit uncertainty. Runtime coverage proves changes after an earlier flush are persisted. | Real network-level commit confirmation loss remains outside the tested fault model. |
| R64 | Exposing raw `Result` values would let callers outlive the UoW or bypass lifecycle controls. | Public raw execution was removed. Internal execution is consumed by scalar/row/write helpers, with materialization, immutable-value validation and result cleanup inside the active UoW. | Business-specific Repository methods are not implemented. |
| R65 | Cleanup and operation failures could overwrite terminal outcomes or retry rollback implicitly. | Terminal `COMMITTED`, `ROLLED_BACK` and `UNKNOWN` outcomes are protected; cleanup is one-shot, UNKNOWN is not rewritten by close, and control-flow cleanup errors propagate with primary evidence preserved. | Durable cleanup evidence and UNKNOWN reconciliation are future work. |
| R66 | Frozen containers and frozen dataclasses do not by themselves prove deep immutability. | DTO output uses an allowlisted recursive immutable vocabulary. Nested mutable fields, ORM/SQLAlchemy resources, iterators and cycles are rejected. Identity pairs are copied into immutable tuples before sorting. | This is the persistence DTO boundary, not a replacement for domain serialization policies. |
| R67 | Existing persistence errors could bypass commit-uncertainty precedence or expose unsafe diagnostics. | Commit uncertainty takes precedence over ordinary `PersistenceError`; SQLSTATE is structurally validated; diagnostic identities use an allowlist and reject malformed/control-sensitive values. Control-flow exceptions are not adapted. | Error adaptation does not implement automatic retry. |
| R68 | The new adapter initially had only one real financial-field case and no nullable coverage. | The isolated PostgreSQL 17 runtime matrix now uses `prepare_financial_bind` and immediate read-back for all 28 registered fields, including all 4 nullable fields. Reject-before-bind and actual affected-row/read-back checks are included. | This is adapter/fixture evidence, not production business-mapper or financial-transaction evidence. |

## Runtime evidence

The dedicated runner created a fresh, identity-guarded PostgreSQL 17
temporary resource with loopback-only port mapping and temporary storage. The
required registry retained the historical 18 cases and added 7 adapter cases,
for 25 required cases total:

`25 passed, 800 deselected, 1 warning`

The report marked Alembic initialization `VERIFIED`, cleanup `VERIFIED`, and
the required runtime registry `25/25`. Credentials were redacted. The
existing `quantlab-postgres` application container was not used by the runner
and remained running; no Volume was deleted.

The new runtime evidence includes:

- final flush after an earlier flush;
- external transaction identity change and connection invalidation;
- Session ownership and adapter terminal-state one-shot behavior;
- simulated commit response loss after the database commit;
- 28/28 exact financial-field immediate read-backs;
- 4/4 nullable financial-field cases, including NULL versus Decimal mismatch;
- reject-before-bind with zero target DML executions.

The response-loss test proves only local classification: the database record
was committed, the adapter reported `UNKNOWN`, normal repository operations
and duplicate commit were blocked, and an independent connection confirmed
the record. Real network commit-loss recovery, durable command evidence and
business reconciliation are not verified.

## Offline and regression evidence

- Targeted persistence unit plus adapter integration selection: `252 passed,
  10 skipped, 1 warning`.
- Full Pytest: `746 passed, 79 skipped, 1 warning`.
- Ruff: passed.
- Mypy: passed, 112 source files.
- P4 cross-process reproducibility: passed.
- Persistence cross-process reproducibility: passed.
- Alembic head: `0011_numeric_finite_checks`.
- Offline upgrade SQL: passed.
- Offline downgrade SQL: passed.
- Migration content identity: `11/11 MATCH`.
- Frozen TD registry: 41 unique identifiers.
- Default PostgreSQL integration skips remain explicitly `SKIPPED /
  NOT_VERIFIED`; they are not counted as passes.

## Boundaries after completion

- Production SQLAlchemy transaction backend: implemented and verified for the
  tested adapter scope.
- SQLAlchemy Unit of Work factory: implemented and verified for the tested
  adapter scope.
- Transaction ownership: verified for the tested Session/connection paths.
- SQLAlchemy business Repositories: `NOT_STARTED`.
- Reference Repositories: `NOT_IMPLEMENTED`.
- Market Data Event Repository: `NOT_IMPLEMENTED`.
- Durable Ledger: `NOT_IMPLEMENTED`.
- Durable Account Transaction: `NOT_VERIFIED`.
- Durable UNKNOWN Recovery: `NOT_IMPLEMENTED`.
- Real network commit-loss recovery: `NOT_VERIFIED`.
- Automatic business retry: `NOT_IMPLEMENTED`.
- Command Evidence Sufficiency: `PENDING_SPECIALIST_REVIEW`.
- Durable Commit Handoff: `PENDING_SPECIALIST_FREEZE`.
- Physical production append-only enforcement: `NOT_IMPLEMENTED`.
- P5-05-05-04-02: `NOT_STARTED`.
- Live Trading: `DISABLED`.

## P5-05-05-04-01-B follow-up

R69–R72 close the remaining transaction-outcome boundary gaps. The adapter
now treats external commit, rollback, close and transaction replacement as
UNKNOWN when the original outcome cannot be proven; local rollback cannot
convert that evidence into a false definite rollback. UoW cleanup does not
retry an already attempted rollback, and Repository `run()` validates immutable
outputs.

The new isolated PostgreSQL 17 result is `27 passed, 809 deselected, 1
warning`, with `27/27` required nodes, Alembic initialization and cleanup
verified. See `docs/p5_sqlalchemy_transaction_outcome_closure.md` for the
complete R69–R72 record. R61–R68 history remains unchanged above.
