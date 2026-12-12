# P5-05-05-03-01 — Decimal Validation and Canonical Serialization Design

## 1. Scope and current-state audit

This document is the design baseline for P5-05-05-03-02. It does not
implement a validator, serializer, Repository mapper, database write, or
migration.

The current implementation has three distinct layers:

| Layer | Current evidence | Compatibility rule |
| --- | --- | --- |
| P4 Backtest identity | `quant_core.backtesting.reproducibility.canonicalize()` and `canonical_json()`; `quant_core.backtesting.identity` hashes canonical JSON with SHA-256 | Frozen. Do not change Decimal formatting, field order, array order, or digest inputs. |
| P5 domain identities | Paper Fill, command, attempt and ledger identities use their own explicit contracts and deterministic content fields | Frozen per the P5 contracts and TD-P5-036/041. A new persistence serializer must not replace them. |
| P5 persistence boundary | ORM uses `NUMERIC(38,10)` for financial values, `NUMERIC(12,6)` for BPS, and finite-value checks; P5-05-05-02 provides DTOs, errors and UoW only | Validator and persistence serializer are not implemented. They are the next scoped package. |

The three concerns must remain separate:

1. **Exact representability** checks whether a supplied Decimal can be stored
   in the approved PostgreSQL typmod without changing its value.
2. **Business calculation** applies the already-approved account, cost-basis,
   commission and PnL rules under the application-owned Decimal context.
3. **Final persistence quantization** is an explicit boundary operation only
   where the frozen policy permits it. It is not an implicit repair step in a
   Repository mapper.

No change to P4/P5 historical Digest semantics is authorized by this design.

## 2. Decimal validation contract

### 2.1 Accepted input and finite-value rules

The persistence financial boundary accepts `Decimal` values produced by the
domain layer. It rejects `bool`, `float`, implicit string/number coercion and
all non-Decimal values unless a separate domain constructor has already
performed an explicit conversion. `Decimal('NaN')`, signaling NaN,
`Infinity`, and `-Infinity` are rejected before a database bind.

Validation must use a local context with precision 80, matching TD-P5-034,
and must not mutate or depend on the process-global Decimal context. The
validator must reject invalid sign/range/null combinations from the field
policy matrix and must return a Decimal, never a float.

### 2.2 `NUMERIC(38,10)` representability

For the approved financial columns, the exact storage domain is:

- at most 38 significant Decimal digits;
- at most 10 fractional digits;
- at most 28 integer digits when the value is non-zero;
- finite values only;
- a non-zero value below `0.0000000001` is not representable.

The positive maximum is
`9999999999999999999999999999.9999999999`; the negative boundary is its
negative. The validator examines the Decimal tuple and exponent rather than
using a float or relying on PostgreSQL to round. A value with more than ten
fractional digits is rejected, even if PostgreSQL would silently apply a
typmod conversion. A value exceeding precision is rejected. Zero is handled
by the field's sign policy; its persistence identity representation is
defined separately below.

The approved BPS mapping remains `NUMERIC(12,6)` whenever a BPS field is
introduced. Its exact representability and sign/range policy must be applied
by a field-specific validator; it must not be treated as a financial
`NUMERIC(38,10)` value by accident. No new BPS column or migration is part of
this task.

### 2.3 Rounding and quantization

There is no implicit rounding in validation, mapping, Repository insertion,
or read-back. The only currently approved financial rounding is the
TD-P5-034 partial-SELL cost-basis allocation at scale 10 using
`ROUND_HALF_EVEN`; its residual remains in the remaining cost basis. A full
close assigns the remaining basis and writes exact zero quantity and basis.

The future implementation must expose separate operations with separate
names and tests for:

- `validate_exact(value, field_policy)` — no value change;
- domain calculation — uses the local precision-80 context;
- `quantize_for_persistence(value, field_policy)` — explicit, versioned and
  only callable where the policy authorizes quantization.

The persistence layer stores the already-calculated domain result. It does
not recalculate moving weighted average cost, reservations, commissions,
PnL, or ledger effects.

### 2.4 Versioned policy identity

The implementation must carry a stable policy identity, initially proposed as
`persistence-decimal-v1`, in validator/serializer metadata and any new
persistence digest that depends on it. Version changes are compatibility
events, not silent formatting changes. This label is a design identifier; it
does not amend TD-P5-034 and does not authorize a schema change.

## 3. Decimal identity contract

Numeric equality and identity equality are different:

