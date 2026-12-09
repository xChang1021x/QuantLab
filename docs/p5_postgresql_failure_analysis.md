# P5-05-04-02-D PostgreSQL Failure Evidence Analysis

Status: `COMPLETED` for evidence classification and corrective design only.

This document analyses the real PostgreSQL evidence without modifying ORM
models, migrations `0001`–`0010`, database data, test expectations, `.env`, or
P4 code. The historical result `15 passed, 4 failed, 402 deselected` is
retained in `docs/p5_postgresql_actual_verification_report.md`.

## 1. Evidence boundary

Baseline reviewed: current HEAD `d18d27f` on
`codex/p5-01-paper-trading-architecture`. The isolated Harness used
PostgreSQL 17, SQLAlchemy 2.1.9, Alembic 1.20.1, Psycopg 3.3.9 and Python
3.12.6. Temporary resources were random, loopback-only, Volume-free and
ownership-checked. No temporary container remained after each attempt.

The detailed diagnostic rerun selected only the Schema Parity test and emitted
all 65 paths. The 65 paths are not 65 independent database defects: they are
21 CHECK-expression representations, 22 UTC timestamp type representations,
21 generated primary-key names, and one partial-index predicate
representation.

Primary classification totals:

| Classification | Count |
| --- | ---: |
| `NORMALIZATION_DEFECT` | 65 |
| `ACTUAL_SCHEMA_DRIFT` | 0 |
| `ORM_DEFINITION_DEFECT` | 0 |
| `INSPECTION_DEFECT` | 0 |
| `UNRESOLVED` | 0 |

Semantic review indicates all 65 are semantically equivalent candidates, but
they remain test failures until the normalizer proves that equivalence. They
are therefore counted under `NORMALIZATION_DEFECT`, not silently ignored.

Legend for the complete list below:

- `TRIM`: PostgreSQL renders `trim(x)` as `trim(both from x)`.
- `ANY`: PostgreSQL renders `IN (...)` as `= ANY (ARRAY[...])`.
- `PAREN`: PostgreSQL preserves/canonicalizes boolean grouping differently;
  SQL precedence was reviewed before classifying it as equivalent.
- `UTC`: ORM `DateTime(timezone=True)` is represented as `DATETIME`, while the
  PostgreSQL Inspector renders the migration's `TIMESTAMP WITH TIME ZONE` as
  `TIMESTAMP` in the current type formatter.
- `PK`: SQLAlchemy metadata leaves the primary-key constraint name unset;
  PostgreSQL assigns the conventional `<table>_pkey` name.
- `PRED`: PostgreSQL returns the partial predicate with one outer pair of
  parentheses.

## 2. Complete R23 difference list

For every row, Expected and Actual are the normalized forms observed in the
diagnostic run. The proposed fix is to improve normalization and comparison
evidence, not to alter the database definition.

