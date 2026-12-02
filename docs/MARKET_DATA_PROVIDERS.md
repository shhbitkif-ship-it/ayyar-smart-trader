# Broker and live market-data integration

## Decision

Broker-originated market data is a valid next step, but it must be integrated as **read-only data first**. A broker quote is not automatically a tick feed, an executable price, or an independent confirmation of global XAU/USD.

Keep live order placement disabled. Never scrape an authenticated account, store a brokerage password, bypass a CAPTCHA, or infer a quote timestamp from the time our Worker fetched it.

## Candidate sources

| Source | Market coverage | Access model | What is verified | Intended role |
|---|---|---|---|---|
| HedgeTech Core / HedgeTech Python SDK | Iran Mercantile Exchange (IME) futures, options and deposit certificates; TSE/IFB shares, funds and related instruments | Authenticated account; REST snapshots and WebSocket streams | The published SDK documents live snapshots and WebSocket streams through `core.hedgetech.ir`. It requires a HedgeTech account. | Preferred candidate for authorized live Iranian exchange data, subject to confirming the exact gold instrument, permissions, latency and redistribution rights. |
| Mofid Bourse View (EasyTrader ecosystem) | Tehran exchange stocks and ETFs, including gold ETFs where listed | Unofficial public JSON endpoints used by Mofid's website; no documented public API | A third-party read-only integration reports 30–60 second polling/cache, unaudited/delayed data, and 1-minute-to-weekly history. The broker does not document this as a public API. | Optional secondary snapshot for the exact ETF symbol (for example, عیار), not a tick feed and not a proxy for spot XAU/USD. |
| Agah public market views | Iranian listed shares and funds | Unofficial public website JSON; no documented public API | A third-party read-only integration reports polled snapshots and non-guaranteed freshness. | Possible second Iranian-market comparison source after a live smoke test. |
| StreamData | Iranian gold/FX, Tehran market, global FX/metals and other markets | API token; REST and WebSocket | The service advertises streaming and REST data, with stated limits of 60 REST requests/minute and 5 WebSocket connections. Current price, licensing and latency were not independently confirmed. | Candidate for broad Iranian + global feeds after written pricing, latency and data-use terms are confirmed. |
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

No broker feed is currently approved for live signals. HedgeTech's documented stream capability is the strongest official candidate, but account entitlement and exact instrument coverage still need confirmation. Mofid/Agah public views are useful research leads, not guaranteed real-time APIs. StreamData requires token/pricing/terms confirmation. Until a provider passes the acceptance gates, the existing engine must continue to return `NO_TRADE` whenever its current source-consensus checks fail.


## Talasanj free API setup

Talasanj's official developer page publishes these limits:
- Unauthenticated testing: 10 requests/minute and 30 requests/day per IP.
- Free API key: 60 requests/minute and 20,000 requests/day.
- Up to 2 simultaneous live-stream connections on the free tier.
- The provider says prices update about every 20 seconds and offers `GET /api/v1/stream` (SSE), emitting a `prices` event when a price changes plus a 25-second keep-alive. The free tier permits 2 concurrent streams per key. Polling faster than the stated update cadence adds no value. Implement SSE only after testing Worker connection lifetime, reconnect/backoff and event parsing.
- Source attribution to `talasanj.info` is required on displayed prices, including the free tier.

For the shared Cloudflare Worker, use a free key rather than relying on the low-volume unauthenticated trial:

1. Open the official [Talasanj developer page](https://talasanj.info/توسعه-دهندگان) and follow its API-key creation flow.
2. In Cloudflare Dashboard, open **Workers & Pages → ayyar-smart-trader-api → Settings → Variables and Secrets**.
3. Add a **Secret** named `TALASANJ_API_KEY` and paste the key there. Never put it in GitHub source, Android resources, logs, or chat.
4. Verify the Worker reports Talasanj as its quote source and that each symbol has a provider timestamp within the configured freshness limit.
5. Keep the provider's source attribution visible in the app wherever its prices are displayed.

The Worker adapter already reads `TALASANJ_API_KEY`, validates each symbol's price, unit and source timestamp, and falls back when the provider is unavailable. The provider's own terms say its public-market prices may be delayed by several seconds to about one minute and must not be relied on to execute trades. Therefore Talasanj can be a supplementary Iranian-market reference, but it must not by itself qualify a scalping signal or be described as exchange-tick real time. Keep the strict freshness gate, display required attribution, and shadow-test the feed. Assess SSE reconnect behavior and actual source timestamps separately before implementing it.
