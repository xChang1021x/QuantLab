# P5 Paper Account and Risk Design

## Account baseline

TD-P5-008 approves one shared USD paper account for multiple strategy runs.
TD-P5-030 approves a Single Account Writer with PostgreSQL row-lock/version
protection, and TD-P5-032 approves the append-only durable ledger as the
persistence source of truth.
TD-P5-023 and TD-P5-024 approve acceptance-time cash and position reservations;
TD-P5-025 and TD-P5-026 approve strategy-level virtual attribution and
cross-strategy conflict rejection. TD-P5-027 approves Immediate Internal
Accounting, and TD-P5-028 limits v1 execution to 09:30–16:00
`America/New_York` regular sessions.
The P5 account inherits the P4 long-only cash baseline: no leverage, no margin,
no financing and no short selling. This is an account safety constraint, not a
real broker buying-power model.

The account distinguishes:

```text
cash_balance        = settled/ledger cash projection
total_reserved_cash = sum(active buy reservations)
available_cash      = cash_balance - total_reserved_cash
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

Frozen conflict and attribution policy:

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

## Cash competition and reservation

Initial cash is USD 10,000. Strategy A and B each request USD 8,000 at the
same event time. FIFO uses the account-assigned `accepted_sequence`; the first
accepted reservation is 8,000 and the second sees only 2,000 available and is
rejected in full. The first version never auto-scales quantity or invents a
partial order.

For a BUY, the approved reservation is:

```text
reserved_cash = quantity × Ask × (1 + 10 bps) + maximum_commission
maximum_commission = 0 USD in v1
total_reserved_cash = sum(active cash reservations)
available_cash = cash_balance - total_reserved_cash
```

Invariant: `total_reserved_cash <= cash_balance`; reservation and order
acceptance occur in one atomic account decision. An
unlimited-liquidity quote never bypasses this constraint.

For a SELL, the approved reservation is:

```text
available_position = position_quantity - reserved_position
requested_sell_quantity <= available_position
```

The same shares cannot be reserved by two strategies. Fill or cancellation
releases the consumed or remaining reservation in the same account transaction.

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

## Unlimited simulated liquidity

TD-P5-019 is `APPROVED`. Bid Size and Ask Size do not limit or consume a paper
fill. The same valid Quote ID may be referenced by multiple independent orders;
there is no simulated depth, queue position, market impact or liquidity
depletion. This simplification does not bypass quote validity/freshness,
account cash, position, attribution or risk checks, and makes no claim about
real market execution.

## Trading session policy

TD-P5-028 is `APPROVED`: v1 accepts simulated execution only during regular US
equity sessions, 09:30 through 16:00 in `America/New_York`, using an explicit
calendar. DST, holidays and early closes are calendar inputs. Pre-market,
after-hours, weekends and non-trading days reject a Market Order immediately;
the order is not automatically queued to the next session.

## Kill switch

The approved behavior is to stop accepting new orders, pause all strategies,
cancel pending orders, release remaining cash/position reservations, preserve
completed history, and never force-liquidate or create reverse orders. Release
requires the same account transaction as cancellation. Recovery requires manual
confirmation of account, quote, reservation and ledger/projection state; the
system never auto-resumes after restart. Unknown Kill Switch state is stopped.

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

## Approved liquidity acceptance scenarios

| Scenario | Expected result |
| --- | --- |
| Ask 100.10, Ask Size 1, BUY 100 | Ask size does not reject the full-fill candidate; with approved 10 bps slippage the reference calculation is `100.10 × 1.001 = 100.2001` before any future accounting rounding policy. Quote identity and unlimited-liquidity policy are retained. |
| Two independent orders use one valid Quote ID | Both may pass independent funds/position/risk checks; displayed size is not decremented; both fills reference the same Quote ID. |
| Insufficient cash | BUY is rejected despite unlimited simulated liquidity; ledger and reservations remain unchanged. |
| Stale quote | No fill; stale diagnostic is recorded. |
| Last Trade only | No fill; Last Trade is not substituted. |
| P4 regression | Golden, Runner and cross-process semantics remain unchanged. |

## P5-03-02 boundary limitation

The P5-03-02 `PaperOrderManager` and in-memory account writer do not perform
cash checks, position checks, cash reservations, position reservations,
commission, slippage, fills or ledger accounting. They accept an injected risk
decision only to establish the order-submission boundary and fail closed when
that decision is missing, invalid or raises an error. Unlimited simulated
liquidity and the approved account reservation rules therefore remain
unimplemented at this stage and must be enforced by the later execution and
shared-account packages.

The writer serializes account commands and assigns the accepted sequence after
risk approval, but this is process-local state and not the durable financial
source of truth. It must not be interpreted as a substitute for the approved
PostgreSQL append-only ledger or its transaction boundary.

## P5-03-05-03 pure-Python implementation boundary

The first shared-account boundary is implemented by `SharedPaperAccountWriter`
and the focused `reservations.py`, `attribution.py`, `risk.py` and
`kill_switch.py` modules. It provides one explicit USD account, long-only
positions, account-level `asyncio.Lock` serialization, accepted-sequence order
submission, cash reservations for BUY orders and position reservations for SELL
orders. Reservation amounts use the already validated execution price plus the
configured maximum commission; slippage and commission are not recalculated by
the account writer.

The account-level position is the financial projection and strategy positions
are an ownership projection. A SELL can consume only the requesting strategy's
available attribution. Account and attribution totals are checked in immutable
snapshots. Duplicate command and Fill identities are idempotent; conflicting
identities fail closed. Failed Fill preparation uses a prepare-then-commit
update, so injected exceptions do not publish partial cash, position or
attribution changes.

`MinimumRiskChecker` requires explicit quantity/notional limits and checks the
approved minimum gates: account, strategy, session, quote, connection,
instrument/side, duplicate identities, Kill Switch, available cash/position and
configured limits. Approved decisions must carry complete immutable audit
metadata and receive a deterministic identity. This is a minimum pre-trade
boundary, not the complete P6 risk system.

`KillSwitchController` blocks new orders, cancels pending orders and releases
reservations without force liquidation. Unknown state remains stopped and
resume requires manual confirmation plus a caller-supplied state recheck.

This implementation is process-local only. It does not provide PostgreSQL
locks, durable ledger facts, restart recovery, or a safe durable
`PENDING -> FILLED` transaction. The coordinator remains the execution
orchestration boundary and P5-05 must atomically commit Fill, ledger,
reservation release and order lifecycle state before a durable Fill claim is
made.

## Final review fixes: acceptance-unknown reservations and risk identity

When an order has already received `accepted_at` and `accepted_sequence` but
the submission outcome is unknown, the process-local shared writer now keeps
the complete reservation before returning `RECONCILIATION_REQUIRED`. BUY keeps
the full cash reservation, including the configured commission buffer; SELL
keeps the account position reservation and the requesting strategy's virtual
position reservation. The order remains non-executable until an explicit
future reconciliation operation revalidates it. Duplicate commands return the
original immutable result and do not add a second reservation.

An approved `RiskDecision` is accepted only when its account, strategy-run and
order identities exactly match the current `PaperOrderIntent`, in addition to
complete audit metadata. `MinimumRiskChecker` rejects an
`RiskEvaluationContext` whose optional identities disagree with the intent and
emits an intent-bound decision identity. Identity mismatch fails before order
acceptance, reservation or Fill creation.
## P5-05-02 persistence decision-review additions

TD-P5-034 remains `PROPOSED`: application-side money, price, quantity, cost
basis and PnL remain finite `Decimal` values under an application-owned local
context. Candidate PostgreSQL `NUMERIC(38,10)` storage and precision-80
context are review parameters, not approved rounding instructions. Cost basis
is authoritative; average cost is derived. A complete close explicitly sets
quantity and cost basis to zero.

TD-P5-035 proposes the following durable cash effects, with commission charged
exactly once:

```text
BUY  cash_delta = -(quantity * execution_price + commission)
SELL cash_delta =  (quantity * execution_price - commission)
```

`fee_delta` is an audit component and is not a second cash mutation during
replay. `OPENING_CASH` and `OPENING_POSITION` are explicit immutable facts and
do not require a fictitious accepted order. Initial attribution and all later
strategy ownership remain projections verified against the account-level
ledger.

The accepted account invariants remain:

```text
total_reserved_cash <= cash_balance
available_cash = cash_balance - total_reserved_cash
available_position = position_quantity - reserved_position
```

Durable Fill settlement must recheck account state, reservation identity,
RiskDecision identity and Kill Switch state inside the account transaction.
Acceptance-time validation alone is not sufficient for a financial commit.

## Final TD-P5-034 cost-basis allocation

For a partial SELL, the current total Cost Basis remains authoritative. Under
the versioned Accounting Precision Policy, the sold allocation is calculated
inside an application-owned Decimal local context candidate of precision 80:

```text
sold_cost_basis = ROUND_HALF_EVEN(
    current_cost_basis * sold_quantity / current_quantity,
    10 decimal places,
)
remaining_cost_basis = current_cost_basis - sold_cost_basis
```

The remainder is not independently rounded. Every later partial sale starts
from the current remainder, so the original basis equals all sold allocations
plus the final remainder. A full close assigns the entire current Cost Basis
to the final sale and writes exact zero quantity and Cost Basis. The policy
version is stored with the Fill/ledger audit identity. Ledger replay consumes
the recorded allocation and does not recalculate or charge commission twice.

For every SELL:

```text
cash_delta = execution_quantity * execution_price - commission
realized_pnl_delta = cash_delta - sold_cost_basis
```

The 10-place allocation boundary, tie behavior, overflow rejection and
`NUMERIC(38,10)` round-trip are proposed design rules and require human
approval; this task does not implement them.

## Final TD-P5-041 Kill Switch exception

An account-wide UNKNOWN/Reconciliation gate blocks financial operations but
does not block emergency Kill Switch activation. Activation is allowed inside
the account lock, persists ACTIVE, appends immutable Risk/System evidence and
increments Account Version. It does not clear the gate, release an UNKNOWN
order's Reservation, or rewrite its order state. Kill Switch release and
normal execution remain blocked until reconciliation completes. If the
database is unavailable, only local stopping may be claimed; durable ACTIVE
must be verified after recovery.