| ID | Table | Component | Expected → Actual | Classification | Proposed fix |
| ---: | --- | --- | --- | --- | --- |
| 1 | instruments | CHECK | `TRIM` | NORMALIZATION_DEFECT | Normalize `trim(both from ...)` |
| 2 | instruments | columns | `UTC` | NORMALIZATION_DEFECT | Normalize timezone-aware timestamp type |
| 3 | instruments | PK name | `None` → `instruments_pkey` | NORMALIZATION_DEFECT | Treat generated PK names as equivalent when ORM name is unset |
| 4 | market_data_events | CHECK | `TRIM` | NORMALIZATION_DEFECT | Normalize `trim` rendering |
| 5 | market_data_events | columns | `UTC` | NORMALIZATION_DEFECT | Normalize timezone-aware timestamp type |
| 6 | market_data_events | PK name | `None` → `market_data_events_pkey` | NORMALIZATION_DEFECT | Normalize generated PK name |
| 7 | paper_account_snapshots | CHECK | `TRIM` | NORMALIZATION_DEFECT | Normalize `trim` rendering |
| 8 | paper_account_snapshots | columns | `UTC` | NORMALIZATION_DEFECT | Normalize timezone-aware timestamp type |
| 9 | paper_account_snapshots | PK name | `None` → `paper_account_snapshots_pkey` | NORMALIZATION_DEFECT | Normalize generated PK name |
| 10 | paper_accounts | CHECK | `TRIM`, `ANY`, `PAREN` | NORMALIZATION_DEFECT | Canonicalize expressions with precedence-aware parser/normalizer |
| 11 | paper_accounts | columns | `UTC` | NORMALIZATION_DEFECT | Normalize timezone-aware timestamp type |
| 12 | paper_accounts | PK name | `None` → `paper_accounts_pkey` | NORMALIZATION_DEFECT | Normalize generated PK name |
| 13 | paper_cash_reservations | CHECK | `TRIM`, `ANY`, `PAREN` | NORMALIZATION_DEFECT | Canonicalize expressions |
| 14 | paper_cash_reservations | columns | `UTC` | NORMALIZATION_DEFECT | Normalize timezone-aware timestamp type |
| 15 | paper_cash_reservations | PK name | `None` → `paper_cash_reservations_pkey` | NORMALIZATION_DEFECT | Normalize generated PK name |
| 16 | paper_command_attempt_events | CHECK | `TRIM`, `ANY`, `PAREN` | NORMALIZATION_DEFECT | Canonicalize expressions |
| 17 | paper_command_attempt_events | columns | `UTC` | NORMALIZATION_DEFECT | Normalize timezone-aware timestamp type |
| 18 | paper_command_attempt_events | PK name | `None` → `paper_command_attempt_events_pkey` | NORMALIZATION_DEFECT | Normalize generated PK name |
| 19 | paper_command_records | CHECK | `TRIM`, `ANY`, `PAREN` | NORMALIZATION_DEFECT | Canonicalize expressions |
| 20 | paper_command_records | columns | `UTC` | NORMALIZATION_DEFECT | Normalize timezone-aware timestamp type |
| 21 | paper_command_records | PK name | `None` → `paper_command_records_pkey` | NORMALIZATION_DEFECT | Normalize generated PK name |
| 22 | paper_fills | CHECK | `TRIM`, `ANY`, `PAREN` | NORMALIZATION_DEFECT | Canonicalize expressions |
| 23 | paper_fills | columns | `UTC` | NORMALIZATION_DEFECT | Normalize timezone-aware timestamp type |
| 24 | paper_fills | PK name | `None` → `paper_fills_pkey` | NORMALIZATION_DEFECT | Normalize generated PK name |
| 25 | paper_ledger_entries | CHECK | `ANY`, `PAREN` | NORMALIZATION_DEFECT | Canonicalize `IN`/`ANY` and grouping |
| 26 | paper_ledger_entries | columns | `UTC` | NORMALIZATION_DEFECT | Normalize timezone-aware timestamp type |
| 27 | paper_ledger_entries | indexes | `entry_type = 'opening_cash'` → `(entry_type = 'opening_cash')` | NORMALIZATION_DEFECT | Strip only semantically outer predicate parentheses |
| 28 | paper_ledger_entries | PK name | `None` → `paper_ledger_entries_pkey` | NORMALIZATION_DEFECT | Normalize generated PK name |
| 29 | paper_order_status_history | CHECK | `TRIM`, `ANY` | NORMALIZATION_DEFECT | Canonicalize expressions |
| 30 | paper_order_status_history | columns | `UTC` | NORMALIZATION_DEFECT | Normalize timezone-aware timestamp type |
| 31 | paper_order_status_history | PK name | `None` → `paper_order_status_history_pkey` | NORMALIZATION_DEFECT | Normalize generated PK name |
| 32 | paper_orders | CHECK | `TRIM`, `ANY`, `PAREN` | NORMALIZATION_DEFECT | Canonicalize expressions |
| 33 | paper_orders | columns | `UTC` | NORMALIZATION_DEFECT | Normalize timezone-aware timestamp type |
| 34 | paper_orders | PK name | `None` → `paper_orders_pkey` | NORMALIZATION_DEFECT | Normalize generated PK name |
| 35 | paper_position_reservations | CHECK | `TRIM`, `ANY`, `PAREN` | NORMALIZATION_DEFECT | Canonicalize expressions |
| 36 | paper_position_reservations | columns | `UTC` | NORMALIZATION_DEFECT | Normalize timezone-aware timestamp type |
| 37 | paper_position_reservations | PK name | `None` → `paper_position_reservations_pkey` | NORMALIZATION_DEFECT | Normalize generated PK name |
| 38 | paper_positions | columns | `UTC` | NORMALIZATION_DEFECT | Normalize timezone-aware timestamp type |
| 39 | paper_positions | PK name | `None` → `paper_positions_pkey` | NORMALIZATION_DEFECT | Normalize generated PK name |
| 40 | paper_strategy_positions | columns | `UTC` | NORMALIZATION_DEFECT | Normalize timezone-aware timestamp type |
| 41 | paper_strategy_positions | PK name | `None` → `paper_strategy_positions_pkey` | NORMALIZATION_DEFECT | Normalize generated PK name |
| 42 | recovery_checkpoints | CHECK | `TRIM`, `ANY` | NORMALIZATION_DEFECT | Canonicalize expressions |
| 43 | recovery_checkpoints | columns | `UTC` | NORMALIZATION_DEFECT | Normalize timezone-aware timestamp type |
| 44 | recovery_checkpoints | PK name | `None` → `recovery_checkpoints_pkey` | NORMALIZATION_DEFECT | Normalize generated PK name |
| 45 | risk_decisions | CHECK | `TRIM`, `ANY`, `PAREN` | NORMALIZATION_DEFECT | Canonicalize expressions |
| 46 | risk_decisions | columns | `UTC` | NORMALIZATION_DEFECT | Normalize timezone-aware timestamp type |
| 47 | risk_decisions | PK name | `None` → `risk_decisions_pkey` | NORMALIZATION_DEFECT | Normalize generated PK name |
| 48 | risk_events | CHECK | `TRIM`, `ANY`, `PAREN` | NORMALIZATION_DEFECT | Canonicalize expressions |
| 49 | risk_events | columns | `UTC` | NORMALIZATION_DEFECT | Normalize timezone-aware timestamp type |
| 50 | risk_events | PK name | `None` → `risk_events_pkey` | NORMALIZATION_DEFECT | Normalize generated PK name |
| 51 | strategies | CHECK | `TRIM` | NORMALIZATION_DEFECT | Normalize `trim` rendering |
| 52 | strategies | columns | `UTC` | NORMALIZATION_DEFECT | Normalize timezone-aware timestamp type |
| 53 | strategies | PK name | `None` → `strategies_pkey` | NORMALIZATION_DEFECT | Normalize generated PK name |
| 54 | strategy_runs | CHECK | `TRIM`, `ANY` | NORMALIZATION_DEFECT | Canonicalize expressions |
| 55 | strategy_runs | columns | `UTC` | NORMALIZATION_DEFECT | Normalize timezone-aware timestamp type |
| 56 | strategy_runs | PK name | `None` → `strategy_runs_pkey` | NORMALIZATION_DEFECT | Normalize generated PK name |
| 57 | strategy_runtime_checkpoints | CHECK | `TRIM` | NORMALIZATION_DEFECT | Normalize `trim` rendering |
| 58 | strategy_runtime_checkpoints | columns | `UTC` | NORMALIZATION_DEFECT | Normalize timezone-aware timestamp type |
| 59 | strategy_runtime_checkpoints | PK name | `None` → `strategy_runtime_checkpoints_pkey` | NORMALIZATION_DEFECT | Normalize generated PK name |
| 60 | system_events | CHECK | `TRIM`, `PAREN` | NORMALIZATION_DEFECT | Canonicalize expressions |
| 61 | system_events | columns | `UTC` | NORMALIZATION_DEFECT | Normalize timezone-aware timestamp type |
| 62 | system_events | PK name | `None` → `system_events_pkey` | NORMALIZATION_DEFECT | Normalize generated PK name |
| 63 | trading_sessions | CHECK | `TRIM`, `ANY` | NORMALIZATION_DEFECT | Canonicalize expressions |
| 64 | trading_sessions | columns | `UTC` | NORMALIZATION_DEFECT | Normalize timezone-aware timestamp type |
| 65 | trading_sessions | PK name | `None` → `trading_sessions_pkey` | NORMALIZATION_DEFECT | Normalize generated PK name |

