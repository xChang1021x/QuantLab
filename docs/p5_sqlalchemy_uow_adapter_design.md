# P5-05-05-04-01 — SQLAlchemy UoW Adapter and Mapper Foundation

## Scope

This package implements the production adapter boundary for the already
approved persistence contracts. It does not implement business repositories,
durable ledger settlement, account transactions, UNKNOWN recovery, or new
schema objects.

The adapter is deliberately dependency-injected: callers provide a fresh
SQLAlchemy `Session` through a `SessionFactory`. The adapter never reads
application settings, creates an Engine, selects `SessionLocal`, or opens a
database connection merely by creating a Unit of Work.

## Component boundaries

| Component | Responsibility | Explicitly does not do |
| --- | --- | --- |
| `SQLAlchemyTransactionBackend` | Own one injected Session and translate transaction operations | Create an Engine, retry, implement business CRUD |
| `SQLAlchemyUnitOfWorkFactory` | Create one fresh backend/UoW pair per call | Share sessions or hide transaction outcomes |
| `SQLAlchemyRepositoryBase` | Enforce UoW/backend ownership and lifecycle guards | Expose a raw Session or define business queries |
| PostgreSQL error adapter | Map structured SQLSTATE/diagnostic fields to typed persistence errors | Parse exception text, log credentials, classify UNKNOWN as ordinary failure |
| Mapper foundation | Validate immutable DTO values, text identity, UTC timestamps and exact numeric binds | Quantize, round, mutate domain values or persist records |

Repositories are transaction participants. They do not own Session lifecycle,
call commit/rollback, create nested transactions, or hide retries.

## Resource ownership and lifecycle safety

The backend claims its Session exclusively. Claims are guarded by a process-local
lock and a weak-reference registry: the registry does not strongly retain
short-lived Session objects, while a live Session cannot be adopted by another
backend, including after the first backend closes. The Unit of Work applies the
same exclusive ownership rule to transaction backends. A failed, unknown or
closed backend is never reused.

The lifecycle distinguishes resource state from transaction outcome:

| State/outcome | Meaning |
| --- | --- |
| `NEW` | No transaction has begun |
| `ACTIVE` | Transaction is in progress and operations are allowed |
| `FAILED` | A known database/operation failure poisoned the transaction |
| `COMMITTED` | Commit was confirmed |
| `ROLLED_BACK` | Rollback was confirmed |
| `UNKNOWN` | Commit result is not known; it is not a rollback |
| `CLOSED` | Resources are closed; this never changes `UNKNOWN` |

Context-manager exit never commits implicitly. A repository is rejected after
its UoW closes, after an operation failure, or when it is bound to another
backend. A backend operation failure poisons the UoW, blocking follow-up SQL
and commit; rollback and close remain safe cleanup operations.

## PostgreSQL transaction setup

After explicit `Session.begin()`, the adapter configures the transaction with:

- `READ COMMITTED` isolation;
- `SET LOCAL lock_timeout = '2000ms'`;
- `SET LOCAL statement_timeout = '10000ms'`.

These settings are scoped to the transaction. They are not a replacement for
the account-writer lock ordering and retry policy frozen by TD-P5-038.

The adapter flushes before commit when necessary. A pre-COMMIT flush failure is
classified as definitely not committed. An exception during `Session.commit()`
is classified as `CommitUnknownError`; the adapter does not retry or invent a
new transaction identity.

## Typed error boundary

The PostgreSQL adapter consumes structured DBAPI/SQLAlchemy fields only:
SQLSTATE, constraint/table diagnostics and connection invalidation state.
Known SQLSTATEs preserve the existing typed taxonomy, including constraint,
numeric, lock/concurrency, timeout, unavailable and transaction failures.
Commit uncertainty is retained as UNKNOWN. Passwords, complete URLs,
parameters and raw sensitive payloads are not copied into diagnostics.

## Exact Decimal bind foundation

`prepare_numeric_bind()` and the financial-field registry are separate from
business calculation and final persistence policy. They:

1. reject non-Decimal financial input, non-finite values and values that are
   not exactly representable by the registered policy;
2. remove coefficient trailing zeros and normalize zero's exponent using the
   Decimal tuple, without float conversion, string expansion, quantization or
   rounding;
3. return a Decimal or `None` and revalidate the bounded bind value; and
4. never mutate the caller's original Decimal or alter P4/P5 domain digest
   input bytes.

The existing financial registry remains authoritative for `NUMERIC(38,10)`;
the `NUMERIC(12,6)` BPS policy is available through the generic policy API and
does not add a schema field. Mapper primitives separately validate exact text
identity and UTC-aware datetimes. The DTO mapper boundary rejects SQLAlchemy
Session/Connection/Result objects and mutable public values.

## Verification boundary

This package includes unit coverage for lifecycle, exclusive ownership, typed
errors, mapper immutability, exact Decimal binds and failure poisoning. The
opt-in runtime runner adds five adapter tests to the original thirteen
required PostgreSQL fixture tests, for eighteen required cases total. Runtime
coverage uses a fresh, identity-guarded PostgreSQL 17 resource and the
existing migrations only.

Not implemented by this package: business Repository methods, SQLAlchemy
ledger/account transaction code, durable UNKNOWN reconciliation, new Alembic
migrations, live trading, or changes to P4/P5 trading semantics.

## P5-05-05-04-01-A final review amendment

R61–R68 are complete for the approved adapter scope. The adapter now preserves
control-flow exceptions, verifies actual SQLAlchemy Session/transaction
ownership, performs a final pre-commit flush, keeps raw Results internal,
protects terminal UoW outcomes, validates deep immutable DTO values and keeps
commit uncertainty ahead of ordinary error classification.

The isolated PostgreSQL 17 runner retains the historical 18 required runtime
cases and adds 7 adapter cases, for `25/25` required cases. New runtime
coverage includes the 28-field exact Decimal bind matrix, all 4 nullable
financial fields, immediate read-back, reject-before-bind, transaction
identity guards and simulated commit response loss. Real network commit-loss
recovery and durable business reconciliation remain unverified.
