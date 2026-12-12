# Ayar order-book and trade-tape diagnostics

Endpoint: `GET /v1/market/ayar-microstructure`

This read-only integration resolves the exact Ayar fund instrument code, then
requests TSETMC's current best-limits and current-day trade endpoints.

## Normalization

- TSETMC quote/trade prices are converted from rial to toman per ETF unit.
- Order-book levels are normalized to bid/ask prices, displayed quantities,
  and order counts when those fields are present.
- Trade rows are checked against the resolved instrument code when a row code
  is supplied. Explicitly cancelled trades are excluded; rows with unknown
  cancellation state are labelled unknown rather than assumed valid.
- Exchange timestamps are parsed as Asia/Tehran time and checked for future
  skew and freshness.
- A server capture timestamp is not represented as an exchange timestamp.
  Order-book data without a verifiable exchange timestamp is labelled
  `OBSERVED_UNTIMESTAMPED`; trades without a verifiable date are unverified.

## Safety and limitations

- This is diagnostic market microstructure data, not proof of queue position,
  order priority, aggressor side, executable liquidity, or fill probability.
- Endpoint payloads and schemas are unofficial and may change.
- Empty responses outside trading hours are expected and must not be treated
  as a zero-liquidity market signal.
- Both subcomponents always set `signal_eligible=false` and
  `execution_enabled=false`.
- No BUY/SELL signals or entry/exit prices are generated from this endpoint.
- Before use in a strategy, compare repeated snapshots with the official
  trading screen and validate timestamp behavior, dropped/duplicate trades,
  cancelled trade semantics, order-book level ordering, market sessions,
  and broker-side execution costs.

## Endpoint references

- `/BestLimits/{insCode}` — current best buy/sell limits.
- `/Trade/GetTrade/{insCode}` — current-day trades.
- `/Instrument/GetInstrumentSearch/{ticker}` — exact instrument identity.

The endpoint references above are community-documented observations, not an
official TSETMC API contract.
