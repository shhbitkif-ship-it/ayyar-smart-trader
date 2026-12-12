# Broker and live market-data integration

## Decision

Broker-originated market data is a valid next step, but it must be integrated as **read-only data first**. A broker quote is not automatically a tick feed, an executable price, or an independent confirmation of global XAU/USD.

Keep live order placement disabled. Never scrape an authenticated account, store a brokerage password, bypass a CAPTCHA, or infer a quote timestamp from the time our Worker fetched it.

## Current no-key market-data plan

This implementation removes the quote snapshot's dependency on Talasanj and on any user-created API key.

- **Iranian gold, coins and USD/IRT:** NerkhAra's public JSON endpoint, `https://nerkhara.com/api/v1/latest.json`. Its published API requires no key or sign-up and refreshes on a roughly ten-minute cycle. Preserve each row's `updated_utc`, `stale`, `sources`, and `spread_pct` fields. The Worker exposes a fresh NerkhAra row as `REFERENCE`, keeps its timestamp and source metadata, and explicitly sets `signal_eligible=false` and `execution_enabled=false`. A stale or invalid row has no displayed price.
- **Global XAU/USD spot:** NerkhAra's XAU row is not promoted to a live spot quote. The app accepts this snapshot only from the separate XAUS endpoint after its source timestamp, unit, provider age and 120-second maximum age all pass validation. If XAUS is unavailable or stale, XAU/USD is unavailable.
- **Global XAU/USD candles:** Continue to use the existing XAUS and BIQUOTE completed-candle validation and multi-timeframe consensus. XAUS's published `/api/v1/chart` contract guarantees OHLCV points but does not require a `data_state` object; therefore freshness for these bars is measured from each interval's latest completed candle close. If an optional `data_state.status` is present, any value other than `fresh` is rejected. SiftingIO remains an optional read-only diagnostic path; it is not required to obtain Iranian reference prices and a passed probe still does not authorize a signal.
- **No synthetic fallback:** Never substitute daily means for intraday candles, never use a NerkhAra reference quote to satisfy the XAU/USD spot gate, and never turn a fetch time into a source timestamp.

NerkhAra's own documentation states that its data refreshes every ten minutes and is informational rather than a broker execution quote. See the [official API documentation](https://nerkhara.com/en/api/) and [methodology](https://nerkhara.com/en/methodology/).


## Candidate sources

| Source | Market coverage | Access model | What is verified | Intended role |
|---|---|---|---|---|
| HedgeTech Core / HedgeTech Python SDK | Iran Mercantile Exchange (IME) futures, options and deposit certificates; TSE/IFB shares, funds and related instruments | Authenticated account; REST snapshots and WebSocket streams | The published SDK documents live snapshots and WebSocket streams through `core.hedgetech.ir`. It requires a HedgeTech account. | Preferred candidate for authorized live Iranian exchange data, subject to confirming the exact gold instrument, permissions, latency and redistribution rights. |
| Mofid Bourse View (EasyTrader ecosystem) | Tehran exchange stocks and ETFs, including gold ETFs where listed | Unofficial public JSON endpoints used by Mofid's website; no documented public API | A third-party read-only integration reports 30–60 second polling/cache, unaudited/delayed data, and 1-minute-to-weekly history. The broker does not document this as a public API. | Optional secondary snapshot for the exact ETF symbol (for example, عیار), not a tick feed and not a proxy for spot XAU/USD. |
| Agah public market views | Iranian listed shares and funds | Unofficial public website JSON; no documented public API | A third-party read-only integration reports polled snapshots and non-guaranteed freshness. | Possible second Iranian-market comparison source after a live smoke test. |
| StreamData | Iranian gold/FX, Tehran market, global FX/metals and other markets | API token; REST and WebSocket | The service advertises streaming and REST data, with stated limits of 60 REST requests/minute and 5 WebSocket connections. Current price, licensing and latency were not independently confirmed. | Candidate for broad Iranian + global feeds after written pricing, latency and data-use terms are confirmed. |
| TSETMC public JSON | Exact Ayar ETF unit price (عیار) | Public, undocumented JSON endpoints; no API key; may block non-Iranian networks | Symbol/name are resolved at runtime; source trade timestamp, instrument status and Rial-to-Toman conversion are validated. Last trade may be delayed; no documented SLA. | Separate read-only shadow endpoint `/v1/market/ayar`; never used as XAU/USD confirmation or signal input. |
| Existing XAUS + BIQUOTE | Global XAU/USD spot/candles | Public read-only feeds | Current code validates freshness, completed bars, OHLC integrity, gaps and cross-provider consensus. | Remains the current global XAU/USD path; do not replace its validation gates. |

