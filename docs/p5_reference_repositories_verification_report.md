# Reference verification on 2026-12-14

P5-05-05-04-02 is PARTIALLY_IMPLEMENTED and PARTIALLY_VERIFIED against
32e715634cd7c921f51ed6c9a29920c244b47d7f. See the
[port, field and identity matrix](p5_reference_repositories_design.md).
No authorization for the next package.

## Evidence

- Python 3.12.6, SQLAlchemy 2.1.9, psycopg 3.3.9 and Docker Engine 27.2.0.
- `tests/unit/test_persistence_references.py` passed 40 cases. All unit tests
  passed 777 cases including safety checks before runtime. Ruff passed.
  Strict Mypy passed 115 files in quant_core and backend.
- `scripts/run_p5_repository_postgresql_verification.py` returned 0.
  Fresh structured results verified all 27 previous and 7 new required nodes.
  34 passed, 0 skipped, failed, errored or xfailed. 849 deselected.
  Initialization through revision 0011 and cleanup both VERIFIED.
- Fixed desktop-linux named pipe, container `aacce65e589faee0f246a7335611c216121f7181b0d9da71d08060d944622b69`,
  loopback port 57986, image `sha256:27aa017e1766f3ab3af3701c15f045b222603c679d06876caadc9d24f6093ade`.
  Server major 17 verified by the connection guard. Image package
  17.12-1.pgdg13+1. Random resource, database and role with tmpfs storage.
  Container ownership and connection identity verified by the existing
  harness. No application container, production database or existing volume used.
- Default full run after cleanup with opt-in URLs absent and process-only
  application URL pointed to disabled loopback port 1 yielded 793 passed,
  90 skipped, 1 existing Starlette/httpx deprecation warning.
  The 34 runtime cases were verified separately. The other 56 skipped checks
  remain NOT_VERIFIED in this run, including application and migration suites.
- Both reproduction scripts passed. Persistence golden
  `feb040aaf3cf687cd926c756d97ee3019db04addede8aa9f95b0c25edc2c566c`
  unchanged. Alembic single head 0011_numeric_finite_checks, offline upgrade
  head and downgrade 0011_numeric_finite_checks:base returned 0.
  Migration SHA-256 matched baseline for 11/11 after line-ending normalization.
  TD-P5 unchanged, 41 distinct entries with 38 approved, 1 proposed and 2 deferred.

## Coverage and limits

The three reference.py modules under persistence contracts, mappers and
repositories implement only instruments, strategies and trading_sessions.
Insert methods insert_if_absent and insert_version and exact get_by_id,
get_by_exchange_symbol, get_by_version and get_for_exchange_day exercise
immutable DTOs, exact field mapping, UTC, corrupt read rejection and key conflicts.
Shared randomized synthetic examples live in tests/reference_examples.py.

The seven nodes in tests/integration/test_p5_reference_repositories.py cover
three-repository commit visibility, explicit rollback and context abandonment
with an independent observer, new-UoW replay, immutable conflicts, explicit
batch rollback, independent schema probes, simulated lost commit reply and
three concurrency suites. Winter/summer microseconds, DATE, timezone, state
and policy round-trip. No authoritative market calendar validation.
The two session CHECK probes returned 23514. The schema accepted two IDs on
one exchange/day inside a rolled-back probe.

Independent transactions with distinct backend PIDs observed pg_blocking_pids
before release. Each PK covered replay, conflicting content, winner rollback
and 55P03 timeout. Instrument and strategy also exercised distinct IDs on the
same unique key. Independent final reads checked cardinality and content.
Trading Session Calendar Collision Concurrency remains PENDING_HUMAN_DECISION.
Neither the same-version different-fingerprint race nor timestamp-only identity
is approved. Do not rely on preflight queries for concurrent exclusion.

The adapter now rejects mapper binds and checks driver autocommit, selected
routing/listener configurations and original roots during failed cleanup.
Reference result cleanup preserves primary control flow. Tests include a
controlled post-commit interruption with original correlation and UNKNOWN
retained. Arbitrary factory hooks, live network loss and durable recovery
remain unverified. Recheck SQLAlchemy private bind storage on dependency changes.
Resource release is separate from rollback evidence. No new universal cleanup
receipt or physical database protection is claimed.

Reference Repository API is INSERT_ONLY. Strategy Run, Market Data Event,
Account and Order repositories remain NOT_STARTED. Durable Ledger, Durable
UNKNOWN Recovery, automatic retry and production append-only enforcement are
NOT_IMPLEMENTED. Durable Account Transaction and real network commit-loss
recovery are NOT_VERIFIED. Command evidence awaits specialist review and durable
commit handoff awaits specialist freeze. Live Trading remains DISABLED.
