# P5-05-05 Financial Persistence Validation and Canonical Serialization

Status: `OFFLINE_VALIDATION_IMPLEMENTED — POSTGRESQL ROUND-TRIP NOT_VERIFIED`
Frozen source: TD-P5-034, TD-P5-035, TD-P5-036 and TD-P5-040.

## 1. Financial storage contract

The current 22-table ORM metadata contains 28 financial `NUMERIC(38,10)`
columns. The repository validator must reject a value before binding it to
PostgreSQL when it is not an exact permitted representation. PostgreSQL
typmod conversion must never be used as an input-validation mechanism.

| Policy | Frozen rule |
| --- | --- |
| Python type | `Decimal` only for financial values; `bool` and `float` are rejected |
| Local calculation context | Application-owned `localcontext(prec=80)` where domain calculations require it |
| Storage | `NUMERIC(38,10)` for the 28 listed fields; `NUMERIC(12,6)` for approved BPS values if introduced |
| Finite values | Reject NaN, sNaN, +Infinity and -Infinity before SQL binding |
| Scale | At most 10 fractional digits for `NUMERIC(38,10)`; trailing zeros are allowed |
| Rounding | No implicit Repository rounding; only TD-approved partial SELL allocation uses `ROUND_HALF_EVEN` |
| Overflow | Reject before bind with a typed validation error; never rely on SQLSTATE 22003 after typmod conversion |
| Read-back | Require finite Decimal, approved scale/range and field sign policy; unexpected DB facts raise integrity failure |
| Null | Accepted only by the four nullable fields listed below and only when their business state permits it |
| Signed zero | Canonical financial identity normalizes `-0` to numeric zero unless a future identity decision says otherwise |

There is no BPS column in the current 22-table ORM model. Any future BPS
column must use the frozen `NUMERIC(12,6)` policy and a separately reviewed
field contract; it must not be added by this task.

## 2. Complete 28-field policy matrix

`N` means non-null and `Y` means nullable. “Exact” means the value has no more
than ten fractional digits and its coefficient fits the 38-digit precision
before binding. Financial calculations must be completed in the domain layer;
the validator only checks the result.

