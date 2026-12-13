# P5-05-05-04-01-B — Transaction Outcome Boundary Closure

Status: `COMPLETED_FOR_TRANSACTION_OUTCOME_CLOSURE_SCOPE`

Baseline: `30a91bb`
Branch: `codex/p5-01-paper-trading-architecture`

This package is limited to the SQLAlchemy adapter foundation and its tests. It
does not implement business Repositories, account financial transactions,
Durable Ledger or UNKNOWN reconciliation.

## R69 — Transaction ownership loss

Previously, an external `Session.commit()`, rollback, close or replacement
transaction could be detected as a generic lifecycle failure. A later local
rollback could then be mistaken for proof that the original transaction had
not committed.

The adapter now records both the root SQLAlchemy Session transaction and the
root Connection transaction. Before execute, flush, commit and safe rollback,
it verifies the bound Engine, Session transaction identity, Connection
transaction identity, activity and invalidation state. If the original
transaction is gone or replaced without reliable outcome evidence, the backend
enters `UNKNOWN`, raises `CommitUnknownError`, and refuses local rollback as a
substitute for reconciliation.

The UoW preserves the original correlation identity, creates an UNKNOWN
receipt with `reconciliation_required=True`, rejects normal Repository and
commit operations, and does not create a replacement transaction. A direct
external commit is confirmed with an independent PostgreSQL connection in the
runtime test; external rollback, close and replacement are also tested.

## R70 — Single database transaction ownership

Session admission remains restricted to one explicit SQLAlchemy `Engine` with
no active or nested transaction, no mapper-specific/multi-bind routing, no
Connection bind and no AUTOCOMMIT engine. The adapter rejects configurations
whose ownership or isolation cannot be verified. The fixed transaction policy
remains READ COMMITTED with `lock_timeout=2000ms` and
`statement_timeout=10000ms`.

No production application Session Factory was changed. The adapter does not
claim support for arbitrary custom Session routing or arbitrary Engine
configurations.

## R71 — Cleanup and result boundary

UoW context exit now checks whether rollback was already attempted, so a failed
rollback is not automatically retried. Cleanup diagnostics remain queryable,
primary errors are preserved, control-flow exceptions propagate, and UNKNOWN
is not rewritten by flush, execute, rollback or close cleanup.

`SQLAlchemyRepositoryBase.run()` now validates its return value against the
closed immutable persistence vocabulary. Mutable containers and SQLAlchemy
resources are rejected before a result can cross the Repository boundary.
Result consumption and closing remain inside the active UoW.

## R72 — Frozen contract diff review

The comparison of `30a91bb` against `b951bff` for:

- `serialization/canonical.py`;
- `validation/decimal.py`;
- `validation/financial_fields.py`; and
- `contracts/repositories.py`

found only formatting/line-wrapping changes. There was no change to Decimal
acceptance, sign policy, nullability, identity scope, supported serializer
types, normal v1 canonical bytes, historical Digest values or frozen
Repository Protocol semantics. The following identities remain unchanged:

- `persistence-decimal-v1`;
- `persistence-canonical-v1`;
- `persistence-identity-v1`; and
- Golden Digest `feb040aaf3cf687cd926c756d97ee3019db04addede8aa9f95b0c25edc2c566c`.

## Verification evidence

Offline Stage A:

- Full Pytest: `755 passed, 81 skipped, 1 warning`.
- Persistence/adapter targeted tests: `100 passed, 1 warning`.
- Ruff: passed.
- Mypy: passed, 112 source files.
- P4 reproducibility: passed.
- Persistence reproducibility: passed.
- Alembic head: `0011_numeric_finite_checks`.
- Offline upgrade and downgrade: passed.
- Migration SHA-256: `11/11 MATCH` against the pre-task HEAD.
- Frozen TD registry: 41 unique identifiers.

Isolated PostgreSQL 17 Stage B:

- Required runtime registry: `27/27`.
- Runtime result: `27 passed, 809 deselected, 1 warning`.
- Alembic initialization: `VERIFIED`.
- Resource cleanup: `VERIFIED`.
- Credentials: redacted.
- Existing application container and Volume: not used or modified.

Default PostgreSQL tests without the dedicated runtime URL remain
`SKIPPED / NOT_VERIFIED`; those skips are not counted as passes.

## Remaining limits

- SQLAlchemy Business Repositories: `NOT_STARTED`.
- Durable Ledger: `NOT_IMPLEMENTED`.
- Durable Account Transaction: `NOT_VERIFIED`.
- Durable UNKNOWN Recovery: `NOT_IMPLEMENTED`.
- Real network commit-loss recovery: `NOT_VERIFIED`.
- Automatic business retry: `NOT_IMPLEMENTED`.
- P5-05-05-04-02: `NOT_STARTED`.
- Live Trading: `DISABLED`.
