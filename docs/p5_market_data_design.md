# P5 Market Data and Real-Time Clock Design

## Status

TD-P5-002, TD-P5-003, TD-P5-004, TD-P5-005 and TD-P5-028 are `APPROVED`.
The provider vendor choice and aggregation breadth remain deferred to P5-02.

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

The exact protocol belongs to P5-02 and must remain provider-neutral. A Fake
Provider is the first implementation target. No Alpaca, IBKR or other vendor
SDK is selected by P5-01-01.

## Normalized event contracts

All timestamps are aware UTC datetimes. `event_time` is the exchange/provider
event time; `received_at` is local receipt time; `available_at` is the earliest
time the normalized event may be consumed; `processing_time` is recorded by the
engine and is not market availability.

### Quote

Required fields: `event_id`, `instrument`, `bid_price`, `ask_price`,
`bid_size`, `ask_size`, `event_time`, `received_at`, `available_at`, `source`,
`sequence_number`, `schema_version`, `data_quality_status`, and
`trading_status`. Bid/ask prices and sizes are finite non-negative Decimal
values; a crossed book (`bid > ask`) is rejected or marked invalid. A quote
without both sides is not a valid execution quote.

### Trade

Required fields: `event_id`, `instrument`, `trade_price`, `trade_size`,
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

The normalizer must explicitly handle duplicates, out-of-order events, invalid
prices, crossed books, stale quotes, missing sides, source identity conflicts,
halted instruments, connection gaps, and delayed feeds. It must never silently
sort, deduplicate, repair or replace a missing Ask/Bid with Last Trade.

Recommended states are `VALID`, `DELAYED`, `STALE`, `INVALID`, `HALTED`, and
`DISCONNECTED`. Only `VALID` events satisfying the approved three-second
freshness policy may support a simulated fill. A duplicate identity with the
same payload is an idempotent no-op; the same identity with different content
is a conflict. A source sequence gap is an explicit diagnostic and is never
silently filled.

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

The approved clock uses a single account writer. It records an increasing
account event sequence and processes quote events before strategy decisions
that depend on those quotes. A quote must be available before strategy or
order use; an order never uses a future quote. Within an account, commands are
ordered by the writer's actual acceptance sequence, not unstable thread
scheduling. If causal order is uncertain, the system fails closed. A quote
received after an order's acceptance cannot be used to claim an earlier fill.

Historical gap-recovery data may rebuild strategy context or state, but it must
not create a new fill opportunity for a quote whose processing opportunity has
already passed. Recovery mode and live event mode are distinct.

## Sessions and aggregation

The first simulator supports regular US session execution only. The approved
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

- Fake Provider connect/disconnect and subscription idempotency.
- Duplicate and out-of-order event handling.
- Crossed/missing/stale quote rejection.
- Quote age at 3 seconds versus over 3 seconds, future availability and
  source-synchronization rejection.
- Sequence gap detection and recovery watermark.
- UTC/New York session and DST boundaries.
- In-progress bar exclusion and availability alignment.
- Recovery events never produce retroactive fills.
