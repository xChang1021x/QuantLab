# Indicator Contracts

P3-02 defines point-in-time indicator contracts in `quant_core.research`.

## IndicatorContext

An `IndicatorContext` contains one instrument/timeframe series, a UTC `as_of`
time, bars available at that time, and dataset/data-version identity. It rejects
bars that are unavailable, out of order, from another series, or from another
data version.

Indicators must consume this context rather than reading providers, databases,
or future bars directly.

## Indicator and IndicatorResult

The `Indicator` Protocol requires a stable name, version, and `calculate`
method. `IndicatorResult` records:

- indicator name and implementation version;
- serialized parameters;
- instrument and timeframe;
- UTC decision time;
- optional Decimal value;
- last input timestamp;
- dataset ID and data version.

These fields support reproducible research and later backtest audit records.

## Reference implementation

`SimpleMovingAverage` is the minimal reference implementation. It returns no
value until its full lookback is available and calculates only from bars in the
context. It does not place orders, size positions, or access a broker.

The tests prove that a later bar is invisible before its `available_at` time,
so the SMA cannot accidentally use future data.
