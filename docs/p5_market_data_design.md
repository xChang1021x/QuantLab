# P5 Market Data and Real-Time Clock Design

## Status

TD-P5-002, TD-P5-003, TD-P5-004, TD-P5-005 and TD-P5-028 are `APPROVED`.
P5-02 implements the deterministic provider-neutral event boundary and Fake
Provider. Vendor selection, external connectivity and aggregation breadth
remain outside this package.

## Provider-neutral protocol

The provider boundary must expose normalized objects only. Provider identity,
source event identity and source sequence must survive normalization:

```python
class MarketDataProvider(Protocol):
    async def connect(self) -> None: ...
    async def disconnect(self) -> None: ...
    async def subscribe(self, instruments: Sequence[Instrument]) -> None: ...
    async def unsubscribe(self, instruments: Sequence[Instrument]) -> None: ...
    @property
    def connection_status(self) -> ConnectionStatus: ...
    def event_stream(self) -> AsyncIterator[MarketEvent]: ...
```

`quant_core.paper.protocols.MarketDataProvider` is the provider-neutral port and
`quant_core.paper.fake_provider.FakeMarketDataProvider` is its deterministic
in-memory implementation. It preserves fixed input order and requires manual
`advance()` calls or an async stream over the same input. No Alpaca, IBKR or
other vendor SDK is selected or imported.

## Normalized event contracts

All timestamps are aware UTC datetimes. `event_time` is the exchange/provider
event time; `received_at` is local receipt time; `available_at` is the earliest
time the normalized event may be consumed; `processing_time` is recorded by the
engine and is not market availability.

### Quote

`PaperQuote` standardizes the required fields: `event_id`, `instrument`, `bid_price`, `ask_price`,
`bid_size`, `ask_size`, `event_time`, `received_at`, `available_at`, `source`,
`sequence_number`, `schema_version`, `data_quality_status`, and
`trading_status`. Bid/ask prices and sizes are finite non-negative Decimal
values; a crossed book (`bid > ask`) is rejected or marked invalid. A quote
without both sides is not a valid execution quote.

### Trade

`PaperTrade` standardizes the required fields: `event_id`, `instrument`, `trade_price`, `trade_size`,
`event_time`, `received_at`, `available_at`, `source`, sequence and quality
metadata. Trade events may inform analytics but never substitute for Bid/Ask
execution under TD-P5-007.

### Bar

Reuse `MarketBar`: `timestamp` is the completed bar end, `available_at` is the
first usable time, and `DataSourceMetadata.price_adjustment` remains explicit.
An in-progress bar is a separate future contract and must never be passed as a
completed `MarketBar` to a strategy.

### Envelope

`MarketEvent` carries `event_id`, `event_type`, instrument, source, event time,
received time, available time, sequence, schema version, quality/trading state,
and one typed payload. The event ID is globally unique within a source and the
source/sequence pair is used for deduplication and gap detection.

## Quality and ordering

`MarketDataQualityGate` explicitly handles duplicates, out-of-order events,
invalid prices, crossed books, stale quotes, missing sides, source identity
conflicts, halted instruments, connection gaps, delayed feeds, and provider
disconnect state. It never silently sorts, repairs, overwrites a newer quote,
or replaces a missing Ask/Bid with Last Trade.

The gate separates event validity, strategy-context eligibility and future
execution qualification in `MarketEventAssessment`. Only `VALID` events
satisfying the approved three-second freshness policy can be execution-
qualified, and that flag is data qualification only, not a Fill permission. A
duplicate identity with the same payload is an idempotent no-op; the same
identity with different content is a conflict. Duplicate processing preserves
the first event's validity, context and execution flags and never updates the
latest quote or clears a gap. A source sequence gap is an explicit diagnostic
and keeps affected qualification closed.

## Real-time event clock

The clock records these distinct times:

```text
exchange event time
    → received time
    → available time
    → processing time
    → order created time
    → order accepted time
    → fill time
```

`DeterministicPaperClock` advances only when the test calls `set()` or
`advance()` and releases events only when `available_at <= now`. It never uses
sleep or wall-clock timing. The approved clock uses a single account writer. It records an increasing
account event sequence and processes quote events before strategy decisions
that depend on those quotes. A quote must be available before strategy or
order use; an order never uses a future quote. Within an account, commands are
ordered by the writer's actual acceptance sequence, not unstable thread
scheduling. If causal order is uncertain, the system fails closed. A quote
received after an order's acceptance cannot be used to claim an earlier fill.

`MarketDataQualityGate.recover_gap()` installs an explicit source sequence and
availability watermark. It does not replay or fabricate missing events;
qualification resumes only for later verified input. Historical gap-recovery
data may rebuild strategy context or state, but it must
not create a new fill opportunity for a quote whose processing opportunity has
already passed. Recovery mode and live event mode are distinct.

Provider recovery is stream-local and fail-closed. A disconnect enters
`DISCONNECTED`; reconnect enters `RECOVERY_REQUIRED`, then an explicit
`begin_recovery()` enters `RECOVERING`. Only a validated `recover_gap()` can
return that source/instrument stream to `ACTIVE`. Other instruments and sources
remain paused. A second disconnect during recovery discards no history but
requires a new recovery cycle.

The first valid observation establishes the source sequence baseline; sequence
one is not assumed. A verified initial watermark may be supplied explicitly
with `set_initial_sequence()`. Later events must increase from that baseline,
and a failed or backward recovery operation cannot clear an active gap.

## Sessions and aggregation

`ExplicitExchangeCalendar` implements the existing P4 `ExchangeCalendar`
Protocol with explicitly supplied `ExchangeSession` records. Missing dates are
non-trading dates; no weekday or holiday inference is used. The first simulator supports regular US session execution only. The approved
session window is 09:30–16:00 in `America/New_York`; pre-market, after-hours,
holidays, early closes, DST, halts and clock skew must be represented in
explicit session metadata rather than inferred from UTC dates. Non-trading
session orders are rejected rather than automatically queued.

Aggregation targets are 1m, 5m, 15m, 30m, 1h, 4h, 1d and 1w, but P5-02 need
not implement all of them. Aggregators must retain source event identity,
watermarks and `available_at`; incomplete bars are not emitted as completed
bars. Multi-timeframe contexts align by availability time, reusing P2/P3
alignment semantics.

## P5-02 test design

- Fake Provider connect/disconnect, deterministic manual advance and
  subscription idempotency.
- Duplicate and out-of-order event handling.
- Crossed/missing/stale quote rejection.
- Quote age at 3 seconds versus over 3 seconds, future availability and
  source-synchronization rejection.
- Sequence gap detection and recovery watermark.
- UTC/New York session and DST boundaries.
- In-progress bar exclusion and availability alignment.
- Recovery events never produce retroactive fills.
