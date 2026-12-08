# P5-05-04-02-A Harness Review Fixes

Status: `COMPLETED_FOR_OFFLINE_SCOPE`.

This package hardens the PostgreSQL integration Harness without changing P5
technical decisions, ORM models, migration history or business trading code.
Actual PostgreSQL execution remains a separate authorized activity.

## R13 — Database target identity

The Harness now requires:

- An explicit process-local database URL.
- Scope `p5-05-04-02`.
- Explicit destructive-test authorization.
- Expected database name and user.
- Expected loopback host port.
- Container name, full/verified ID prefix and random resource ID.
- Docker labels for scope and resource ID.
- Running state and `127.0.0.1` PostgreSQL port mapping.
- Exact `current_database()` and `current_user` matches.
- PostgreSQL 17.x and internal port 5432.

URL query options that can redirect host, port, database, service or user are
rejected. The Harness never falls back to the project `.env` or the business
`DATABASE_URL`, and all migration/cleanup calls verify the Connection before
executing Alembic.

Pure unit tests cover scope, ID, label, running state, host/port, database,
user, version, redirection parameters, Docker unavailable and secret-safe
failure behavior.

## R14 — Explicit migration dispatch

`run_upgrade()` calls only `alembic.command.upgrade()`.
`run_downgrade()` calls only `alembic.command.downgrade()` and requires explicit
destructive authorization. Cleanup uses `run_downgrade()` and fails closed if
the identity or Alembic version state is ambiguous.

## R15 — Transaction ownership

Online Alembic commands now use `with engine.begin() as connection`. Identity
verification and the Alembic command share that explicit transaction. Success
commits at the context boundary; exceptions propagate and roll back. A fresh
Connection is used for post-command version and schema checks.

`migrations/env.py` consumes only the explicitly injected Connection when one
is supplied; it does not create a second Engine transaction.

Unit tests verify command dispatch, revision arguments, authorization and
identity failure before dispatch.

## R16 — Independent fixtures

The fixture names and responsibilities are now explicit:

- `verified_test_engine`: identity-guarded engine only.
- `empty_migration_database`: prepares a baseline database for lifecycle tests.
- `migrated_head_database`: independently prepares `0010_operational_indexes`.
- `isolated_constraint_connection`: transaction-isolated schema test connection.
- `direct_upgrade_database`: separately declared database for direct-head upgrade.

Each module fixture prepares its own state and restores the verified baseline;
schema tests do not depend on another test function or collection order.

## R17 — Migration lifecycle and schema fingerprint

The migration lifecycle path now covers revision-by-revision upgrade, explicit
downgrade to `0001_baseline`, re-upgrade to head, and normalized fingerprint
comparison. A separately configured direct-upgrade database can be compared
with the lifecycle database. The fingerprint includes columns, types,
precision/scale, nullability, defaults, PKs, FKs, uniques, checks and indexes.

Constraint fixtures exercise SQLSTATE and PostgreSQL constraint names for
account, order, reservation, Fill, Ledger, RiskDecision, Attempt and runtime
checkpoint cases, including cross-identity and rollback boundaries. These
paths remain unexecuted until PostgreSQL is available.

## R18 — NUMERIC evidence

The schema tests use `Decimal` values for legal boundaries, ten fractional
digits, trailing zeros, overflow and special values. PostgreSQL's actual
rounding and NaN/Infinity behavior is intentionally observed by the tests;
the tests do not reinterpret acceptance as compliance with the approved finite
Decimal policy. Any accepted special value must become a schema finding and
receive a separately approved corrective revision.

## Automation entry point

The opt-in script is:

```text
D:\xChangx\AIWork\QuantLab\scripts\run_p5_postgresql_migration_verification.py
```

It checks Docker Engine, generates random credentials and resource identity,
creates a PostgreSQL 17 container without a Volume, binds only a random
loopback port, creates a second direct-upgrade database, runs the opt-in
tests, propagates the real exit code, and removes only the verified owned
container. It never modifies `.env`, uses `docker system prune`, uses an
existing Volume, or deletes an unverified resource.

The script was not executed in this package because Docker Engine was
unavailable and this task explicitly defers actual PostgreSQL execution to
P5-05-04-02-B.

## Remaining evidence

- PostgreSQL 17 migration and schema verification: `NOT_VERIFIED`.
- Actual SQLSTATE, schema parity, NUMERIC, DDL rollback, downgrade and
  re-upgrade results: `NOT_VERIFIED`.
- Repository, durable ledger, account transactions, append-only permissions,
  recovery and concurrency: not implemented here.
- P5-05-05: not started.
- Live Trading: disabled.

## R19–R22 final review fixes

The final offline review added migration-time Docker identity revalidation for
upgrade, downgrade and baseline reset; a fail-closed head fixture without a
revision-mismatch skip; normalized ORM/PostgreSQL schema parity including
defaults, foreign-key actions, checks and complete explicit index metadata; and
verified Docker cleanup with exit-code and post-removal checks. These changes
do not alter migrations, ORM models, P4 semantics or database data.

The offline scope is complete. PostgreSQL 17 integration remains
`NOT_VERIFIED`; P5-05-04-02-B and P5-05-05 have not started.
