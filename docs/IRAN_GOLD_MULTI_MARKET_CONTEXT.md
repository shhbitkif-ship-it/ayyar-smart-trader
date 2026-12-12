# Iranian gold multi-market context

## Trading scope

The only intended execution instrument is the Ayar gold ETF (ticker `عیار`). Other
Iranian gold ETFs and domestic reference prices are context inputs, not alternate
execution instruments. Global gold and FX are macro references only.

## First read-only integration

- `GET /v1/market/iran-gold-context` combines:
  - the Ayar TSETMC quote,
  - a configured shortlist of candidate gold ETF quotes from TSETMC,
  - domestic gold, coin, free-market USD and global-ounce reference quotes from
    the existing NerkhAra snapshot.
- ETF candidate tickers currently configured: `عیار`, `طلا`, `گوهر`,
  `زر`, `مثقال`, `آلتون`, `کهربا`.
- Every ETF candidate is resolved by exact ticker and checked for a fund/gold
  identity before its quote is accepted. Ambiguous, missing, stale, mismatched,
  or non-tradable quotes are withheld.
- Prices from TSETMC are converted from rial to toman and remain explicitly
  denominated in toman per ETF unit. They are not gram-gold prices.
- The candidate list is not yet a verified complete universe. A ticker only
  appears as live after exact instrument resolution; new candidates require
  identity review before being added.
- NerkhAra values remain indicative reference quotes. Their provider's reported
  source count does not by itself prove independent upstream lineage.

## Deliberate limitations

This first integration is market context only. It does not fetch or validate
intraday OHLC candles, historical trade completeness, ETF NAV/premium-discount,
market depth, trading fees, or slippage. TSETMC public endpoints are unofficial
and may be delayed, blocked, or changed. Published endpoint research has also
reported incomplete historical trade coverage in some tests; historical ticks
must be reconciled against exchange totals before use in a scalping backtest.

Therefore:

- `signal_eligible` remains false for all context records.
- `execution_enabled` remains false.
- No BUY/SELL signal, entry, target, or stop is generated from this endpoint.
- The app must continue to show WAIT until a separate AYAR-specific intraday
  candle pipeline and realistic cost model pass validation.

## Next validation stages

1. Confirm the complete current gold-ETF universe and exact instrument codes.
2. Add ETF NAV and premium/discount only after verifying the TSETMC response
   schema and units.
3. Add live order book and trade snapshots with explicit exchange timestamps.
4. Obtain historical intraday trades/candles and measure missing-record rates
   against official daily totals.
5. Validate session calendar, suspensions, price limits, liquidity, spread,
   fees, slippage, and corporate actions.
6. Run out-of-sample and walk-forward tests on verified AYAR data only.
7. Only after those gates pass, enable instrument-specific signal evaluation.
