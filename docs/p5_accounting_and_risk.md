# P5 Paper Account and Risk Design

## Account baseline

TD-P5-008 approves one shared USD paper account for multiple strategy runs.
The safe proposed inheritance from P4 is long-only cash, no leverage, no
margin, no financing and no short selling. This inheritance must be confirmed
as part of P5-01-02 before implementation.

The account distinguishes:

```text
cash_balance       = settled/ledger cash projection
reserved_cash      = accepted buy obligations not yet consumed
available_cash     = cash_balance - reserved_cash
buying_power       = explicit paper policy, never called broker buying power

position_quantity  = ledger quantity
reserved_position  = accepted sell obligations not yet consumed
available_position = position_quantity - reserved_position
```

Equity remains cash plus valid market value. Paper buying power must never be
described as real broker buying power. Immediate internal accounting may be
used, but it is not a complete securities settlement model.

## Shared-account attribution

The account-level ledger is authoritative. Every Strategy Run, Order, Fill and
Risk Decision carries attribution metadata. Strategy-level virtual positions
are projections, not independent cash accounts.

Recommended initial conflict policy (`PROPOSED`):

1. A strategy may sell only the quantity it owns through its own accepted
   attribution, unless an explicit account-level manual allocation exists.
2. `TARGET_FLAT` from Strategy B cannot sell Strategy A's attributed position.
3. If net account quantity is insufficient for a strategy's sell, reject with
   `STRATEGY_POSITION_CONFLICT`; do not silently net or transfer ownership.
4. A buy target may increase account position only after shared cash and
   strategy allocation checks pass.
5. Cross-strategy netting or reallocation requires an explicit future policy.

This conservative rule avoids allowing one strategy to liquidate another
strategy's position by accident. It also means a shared account requires a
deterministic priority/allocation policy for competing buys.

## Cash competition scenario

Initial cash is USD 10,000. Strategy A and B each request USD 8,000 at the
same event time. The reservation transaction serializes a deterministic order
priority. The first accepted reservation is 8,000; the second sees only 2,000
available and is rejected or reduced only if a future approved policy permits
it. The first version must not auto-scale quantity or invent a partial order.

Invariant: the sum of active cash reservations never exceeds available cash;
reservation and order acceptance occur in one atomic account decision.

## Minimum P5 risk checks

These checks are mandatory before paper acceptance, even though P6 will build a
broader independent risk service:

- account is enabled and not halted;
- strategy run is active and authorized for the account;
- session is tradable under the approved session policy;
- quote is valid, complete and fresh;
- order quantity and notional are positive and within configured limits;
- available cash/position includes existing reservations;
- duplicate client order and duplicate command are rejected/idempotent;
- instrument and order side are permitted;
- kill switch and connection state allow new orders.

Each decision stores rule, input snapshot identity, result, reason and event
time. P6 may add exposure, concentration, frequency, loss-limit, portfolio
and circuit-breaker rules; P5 must not claim the minimum checks are a full
risk system.

## Kill switch proposal

Recommended default is stop accepting new orders and pause strategy runtimes.
Existing pending orders are not force-liquidated. Whether the switch cancels
pending orders, and what human action re-enables it, requires approval. The
switch is append-only, auditable and fail-closed when its state is unknown.

## Acceptance scenarios

| Scenario | Expected invariant |
| --- | --- |
| Two strategies reserve 8,000 each from 10,000 | At most one full reservation; second has explicit rejection. |
| Stale quote buy | No fill or ledger mutation; stale diagnostic recorded. |
| Last Trade without Bid/Ask | No fill; no substitution. |
| Duplicate Fill ID | No duplicate cash, commission, quantity or P&L. |
| Strategy B targets flat while A owns shares | B cannot sell A's attributed shares without approved transfer. |
| Cancel reserved order | Remaining cash/position reservation is released and cancellation is audited. |
| Database commit failure | No false success; unknown outcome enters reconciliation-required state. |
