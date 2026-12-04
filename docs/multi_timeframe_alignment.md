# Multi-Timeframe Alignment

P2-04 adds availability-time utilities in `quant_core.data.alignment`.

## Semantics

Each `MarketBar` has two independent times:

- `timestamp`: the completed bar's end/close instant;
- `available_at`: the earliest instant the completed bar may be consumed.

Alignment is performed at the anchor bar's `available_at`. A reference bar is
eligible only when:

```text
reference.available_at <= anchor.available_at
```

This prevents a higher-timeframe bar from being used before its completed data
was actually available. Availability equality is allowed.

## Ordering rules

The input sequences must have strictly increasing bar timestamps and
non-decreasing availability times. The utilities reject violations rather than
sorting or forward-filling silently. All bars in an alignment must represent
the same instrument.

## Missing reference data

If no reference bar was available at an anchor's availability time, the result
contains `reference=None`. Callers must decide whether to skip the anchor,
wait, or report a data-quality issue; the core utility never invents data.

## Deferred concerns

Session calendars, exchange holidays, daylight-saving transitions, bar gap
classification, and provider-specific resampling remain separate concerns.
They must preserve these availability-time semantics when implemented.
