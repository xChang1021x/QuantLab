# P5-05-04-02-A Final PostgreSQL Harness Review

Status: `COMPLETED_FOR_OFFLINE_SCOPE`.

This review closes offline safety findings R19–R22. It does not claim an
online PostgreSQL result and does not start Docker, create a database, execute
Alembic, or modify historical migrations.

## R19 — Migration-time identity revalidation

`run_upgrade()`, `run_downgrade()` and `reset_to_baseline()` revalidate the
complete process-local target immediately before destructive work. The check
covers the exact container ID, resource ID, scope/resource labels, running
state, loopback port mapping, URL host/port/database/user and PostgreSQL
identity. A failed check occurs before opening the Alembic transaction, so
Alembic is not called. Secrets and full URLs are never included in diagnostics.

## R20 — Fail-closed fixtures

Schema tests use the `migrated_head_database` dependency through
`isolated_constraint_connection`. The former `_require_head()` skip path was
removed. A prepared fixture at any revision other than
`0010_operational_indexes` raises `HarnessSecurityError`; only the absence of
the explicitly configured PostgreSQL environment remains an intentional skip.

## R21 — Schema parity

The Harness exposes normalized descriptions for live PostgreSQL and SQLAlchemy
metadata. Comparisons include columns and PostgreSQL type shape, precision and
scale, nullability, defaults, primary keys, foreign-key local/target columns
and actions, unique/check expressions, and explicit index keys, order/direction,
uniqueness and partial predicates. SQL expressions and DefaultClause values are
normalized before comparison; constraint names alone are never sufficient.

## R22 — Verified cleanup

The opt-in verification script rechecks ownership immediately before removal,
checks the `docker rm --force` exit code, inspects after removal, and requires
the target to be absent. Identity changes, Docker unavailability, failed
removal, or a surviving container fail the overall verification. The script
never uses Docker Prune, never removes a Volume, and never touches an existing
business container.

## Evidence and boundary

Offline Harness and cleanup tests cover the new fail-closed paths. Actual
PostgreSQL 17 migration, schema parity, SQLSTATE, NUMERIC and cleanup evidence
remain `NOT_VERIFIED` until a human provides an explicitly owned Docker test
resource. P5-05-04-02-B is not started, P5-05 is not closed, P5-05-05 is not
started, and Live Trading remains disabled.