- `Decimal('1.0') == Decimal('1.00')` is true as a numeric comparison.
- Existing P4 canonical serialization currently emits `"1.0"` and
  `"1.00"` differently, so they are not interchangeable in an existing P4
  Digest input.
- A new persistence identity may normalize trailing fractional zeroes and
  signed zero, but only under an explicit versioned policy.

For `persistence-decimal-v1`, the proposed numeric identity string is finite,
fixed-point, non-exponential, with trailing fractional zeroes removed and
all zero values represented as `"0"`. A negative sign is retained only for a
non-zero value. This representation is for new persistence identity
comparison; it must not be applied globally to P4, Paper Fill IDs, command
IDs, attempt IDs, ledger IDs, Run Fingerprints, Candidate Digests, or Result
Digests.

If exact lexical evidence matters for an immutable command or attempt, the
original evidence representation must be retained in the versioned payload
or audit evidence separately from the normalized numeric identity. PostgreSQL
`NUMERIC` alone cannot reconstruct exponent spelling, trailing zeroes, or a
negative-zero lexical form.

Changing the persistence policy version requires a versioned identity domain.
Old and new digests must not be compared as if they used the same canonical
contract. No global Decimal formatter change is permitted.

## 4. Canonical persistence serialization contract

The new serializer is independent of the P4 serializer and existing P5
identity builders. The proposed implementation identity is
`persistence-canonical-v1`.

### 4.1 Canonical bytes

The canonical payload bytes are exactly the UTF-8 bytes of the canonical JSON
document, with no BOM, newline, or surrounding whitespace. The document contains the
serializer version and a deterministic field map. Object keys are sorted by
Unicode code point; arrays retain their declared order. JSON uses compact
separators and `ensure_ascii=True`. The lowercase hexadecimal SHA-256 digest
is the output representation. For `persistence-identity-v1`, the complete
SHA-256 input is a domain-separated envelope containing length-prefixed
serializer version, identity version, domain and canonical payload bytes. The
digest is over that complete input, not over the payload bytes alone.

The serializer must use the following typed envelope so that `null`, `bool`,
integer, text, UUID, Decimal, date and UTC datetime do not collide merely
because a JSON representation looks similar:

```json
{"schema":"persistence-canonical-v1","fields":{"amount":{"t":"decimal","v":"1"}}}
```

The exact recursive rules are:

- the root is an object with exactly `schema` and `fields`;
- `fields` is a lexicographically sorted map from declared field name to one
  typed value object;
- scalar values use `{"t": <type-code>, "v": <canonical-value>}`;
- nested maps use `{"t":"map","v":[[<key>,<typed-value>],...]}` with
  pairs sorted by key; nested sequences use
  `{"t":"list","v":[<typed-value>,...]}`;
- the JSON bytes use UTF-8, compact separators, `ensure_ascii=True`,
  `sort_keys=True`, no BOM and no trailing newline;
- the canonical payload bytes are exactly those bytes; the persistence digest
  additionally applies the versioned, length-prefixed identity envelope above.

The observable scalar rules are:

| Value | Required encoding rule |
| --- | --- |
| `null` | Explicit null type; never omitted because it is falsey |
| `bool` | Boolean type, distinct from integer |
| integer | Base-10 JSON integer; no float conversion |
| `Decimal` | Validated finite policy-v1 fixed-point string |
| UUID | Lowercase canonical textual UUID with UUID type |
| text | UTF-8/JSON string with text type; no trimming |
| UTC datetime | Aware UTC only, `isoformat(timespec="microseconds")` with `+00:00` replaced by `Z`; sub-microsecond values are impossible in the Python input |
| date | ISO calendar date with date type |
| enum | Stable explicit enum value plus its declared type/namespace |
| mapping | String keys, sorted deterministically |
| sequence | Ordered array; unordered sets are rejected |

Financial values must never pass through float. Unsupported objects,
unordered collections, naive datetimes, non-finite numbers, current time,
random values, Python `hash()` and `repr(object)` are rejected.

The serializer's `MAX_CANONICAL_DEPTH` (64) and
`MAX_CANONICAL_DECIMAL_DIGITS` (100000) are defensive resource limits for
canonical serialization. They are not replacements for the financial
`NUMERIC(38,10)`/`NUMERIC(12,6)` storage policies.

### 4.2 Boundaries with existing serializers

The following must not be merged:

1. P4 `canonicalize()`/`canonical_json()` remains the source of existing
   backtest identity compatibility.
2. P5 domain identity functions remain responsible for their frozen Fill,
   command, attempt and ledger scopes.
