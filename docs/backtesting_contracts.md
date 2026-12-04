# QuantLab P4 Backtesting Contracts

Status: Approved design baseline for P4-01. This document freezes the four
human-approved decisions TD-017 through TD-020. It defines semantics and
implementation boundaries; it does not claim that a backtest engine exists.

## Scope and non-goals

P4-01 establishes framework-independent contracts and deterministic
configuration for the future OHLCV backtest engine. Keep domain logic in
`quant_core`, independent of FastAPI, SQLAlchemy, concrete data vendors, and
brokers.

P4-01 must not implement a complete event loop, portfolio accounting, a live or
paper broker, database persistence, frontend integration, or real order
submission. Do not add business tables or Alembic migrations. Live trading
remains disabled.

## TD-017: Event-driven clock and next-bar execution

1. The event clock is driven by market-data availability events, not by an
   arbitrary fixed wall-clock step.
2. A bar's `timestamp` remains its completed-bar end/close instant;
   `available_at` remains the earliest instant it may be consumed.
3. A strategy decision at time `decision_time` may consume only bars for which
   `available_at <= decision_time`.
4. A signal/order created from a bar cannot fill using that same bar's open,
   high, low, or close. The default OHLC market-order execution opportunity is
   the open of the next eligible bar, and its execution event must occur after
   the signal became available.
5. The next eligible bar must match the order instrument and supported
   timeframe/session constraints. Missing bars do not permit synthetic prices.
6. Use aware UTC instants for event ordering. US market-session interpretation
   uses `America/New_York`; exchange calendars and session/holiday handling
   must be explicit dependencies, not guessed from naive timestamps.
7. Equal-time event ordering must be deterministic and documented before the
   event loop is implemented. Do not use future availability information to
   reorder a strategy decision.

## TD-018: Pluggable commissions and basis-point slippage

1. Commission and slippage are separate, configurable cost-model contracts.
2. The core contracts must not encode one broker's fee schedule or hardcode a
   universal default rate.
3. Monetary values, quantities where fractional precision is allowed, fees,
   and prices use `Decimal`; avoid binary floating-point arithmetic for
   money.
4. Slippage is configured in basis points and is adverse to the trader:
   buy execution prices move upward from the reference price and sell execution
   prices move downward. The exact reference price is the eligible next-bar
   open under TD-017.
5. Commission models must be replaceable and must define their inputs and
   output currency. A per-share model and configurable minimum commission may
   be supplied as a simple reference implementation only if its assumptions
   are explicit.
6. Do not silently add regulatory, exchange, borrow, financing, or tax charges
   unless a separately named model/configuration represents them.
7. Cost configuration and model identity/version are part of the backtest
   configuration fingerprint.

## TD-019: Conservative intrabar uncertainty

1. OHLC bars do not reveal the order of intrabar price movements.
2. The engine must never invent an intrabar path or select the favorable
   sequence when multiple incompatible conditions are touched within one bar.
3. Initial P4 OHLC execution supports only the explicitly defined next-bar-open
   market execution model. Do not imply that OHLC can accurately simulate
   intrabar stop/limit execution.
4. If a later supported order type encounters ambiguous same-bar triggers,
   classify the result as ambiguous and apply an explicitly configured
   conservative policy, or reject/mark the simulation as unsupported. Never
   silently choose a favorable fill.
5. Record ambiguity diagnostics in the result/audit model when that feature is
   introduced. A conservative policy must be deterministic and testable.

## TD-020: Complete backtest run identity

The deterministic configuration fingerprint must include, at minimum:

- strategy name, implementation version, and canonical parameters;
- dataset ID and data version;
- requested instrument universe/timeframes and backtest interval;
- initial capital and base currency;
- commission model name/version and complete parameters;
- slippage model name/version and complete parameters;
- event-clock, order eligibility, fill-price, and intrabar ambiguity policies;
- backtest engine implementation version.

Canonical serialization must be stable across mapping insertion order and
must reject non-finite numeric values. Use SHA-256 over canonical UTF-8 JSON.

Distinguish:
- `run_fingerprint`: deterministic identity of the complete input
  configuration; equal inputs should produce equal fingerprints.
- `backtest_result_id`: unique identifier for one actual execution, including
  repeated executions of the same fingerprint.

Do not claim that a fingerprint proves bit-for-bit deterministic results until
the engine's determinism and serialization boundaries are tested. Persisted
result records are a later concern and must use Alembic if database storage is
introduced.

## P4-01 implementation instructions for Codex

1. Read `AGENTS.md`, this document, the existing data/research/strategy
   contracts, and the current tests before editing.
2. Implement only small immutable, validated, framework-independent contracts
   and configuration types needed to express the frozen semantics. Prefer
   standard-library types and existing project conventions.
3. Add focused unit tests for invalid identities/configurations, UTC and
   availability constraints, adverse buy/sell slippage direction, commission
   configuration validation, canonical serialization, fingerprint changes
   when any identity input changes, and distinct result IDs if a result-ID
   contract is included.
4. Add tests that demonstrate same-bar prices cannot be selected as the
   execution price for a signal created from that bar. Keep event-loop behavior
   out of scope unless the approved contract can be tested without building an
   engine.
5. Do not implement portfolio accounting, metrics, a full event loop, intrabar
   stop/limit fills, broker adapters, persistence, API routes, or frontend code.
6. Do not introduce dependencies without justification. Do not lower Ruff,
   Mypy, or Pytest standards.
7. Update the acceptance criteria and development status to distinguish
   contract completion from engine completion.
8. Run relevant Pytest, Ruff, and Mypy checks; report exact commands and
   results. Review the complete diff and identify limitations.
9. Do not commit directly to `main`, merge, open a PR, change database state,
   or enable live trading without separate authorization.

## P4 dependency sequence

P4-01 contracts/configuration must precede P4-02 event-loop implementation.
P4-02 must precede P4-03 fill and cost application. P4-04 portfolio ledger,
P4-05 metrics/results, and P4-06 end-to-end validation build on those
foundations. Later work packages must preserve TD-017 through TD-020 unless a
new explicit human decision supersedes them.
