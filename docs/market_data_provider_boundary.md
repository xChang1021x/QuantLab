# Historical Market Data Provider Boundary

P2-02 defines the provider boundary in `quant_core.data.providers` without
adding a concrete vendor SDK or network client.

## HistoricalDataRequest

Requests use a half-open UTC interval `[start, end)`. The end is exclusive so
adjacent requests can be concatenated without duplicating a boundary bar. A
request also fixes the instrument, timeframe, and raw/adjusted price state.

## HistoricalDataProvider

Concrete adapters implement the small Protocol:

- `source`: stable provenance identifier
- `fetch_historical_bars(request)`: returns normalized `MarketBar` values

Adapters must parse vendor responses and assign `DataSourceMetadata` before
returning bars. Vendor SDK response types must not cross into `quant_core`.

## Ingestion validation

`ingest_historical_bars` validates and collects provider output. It rejects:

- an instrument or timeframe different from the request;
- bars outside `[start, end)`;
- a provider/source mismatch;
- a raw/adjusted price-state mismatch;
- mixed data versions in one result;
- unsorted or duplicated timestamps.

It intentionally does not sort, deduplicate, or silently repair output. The
adapter must make those decisions explicitly. The result is an immutable tuple
ready for a future persistence or research pipeline; this task does not write
to PostgreSQL.

## Deferred provider concerns

P2-02 does not choose a vendor, credentials, rate-limit policy, retry policy,
corporate-action feed, or network transport. Those choices belong in a later
provider-specific task and must preserve the contracts and provenance fields.