| # | Table.column | Domain meaning | Null | Sign policy | Persistence rule / owner |
| ---: | --- | --- | :---: | --- | --- |
| 1 | `paper_account_snapshots.cash_balance` | Account cash projection | N | `>= 0` | Exact finite; projection verifier |
| 2 | `paper_account_snapshots.total_reserved_cash` | Cash held by active reservations | N | `>= 0`, `<= cash_balance` | Exact finite; account projection |
| 3 | `paper_accounts.cash_balance` | Current USD cash | N | `>= 0` | Exact finite; Account Writer transaction |
| 4 | `paper_accounts.total_reserved_cash` | Current total cash reservation | N | `>= 0`, `<= cash_balance` | Exact finite; Account Writer transaction |
| 5 | `paper_cash_reservations.original_amount` | BUY reservation amount | N | `> 0` | Exact finite; acceptance transaction |
| 6 | `paper_cash_reservations.remaining_amount` | Unconsumed BUY reservation | N | `>= 0`, `<= original_amount` | Exact finite; versioned lifecycle mutation |
| 7 | `paper_fills.reference_price` | Bid/Ask reference price | N | `> 0` | Exact finite; copy from decision, do not recalculate |
| 8 | `paper_fills.execution_price` | Slippage-adjusted candidate price | N | `> 0` | Exact finite; copy once, no second slippage |
| 9 | `paper_fills.quantity` | Full v1 Fill quantity | N | `> 0` | Exact finite; equal to order quantity |
| 10 | `paper_fills.commission` | Fill commission | N | `>= 0` | Exact finite; USD and calculated once |
| 11 | `paper_ledger_entries.quantity_delta` | Signed position change | N | BUY/opening positive; SELL negative | Exact finite; ledger semantic owner |
| 12 | `paper_ledger_entries.cash_delta` | Signed cash change | N | BUY negative; SELL net proceeds positive | Exact finite; includes commission exactly once |
| 13 | `paper_ledger_entries.fee_delta` | Fee audit component | N | `>= 0` | Exact finite; must reconcile to Fill commission |
| 14 | `paper_ledger_entries.realized_pnl_delta` | Realized PnL effect | N | Signed | Exact finite; SELL formula from domain ledger |
| 15 | `paper_ledger_entries.cost_basis_delta` | Cost basis change | N | BUY positive; SELL negative | Exact finite; moving-average/residual semantics |
| 16 | `paper_ledger_entries.sold_cost_basis` | Cost basis assigned to SELL | Y | `>= 0` when present | Exact finite; NULL only for non-SELL/opening facts |
| 17 | `paper_orders.quantity` | Requested full order quantity | N | `> 0` | Exact finite; immutable order intent |
| 18 | `paper_position_reservations.original_quantity` | Full SELL reservation | N | `> 0` | Exact finite; acceptance transaction |
| 19 | `paper_position_reservations.remaining_quantity` | Unconsumed SELL reservation | N | `>= 0`, `<= original_quantity` | Exact finite; versioned lifecycle mutation |
| 20 | `paper_positions.quantity` | Account position projection | N | `>= 0` | Exact finite; ledger rebuild verifies |
| 21 | `paper_positions.reserved_quantity` | Account SELL reservation projection | N | `>= 0`, `<= quantity` | Exact finite; reservation transaction |
| 22 | `paper_positions.cost_basis` | Account authoritative cost basis projection | N | `>= 0`; zero quantity implies zero basis | Exact finite; average cost is derived |
| 23 | `paper_strategy_positions.quantity` | Strategy virtual position | N | `>= 0` | Exact finite; attribution projection |
| 24 | `paper_strategy_positions.reserved_quantity` | Strategy SELL reservation | N | `>= 0`, `<= quantity` | Exact finite; cross-owner isolation |
| 25 | `paper_strategy_positions.cost_basis` | Strategy attribution cost basis | N | `>= 0`; zero quantity implies zero basis | Exact finite; verified against account projection |
| 26 | `risk_decisions.quantity` | Quantity used by risk decision | Y | `> 0` when present | Exact finite; required for APPROVED decision |
| 27 | `risk_decisions.execution_price` | Price used by risk decision | Y | `> 0` when present | Exact finite; required for APPROVED decision |
| 28 | `risk_decisions.notional` | Risk notional | Y | `>= 0` when present | Exact finite; required for APPROVED decision |

The four nullable financial fields are exactly `sold_cost_basis` and the three
`risk_decisions` fields. A NULL is not a substitute for invalid, unknown or
non-finite data.

## 3. Exact representability algorithm

The future validator must perform these checks before `Session.execute()`:

1. Require `type(value) is Decimal`; reject `bool`, `int`, `float`, strings
   and implicit numeric coercion at the financial boundary unless the domain
   contract explicitly provides a Decimal already.
2. Require `value.is_finite()` and reject signed signaling values.
3. Apply the field sign and null policy.
4. Inspect the Decimal tuple under a local precision-80 context. Reject a
   non-zero value whose exponent implies more than ten fractional digits; do
   not silently call `quantize()`.
5. Reject a coefficient whose integer and fractional digits cannot fit
   `NUMERIC(38,10)`, including values expressed with scientific notation or a
   huge exponent.
6. Preserve an exactly representable value and bind it as Decimal.
7. On read-back, repeat finite/range/sign validation and compare the canonical
   Decimal with the expected value. A different value is an integrity failure,
   not a reason to overwrite the input or projection.

The validator does not calculate average cost, PnL, reservation size or
commission. Those are domain/service results governed by TD-P5-034/035.

## 4. Rounding and ledger semantics

The only approved financial rounding is partial SELL cost-basis allocation:

