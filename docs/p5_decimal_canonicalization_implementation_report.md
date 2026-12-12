# P5-05-05-03-02 — Decimal Validator and Canonical Persistence Serializer

## 1. Scope

The offline implementation is complete. This package adds pure-Python
validation, serialization and digest adapters only. It does not implement a
SQLAlchemy Repository, connect PostgreSQL, execute SQL, change ORM metadata or
change any P4/P5 existing identity path.

## 2. Implementation layout

- `backend/app/persistence/validation/financial_fields.py`
  - immutable `NUMERIC(38,10)` and `NUMERIC(12,6)` policies;
  - immutable 28-field registry with 4 nullable fields;
  - explicit sign policies, including Ledger `CONTEXT_REQUIRED` fields.
- `backend/app/persistence/validation/decimal.py`
  - strict Decimal-only input validation;
  - tuple-based exact representability without quantization or giant string
    expansion;
  - read-back validation with `PersistenceIntegrityError`.
- `backend/app/persistence/serialization/canonical.py`
  - `persistence-canonical-v1` typed envelope;
  - deterministic UTF-8 JSON bytes and defensive type/cycle/depth checks.
- `backend/app/persistence/identity/digest.py`
  - `persistence-identity-v1` domain-separated SHA-256 digest adapter;
  - length-prefixed version/domain/payload components.
- `scripts/verify_persistence_reproducibility.py`
  - Windows-compatible independent child-process verification.

## 3. Decimal policy and validation

Financial values require the exact built-in `Decimal` type, are finite, and
are checked against precision 38 and scale 10. The accepted integer boundary
is 28 digits; the exact positive maximum is
`9999999999999999999999999999.9999999999`, and the smallest non-zero value is
`0.0000000001`. Trailing zeroes and extreme-exponent zero values are accepted
when the field sign/null policy allows them. Non-zero values with excess scale
or precision are rejected before any database bind.

The BPS policy is independently available as precision 12, scale 6, with a
six-digit integer boundary. No current ORM BPS column was added.

Validation does not call `quantize()`, `normalize()`, or convert through
float. It uses Decimal tuple structure and does not depend on ambient
precision, rounding or traps. Business calculations and the TD-P5-034
partial-SELL `ROUND_HALF_EVEN` operation remain outside this generic
validator.

The four nullable fields are `paper_ledger_entries.sold_cost_basis` and the
three `risk_decisions` financial fields. Unknown table/column identities fail
closed.

## 4. Read-back and Ledger context

Read-back validation reuses the same finite, exact shape and sign checks but
maps violations to `PersistenceIntegrityError`. Expected values compare by
numeric Decimal equality, so legal trailing-zero differences do not appear as
financial changes. No original lexical Decimal representation is fabricated
after PostgreSQL has returned a numeric value.

Ledger signed fields remain `CONTEXT_REQUIRED`; the adapter does not infer
BUY/SELL/OPENING entry semantics or implement settlement. Cross-field and
cross-record invariants remain Account/Ledger service responsibilities.

## 5. Canonical serializer and identity

The serializer emits the exact root shape:

```json
{"schema":"persistence-canonical-v1","fields":{"amount":{"t":"decimal","v":"1"}}}
```

Object keys are sorted, arrays preserve order, strings are valid UTF-8 and
serialized with compact JSON and `ensure_ascii=True`. Decimal numeric identity
is finite fixed-point text with trailing zeroes removed and signed zero mapped
to `0`. Datetimes must be aware, are normalized to UTC, and use six explicit
fractional digits followed by `Z`. UUID, Enum, null, bool, integer, text, map
and list values have distinct type codes. Floats, non-string mapping keys,
naive datetimes, cycles, excessive depth, unsupported objects and invalid
Unicode are rejected.

The digest uses `persistence-identity-v1`, SHA-256, and explicit length
prefixes for serializer version, identity version, domain and canonical
payload bytes. It does not create or replace account-scoped command IDs,
Fill IDs, Attempt IDs or Ledger IDs.

Original evidence is preserved only when the caller supplies it as part of an
approved payload. The serializer cannot recover lexical Decimal spelling that
was already discarded upstream.

## 6. Compatibility

