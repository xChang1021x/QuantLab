# P5-05-05 Repository Human Approval Registry

## P5-05-05-04-02 reference repositories

PARTIALLY_IMPLEMENTED / PARTIALLY_VERIFIED / PENDING_HUMAN_DECISION

Pending additional decisions cover created_at-only differences, strategy version reuse across fingerprints and concurrent calendar identity. Previous approvals remain unchanged.
See [reference design](p5_reference_repositories_design.md) and
[verification evidence](p5_reference_repositories_verification_report.md).
Earlier status entries below retain their historical scope.

Status: `FROZEN_FOR_APPROVED_SCOPE — 9/9 RECORDED`
Approval baseline: `322b0b4 docs: design p5 persistence repository architecture and contracts`
Approval date: 2026-12-09, by explicit project-owner authorization in
P5-05-05-01-A. This registry records scoped approval of Repository design
choices. It does not alter the 41-entry P5 technical-decision registry and does
not authorize Repository implementation.

| Decision ID | Question | Existing evidence | Options | Recommended option | Required before |
| --- | --- | --- | --- | --- | --- |
| R-REPO-001 | Which persistence layout is adopted? | `quant_core` is pure Python; ORM is under `backend/app/db`; no persistence layer exists | Keep all code in `db/`; add `persistence/` boundary; split into service packages | `APPROVED`: add the documented `persistence/` boundary with contracts/mappers/repositories/validation/serialization/identity/errors/UoW. Layout only; no skeleton here. | P5-05-05-02 |
| R-REPO-002 | Which public Unit of Work API and state names are frozen? | TD-P5-041 requires separate A/B transactions and UNKNOWN handling | Context manager only; explicit lifecycle methods; hybrid explicit commit plus context cleanup | `APPROVED_WITH_LIFECYCLE_CONSTRAINTS`: explicit `begin/flush/commit/rollback/close`, no implicit commit, separate resource/outcome states, UNKNOWN preserved. | P5-05-05-02 |
| R-REPO-003 | How should persistence Decimal identity treat trailing zeros? | Existing P4 canonical JSON preserves Decimal scale; NUMERIC equality is numeric | Preserve representation; normalize all financial values; versioned fact-vs-identity policy | `APPROVED_WITH_COMPATIBILITY_CONSTRAINTS`: exact representability plus a versioned identity policy; do not alter P4/P5 IDs or original evidence. | P5-05-05-03 |
| R-REPO-004 | Is digest/evidence sufficient for original command replay? | `paper_command_records` has digest/type/first result but no full payload/result diagnostic columns | Digest only; versioned payload/result evidence; additive fields later | `APPROVED_FOR_EVIDENCE_REVIEW_ONLY`: perform the sufficiency review; no durable command acceptance until evidence is proven or separately approved. | Before P5-05-05-05 |
| R-REPO-005 | What database enforcement is required for append-only facts? | Repository omission of update/delete is not physical protection | Application contract; role privileges; triggers; combined roles/triggers | `APPROVED_DIRECTION_ONLY`: separate application/migration roles and targeted protection are the direction; no role, grant, trigger or migration change here. | P5-05-05-08 |
| R-REPO-006 | How is durable commit handoff exposed? | TD-P5-041 requires Attempt Evidence and an account gate; current runtime is in-memory | Synchronous receipt; explicit UNKNOWN; reconciliation command/query | `APPROVED_INTERFACE_DIRECTION`: explicit UNKNOWN receipt with original identities and read-only reconciliation boundary; handoff/ownership remains a gate. | Before P5-05-07 |
| R-REPO-007 | What is the repository runtime PostgreSQL fixture policy? | Migration Harness is identity-guarded and temporary; runtime needs rows/concurrency | Reuse migration fixture; per-test DB; session/schema isolation | `APPROVED_FOR_FIXTURE_DESIGN`: separate identity-guarded PostgreSQL 17 runtime fixture, deterministic and volume-free; no implementation here. | Before first Repository DB test |
| R-REPO-008 | Are current fields sufficient for rejected-command diagnostics? | Rejected commands may have no order; `first_result` is TEXT | Encode in existing result; JSONB evidence; separate rejection table | `APPROVED_FOR_JOINT_EVIDENCE_REVIEW_ONLY`: review with R-REPO-004; no schema change or claim of sufficiency yet. | Before P5-05-05-05 |
| R-REPO-009 | What owns projection rebuild? | TD-P5-040 requires verified projections and pause on mismatch; no rebuild service exists | Repository helper; account service; recovery service | `APPROVED`: Recovery Service orchestrates rebuild; repositories stream immutable evidence and apply controlled projection writes only. | P5-05-05-06/08 |

## Non-decisions

The following are not open options because they are already frozen:

- `READ COMMITTED`, account row first and retry limits from TD-P5-038.
- Append-only Ledger as financial source of truth from TD-P5-032/035.
- State-only Replay from TD-P5-031.
- Long-only single USD account and no double-entry from TD-P5-008/035.
- No automatic Live Trading, broker or real credentials.
- No `0012` migration in this review.

## Freeze and remaining gates

The nine approvals are recorded with the scope shown above. They do not
authorize Python implementation, SQLAlchemy changes, migrations, database
writes, roles/grants/triggers, Docker operations, or runtime trading behavior.

Remaining gates are: command first-result/rejected-evidence sufficiency,
physical append-only enforcement, Durable Commit Handoff and ownership
transfer, PostgreSQL runtime fixture implementation/execution, and any
additive Schema Gap requiring a separately approved migration. `P5-05-05-02`
is ready for a separate implementation authorization but has not started.

The frozen P5 registry remains 41 entries: 38 `APPROVED`, TD-P5-013
`PROPOSED`, and TD-P5-016/017 `DEFERRED`.

## Runtime fixture implementation amendment

R-REPO-007 is implemented for its approved fixture-design scope. The
identity-guarded PostgreSQL 17 runtime fixture is separate from the migration
harness, deterministic, volume-free and opt-in. This amendment does not
authorize SQLAlchemy Repository implementation, production database writes,
roles/triggers, Durable Ledger runtime or account transactions.

## Runtime fixture final review amendment (R46-R53)

The approved runtime fixture safety review is complete for its authorized
scope. The final evidence is a temporary PostgreSQL 17 resource, 13/13
required structured runtime tests passed, migration initialization verified,
and identity-checked cleanup verified. This does not alter the 41-entry frozen
TD registry and does not authorize production Repository implementation,
database writes, Durable Ledger runtime or account transactions.

## P5-05-05-04-01 implementation gate result

This package implements only the approved SQLAlchemy transaction boundary and
mapper foundation. It does not add or alter a TD, ORM schema, migration,
durable financial transaction or retry policy. The isolated runtime evidence
is limited to the guarded temporary PostgreSQL 17 fixture; production database
and existing application resources remain outside scope.