```text
sold_cost_basis = quantize(
    current_cost_basis * sold_quantity / current_quantity,
    Decimal("0.0000000001"),
    rounding=ROUND_HALF_EVEN,
)
remaining_cost_basis = current_cost_basis - sold_cost_basis
```

The final close assigns the complete remaining basis to the last sale and
writes exact zero quantity and basis. BUY reservation is never rounded down to
make an order fit. A Repository stores the already-calculated result and
verifies representability; it does not invent another rounding operation.

## 5. Canonical serialization

The existing P4 `quant_core.backtesting.reproducibility.canonicalize()` and
`canonical_json()` are reusable as a compatibility reference:

- Decimal values are finite strings using fixed-point formatting, never float.
- UTC-aware datetimes become UTC ISO-8601 strings.
- Enum values are serialized by their stable value.
- Mapping keys are strings and sorted; arrays preserve order.
- JSON uses deterministic separators and UTF-8-safe `ensure_ascii=True`.
- Sets and unsupported objects are rejected.

The persistence adapter may wrap this helper with a version tag and
field/schema contract, but may not change existing P4 Fill IDs, Candidate
Digests or Run Fingerprints. ORM JSONB payloads must be canonicalized before
their `payload_identity`, `content_digest`, `decision_digest`,
`candidate_digest`, `context_hash` or snapshot hash is computed.

`Decimal("1.0")` and `Decimal("1.00")` compare numerically equal but have
different P4 canonical strings today. The persistence identity question is not
approved: financial *facts* should use a field policy that can normalize
trailing zeros for equality, while audit payloads may need to retain the exact
representation. The recommended design is to version this distinction and
include the policy version in the digest, without changing existing P4/P5 IDs.

Canonical serialization must define: schema version, UTC timestamps, enum
values, `null`, Unicode, integer representation, Decimal representation,
signed-zero normalization, key ordering and array order. It must reject current
time, random values, Python `hash()` and `repr(object)` in deterministic
identity inputs.

## 6. Read-back and integrity failures

Unexpected PostgreSQL NaN/infinity, typmod rounding, wrong scale, wrong sign,
unknown currency, account mismatch or mismatched digest is
`PersistenceIntegrityError`. The Repository must not coerce to zero, silently
repair, re-run the business calculation or replace an immutable fact.

## 7. Validation test design

Unit tests must cover all 28 fields through a generated field-policy matrix,
finite/non-finite values, scientific notation, max/min representable values,
scale-10 boundaries, excess fractional digits, signed zero, bool/float input,
NULL and sign rules, read-back mismatch and Decimal trailing-zero policy.
PostgreSQL tests must additionally prove that invalid input is rejected before
typmod rounding and that a valid round trip preserves the approved canonical
value.

## 8. P5-05-05-01-A financial identity freeze

R-REPO-003 is approved with compatibility constraints. Exact NUMERIC(38,10)
representability, finite-value checks and calculation context 80 remain
unchanged. Persistence numeric identity is versioned and may normalize numeric
trailing zeros or signed zero for identity comparison; it must not rewrite
original evidence and must not replace P4/P5 Fill IDs, Candidate Digests, Run
Fingerprints or other existing identities. The complete 28-field matrix is
interpreted by Ledger Entry Type (OPENING_CASH, OPENING_POSITION, BUY, SELL),
not by one column-wide sign rule.

This is a design freeze only. The validator and persistence serializer are not
implemented, and no PostgreSQL value is being written or read by this task.

## 9. P5-05-05-03-01 design-review amendment

The detailed implementation baseline is now recorded in
`docs/p5_decimal_canonicalization_design.md`. It separates exact
representability, Decimal business calculation and explicit persistence
quantization. The proposed persistence identity may normalize trailing zeros
and signed zero only under a new versioned policy; existing P4/P5 identities
remain unchanged. The exact typed JSON envelope and datetime precision remain
implementation-gate questions for P5-05-05-03-02.