3. The persistence serializer is for new persistence content digests,
   immutable DTO payloads and mapper evidence only, with its own version.

An adapter may reuse tested low-level behavior, but it must not silently
change Decimal scale, datetime precision, enum scope, field set, or byte
layout in an existing identity.

## 5. Compatibility matrix

| Input/scenario | Persistence v1 behavior | Existing P4/P5 behavior |
| --- | --- | --- |
| `Decimal("1.0")` | Exact storage; identity string `"1"` | P4 canonical string remains `"1.0"` |
| `Decimal("1.00")` | Exact storage; identity string `"1"`; evidence may retain source form | P4 canonical string remains `"1.00"` |
| `Decimal("0")` | Exact storage; identity string `"0"` | Existing digest input unchanged |
| `Decimal("-0")` | Exact storage if field allows zero; identity string `"0"` | Existing digest input unchanged |
| 10 fractional digits | Accepted when all other limits fit | Existing domain rules unchanged |
| More than 10 fractional digits | Rejected unless an explicitly approved domain quantization occurs before persistence | No global change |
| 38 significant digits at the representable boundary | Accepted if integer/scale limits fit exactly | Existing digest input unchanged |
| More than NUMERIC precision | Rejected before bind | Existing digest input unchanged |
| NaN / Infinity | Rejected | Existing P4 finite checks remain unchanged |
| Different processes | Same persistence bytes and digest for the same v1 typed values | Existing P4 cross-process behavior must remain unchanged |
| Different environments | Same result when the same UTF-8/version/policy inputs are supplied | No environment-dependent identity allowed |

## 6. Golden and regression test strategy

Historical tests are compatibility gates and must not be rewritten:

- P4 Golden, Runner, Canonical Serialization and cross-process
  reproducibility tests must pass with their existing expected values.
- Existing P5 Fill, command, attempt, ledger and identity tests must pass
  unchanged.

The future 03-02 unit suite must add:

1. all 28 financial field policies, finite/non-finite values, null and sign
   rules;
2. exact scale-10 boundaries, over-scale values, precision overflow and
   scientific-notation input;
3. bool/float/non-Decimal rejection and local-context isolation;
4. `1.0`/`1.00`, `0`/`-0`, and original-evidence preservation;
5. Decimal, datetime, UUID, enum, null, mapping and sequence type separation;
6. unsupported/naive/non-finite values and stable UTF-8 bytes;
7. policy/version changes producing distinct new persistence digests;
8. two-process and two-environment digest equality;
9. read-back mismatch as `PersistenceIntegrityError`, never silent repair;
10. proof that P4/P5 identity outputs remain byte-for-byte unchanged.

PostgreSQL round-trip tests belong to a later Repository package and must not
be replaced by offline tests. When PostgreSQL is unavailable, those tests
remain `SKIPPED / NOT_VERIFIED`.

## 7. 03-02 implementation boundary

The next implementation package may add pure Python modules analogous to:

- `backend/app/persistence/validation/decimal.py`
- `backend/app/persistence/serialization/canonical.py`
- focused unit tests under `tests/unit/`.

It may not add ORM columns, alter migrations 0001–0011, create 0012, write to
PostgreSQL, or change P4/P5 identity behavior. Any requirement to persist
original lexical Decimal evidence that is not already represented by an
existing JSON/text field is a separate schema decision and is not authorized
here.

## 8. Open design questions

The following are intentionally not silently decided by this review:

- whether every immutable payload stores original Decimal lexical evidence or
  only selected command/attempt/fill/ledger evidence;
- final production names for the Decimal and serializer policy versions;
- whether any future schema needs an additive evidence field.

The v1 envelope and datetime rule above are the recommended implementation
baseline; 03-02 must freeze them in tests and obtain the normal implementation
approval before any Repository consumes the serializer. No existing frozen TD
is changed by leaving the evidence-retention and schema questions open.

## 9. Status

- `P5-05-05-03-01: COMPLETED_FOR_DESIGN_REVIEW_SCOPE`
- `Decimal Validation Implementation: IMPLEMENTED_FOR_OFFLINE_SCOPE`
- `Canonical Persistence Serializer: IMPLEMENTED_FOR_OFFLINE_SCOPE`
- `P4/P5 Digest Compatibility: VERIFIED_FOR_EXISTING_REGRESSION_SCOPE`
- `P5-05-05-03-02: COMPLETED_FOR_OFFLINE_IMPLEMENTATION_SCOPE`
- `Durable Repository: NOT_IMPLEMENTED`
- `Live Trading: DISABLED`
