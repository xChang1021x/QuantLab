# P5-05-05 Repository Human Approval Registry

Status: `OPEN — NO NEW DECISION APPROVED`
This registry records choices that must be reviewed before Repository code is
implemented. It does not alter the 41-entry P5 technical-decision registry.

| Decision ID | Question | Existing evidence | Options | Recommended option | Required before |
| --- | --- | --- | --- | --- | --- |
| R-REPO-001 | Should the proposed `backend/app/persistence/` layout be adopted? | `quant_core` is pure Python; ORM is under `backend/app/db`; no persistence layer exists | Keep all code in `db/`; add `persistence/` boundary; split into service packages | Add `persistence/` with contracts/mappers/repositories/validation/serialization/identity/errors/UoW | P5-05-02 |
| R-REPO-002 | Which public Unit of Work API and state names are frozen? | TD-P5-041 requires separate A/B transactions and UNKNOWN handling | Context manager only; explicit lifecycle methods; hybrid explicit commit plus context cleanup | Explicit `begin/flush/commit/rollback/close` with `UNKNOWN` state and no implicit commit | P5-05-02 |
| R-REPO-003 | How should persistence Decimal identity treat trailing zeros? | Existing P4 canonical JSON preserves Decimal scale (`1.2300`); NUMERIC equality is numeric | Preserve representation; normalize all financial values; versioned fact-vs-identity policy | Versioned policy: storage validates exact scale; business identity normalization is explicit and does not alter P4/P5 IDs | P5-05-03 |
| R-REPO-004 | Is `content_digest` plus immutable evidence sufficient for original command replay? | `paper_command_records` has digest/type/first result but no full payload/result diagnostic columns | Use digest only; store versioned payload/result evidence; add schema fields in a later revision | First perform a schema sufficiency review; if complete evidence cannot be reconstructed, propose additive fields before runtime enablement | P5-05-05 / before durable command acceptance |
| R-REPO-005 | What database enforcement is required for append-only facts? | Repository contracts can omit update/delete; migration verification did not prove database privileges | Application contract only; separate application role privileges; triggers; combined roles/triggers | Separate application role without UPDATE/DELETE plus migration role, with targeted trigger only if privilege analysis leaves a gap | P5-05-05-08 |
| R-REPO-006 | How is the durable commit handoff exposed to callers? | TD-P5-041 requires Attempt Evidence and account gate; current runtime is in-memory | Synchronous receipt only; explicit `UNKNOWN`; durable reconciliation command/query | Explicit `UNKNOWN` receipt with original identities and read-only reconciliation boundary; no blind retry | P5-05-05-08 |
| R-REPO-007 | What is the repository runtime PostgreSQL fixture policy? | Migration Harness is identity-guarded and temporary; runtime tests need rows and concurrency | Reuse migration fixture; new per-test DB; session/schema isolation | Separate identity-guarded runtime fixture derived from Harness safety, with no Volume and deterministic cleanup | P5-05-05-09 |
| R-REPO-008 | Are current schema fields sufficient for rejected command diagnostics? | Rejected commands may have no order; `first_result` is TEXT | Encode all diagnostics in existing result; add JSONB evidence; separate rejection table | Do not change schema now; document a versioned evidence requirement and approve an additive change only if implementation proves necessary | P5-05-05-05 |
| R-REPO-009 | What operational boundary owns projection rebuild? | TD-P5-040 requires verified projections and pause on mismatch; no rebuild service exists | Repository helper; account service; recovery service | Recovery service owns rebuild orchestration; repositories only stream immutable ledger/evidence and apply controlled projection writes | P5-05-05-06/08 |

## Non-decisions

The following are not open options because they are already frozen:

- `READ COMMITTED`, account row first and retry limits from TD-P5-038.
- Append-only Ledger as financial source of truth from TD-P5-032/035.
- State-only Replay from TD-P5-031.
- Long-only single USD account and no double-entry from TD-P5-008/035.
- No automatic Live Trading, broker or real credentials.
- No `0012` migration in this review.

No item above may be marked `APPROVED` by implementation work. The project
owner must review the registry before P5-05-05-02 starts.
