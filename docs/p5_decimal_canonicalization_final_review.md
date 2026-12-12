# P5-05-05-03-02-A — Decimal Validation & Canonical Persistence Final Review

Status: `COMPLETED_FOR_OFFLINE_REVIEW_SCOPE`

This review records the R39–R45 fixes for the pure-Python persistence boundary.
It does not authorize SQLAlchemy Repository work, PostgreSQL writes, schema
changes, migration changes or durable financial runtime implementation.

## 1. Scope and safety boundary

The changed implementation is limited to:

- strict Decimal validation and read-back classification;
- immutable financial field policy metadata and the 28-field registry;
- typed canonical persistence serialization;
- persistence digest evidence and cross-process verification;
- focused unit/integration tests and documentation.

No ORM, Migration 0001–0011, PostgreSQL database, Docker resource, `.env`,
P4 business code or existing P4/P5 identity path was changed.

## 2. R39 — read-back expectation semantics

`validate_decimal_readback` now distinguishes three caller states:

1. expected value omitted: validate and return the actual stored Decimal/NULL;
2. explicit `None`: require an actual nullable SQL NULL;
3. explicit Decimal: validate the caller expectation and compare numeric value.

Invalid stored data is `PersistenceIntegrityError`. An invalid caller
expectation is `PersistenceValidationError`, so caller input errors cannot be
mistaken for database corruption. Legal trailing-zero differences compare by
Decimal numeric equality.

## 3. R40 — complete field matrix and context metadata

The immutable registry contains 28 financial fields: 24 non-nullable and 4
nullable. Every field is tested for excess scale, overflow, invalid types,
non-finite values, zero/sign behavior and ORM nullability.

Scalar sign checks remain intentionally separate from cross-record rules.
Explicit context metadata identifies account projections, cash reservations,
position reservations, ledger entry types and risk decisions. Context-required
ledger values are not incorrectly rejected merely because they are signed.

## 4. R41 — policy constructor validation

`NumericStoragePolicy` rejects malformed names, precision/scale metadata,
boolean-as-integer values and unknown policy versions. `FinancialFieldPolicy`
rejects malformed field identities, unsupported storage policies, invalid sign
policies, inconsistent context flags and invalid nullability metadata.

The production registry uses the frozen `NUMERIC(38,10)` policy. The approved
independent `NUMERIC(12,6)` BPS policy remains available for future reviewed
fields; no BPS column was added.

## 5. R42 — Decimal policy binding

The supported Decimal identity policy is `persistence-decimal-v1`. It is bound
one-to-one to `persistence-canonical-v1` for the supported offline serializer.
The policy version is exposed in `PersistenceDigest` evidence and unsupported
versions are rejected.

The existing `persistence-identity-v1` digest input bytes were not changed;
therefore the existing hard-coded Golden digest remains valid. The Decimal
policy evidence is metadata in this version, not an unreviewed addition to the
historical hash input.

## 6. R43 — canonical serializer rejection rules

The serializer fails closed for:

- local or `__main__` Enum namespaces and unsupported Enum value types;
- duplicate keys exposed by adversarial Mapping implementations;
- naive or invalid timezone-aware datetime implementations;
- cycles, unsupported values, floats and invalid UTF-8.

It preserves typed distinctions for NULL, bool, integer, Decimal, UUID, text,
date, datetime, Enum, mapping and ordered sequence. Depth 64 and 100000
Decimal expansion digits are defensive resource limits, not financial storage
limits.

## 7. R44 — canonical payload and digest evidence

The canonical payload is the compact UTF-8 JSON bytes of the typed envelope.
The complete SHA-256 input is a separate domain-separated envelope containing
length-prefixed serializer version, identity version, domain and payload.
Tests independently assert both byte layers, including domain separation and
length boundaries.

Original lexical Decimal evidence is preserved only if the caller supplies it
in an approved payload. PostgreSQL NUMERIC cannot reconstruct exponent spelling,
trailing-zero spelling or negative-zero lexical form after it is discarded.
This review does not invent a schema for that evidence.

## 8. R45 — cross-process reproducibility

The Windows-compatible script runs independent child processes with varied
hash seeds, Decimal contexts and timezone environment values. It verifies:

- equivalent mappings produce identical canonical bytes and digests;
- changed scalar content changes both;
- changed array order changes both;
- unchanged payload with a changed digest domain keeps payload bytes but changes
  the digest.

The P4 backtest reproducibility script remains a separate regression gate and
was not replaced by this persistence check.

## 9. Verification evidence

Final evidence for this review is recorded after the implementation changes:

- focused Persistence tests: `150 passed`;
- Persistence reproducibility script: passed;
- full Pytest: `638 passed, 54 skipped, 1 warning`; all PostgreSQL skips are
  `SKIPPED / NOT_VERIFIED` because no dedicated URL was configured;
- Ruff: passed;
- Mypy `quant_core backend`: passed, 102 source files;
- Persistence cross-process script: passed;
- P4 cross-process reproducibility: passed;
- Alembic head: `0011_numeric_finite_checks`;
- normalized historical Migration hashes: `11/11 MATCH` against `a05abbc`.

No skipped PostgreSQL test is counted as a pass.

## 10. Final status and remaining gates

- `P5-05-05-03-02-A: COMPLETED_FOR_OFFLINE_REVIEW_SCOPE`
- `Decimal Validation: VERIFIED_FOR_APPROVED_OFFLINE_SCOPE`
- `Financial Field Policy Coverage: 28/28`
- `Canonical Persistence Serializer: VERIFIED_FOR_APPROVED_OFFLINE_SCOPE`
- `Persistence Identity Digest: VERIFIED_FOR_APPROVED_OFFLINE_SCOPE`
- `Persistence Cross-process Reproducibility: VERIFIED`
- `P4/P5 Digest Compatibility: VERIFIED_FOR_EXISTING_REGRESSION_SCOPE`
- `PostgreSQL Decimal Round-trip: NOT_VERIFIED`
- `PostgreSQL Runtime Fixture: DESIGN_APPROVED_NOT_IMPLEMENTED`
- `P5-05-05-03-02: COMPLETED_FOR_OFFLINE_IMPLEMENTATION_SCOPE`
- `P5-05-05-05 Repository: NOT_STARTED`
- `Durable Ledger: NOT_IMPLEMENTED`
- `Durable Account Transaction: NOT_VERIFIED`
- `Live Trading: DISABLED`

The next work package requires separate authorization and must preserve the
P4/P5 identity boundary and the distinction between validation, domain
calculation and persistence serialization.
