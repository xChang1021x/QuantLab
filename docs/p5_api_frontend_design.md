# P5 API and Paper Trading Workbench Design

## Boundary

TD-P5-013 remains `PROPOSED`. The REST and WebSocket resource list below is
planning material only and is not an approved public API contract.

This document plans APIs and UI only. P5-01-01 does not add routes, WebSocket
handlers, SQLAlchemy repositories or React pages. All state-changing commands
must call application services that enforce idempotency, authorization,
risk checks, transactions and audit recording.

## REST resource candidates

| Resource | Read operations | State-changing operations |
| --- | --- | --- |
| Account | account, cash, reservations, equity | enable/pause only through guarded control service |
| Positions | account and strategy-attributed projections | no direct mutation |
| Orders | list/detail/status history | create paper order, cancel order |
| Fills | list/detail and quote references | no direct mutation |
| Ledger | paginated append-only entries | no direct mutation |
| Strategies | definitions and runtime state | start, pause, stop |
| Risk | decisions, alerts and kill-switch state | acknowledge/recover only with explicit control policy |
| Market data | subscriptions, connection, quality and freshness | subscribe/unsubscribe |
| Recovery | phase, checkpoint and diagnostics | request/retry recovery under guard |
| System | health, version and paper-mode status | no trading bypass |

State-changing endpoints require validated request IDs, authenticated local
operator context when introduced, idempotency keys, a clear error schema,
service-level risk checks and an audit event. WebSocket messages cannot create
orders or bypass REST/application command validation.

## WebSocket message design

Message families are versioned and include `message_id`, `message_type`,
`schema_version`, `sequence`, `event_time`, `available_at`, `published_at`,
resource identity and payload. Families include Quote, Bar, Signal, Order,
Fill, Account, Position, RiskAlert, StrategyRuntimeStatus and SystemStatus.

Clients receive a snapshot followed by ordered deltas. Reconnect uses the last
acknowledged sequence; if the server cannot provide a gap-free delta, it sends
a fresh snapshot. Clients deduplicate by message ID and never treat UI state as
the accounting source of truth.

## React workbench

Planned areas are Dashboard, Market Watch, Chart, Strategy Management, Paper
Account, Positions, Open Orders, Trade History, Performance, Risk Monitor and
System Monitor. Every screen must visibly show `PAPER TRADING`, account mode,
quote live/delayed/stale state, provider connection, strategy state, order
state and risk alerts. Wording and colors must not suggest real-money trading.

## API acceptance tests

- read endpoints expose immutable audit identities;
- duplicate command IDs are idempotent;
- invalid or stale state-changing commands return a deterministic error;
- cancel releases reservations through the service, not the route;
- WebSocket reconnect receives a snapshot when a sequence gap exists;
- no API or WebSocket path can call a broker or enable live trading;
- backend tests remain independent of React build artifacts.