No VARCHAR/CHAR/TEXT mismatch, NUMERIC precision/scale mismatch, FK action
mismatch, unique-constraint mismatch, index key-order mismatch, direction
mismatch or index-uniqueness mismatch was reported. The partial-index
predicate was the one index representation defect at ID 27.

## 3. R24 Financial Numeric Inventory

Static ORM and migration inspection found 28 mapped NUMERIC fields across 10
tables. Every mapped field is `NUMERIC(38,10)`; no actual mapped column uses
`NUMERIC(12,6)`. `bps_numeric()` exists as an unused type helper and is not a
database column. All fields are `NOT NULL` except `paper_ledger_entries.sold_cost_basis`
and the three nullable `risk_decisions` numeric fields.

| Table | Fields | Existing semantic bounds |
| --- | --- | --- |
| paper_accounts | `cash_balance`, `total_reserved_cash` | both nonnegative; reserved cash ≤ cash |
| paper_account_snapshots | `cash_balance`, `total_reserved_cash` | both nonnegative; reserved cash ≤ cash |
| paper_cash_reservations | `original_amount`, `remaining_amount` | original > 0; remaining in [0, original]; terminal status rules |
| paper_position_reservations | `original_quantity`, `remaining_quantity` | original > 0; remaining in [0, original]; terminal status rules |
| paper_orders | `quantity` | > 0 |
| paper_fills | `reference_price`, `execution_price`, `quantity`, `commission` | prices/quantity > 0; commission ≥ 0 |
| paper_ledger_entries | `quantity_delta`, `cash_delta`, `fee_delta`, `realized_pnl_delta`, `cost_basis_delta`, `sold_cost_basis` | fee ≥ 0; entry-type sign/identity/nonzero rules; sold basis nullable |
| paper_positions | `quantity`, `reserved_quantity`, `cost_basis` | quantity/cost ≥ 0; reserved quantity in [0, quantity]; zero quantity implies zero basis |
| paper_strategy_positions | `quantity`, `reserved_quantity`, `cost_basis` | same position bounds |
| risk_decisions | `quantity`, `execution_price`, `notional` | nullable; approved input completeness; quantity/price > 0 and notional ≥ 0 when present |

