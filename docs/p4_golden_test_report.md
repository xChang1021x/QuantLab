# P4-06-06 Golden Test and End-to-End Acceptance Report

## Scope and evidence policy

This report records the P4-06-06 fixed in-memory acceptance evidence. Expected
values below are independent Decimal calculations written in the tests; they
are not obtained by calling production code to derive the expected answer.
The tests execute the existing Runner, fill, ledger, valuation, curve, and
analytics components and compare their outputs with those values.

No database, network data provider, Docker volume, broker, API, frontend,
credential, live-order, or real-money path is used.

## Golden Test A — Runner buy and full flat

Input:

- Initial cash: `10,000.000 USD`.
- Instrument: `SPY/NYSE`.
- Fixed target: `10` shares.
- Buy reference open: `100.00 USD`.
- Sell reference open: `110.00 USD`.
- Slippage: adverse `10 bps`.
- Commission: `max(0 * quantity, 1.00 USD)` per fill.

Independent calculation:

| Step | Formula | Expected |
| --- | --- | ---: |
| Buy execution price | `100 * (1 + 10 / 10000)` | `100.100` |
| Buy gross notional | `10 * 100.100` | `1,001.000` |
| Buy slippage notional | `10 * (100.100 - 100)` | `1.000` |
| Buy cash cost | `1,001.000 + 1.000` commission | `1,002.000` |
| Cash after buy | `10,000 - 1,002` | `8,998.000` |
| Cost basis | buy cash cost | `1,002.000` |
| Average cost | `1,002 / 10` | `100.200` |
| Sell execution price | `110 * (1 - 10 / 10000)` | `109.890` |
| Sell gross notional | `10 * 109.890` | `1,098.900` |
| Sell slippage notional | `10 * (110 - 109.890)` | `1.100` |
| Cash after sell | `8,998 + 1,098.900 - 1` | `10,095.900` |
| Realized P&L | `10 * (109.890 - 100.200) - 1` | `95.900` |
| Final position | `10 - 10` | `0` |
| Final equity | cash plus zero market value | `10,095.900` |
| Total return | `95.900 / 10,000` | `0.0095900` (`0.959%`) |

The executable test additionally checks:

- two fills, one buy and one sell;
- total commission `2.000` and total slippage notional `2.100`;
- event equity `9,998.000` after the buy mark and `10,095.900` after the
  sell;
- daily equity `10,000.000` → `10,095.900`;
- zero final unrealized P&L;
- insufficient-data/undefined statuses for risk ratios where the sample size
  or denominator does not support a numeric result.

## Golden Test B — P4-04 partial sell ledger

This is intentionally a ledger-only test because the current action-only
strategy contract supports full `TARGET_FLAT`, not quantity-aware partial
targets.

Input and hand calculation:

- Initial cash: `50,000.00 USD`.
- Buy `100` at `100`, commission `1`.
- Buy `100` at `110`, commission `1`.
- Sell `80` at `120`, commission `1`.
- Moving cost basis after buys: `100 * 100 + 1 + 100 * 110 + 1 = 21,002`.
- Average cost: `21,002 / 200 = 105.01`.
- Remaining cost basis: `21,002 - 80 * 105.01 = 12,601.20`.
- Cash: `50,000 - 10,001 - 11,001 + 9,600 - 1 = 38,597`.
- Realized P&L: `80 * (120 - 105.01) - 1 = 1,198.20`.
- Mark value at `120`: `120 * 120 = 14,400`.
- Unrealized P&L: `14,400 - 12,601.20 = 1,798.80`.
- Equity: `38,597 + 14,400 = 52,997`.
- Total P&L: `1,198.20 + 1,798.80 = 2,997.00`.

The test compares each value and confirms complete valuation.

## Time and causality evidence

The Runner integration suite verifies:

- contexts expose only bars with `available_at <= as_of`;
- opening events are processed before data events at the same timestamp;
- a signal created at that timestamp cannot fill the same opening event;
- delayed bar availability leaves the earlier opening without a fill;
- execution is performed at the explicit opening price, not the next bar close;
- GTC orders survive an overnight boundary and fill at the next explicit
  session opening;
- the exclusive end boundary cancels pending orders and does not force a
  liquidation.

