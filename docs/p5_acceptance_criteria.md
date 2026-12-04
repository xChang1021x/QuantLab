# P5 Paper Trading Acceptance Criteria

## Status

This is the P5 planning baseline. Checked items are design constraints, not
evidence that the corresponding implementation exists. Implementation criteria
are intentionally unchecked until their work package runs.

## Safety and boundary

- [x] Paper mode is distinct from Backtest and Live Trading.
- [x] No real broker, real credentials or real-money path is allowed.
- [x] `LIVE_TRADING_ENABLED` remains false by default.
- [x] `quant_core` remains independent of FastAPI, SQLAlchemy, React and SDKs.
- [x] P4 modules are reused only through explicit compatibility boundaries.
- [x] TD-P5-019 approves Unlimited Simulated Liquidity without bypassing quote,
  account or risk checks.
- [x] TD-P5-030 approves Single Account Writer plus PostgreSQL row-lock/version
  protection for account concurrency.
- [x] TD-P5-031 approves State-only Replay with no historical side effects.
- [x] TD-P5-032 approves Append-only Durable Ledger plus Verified Projections.
- [ ] Remaining P5-01-02 parameters are approved: freshness, same-time event
  precedence, delay, commission/slippage defaults, FIFO details, reservations,
  attribution, session policy, kill switch and checkpoint fields.

## Market data and clock

- [ ] Provider-neutral Market Data Provider Protocol implemented.
- [ ] Quote, Trade and Market Event contracts implemented with event,
  received, available and processing time semantics.
- [ ] Duplicate, ordering, gap, quality, crossed-book and stale-quote handling
  tested.
- [ ] Fake Provider supports deterministic subscription and recovery tests.
- [ ] Regular-session policy, DST, early close and halt behavior tested.
- [ ] Completed bars and in-progress bars are never confused.
- [ ] Multi-timeframe contexts align by availability without look-ahead.

## Orders and execution

- [ ] Paper-specific order lifecycle is approved and implemented.
- [x] First-version order scope is frozen to BUY/SELL Market, Full Fill or
  Reject, Pending Cancellation, Commission and Slippage.
- [x] Limit, Partial Fill, Stop, Stop Limit, complex Time in Force and depth
  simulation are deferred; `PARTIALLY_FILLED` is not reachable in v1.
- [ ] BUY uses valid Ask and SELL uses valid Bid.
- [ ] Unlimited Simulated Liquidity is implemented and tested without consuming
  displayed Bid/Ask size or preventing repeated Quote ID references.
- [ ] Last Trade is never substituted for missing Bid/Ask.
- [ ] Quote freshness, availability and causal ordering are enforced.
- [ ] Commission and slippage are applied exactly once and audited.
- [ ] Cancel is idempotent and releases remaining reservation.
- [ ] Fill identity is unique, idempotent and conflict-detecting.
- [ ] Partial fills are either explicitly approved and implemented or remain
  clearly unavailable; no accidental partial-fill behavior.

## Account and risk

- [ ] One shared USD account serializes cash and position reservations.
- [ ] Active reservations never exceed available cash or position quantity.
- [ ] Strategy attribution prevents unauthorized cross-strategy liquidation.
- [ ] Minimum pre-trade risk checks are independent and auditable.
- [ ] Kill switch fails closed and does not force liquidation implicitly.
- [ ] Account, reservation, fill and ledger updates are atomic.

## Persistence and recovery

- [ ] PostgreSQL business models are approved before implementation.
- [ ] Schema changes use Alembic only.
- [ ] Append-only orders, fills, ledger, status and risk history are queryable.
- [ ] Transaction failure cannot report false execution success.
- [ ] Restart restores orders, reservations, ledger and checkpoints once.
- [ ] Gap recovery never creates retroactive fills.
- [ ] Inconsistent state remains paused pending reconciliation.

## API and frontend

- [ ] REST commands use application services, idempotency and audit records.
- [ ] WebSocket provides versioned snapshot/delta synchronization only.
- [ ] Reconnect handles sequence gaps with a fresh snapshot.
- [ ] UI labels PAPER TRADING, data freshness, connection, risk and strategy
  state clearly.
- [ ] UI cannot enable Live Trading or bypass risk/order services.

## Regression and final acceptance

- [ ] P4 Golden Tests pass after every shared-domain change.
- [ ] P4 Runner Tests pass after every shared-domain change.
- [ ] P4 cross-process reproducibility passes after every shared-domain change.
- [ ] Cash competition, stale quote, missing quote, duplicate fill, commit
  failure, restart, strategy conflict, gap recovery and cancel scenarios pass.
- [ ] Long-running Paper Trading acceptance passes without real broker access.
- [ ] Backup/restore and PostgreSQL integration are verified.
- [ ] Human approval confirms no live order path exists.
