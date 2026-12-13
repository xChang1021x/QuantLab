# P5 Repository PostgreSQL Runtime Fixture Design

Status: `P5-05-05-04-00 COMPLETED_FOR_APPROVED_RUNTIME_FIXTURE_SCOPE`

This document defines the isolated PostgreSQL 17 runtime fixture used to
verify persistence behavior against a real database. It is test infrastructure,
not a production Repository, Unit of Work adapter, account writer, or recovery
runtime.

## Scope and isolation

The fixture is opt-in and lives in:

- `tests/integration/p5_repository_postgresql_support.py`
- `tests/integration/test_p5_repository_runtime_fixture.py`
- `scripts/run_p5_repository_postgresql_verification.py`
- `tests/unit/test_p5_repository_postgresql_safety.py`

Normal `pytest` never starts Docker. Without
`QUANTLAB_P5_REPOSITORY_TEST_DATABASE_URL`, the 13 runtime tests are
reported as `SKIPPED / NOT_VERIFIED`.

The explicit runner creates one temporary `postgres:17` container with:

- a random name, database, role and password;
- a random host port bound only to `127.0.0.1`;
- `desktop-linux` and the local Docker Desktop Linux named pipe only;
- `tmpfs` at `/var/lib/postgresql/data` with `rw,noexec,nosuid`;
- no named or anonymous volume;
- resource and scope labels unique to this work package;
- bounded CPU and memory settings.

The existing `quantlab-postgres` application container is never used or
modified.

## Identity guards

Every runtime connection verifies the exact container before opening a
connection and verifies the exact connection before executing test SQL. The
checks include full container ID, name, image ID, scope/resource labels,
running state, loopback port mapping and tmpfs configuration.

The connection checks include database, current user, session user,
PostgreSQL 17 version, internal server port 5432, public schema, database OID
and PostgreSQL cluster system identifier. The cluster and database identities
are first obtained from the trusted container and must match the host
connection.

The runtime URL is constructed only in memory for the child process. It is not
printed. Application `DATABASE_URL`, `PG*` overrides, old migration-harness
variables and Docker redirection variables are excluded from the child
environment.

## Schema preparation

The owned database must be empty before initialization. The existing Alembic
chain is injected with a verified SQLAlchemy connection and upgraded normally
from `0001_baseline` through `0011_numeric_finite_checks`. No `stamp`, manual
`alembic_version` edit or migration-file modification is permitted.

After upgrade the fixture verifies:

- Alembic head `0011_numeric_finite_checks`;
- the expected public table set;
- normalized live PostgreSQL schema against ORM metadata, including columns,
  types, precision/scale, nullability, defaults, keys, foreign keys,
  constraints, indexes, ordering, uniqueness and predicates.

## Runtime coverage

The real PostgreSQL tests cover:

- identity and schema-head validation;
- commit visibility and rollback isolation;
- transaction rollback and savepoint behavior;
- READ COMMITTED row locking and statement timeout SQLSTATEs;
- unique-key SQLSTATE and diagnostic preservation;
- all 28 registered financial fields, including finite Decimal round trips and
  reject-before-bind NaN behavior;
- UTC-aware timestamp round trips under a non-UTC session timezone;
- typed JSONB and persistence canonical digest round trips;
- cross-process committed-row visibility using a separately spawned Python
  process.

The deterministic seed graph is owned by the test module and is deleted in
foreign-key-safe reverse order. Cleanup does not use `TRUNCATE`, `CASCADE`,
volume deletion or broad database cleanup.

## Cleanup contract

Cleanup revalidates Docker context, full container identity, labels, image,
loopback mapping and tmpfs before invoking `docker rm --force` with the full
container ID. It checks the removal exit code and confirms that both the full
ID and owned name no longer exist. Any inability to prove ownership fails
closed and leaves the resource for manual review.

## Boundary

This fixture does not implement SQLAlchemy Repository classes, production
Session ownership, Durable Ledger behavior, account transactions, UNKNOWN
commit recovery, migrations beyond executing the existing chain, or live
trading. The next repository package requires a separate authorization and
must consume this fixture without weakening its identity or cleanup guards.

## Final review amendment (R46-R53)

The final review expanded the required runtime set to 13 exact tests and added
fail-closed handling for Docker context, image identity, PostgreSQL connection
identity, empty-schema preparation, fresh JUnit evidence and post-delete
inspection. The final Stage B run completed 13/13 required tests with cleanup
verified. The earlier eight-test result remains historical evidence from the
pre-amendment fixture and is superseded by the 13-test report recorded in
`docs/p5_repository_runtime_fixture_final_review.md`.