The existing P4 `canonicalize()`/`canonical_json()` and all existing P5 Fill,
Candidate, market-event, strategy, recovery and ledger identity paths remain
unchanged. The new serializer is not wired into those paths. P4 Golden,
Runner, canonical serialization and cross-process tests passed in the full
offline regression.

## 7. Verification evidence

This task's actual results:

- Decimal and canonical unit tests: `49 passed`.
- Persistence cross-process test: `1 passed`.
- Full Pytest: `538 passed, 54 skipped, 1 warning`.
- Skips: PostgreSQL integration, because the dedicated test URL was not set;
  status is `SKIPPED / NOT_VERIFIED`.
- Ruff: passed.
- Mypy `quant_core backend`: passed, 102 source files.
- Persistence cross-process script: passed.
- P4 cross-process reproducibility script: passed.
- Alembic head: `0011_numeric_finite_checks`.
- Migration SHA-256 comparison: all `0001`–`0011` files matched the baseline
  after normalizing working-tree CRLF to repository LF; Git tree content is
  unchanged.
- `git diff --check`: passed before commit.

The existing FastAPI/httpx deprecation warning remains non-fatal.

## 8. Remaining gates and status

- `P5-05-05-03-02: COMPLETED_FOR_OFFLINE_IMPLEMENTATION_SCOPE`
- `Decimal Validation: IMPLEMENTED_AND_UNIT_VERIFIED`
- `Financial Field Policy Coverage: 28/28`
- `Canonical Persistence Serializer: IMPLEMENTED_AND_UNIT_VERIFIED`
- `Persistence Identity Digest: IMPLEMENTED`
- `Persistence Cross-process Reproducibility: VERIFIED`
- `P4/P5 Digest Compatibility: VERIFIED_FOR_EXISTING_REGRESSION_SCOPE`
- `PostgreSQL Decimal Round-trip: NOT_VERIFIED`
- `SQLAlchemy Repository: NOT_STARTED`
- `PostgreSQL Runtime Fixture: DESIGN_APPROVED_NOT_IMPLEMENTED`
- `Durable Ledger: NOT_IMPLEMENTED`
- `Durable Account Transaction: NOT_VERIFIED`
- `Alembic Head: 0011_numeric_finite_checks`
- `Live Trading: DISABLED`

Open design gates remain original-evidence retention/schema sufficiency,
Repository implementation, PostgreSQL runtime verification and later durable
financial runtime work. No automatic transition to the next phase occurs.

## 9. P5-05-05-03-02-A final review amendment

R39–R45 are complete for the approved offline scope. The earlier verification
section is retained as historical evidence; final counts are recorded below.

- R39: read-back distinguishes omitted expected value, explicit SQL NULL and
  an expected Decimal. Invalid stored data is an integrity error; an invalid
  caller expectation is a validation error.
- R40: all 28 fields are exercised for exact scale, overflow, finite values,
  type rejection, zero/sign behavior and ORM nullability. Context metadata is
  explicit for account projections, reservations, ledger entry types and risk
  decisions.
- R41: storage-policy constructors reject malformed metadata and unknown
  versions while the financial registry accepts only the two approved
  production storage policies.
- R42: `persistence-decimal-v1` is bound one-to-one to
  `persistence-canonical-v1`; it is exposed in digest evidence without
  changing the existing v1 digest input or Golden output.
- R43: unstable/local Enum namespaces, unsupported Enum values, duplicate
  mapping keys and invalid timezone implementations fail closed with typed
  errors.
- R44: canonical payload bytes and complete domain-separated digest input are
  tested independently, including length prefixes, domain separation and
  version evidence.
- R45: independent child processes verify equivalent bytes/digests, changed
  content, changed array order and changed digest domain. The existing P4
  reproducibility check remains a separate gate.

The final focused Persistence tests are `150 passed`; PostgreSQL Decimal
round-trip remains `NOT_VERIFIED` because no dedicated PostgreSQL runtime was
used. No ORM, migration, database, P4 business code or existing P4/P5
identity path was modified. Original lexical Decimal evidence is preserved
only when supplied by the caller; it cannot be reconstructed from PostgreSQL
NUMERIC.