The real test demonstrated that PostgreSQL accepted `NUMERIC` NaN for the
account cash path. Positive and negative Infinity were rejected by the
existing tested path. This does not establish a finite-value guarantee for all
28 fields.

### Proposed corrective revision (design only)

Proposed revision: `0011_numeric_finite_checks`, down revision
`0010_operational_indexes`. It requires human approval and is not created in
this task.

Propose one named CHECK per numeric column, for 28 proposed checks:
`ck_<table>_<column>_finite`. For non-null fields:

```sql
<column> NOT IN ('NaN'::numeric, 'Infinity'::numeric, '-Infinity'::numeric)
```

For nullable fields, preserve NULL semantics with:

```sql
<column> IS NULL OR <column> NOT IN
('NaN'::numeric, 'Infinity'::numeric, '-Infinity'::numeric)
```

The existing sign, range, status and identity checks remain unchanged. Upgrade
must first detect existing invalid values and fail rather than silently delete,
rewrite or round financial data. Downgrade drops only the 28 new checks. ORM
metadata must add the same checks before parity is revalidated.

This database guard does not replace Repository validation: `Decimal.is_finite`,
precision, scale, overflow, explicit rounding policy and canonical Decimal
serialization remain required. TD-P5-034 is not changed.

## 4. R25 Opening Cash diagnostics

The original failing fixture did not isolate the target partial index. The
second Opening Cash row reused `ledger_sequence=2`, already occupied by the
first BUY ledger row, so PostgreSQL correctly reported:

```text
UniqueViolation, SQLSTATE 23505,
constraint_name=uq_ledger_account_sequence,
table_name=paper_ledger_entries, schema_name=public
```

The diagnostic fixture was corrected in-memory only to use an unused sequence.
The target then reported:

```text
UniqueViolation, SQLSTATE 23505,
constraint_name=uq_ledger_one_opening_cash_per_account,
table_name=paper_ledger_entries, schema_name=public
```

Catalog and migration evidence identify the target as a unique index on
`paper_ledger_entries(account_id)` with predicate
`entry_type = 'opening_cash'`. The corrected diagnostic proves the first
Opening Cash succeeds and the second same-account Opening Cash is rejected by
the intended index. The final test design must additionally prove different
accounts can each create Opening Cash and non-Opening Cash entries are not
blocked by this predicate.

