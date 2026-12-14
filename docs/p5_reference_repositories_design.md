# P5-05-05-04-02 global reference evidence

Scope is partial pending identity decisions. See the [verification report](p5_reference_repositories_verification_report.md).
Only the three global tables participate. No account, strategy run, application
service, calendar generator or production access path is included.

## Ports and exact immutable mappings

The database-independent protocols and frozen, slotted records live in
`backend/app/persistence/contracts/reference.py`. The earlier generic
`ReferenceRepository` remains unchanged. These specific ports do not claim
interchangeability with its digest-only record or result wrapper.

| Protocol and DTO | Primary key | Alternate lookup | Other immutable columns |
| --- | --- | --- | --- |
| InstrumentRepository / InstrumentRecord | instrument_id | exchange, symbol (unique) | asset_class, currency CHAR(3), identity_version, created_at |
| StrategyRepository / StrategyRecord | strategy_id | strategy_name, strategy_version, parameter_fingerprint (unique triple) | data_version, created_at |
| TradingSessionRepository / TradingSessionRecord | session_id | exchange, trading_day DATE (ordinary index) | timezone, opened_at, closed_at, session_state, policy_version, created_at |

All fields are required. Each mapper in `mappers/reference.py` maps the listed
names one to one in both directions on the corresponding ORM table. Timestamps
are TIMESTAMPTZ and other unannotated fields are TEXT. Bind validation runs
before SQL. Reads reject missing, extra or invalid columns with
`PersistenceIntegrityError`. No ORM instances, live results or mutable mappings
cross the port. Exact comparison uses every field including version and original
UTC creation evidence. No generated IDs, inferred versions, payload reconstruction
or persisted/reference digests.

- Instruments expose `insert_if_absent(instrument: InstrumentRecord)`,
  `get_by_id(instrument_id: str)` and `get_by_exchange_symbol(exchange: str, symbol: str)`.
- Strategies expose `insert_version(strategy: StrategyRecord)`,
  `get_by_id(strategy_id: str)` and `get_by_version(name: str, version: str, fingerprint: str)`.
- Sessions expose `insert_if_absent(session: TradingSessionRecord)`,
  `get_by_id(session_id: str)` and `get_for_exchange_day(exchange: str, day: date)`.
  The latter is a single-calendar lookup only. Multiple rows fail integrity
  checking. No implicit selection among versions or alternative calendars.
- For each record type T, reads return `T | None`. Writes return
  `PersistenceOperationResult[T]`. A staged or duplicate value is the
  independently mapped row. Conflict returns no replacement value.

Identities require exact nonblank UTF-8 strings without NUL or outer whitespace.
No case or Unicode rewriting. Instrument pairs must already match the domain
Instrument canonical form. Asset class is explicit nonblank text and currency is
three characters. Neither an asset enum nor a USD-only reference restriction
is inferred from account rules. Preserve the supplied strategy fingerprint
verbatim. No complete parameter payload is stored.

Writes require aware zero-offset instants. Reads convert aware instants to UTC.
Reject naive values and datetime passed as DATE. Use ExchangeSession with
America/New_York boundaries and compare the local opening date to trading_day.
Close must follow open. Preserve scheduled/open/closed/halted without wall-clock
transitions. Other timezone identities fail validation. Upstream owns the actual
calendar, holidays, early closes and regular-hours qualification.

## Transaction and failure rules

`ReferenceRepositories.bind(uow, backend)` in `repositories/reference.py`
composes instruments, strategies and trading_sessions over one explicitly
injected SQLAlchemyUnitOfWorkFactory transaction. The caller begins and
commits or rolls back. Context exit never commits. Only use an audited fresh
single-Engine sync Session with standard routing and execution, no other dirty
work, external binds, nested transactions, AUTOCOMMIT or custom transaction
listeners. Use the approved verified connection guard in runtime tests.
The guard checks the UoW and original Session/Connection roots on each operation.

At READ COMMITTED use a fixed bound INSERT ON CONFLICT DO NOTHING RETURNING.
STAGED only confirms insertion in this transaction. On an empty result read
again in a new statement by PK or complete unique key. A single identical
row means DUPLICATE_SAME_CONTENT. Divergent immutable content or split keys
mean IDENTITY_CONFLICT. A missing winner raises integrity failure. A database
23505 alone proves neither replay nor identity. No overwrite, retry or savepoint.
The caller must abandon the entire batch on any conflict or validation failure.
A conflict status does not abort PostgreSQL. No status proves durable commit.

Invalid input or a pending evidence decision raises PersistenceValidationError.
SQL failures retain the adapter's constraint, concurrency (including 55P03),
availability and transaction classifications. Keep 2000 ms lock and 10000 ms
statement timeouts. Result consumption and close happen in scope. Preserve
primary failures and control flow. SQL or materialization failure poisons the UoW.
InvalidLifecycleError and RepositoryClosedError protect ended work. Ownership
loss or uncertain commit requires reconciliation. Closing cannot resolve UNKNOWN.
No physical append-only enforcement or automatic business retry.

## Unapproved identity decisions

These entries supplement the [approval registry](p5_repository_human_approval_registry.md).
All three are PENDING_HUMAN_DECISION. No frozen TD changes.

| Issue and evidence | Current block | Options, recommendation and compatibility |
| --- | --- | --- |
| Creation time. Frozen immutable facts require supplied created_at. All three tables require it. Domain identities do not classify storage timestamps. | Reject a timestamp-only difference pending review. Never manufacture a new time or silently drop it. | Approve original creation instant as content for reproducible replay, or treat it as storage metadata with explicit exclusions. Recommend original evidence. Callers must retain it. Record policy approval, no migration required. |
| Strategy. Frozen contract mentions fingerprint conflict. StrategyDefinition exposes name@version and run fingerprints have wider inputs. SQL uniquely indexes the full triple, without parameters. | Block visible new ID reusing name/version with another fingerprint. Concurrent different fingerprints are unprotected. Do not deploy such writers. | Approve coexistence by full triple with distinct supplied IDs, or require a version bump. Recommend the triple to retain parameter variants if upstream can supply distinct stable IDs. Requires identity decision and compatibility review. Stricter uniqueness needs an additive migration or approved serialization. |
| Calendar. Frozen contract treats collisions as conflicts. ExplicitExchangeCalendar rejects two sessions per day within one calendar. SQL has no unique exchange/day or separate calendar key. | Reject a visible second ID for the same exchange/day and ambiguous reads. PK races alone are verified. Cross-calendar cardinality and concurrent different-ID writes remain blocked for production. | Recommend a single session per exchange/day for current lookup compatibility after collision audit and additive unique migration. Alternatives include approved all-writer serialization or explicit calendar/version dimensions and a redesigned lookup. Require a calendar identity decision first. |

Preflight reads cannot serialize different keys. No lock protocol or new schema
was introduced. R-REPO-004/008 command sufficiency, 005 physical protections
and 006 commit handoff retain their independent gates.
