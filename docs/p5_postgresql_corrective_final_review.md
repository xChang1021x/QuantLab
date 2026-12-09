# P5-05-04-02-E Corrective Final Review

## Scope and final status

This package implements the R27–R31 offline code and test scope only. Docker
was not started, no PostgreSQL URL was configured, and no online Alembic
migration was executed. Earlier PostgreSQL failure evidence remains historical.

- Final Review Fixes: `COMPLETED_FOR_OFFLINE_SCOPE`
- Alembic head: `0011_numeric_finite_checks`
- Corrected PostgreSQL integration: `NOT_VERIFIED`
- P5-05-04-02-B Retry 3: `NOT_STARTED`
- P5-05-04: `NOT_CLOSED`
- P5-05-05: `NOT_STARTED`
- Live Trading: `DISABLED`

## R27 — Symmetric timestamp type normalization

The schema harness describes SQLAlchemy and PostgreSQL temporal types with
structured logical type, timezone, and precision fields. `DATE`, `TIME`,
`TIMESTAMP`, and `TEXT` remain distinct. Offline tests cover timezone
equivalence, timezone mismatch, precision mismatch, and cross-type mismatch.
No live PostgreSQL rendering is claimed.

## R28 — Safe SQL expression normalization

`normalize_sql_expression()` now uses a bounded tokenizer and explicit reviewed
rewrites. Quoted strings and quoted identifiers are preserved. Numeric casts
remain significant; only safe text-literal casts are removed. The normalizer
supports `TRIM(BOTH FROM ...)`, exact `= ANY(ARRAY[...])` and
`<> ALL(ARRAY[...])` forms, and proven redundant outer parentheses. Unknown or
non-equivalent expressions remain different.

Golden tests cover the approved PostgreSQL/SQLAlchemy forms, including the
finite-value expressions. Negative tests cover literal content, quoted
identifiers, trim variants, `IN`/`NOT IN`, `ANY`/`ALL`, set members, NULL
semantics, meaningful casts, boolean precedence, and partial predicates.
These are offline expected-rendering cases, not live evidence.

## R29 — Primary-key and catalog identity

Live descriptions retain the actual primary-key constraint name. The comparer
accepts conventional `<table>_pkey` only when ORM metadata left the key
unnamed; explicit names must match. Primary-key presence, columns, and order
are always compared.

The descriptor also includes foreign-key target schema, local/target columns,
delete/update actions, CHECK validation, index validity/readiness, method, key
order/direction, uniqueness, and partial predicates. All explicit indexes are
retained; only indexes proven by catalog constraints to back a PK/unique
constraint are excluded. Reverse tests cover unexpected objects and state
drift.

## R30 — Complete 28-field numeric matrix

The parameterized integration matrix has exactly 28 fields:

| Entity | Count |
| --- | ---: |
| `paper_accounts` | 2 |
| `paper_account_snapshots` | 2 |
| `paper_cash_reservations` | 2 |
| `paper_position_reservations` | 2 |
| `paper_orders` | 1 |
| `paper_fills` | 4 |
| `paper_ledger_entries` | 6 |
| `paper_positions` | 3 |
| `paper_strategy_positions` | 3 |
| `risk_decisions` | 3 |
| **Total** | **28** |

Each case constructs dependencies and changes only its target field. It checks
finite Decimal acceptance, NULL behavior, and NaN/positive-infinity/
negative-infinity rejection. SQLSTATE `22003` is accepted for NUMERIC typmod
overflow; SQLSTATE `23514` requires the exact finite-check diagnostic. The four
nullable fields have independent NULL cases and Savepoint isolation.

The matrix is collected but skipped without `QUANTLAB_P5_TEST_DATABASE_URL`,
so it is not counted as passed.

## R31 — Existing invalid data fails atomically

The isolated direct-database test upgrades to `0010_operational_indexes`,
commits legacy-allowed `NaN` data in a late registry field, and attempts the
`0011` upgrade. It requires SQLSTATE `23514`, the exact constraint diagnostic,
revision `0010`, no partial finite checks, unchanged catalog objects, and the
original `NaN` value from a fresh connection. It does not use `stamp` or edit
`alembic_version` manually. It is currently collected but skipped without the
direct PostgreSQL environment.

## Independent 0010 ↔ 0011 boundary

An independent integration test verifies that upgrade adds exactly 28 checks
and no table/index, downgrade removes exactly those checks, and re-upgrade
restores the same normalized schema fingerprint. This is separate from the
full lifecycle test.

## Migration protection

Files `0001`–`0011` were hash-checked before and after; every hash is
unchanged. Current SHA-256 values are:

```text
0001 2FE9F403B5690934BE731B6821B690191309BCDB62F8E9BFCB1D455E54F6B5D6
0002 3667D1274B15DB4510506A6FE6E1A7EE0A86FA3E93DB93EC7C6DBEF078090D42
0003 A9D834CBDD99937659609DA5991AF06FB93DCFA15E88ECA94ECA2BB8286658BF
0004 26EE22404764CB85469A2A12971E34EBAAD28D779BBA93D14EA692BB8111D570
0005 B359A9621684232C1A3A748A13B4E91B09595949DDF0956BEE0F217E3A1AAB16
0006 483D815D573ABE8FAEB73CE83F01E0C77688AFBA874768F05A2BABD808B29BBD
0007 C5EF726859589E0A4F9AEEB649CCDB4E30FD3A8366E5E9D166F509C3BB082C63
0008 574DF0B1F358B1CB6BDE2FEC108542830EEAAC9474B033A72143574F1DB80B1C
0009 4EB2CF9B986BDD70077E1E138E56201FADC8268A8E74A0079180D9557A3897
0010 43B6F33BA06E05D210B4383F7129E4D8FE712CAA4F66497C554CD36DEC87014E
0011 975BA803D40C4F4554D886D88F23EA9166993924EC510D5057440B4E64E577C9
```

No `0012` was added. No P4 code, `.env`, Docker Compose, Volume, frozen TD,
or live-trading path changed. Human authorization is still required for the
PostgreSQL 17 verification retry; P5-05-05 must not start before that gate.

## P5-05-04-02-F Final Review Fixes

R31-A now uses a function-scoped direct-database Fixture. Each invocation
creates an identity-verified engine, explicitly resets the owned database to
`0001_baseline`, verifies the revision and absence of business tables, and
cleans up through the same verified baseline path. R31 itself repeats this
preparation before upgrading through `0010`, so it does not depend on a prior
test or on the database's starting revision.

R31-B now snapshots the complete normalized catalog description: tables,
columns and structured types, NUMERIC precision/scale, nullability, defaults,
primary keys, foreign keys and actions, unique constraints, CHECK expressions
and validation, and complete explicit index properties. The snapshot is
catalog-only, canonically JSON ordered, and is reread using a new connection
after the failed migration. The test verifies revision `0010`, SQLSTATE
`23514`, the named cost-basis finite constraint, no partial finite checks,
unchanged catalog, and retained `NaN` data.

Offline tests cover baseline preparation, head-to-baseline reset independence,
stable catalog ordering, and detection of column, foreign-key, unique,
CHECK-validation, and index drift. PostgreSQL execution remains
`NOT_VERIFIED`.
