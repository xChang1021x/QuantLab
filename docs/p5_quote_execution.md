# P5-03-03 Quote Validation and Paper Execution Policy

## Scope

P5-03-03 implements a pure-Python quote qualification and candidate pricing
boundary. `QuoteExecutionPolicy` (also exported as
`QuoteEligibilityPolicy`) returns an immutable `ExecutionDecision`; it does
not create a Fill, change an order, reserve cash or position, update a ledger,
persist data, or contact a provider or broker.

## Quote eligibility

An eligible quote must:

- belong to the order instrument;
- have positive Bid and Ask values with `Bid <= Ask`;
- have `data_quality_status == VALID`;
- have both `event_time` and `available_at` no later than processing time;
- be no older than three seconds from `available_at` to processing time,
  including the exactly-three-second boundary;
- be evaluated while the stream is `ACTIVE`, which means provider recovery has
  already been verified.

`DISCONNECTED`, `RECOVERY_REQUIRED`, `RECOVERING` and the legacy generic
`CONNECTED` state are rejected by the execution policy. A Last Trade cannot be
passed as a `PaperQuote` and is never substituted for Bid/Ask.

The policy can receive a `MarketEventAssessment` from
`MarketDataQualityGate`. When that assessment says execution is not eligible,
its original blocking diagnostic is retained, including for duplicate events.
This prevents an invalid or recovery-blocked quote from being promoted by a
later duplicate delivery.

When selecting from multiple quotes, the newest valid quote is selected by
`(event_time, available_at, quote_id)`. Quote size is observational only and
is never consumed, so independent decisions may reference the same Quote ID.

## Candidate pricing

The reference and candidate execution prices are:

```text
BUY  reference = Ask       execution = Ask * (1 + 10 / 10000)
SELL reference = Bid       execution = Bid * (1 - 10 / 10000)
```

`BasisPointSlippageModel` uses Decimal arithmetic and carries a versioned
`CostModelIdentity`. A custom slippage model is rejected if it returns a
non-finite/non-positive value or improves the trader's reference price.

`ZeroCommissionModel` is the approved default. It returns `Decimal("0")` in
USD and carries an explicit versioned identity. A custom commission model is
rejected if it raises, returns a non-finite/negative value, lacks a currency,
or returns a non-Decimal amount. The selected quote is priced first and its
commission is calculated once for the resulting immutable decision.

The decision records Quote ID, quote event time, availability time, processing
time, reference price, execution price, commission, currency, model
identities and `unlimited_simulated_liquidity=True`. These fields are audit
metadata only; they do not constitute a submitted or filled order.

## Deferred boundaries

P5-03-03 does not implement account funds, position checks, reservations,
Paper Fill persistence, order status transitions, portfolio accounting,
PostgreSQL, REST/WebSocket, real providers, brokers or live trading. The
existing P5-03-02 Account Writer remains the submission boundary. Integration
of a valid decision into a full-fill execution flow requires the subsequent
P5 work package and must preserve the no-lookahead, no-double-cost and
reconciliation rules.
