# P4-06-07 Reproducibility and Result Integrity

## Scope

P4-06-07 verifies that the pure-Python Runner is reproducible across fresh
Python processes and that a result comparison does not rely only on final
equity. It adds no trading capability, persistence, API, broker, or live-order
path.

The verification boundary is:

```text
fixed in-memory fixture
  -> fresh Python process
  -> BacktestRunner
  -> BacktestRun / BacktestResult
  -> canonical result summary
  -> parent-process comparison
```

## Canonical serialization

`quant_core.backtesting.reproducibility` provides the small canonicalization
boundary used by the verification script and tests.

- `Decimal` values remain canonical strings and must be finite.
- Aware datetimes are normalized to UTC ISO-8601 strings; naive datetimes are
  rejected.
- Dates use ISO-8601 strings.
- Enums use their stable `.value`.
- `None` remains JSON `null`.
- Tuples and lists become ordered JSON arrays; business ordering is retained.
- Mapping keys must be strings and are sorted.
- Unicode is emitted with `ensure_ascii=True`, so output bytes are stable.
- Finite floats are accepted as floats; NaN and Infinity are rejected.
- Sets, frozensets, unsupported objects, and object representations are
  rejected to prevent process-dependent ordering or memory addresses.
- Timedeltas use signed integer microseconds as canonical strings.

The adapter does not replace the existing identity contracts. Existing
`BacktestConfig.canonical_json`, `BacktestRunIdentity.run_fingerprint`, and
`BacktestResult` digest logic remain authoritative for their historical
fields. The new summary is an audit projection, not a new result identity.

## Three identity roles

1. `Run Fingerprint` identifies normalized configuration and execution rules.
2. `Result Digest` identifies the approved normalized result content and also
   retains the existing run-fingerprint linkage.
3. `Result ID` identifies one execution record and is intentionally random per
   run. It is reported but excluded from cross-run equality.

The Runner now exposes accepted `ledger_entries` through the immutable
`BacktestRun` wrapper. This avoids widening `BacktestResult` while allowing
the audit adapter to compare ledger transitions directly. Portfolio snapshots
come from the valuation audits, and order lifecycle histories come from the
Runner execution/cancellation records.

## Compared result fields

The summary compares, independently of `result_id`:

- run fingerprint and result digest;
- engine and strategy-run identity;
- orders and order status history;
- fills;
- ledger entries;
- portfolio snapshots and valuation audits;
- event and daily equity curves;
- performance metrics;
- trade statistics;
- total commission, slippage, and full cost statistics;
- diagnostics and limitations.

This prevents two different transaction paths with coincidentally equal final
equity from being treated as identical.

## Cross-process verification

Run from the repository root:

```powershell
.venv\Scripts\python.exe scripts\verify_backtest_reproducibility.py
```

The script starts two independent child interpreters. Each child constructs a
fresh fixture strategy and input, runs the Runner, and emits exactly one
canonical JSON summary. The parent compares the summaries and prints a
machine-readable report. A mismatch or child failure returns a non-zero exit
code. The script does not use PostgreSQL, `.env`, network data, or a broker.

The report schema is versioned and contains:

- `schema_version` and `verification_status`;
- two run identity records;
- per-field comparison statuses;
- configuration variation observations;
- Python and engine environment metadata;
- explicit failure diagnostics.

Environment metadata is explanatory only. It is not included in the run
fingerprint or result digest.

## Configuration variation matrix

The script runs independent variants for:

- strategy parameters;
- data version and fixture bar content;
- commission model;
- slippage model;
- valuation freshness configuration;
- engine version;
- ledger policy version.

Every variant must change the run fingerprint. The report records which result
fields actually changed; it does not assume every configuration change must
alter every result field. Commission and slippage variants change the relevant
fills, costs, ledger transitions, curves, and metrics. Parameter, valuation,
engine, and ledger identity changes may change identity-linked digest content
without changing the fixture's trade path.

## Current verification result

The P4-06-07 tests execute the script as a real subprocess and assert that the
report is `passed`, all compared fields match across the two processes, the
result IDs differ, and all configured variation fingerprints change.

The executed report returned `verification_status: "passed"`. Both child
processes matched every comparison field, their Result IDs were distinct, and
all seven configured variation fingerprints changed. The full repository
validation was `126 passed, 2 skipped`; the skips were the existing PostgreSQL
integration tests because PostgreSQL was unavailable. The cross-process test
itself was not skipped.

## Compatibility and limitations

- No historical result is rewritten and no database migration is introduced.
- Existing fingerprint and digest semantics are not silently reinterpreted.
- The canonical summary is versioned separately as schema `1.0.0`.
- The fixture still uses the approved action-only strategy and does not add
  quantity-aware partial selling.
- Multi-instrument cash contention and composite multi-timeframe strategy
  decisions remain future acceptance work.
