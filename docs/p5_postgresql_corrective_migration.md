# P5-05-04-02-E Corrective Migration

## Scope

P5-05-04-02-E corrects the offline evidence from the historical PostgreSQL
attempt. It does not start Docker, connect to PostgreSQL, execute DDL, modify a
Volume, or change migrations `0001` through `0010`.

## R23 — Schema normalization

The parity harness now compares normalized semantics rather than PostgreSQL's
rendering details. The normalizer preserves quoted literal case, removes
equivalent casts, canonicalizes `TRIM`, PostgreSQL `ANY(ARRAY[...])` versus
`IN (...)`, boolean grouping, generated primary-key names, and timezone-aware
timestamp types. It compares every explicit index, including method, key order
and direction, uniqueness, and partial predicates; only indexes backing a
primary-key or unique constraint are excluded as catalog-generated indexes.

Unknown explicit indexes are therefore reported as drift instead of being
hidden by the prior `0010` name allow-list.

## R24 — Finite financial numerics

The fixed registry contains exactly 28 `NUMERIC(38,10)` fields. Four nullable
fields retain `NULL` semantics; all 28 reject `NaN`, `Infinity`, and
`-Infinity` with named CHECK constraints. The new revision is:

```text
0010_operational_indexes -> 0011_numeric_finite_checks
```

`0011` has no table ownership and performs only `ALTER TABLE ... ADD/DROP
CONSTRAINT` operations. It is independent of current ORM inspection. ORM
metadata mirrors the same 28 names and expressions. Invalid pre-existing data
must make an online upgrade fail; the migration does not rewrite or round it.

## R25/R26 — Fixture corrections

The Opening Cash negative case now uses an unused ledger sequence, so it tests
`uq_ledger_one_opening_cash_per_account` rather than the unrelated sequence
constraint. The Runtime Checkpoint negative case now uses a fresh checkpoint ID,
so it tests `uq_runtime_checkpoints_run_history` rather than the primary key.

## Verification boundary

Offline Alembic heads/history, SQL generation, ORM metadata, harness
normalization, fixture tests, Ruff, Mypy, full Pytest, and the P4
cross-process reproducibility check are required evidence. PostgreSQL 17
schema enforcement and corrected parity remain `NOT_VERIFIED` until a human
starts an explicitly owned integration environment and authorizes the next
verification attempt.

Current status:

- P5-05-04-02-E: `COMPLETED_FOR_OFFLINE_SCOPE`
- Alembic head: `0011_numeric_finite_checks`
- PostgreSQL integration: `NOT_VERIFIED`
- P5-05-04: `NOT_CLOSED`
- P5-05-05: `NOT_STARTED`
- Live Trading: `DISABLED`

## P5-05-04-02-E Final Review Fixes (R27–R31)

The final offline review hardened symmetric temporal type normalization, bounded
SQL expression canonicalization, explicit primary-key identity, and complete
catalog comparison. It adds the complete 28-field NUMERIC matrix, independent
nullable-field cases, the isolated 0010↔0011 boundary test, and the atomic
invalid-data migration test. These PostgreSQL cases remain `NOT_VERIFIED`
without the explicitly authorized environment. See
`docs/p5_postgresql_corrective_final_review.md` for the full evidence boundary.
