# P5 Engineering Skeleton

## Scope

P5-01-03 establishes the pure-Python module boundary for Paper Trading. The
package contains immutable value objects, Protocol ports, validation helpers,
error categories and a conservative operational logging boundary. It does not
implement a provider, event loop, order lifecycle, risk rules, reservations,
fills, account state, persistence or an API.

## Added files

| File | Responsibility |
| --- | --- |
| `quant_core/paper/__init__.py` | Public pure-Python contract exports. |
| `quant_core/paper/types.py` | Stable IDs, diagnostic, connection state, UTC and Decimal validation. |
| `quant_core/paper/errors.py` | Paper boundary error taxonomy. |
| `quant_core/paper/market_events.py` | Normalized event envelope and immutable quote payload. |
| `quant_core/paper/clock.py` | `PaperClock`, clock observation and availability-time validation. |
| `quant_core/paper/orders.py` | Market-order intent only; no lifecycle or execution. |
| `quant_core/paper/account.py` | Account-writer result envelope only. |
| `quant_core/paper/risk.py` | Risk context and decision envelope only. |
| `quant_core/paper/execution.py` | Execution-policy decision envelope only. |
| `quant_core/paper/recovery.py` | TD-P5-033 checkpoint and state-recovery result contracts. |
| `quant_core/paper/protocols.py` | Provider, writer, execution, risk, recovery and audit ports. |
| `quant_core/paper/logging.py` | Standard logging adapter and sensitive-field redaction. |
| `tests/unit/test_paper_skeleton.py` | Import, structure, validation, protocol and logging tests. |

## Dependency direction

```text
quant_core.data / research / strategies / backtesting
                         ↓
                 quant_core.paper
                         ↓
             backend application services
                         ↓
          repositories / FastAPI / database
```

`quant_core.paper` uses only standard-library infrastructure plus the existing
provider-neutral `Instrument` contract. It does not import FastAPI, SQLAlchemy,
Pydantic Web/API models, React, provider SDKs or broker SDKs. No module import
starts a thread, opens a database connection, accesses a network, installs a
logging handler or creates global account state.

## Protocol ports

- `MarketDataProvider`: asynchronous connection, subscription and normalized
  event-stream boundary. A concrete Fake Provider belongs to P5-02.
- `PaperClock`: synchronous UTC processing-time source.
- `AccountWriter`: asynchronous serialized order/cancellation command port.
- `PaperExecutionPolicy`: synchronous quote-policy decision port; it returns a
  decision and never creates a Fill.
- `RiskCheck`: independent pre-trade decision port; it does not reserve or
  mutate account state.
- `StateRecovery`: asynchronous State-only Replay port; it does not re-trigger
  historical trading side effects.
- `AuditLogger`: operational logging port, separate from the financial ledger.

The ports are structural interfaces only. Approved TD-P5 rules remain the
contract for later implementations: Bid/Ask execution, 3-second freshness,
Unlimited Simulated Liquidity, 10 bps slippage, zero commission, acceptance-
time reservations, Single Account Writer and State-only Replay.

## Validation and logging boundaries

All paper timestamps must be aware UTC values. Money, prices and quantities at
this boundary must be finite `Decimal` values; floats, NaN and infinity are
rejected. The immutable event, quote, order-intent and checkpoint records carry
identity and causality metadata without applying execution semantics.

Operational logs use Python `logging` without package-level handlers. Known
credential, token, password, authorization and database-URL fields are
redacted recursively both when an `AuditLogRecord` is constructed and again at
emission. Logs do not replace append-only financial ledger facts.

`PaperOrderIntent` writes trimmed, validated values back into all five identity
fields (`order_id`, `client_order_id`, `command_id`, `account_id` and
`strategy_run_id`). `MarketEvent` requires `available_at` to be no earlier than
both `event_time` and `received_at`. It intentionally does not require
`event_time` to precede `received_at`; provider clock quality belongs to P5-02.

## Verification coverage

`tests/unit/test_paper_skeleton.py` verifies:

- package import in a clean child process without FastAPI, SQLAlchemy or
  Pydantic import side effects;
- static dependency-boundary imports and structural Protocol compatibility;
- UTC-aware timestamp and finite Decimal rejection;
- identity normalization and rejection of empty/non-string order identities;
- `available_at` causality against event and receipt times without imposing a
  provider clock-order assumption;
- event/checkpoint causal boundaries and error taxonomy;
- constructor-time and emission-time recursive log redaction, including nested
  and list values, plus absence of package-installed handlers.

The existing P4 tests remain unchanged and are run with the full project suite.

## Not implemented in P5-01-03

This package does not create a Fake Provider event stream, event scheduler,
market-data quality gate, paper order queue, quote-driven fill, cash or
position reservation, strategy attribution, Kill Switch workflow, PostgreSQL
model, Alembic migration, REST route, WebSocket, frontend page, broker
connection or Live Trading path.

## P5-02 additions

P5-02 extends the skeleton with `PaperTrade`, `DeterministicPaperClock`,
`FakeMarketDataProvider`, `MarketDataQualityGate`, `ExplicitExchangeCalendar`
and their deterministic tests. The quality gate records identity, sequence,
freshness, session and connection diagnostics while separating context and
future execution qualification. It does not create an Order or Fill.

## Next entry point

P5-03-01 adds only immutable paper-order, status-event and cancellation-command
contracts. After human review of those contracts, P5-03-02 may add the Order
Manager and Account Writer submission boundary. Execution, reservations,
ledger mutation and API work remain separate; TD-P5-013 stays blocked.
