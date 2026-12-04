# P4-03 Order Fills and Costs

P4-03 applies the approved next-eligible-bar-open execution policy to a
validated `MarketOrder`. It does not maintain cash, positions, or a broker
connection.

`fill_market_order` first asks `ExecutionPolicy` to reject same-bar and
otherwise ineligible fills. It then passes the eligible bar's open through the
configured `SlippageModel`, calculates commission from the resulting execution
price, and returns an immutable `MarketOrderFill`.

The fill records gross notional, commission and currency, slippage notional,
and both model identities. No regulatory, exchange, borrow, financing, tax, or
portfolio effects are added implicitly. Those concerns require later explicit
models and the P4-04 ledger boundary.
