# P5-05-05-04-01 — Verification Report

## Scope and baseline

- Branch: `codex/p5-01-paper-trading-architecture`
- Baseline: `274db53 fix: harden postgresql runtime fixture safety and verification coverage`
- Requested commit: `feat: add sqlalchemy unit of work adapter and exact decimal bind foundation`
- No ORM model, migration, application Session Factory, `.env`, Compose file,
  P4 business code, production container or volume was changed.

## Implemented evidence

The adapter uses an injected SQLAlchemy Session and an injected SessionFactory.
Backend and Session ownership are exclusive and thread-safe without an
unbounded strong-reference registry. Repositories are lifecycle-guarded and
operation failures poison the UoW. PostgreSQL diagnostics preserve structured
SQLSTATE, constraint and phase information; commit exceptions remain
`CommitUnknownError`.

The mapper foundation validates immutable DTO boundaries, text identities and
UTC-aware timestamps. Exact financial binds return Decimal/None, use the
formal financial-field policy, reject float/string input and do not quantize.
Extreme signed-zero and trailing-zero Decimal representations are bounded by
Decimal tuple normalization without changing their mathematical value.

## Validation results

### Stage A — offline and regression

- Full Pytest: `714 passed, 72 skipped, 1 warning`.
- Persistence unit suite (`tests/unit/test_persistence*.py`): `220 passed,
  1 warning`.
- Ruff: passed.
- Mypy: passed, `112 source files`.
- P4 backtest reproducibility: passed; equivalent runs matched and intentional
  configuration/content/order/domain changes were distinguished.
- Persistence reproducibility: passed; equivalent processes matched and
  changed content/order/domain cases differed.
- Alembic offline upgrade SQL: passed.
- Alembic offline downgrade SQL (`0011_numeric_finite_checks:base`): passed.
- Default PostgreSQL integration cases without the dedicated URL remained
  `SKIPPED / NOT_VERIFIED`; they were not counted as passes.

### Stage B — isolated PostgreSQL 17 runtime

The explicit runner created a fresh random PostgreSQL 17 temporary resource
with identity verification, loopback-only random port mapping, and isolated
temporary storage. It initialized the existing migration chain and ran the
original thirteen required runtime cases plus five new adapter/bind cases:

`18 passed, 768 deselected, 1 warning`.

The runner reported Alembic initialization VERIFIED, cleanup VERIFIED, and no
primary error. The existing application PostgreSQL container and its volume
were not used or modified. Credentials were redacted from the report.

New runtime cases covered UoW commit/rollback/context exit, flush error typing
and poisoning, repository operation failure blocking follow-up SQL, transaction
settings and independent resources, and exact Decimal zero/trailing-zero
round-trip.

The new adapter bind test directly covered one financial field with three
representations (`0E-100000`, `0E+100000`, and `1.230000000000`). The existing
fixture's historical 28-field financial matrix is retained as prior evidence,
not relabeled as new adapter coverage. New adapter nullable-field coverage is
zero; the historical nullable matrix remains separate.

## R54–R60 disposition

| Review item | Implementation and evidence | Status/limit |
| --- | --- | --- |
| R54 | Weak-reference, locked ownership registries for UoW backends and SQLAlchemy Sessions; same live object cannot be reused after close | Verified by unit tests; no long-lived strong retention |
| R55 | Structured PostgreSQL error adapter preserves SQLSTATE, constraints, phase and commit UNKNOWN | Verified offline and by runtime SQL failures; network-level commit-loss simulation remains unverified |
| R56 | Repository operation failure records primary evidence, poisons UoW, blocks follow-up SQL/commit, while rollback/close remain available | Verified by unit and runtime tests |
| R57 | Explicit begin/flush/commit/rollback/close lifecycle, no implicit context commit, safe terminal cleanup | Verified by unit and runtime tests |
| R58 | Immutable DTO and mapper boundary rejects Session/Connection/Result and mutable values | Verified by unit tests |
| R59 | The supplied review text has no separately numbered R59 section; mapper/error/lifecycle safety coverage is recorded under the applicable items above | No independent claim made |
| R60 | Existing runtime fixture identity and cleanup guards were retained; new tests use the guarded runtime engine and separate temporary resource | Verified by Stage B; no production database was touched |

## Schema and migration integrity

- Alembic head remains `0011_numeric_finite_checks`.
- Historical migration files `0001` through `0011` remain unchanged from the
  baseline SHA-256 evidence.
- Frozen P5 decision identifiers remain unchanged; no new TD was introduced.
- No `0012` migration, ORM change, DDL/DML against the application database,
  or Docker Volume operation was performed.

## Remaining boundaries

Business SQLAlchemy repositories, Durable Ledger, durable account transactions,
UNKNOWN recovery runtime, repository Decimal read-back integration beyond the
scoped bind test, and live trading remain unimplemented or unverified. This
package does not authorize P5-05-05-04-02.

## R61–R68 final review amendment

The final review fixes are recorded in
`docs/p5_sqlalchemy_uow_adapter_final_review.md`. The current evidence
supersedes the earlier runtime counts in this historical report: the required
registry is now 25 cases (the original 18 plus 7 new adapter cases), and the
isolated PostgreSQL 17 result is `25 passed, 800 deselected, 1 warning` with
Alembic initialization and cleanup verified.

The new adapter runtime evidence covers 28/28 registered financial fields and
4/4 nullable fields through `prepare_financial_bind`, guarded DML, immediate
read-back and `validate_decimal_readback`. It also covers final flush,
transaction identity/connection invalidation, Session ownership, terminal
state protection and simulated commit response loss. The latter confirms
local UNKNOWN classification after an actual commit; it does not verify real
network failure recovery or durable reconciliation. Default PostgreSQL tests
without the dedicated URL remain `SKIPPED / NOT_VERIFIED`.