Existing P4-03/P4-06-03 tests additionally cover same-bar identity protection,
strict `eligible_after`, session validation, DST, early close, and duplicate
opening events.

## Ledger and cost consistency

Golden A verifies the cash equation, position transition, moving-average cost,
realized P&L, final equity, and cost totals. The lower-level ledger suite
verifies atomic rejection, duplicate fill idempotency, conflicting fill IDs,
oversell, insufficient cash, and no repeated slippage booking. The Runner uses
the existing fill factory and applies costs only through the execution bridge;
the ledger and analytics layers do not deduct them again.

## Equity curve and analytics evidence

The Runner output contains event and daily points generated from the same
ledger snapshots. Golden A checks both curves and the final valuation audit.
The incomplete-price Runner tests verify `INCOMPLETE` status and partial
equity rather than a fabricated zero or valid final net value.

The analytics checks cover total return, realized/final equity, maximum
drawdown, trade fill counts, sell-event win rate, profit-factor undefined
semantics, commission, slippage, and insufficient-data statuses for Sharpe and
Sortino. Existing P4-05 tests independently cover annualized return,
volatility, drawdown, Sharpe, Sortino, Calmar, and benchmark semantics.

## Determinism evidence

Two identical Runner inputs are executed independently. The tests compare:

- run fingerprint;
- result digest;
- event and daily curves;
- performance metrics;
- order IDs, fill IDs, execution prices, and fill count.

They also confirm result IDs differ while referencing the same run fingerprint.
Changing the engine version changes the canonical configuration identity.

## Failure cases

The current combined suite covers:

- unsupported `TARGET_SHORT` intent;
- insufficient cash;
- oversell and no-position sell at ledger/bridge level;
- missing and stale valuation prices;
- future and adjusted valuation prices;
- invalid opening/session/availability events;
- duplicate fills and fill-ID conflicts;
- duplicate/reordered opening events;
- order identity conflicts;
- out-of-scope Runner valuation input, which raises before a result is built.

The tests distinguish rejected orders, incomplete valuations, and raised input
or ledger failures. No failure path is converted into a successful
`BacktestResult`.

## Acceptance status

| Area | Status | Evidence |
| --- | --- | --- |
| Golden A Runner buy/flat | Passed | `test_golden_a_runner_matches_independent_buy_and_flat_calculation` |
| Golden B partial ledger | Passed | `test_golden_b_ledger_partial_sell_matches_p4_04_calculation` |
| Time causality | Passed | Runner integration plus P4 execution tests |
| Ledger and cost equations | Passed | Golden A/B plus P4-04/P4-06-03 tests |
| Equity curves and incomplete valuation | Passed | Golden A plus valuation/Runner tests |
| Analytics definitions/statuses | Passed | Golden A plus P4-05 tests |
| Repeat-run determinism | Passed | `test_golden_determinism_compares_canonical_outputs_not_result_ids` |
| Failure distinction | Passed | Golden failure test plus lower-level negative tests |
| Full repository validation | Passed | 123 passed, 2 PostgreSQL integration tests skipped; Ruff, Mypy, and diff check passed |

## Actual repository validation

- Pytest: `123 passed, 2 skipped`.
- Skips: PostgreSQL unavailable for the two existing database integration
  tests; no Golden or Runner test was skipped.
- Ruff: passed with `All checks passed!`.
- Mypy: passed with no issues in 54 source files.
- `git diff --check`: passed.
- Existing FastAPI/httpx deprecation warning remained non-fatal.

## Deliberately uncovered or deferred

- The Runner does not implement quantity-aware partial-sell signals. The
  action-only contract and full `TARGET_FLAT` behavior remain unchanged.
- A full Runner scenario with multiple instruments competing for the same
  cash and a composite multi-timeframe strategy context is not implemented;
  existing lower-level deterministic ordering and alignment tests remain the
  evidence for those contracts.
- PostgreSQL integration is unrelated to this pure-Python acceptance and may
  remain skipped when the local service is unavailable.

## P4-06-07 recommendation

P4-06-07 should make reproducibility evidence a named, machine-readable
artifact: serialize canonical fills, ledger entries, snapshots, curve points,
metrics, fingerprint, and digest; run the same fixture in separate processes;
then mutate one identity dimension at a time and assert the intended
fingerprint/digest change. It should not introduce persistence or live trading.