Root cause: `FIXTURE_DEFECT`, not a database or driver diagnostic defect.

## 5. R26 Runtime Checkpoint diagnostics

The original negative row reused `checkpoint_id='checkpoint-2'`, already
inserted by the positive setup row. PostgreSQL correctly reported:

```text
UniqueViolation, SQLSTATE 23505,
constraint_name=strategy_runtime_checkpoints_pkey,
table_name=strategy_runtime_checkpoints, schema_name=public
```

With a fresh checkpoint ID and the same `(strategy_run_id, history_sequence)`,
PostgreSQL reported:

```text
UniqueViolation, SQLSTATE 23505,
constraint_name=uq_runtime_checkpoints_run_history,
table_name=strategy_runtime_checkpoints, schema_name=public
```

The catalog/migration definition is a unique constraint on
`(strategy_run_id, history_sequence)`. Root cause: `FIXTURE_DEFECT`; no
exception-unwrapping or PostgreSQL diagnostic defect was found.

Required regression matrix:

1. Same strategy run and different history sequences succeed.
2. Same strategy run and same history sequence fail on
   `uq_runtime_checkpoints_run_history`.
3. Different strategy runs may reuse a history sequence.
4. Duplicate checkpoint ID fails on the primary key independently.
5. Reversed watermarks fail on `ck_runtime_checkpoint_watermark_order`.

## 6. Corrective implementation order

1. Approve the 0011 finite-value scope and 28 constraint names.
2. Correct the two integration fixtures so each negative case isolates its
   intended index/constraint.
3. Improve Schema normalization for timezone-aware timestamps, generated PK
   names, `trim`, `IN`/`ANY`, boolean grouping and partial predicates.
4. Add no-DB unit tests for each normalization rule and numeric inventory.
5. Implement ORM checks and the approved 0011 migration in a separate task.
6. Run offline migration checks and then the isolated PostgreSQL Harness.
7. Re-run full PostgreSQL parity, NUMERIC and transaction evidence.

## 7. Proposed file changes for a later approved implementation

- `tests/integration/p5_postgresql_support.py`: semantic normalizer and
  complete catalog comparison.
- `tests/integration/test_p5_postgresql_schema_constraints.py`: isolated R25/R26
  fixtures and finite-value cases.
- `backend/app/db/models/common.py` and affected model modules: approved finite
  checks only.
- `migrations/versions/0011_numeric_finite_checks.py`: new migration only after
  approval.
- `tests/unit/test_p5_alembic_migrations.py`: 0011 ownership and downgrade
  order tests.

No such implementation was made in P5-05-04-02-D.

## 8. Remaining decisions and status

Human approval is required for the 0011 revision, all 28 constraint names, the
ORM synchronization, the corrected integration fixture assertions and the
normalizer changes. Existing 0001–0010 history remains unchanged.

P5-05-04-02-D Failure Analysis: `COMPLETED`.
P5-05-04-02-B PostgreSQL Integration: `FAILED`, pending corrective
implementation.
P5-05-04: `NOT_CLOSED`.
P5-05-05: `NOT_STARTED`.
Live Trading: `DISABLED`.

## 9. P5-05-04-02-E corrective implementation

The human-approved offline corrective scope is complete. A new independent
revision `0011_numeric_finite_checks` adds the 28 fixed finite-value checks and
the ORM metadata mirrors them. The parity harness now normalizes semantic
equivalents and reports unknown explicit indexes. R25 and R26 use distinct
identities so their negative assertions reach the intended unique rules.

Historical migrations `0001`–`0010` were not modified; their pre-change SHA-256
inventory was recorded before implementation. No Docker resource, PostgreSQL
database, `.env`, Volume, P4 code, or production database was touched.

P5-05-04-02-E is `COMPLETED_FOR_OFFLINE_SCOPE`. Alembic head is
`0011_numeric_finite_checks`. Corrected PostgreSQL verification is
`NOT_VERIFIED`; P5-05-04 remains `NOT_CLOSED` and P5-05-05 remains
`NOT_STARTED`.
