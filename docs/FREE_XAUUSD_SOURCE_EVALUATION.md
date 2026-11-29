# Evaluation of additional free XAU/USD data sources

**Status: research only — no provider approved for live signal eligibility.**

This note records two additional public candidates found during the data-quality review. It deliberately separates historical/backtest usefulness from live-market suitability.

## Candidate summary

| Provider | Publicly documented free access | Potential use | Important limitation |
|---|---|---|---|
| AlgoSpecial Data API | No-key OHLC JSON/CSV; documented 60 requests/minute, 1,000/day, up to 2,000 rows and 31-day preview | Independent historical M1/M5/M15/H1 data for offline comparison and backtest fixtures | Timestamps are broker-server time; dataset provenance, update cadence and live delivery are not established by the public guide. Do not treat fetched historical rows as live candles. |
| Naif API | Free key; documented 1,500 requests/day, 60-second updates, REST and SSE; candle endpoint supports XAUUSD | Candidate for a future read-only live quote/stream probe and short-window candle diagnostics | Free-tier resolution/history entitlements must be checked from the account usage endpoint. The last candle may be open. Underlying market source, timestamp semantics and independent relationship to existing feeds need validation. |
| XAUS | No key; spot endpoint with explicit `data_state.as_of` and age; documented 60-second cache | Existing spot reference; daily/intraday history for research | Public docs describe intraday as its own 5-minute sampled series; it is not a substitute for an independently sourced consolidated exchange feed. |
| GoldPrice.dev | Free/keyless bars for recent daily XAU/USD; free tier does not include intraday bars | Daily history and long-term context only | Free/keyless spot is documented as 15 minutes delayed; intraday bars require paid tiers. Not suitable as a free live scalping feed. |

## Acceptance tests before any integration

1. Identify the exact instrument, quote convention, currency, unit, and provider/source identity.
2. Capture the provider's event/bar timestamp separately from local receive time. A server fetch timestamp must never be substituted for source time.
3. Confirm whether data is live, delayed, sampled, or historical. Expose this classification in diagnostics.
4. For candles, reject the current forming bar; validate monotonic timestamps, interval alignment, OHLC bounds, duplicates, gaps, and timezone conversion.
5. Measure latency and timestamp age over multiple market sessions, including reconnects and provider outages.
6. Check free-tier limits, key handling, attribution, caching, and personal/commercial use terms before enabling polling or streaming.
7. Compare only equivalent XAU/USD instruments and matching intervals. Never use an Iranian ETF quote such as عیار as confirmation for global spot XAU/USD.
8. Keep the existing XAUS + BIQUOTE consensus gate unchanged until a candidate passes a documented live smoke test.
9. Fail closed: missing timestamps, unknown timezone, stale data, partial candles, or provider disagreement must produce STALE/UNAVAILABLE and NO_TRADE.

## Recommended sequence

- Use AlgoSpecial only as an offline historical cross-check initially. Normalize its broker-server timezone only after the exact timezone/DST convention is confirmed; otherwise retain raw timestamps and mark the series ineligible.
- Run a read-only Naif probe behind a feature flag. Record HTTP/SSE availability, actual source timestamps, cadence, latency, reconnect behavior, symbol identity, and candle closure. Do not use its data for signals during the probe.
- If Naif passes all tests, add it as a separately named provider and require agreement with an independently operated source. Do not silently replace XAUS or BIQUOTE.
- Do not enable order execution. The product remains signal-only with execution disabled.

## Public references

- AlgoSpecial API overview: https://www.algospecial.com/data-api/
- AlgoSpecial XAUUSD API details: https://www.algospecial.com/data-api/xauusd/
- Naif API documentation: https://naif.ae/docs
- XAUS API documentation: https://xaus.com/api/
- GoldPrice.dev API reference: https://goldprice.dev/docs/api-reference

Documentation reviewed 2026-11-29. Provider claims are not independent proof of accuracy or uptime; re-check current terms and live behavior before implementation.