## Instrument separation

- **XAU/USD spot** is a global OTC/CFD reference quote, normally in USD per troy ounce.
- **عیار (Ayar)** is a listed Iranian gold ETF unit traded on the Iranian commodity exchange. Its price includes ETF-specific supply/demand, premium/discount to NAV, local trading hours and market microstructure.
- **18k gram, mesghal, coin and USD/IRT** are separate Iranian price series with their own units, sources and update schedules.

Never compare or merge these as if they were the same instrument. A live Ayar quote can support a separate Ayar instrument view and later a dedicated Ayar strategy; it cannot confirm an XAU/USD candle.

## Acceptance gates for a broker adapter

A provider must pass all of these before its data can be labelled LIVE or used by a signal:

1. **Instrument identity:** exact exchange symbol/ISIN and asset type are resolved from the provider, not guessed or hard-coded from a third-party page.
2. **Source timestamp:** use the provider's actual exchange/trade timestamp. Fetch time is metadata only and cannot make an old quote fresh.
3. **Freshness:** set an instrument-specific maximum age. For a broker snapshot cached/polled every 30–60 seconds, expose that cadence honestly; do not market it as tick-by-tick.
4. **Market state:** detect trading session, halt, auction, closed market and stale last-trade time. A previous session's close is not a live quote.
5. **Price integrity:** positive finite values, expected unit/currency, valid bid/ask ordering, and no impossible jumps without a flagged market event.
6. **Candles:** only completed bars; validate monotonic aligned timestamps, OHLC bounds, duplicates and gaps. Do not synthesize missing bars.
7. **Independent consensus:** compare only equivalent instruments and matching intervals. Ayar ETF data must not be cross-validated against XAU/USD spot as though they were identical.
8. **Operational limits:** bounded timeouts, low request rate, caching within provider terms, explicit attribution, and clear handling of HTTP 401/403/429/5xx.
9. **Permissions:** confirm the provider permits the intended personal/app display and any redistribution. Unofficial website endpoints may change or be restricted without notice.
10. **Fail closed:** if any required field is absent or stale, return UNAVAILABLE/STALE and block dependent signals.

## Implementation sequence

1. Confirm whether HedgeTech has enabled a read-only Data Engine account for the user and whether it exposes the exact gold ETF/futures/certificate instruments needed. Use only Data Engine permissions; do not enable EMS order execution.
2. Run a time-bounded live diagnostic from the deployed backend: provider timestamp, local receive time, latency, quote age, reconnects, missing messages, symbol identity and market state. Do not log credentials or JWTs.
3. In parallel, validate whether Mofid's public Ayar snapshot is accessible from the Cloudflare Worker and record its real last-trade timestamp. Treat it as an experimental secondary snapshot only.
4. Add the provider behind a feature flag and a dedicated instrument endpoint. Do not alter the existing XAU/USD consensus or permit an Iranian ETF quote to satisfy it.
5. Keep the source in shadow mode until at least several full trading sessions have been observed and the timestamp/freshness/error-rate checks pass. Only then consider it for a separate paper strategy.

## Current status

TSETMC is now wired as a separate read-only Ayar ETF shadow endpoint. It is not a broker feed, has no documented latency SLA, and remains excluded from the signal engine. No Iranian feed is currently approved for live signals. HedgeTech's documented stream capability is the strongest official candidate, but account entitlement and exact instrument coverage still need confirmation. Mofid/Agah public views are useful research leads, not guaranteed real-time APIs. StreamData requires token/pricing/terms confirmation. Until a provider passes the acceptance gates, the existing engine must continue to return `NO_TRADE` whenever its current source-consensus checks fail.


## Owner scope update — 2026-12-12 (authoritative)
The product scope is **Iranian gold market only**. Global XAU/USD, XAUS, BIQUOTE and SiftingIO are excluded from the product's signal path. Their historical diagnostics may remain in the repository for audit purposes, but must not be used to produce user-facing trading signals.

The primary planned tradable instrument is the Iranian gold ETF عیار (AYAR). Domestic gold, coin and local FX quotes are separate reference series, not substitutes for an AYAR quote or order book. TSETMC's current AYAR adapter remains read-only and is not signal-eligible. No Iranian feed is approved for live signals yet.

Before AYAR paper signals can be enabled, validate exact instrument identity, exchange/source timestamps, market session and halt state, quote, NAV, bid/ask/order book, trade tape, volume/turnover, spread/liquidity, premium/discount and independent domestic-source agreement over multiple full trading sessions. Missing, stale, inconsistent or incomplete inputs must return NO_TRADE. Automatic execution stays disabled.
