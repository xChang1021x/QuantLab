# Market Data Contracts

P2-01 defines provider-neutral contracts in `quant_core.data`. The contracts
do not depend on FastAPI, SQLAlchemy, a database, or a concrete data provider.

## `Instrument`

`Instrument` contains a canonicalized `symbol` and `exchange`. Both values are
trimmed and uppercased. Empty identifiers are rejected.

## `Timeframe`

Supported bar periods are `1m`, `5m`, `15m`, `30m`, `1h`, `4h`, `1d`, and `1w`.
Providers must map their native intervals to one of these values before
constructing a `MarketBar`.

## `MarketBar`

Each bar contains:

- `instrument`
- `timeframe`
- `timestamp`: the completed bar's end/close instant, in UTC
- `available_at`: the earliest instant the completed bar may be consumed, in
  UTC
- OHLC values as `Decimal`
- non-negative integer `volume`
- `metadata`

The contract rejects naive or non-UTC timestamps and requires
`available_at >= timestamp`. This is the first line of defense against
look-ahead bias. It also validates positive OHLC values and the usual high/low
envelope.

## `DataSourceMetadata`

Every bar records a non-empty `source`, a non-empty `data_version`, and whether
prices are `raw` or `adjusted`. Raw and adjusted prices must not be mixed in a
single dataset without an explicit transformation step.

## Provider adapter boundary

Future provider adapters are responsible for parsing vendor responses,
normalizing symbols/exchanges and timestamps, and assigning source/version
metadata. They must emit these contracts; `quant_core` must not import vendor
SDKs or provider-specific response types.