The current state remains design-only: no Decimal Validator, persistence
Canonical Serializer, ORM change, migration or PostgreSQL round trip was
implemented.

## 10. P5-05-05-03-02 implementation amendment

The pure-Python Decimal Validator, 28-field Registry, read-back validator and
versioned Canonical Persistence Serializer are implemented under
`backend/app/persistence/`. The implementation preserves this field matrix,
the frozen precision/rounding decisions and all existing P4/P5 identities.
PostgreSQL round-trip validation and SQLAlchemy Repository integration remain
not verified/not started.

## 11. P5-05-05-03-02-A final review amendment

The offline validator now covers all 28 registered fields with explicit
nullability and context metadata. Read-back validation distinguishes an
omitted expected value from explicit NULL and from a Decimal expectation;
numeric equality permits legal trailing-zero differences, while malformed
stored values fail as `PersistenceIntegrityError`.

`NumericStoragePolicy` and `FinancialFieldPolicy` validate identity, precision,
scale, version, sign and context metadata at construction. The registry still
uses only the frozen `NUMERIC(38,10)` financial mapping; the independent
`NUMERIC(12,6)` BPS policy remains available without adding a schema column.
No implicit rounding is introduced.

The persistence serializer and digest expose Decimal policy evidence and
enforce the supported v1 binding without changing existing digest input
bytes. Canonical payload bytes are distinct from the complete length-prefixed
domain-separated digest input. Serializer depth and Decimal digit limits are
safety guards, not financial precision rules. Original lexical Decimal
evidence is preserved only when supplied by the caller.

## 12. PostgreSQL runtime evidence

The P5-05-05-04-00 runtime fixture exercised all 28 registered financial
fields against a real PostgreSQL 17 database. Finite Decimal values, scale
boundaries, signed zero and the maximum approved `NUMERIC(38,10)` value were
round-tripped; NaN was rejected by the validator before a SQL bind. The run
also verified typed JSONB and persistence digest round trips. This evidence
does not replace the pure-Python policy tests and does not authorize a
production Repository or financial transaction implementation.

## Final runtime fixture amendment (R46-R53)

The final isolated PostgreSQL 17 run completed the full 28-field financial
round-trip matrix, finite boundary cases, signed-zero coverage and validator
reject-before-bind checks. It also recorded actual driver behavior for extreme
zero exponents: the validator accepts finite zero values, while the PostgreSQL
driver may reject an extreme exponent with SQLSTATE `22003`; the fixture
classifies that behavior explicitly rather than treating it as a successful
financial write. The runtime SQLSTATE matrix, typed JSONB and timestamp
round-trip tests passed. No production financial transaction path was added.

## P5-05-05-04-01 exact bind amendment

The production adapter boundary now consumes the formal financial registry for
exact Decimal binds. Bind preparation rejects float/string/non-finite values,
does not implicitly round, and bounds extreme zero/trailing-zero exponents via
Decimal tuple normalization without changing value or existing domain digest
input. The new runtime case verified three representations on one financial
field; the prior 28-field PostgreSQL matrix remains historical fixture
evidence and is not relabeled as new adapter coverage. No nullable-field
coverage was claimed for the new adapter case.

## P5-05-05-04-01-A adapter verification amendment

The new SQLAlchemy adapter runtime path now covers all 28 registered financial
fields with immediate PostgreSQL read-back and integrity validation. All 4
approved nullable fields are tested for legal NULL, legal Decimal values and
NULL/Decimal mismatch. This is distinct from the historical fixture matrix
and from future production business-mapper coverage.

The adapter preserves the exact Decimal tuple normalization policy, performs
reject-before-bind validation and does not modify the frozen NUMERIC(38,10),
NUMERIC(12,6), Decimal context or rounding decisions. Extreme zero exponent
behavior is classified from actual driver evidence; it is not treated as an
implicit rounding or a policy change.
