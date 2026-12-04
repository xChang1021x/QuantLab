# Strategy Versioning and Run Identity

P3-03 adds framework-independent records for reproducible strategy execution.
They do not create database tables, submit orders, or run a backtest.

## Strategy parameters

`StrategyParameters` stores sorted `(name, serialized_value)` pairs. The
`from_mapping` constructor serializes JSON-compatible values with stable JSON
options, rejects non-JSON values, and makes equivalent mappings produce the
same record.

## Strategy definition

`StrategyDefinition` combines a stable strategy name, implementation version,
and parameter record. Its `canonical_json` can be persisted later without
depending on a Python object representation.

## Strategy run identity

`StrategyRunIdentity` combines the strategy definition with `dataset_id` and
`data_version`. Its SHA-256 `fingerprint` is deterministic for the complete
set of current run inputs. Future backtests can store this record alongside
cost, slippage, and result metadata.

The records remain in `quant_core` and contain no FastAPI, SQLAlchemy, broker,
or live-trading behavior.
