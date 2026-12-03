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


## Third-source entitlement review (2026-12-03)

The official provider documentation was rechecked before treating either candidate as a consensus source.

### Naif free API

The official plan documentation states: 1,500 requests/day, at most 1 request/second and 30/minute, one-minute refresh, only one-minute candles for the previous 24 hours, no SSE streaming, attribution required, one verified domain plus one IP, and no data redistribution. The current Worker diagnostic correctly checks the account's actual `/usage` entitlements, the source timestamp on XAUUSD rates, and completed one-minute candles. It is intentionally diagnostic-only.

**Decision:** Naif free tier is useful for a private, read-only observation and short-window comparison if its key is configured server-side. It is not approved as a third signal-consensus provider: the free plan has no redistribution permission, its candle history cannot support 15m/60m/1d multi-timeframe validation, and minute-level refresh is not a tick feed. Do not expose its prices through the public app/API or merge its data into XAUS/BIQUOTE consensus under the free entitlement.

### GoldPrice.dev keyless/free API

The official documentation states that keyless and Free spot responses are delayed by 15 minutes. Free history includes only 30 days of daily data; intraday bars are not included in the Free tier. Its keyless XAU spot endpoint can therefore serve only as an independently labelled delayed reference / offline cross-check, not as live confirmation or a scalping signal input.

**Decision:** Do not add GoldPrice.dev keyless/Free to live consensus. It may be used in a separate research-only daily comparison if the source timestamp and `delayed_minutes` are retained and displayed honestly.

### Required next path

A suitable third source for live consensus must provide documented source timestamps and timezone/bar-boundary semantics, matching completed OHLC intervals, sufficient historical depth, measurable freshness/latency, independently operated upstream data lineage, and explicit permission for the intended app display/use. Until one candidate meets all conditions, keep the current two-source gate fail-closed and keep order execution disabled.

Official documentation reviewed:
- Naif API docs: https://naif.ae/docs
- Naif pricing/plan limits: https://naif.ae/pricing
- GoldPrice.dev API reference: https://goldprice.dev/docs/api-reference
- GoldPrice.dev Free plan limits: https://goldprice.dev/free-plan-limits


## Automated historical-only probe (2026-12-03)

Added `.github/workflows/algospecial-historical-diagnostics.yml`. It can be run manually or weekly and requests a fixed historical XAUUSD M15 sample from 2026-10-01 through 2026-10-03. It records only response/schema and data-quality metadata (row count, malformed rows, OHLC violations, duplicate timestamps, and raw timestamp range); it does not print price values.

The probe deliberately preserves the provider's naive broker-server timestamps without converting them to UTC. The fixed broker timezone and daylight-saving convention have not been independently established. The workflow labels the feed `HISTORICAL_ONLY_NOT_LIVE`, `signal_eligible=false`, and `execution_enabled=false`. A successful historical-quality probe is not evidence of live freshness, provider independence, or permission to redistribute the data.


## Automated provider availability recheck (2026-12-03, 18:18 UTC)

The scheduled live-source gate now also requests AlgoSpecial M15, H1 and D1 bars over a rolling 30-calendar-day window and checks its provider quality endpoint. This is a read-only probe; its timestamps remain broker-server time and are never converted or used by the signal engine.

Observed result:

- All three OHLC requests returned HTTP 200 but **zero rows** for the requested 2026-11-03 through 2026-12-03 window.
- The provider quality catalog still reported its latest available bar as **2026-10-30** for M15 and H1, and 2026-10-30 for D1. Thus the catalog's latest sample was about 34 days behind this recheck, and no recent/live bars were available.
- Provider quality metadata reported M15 grade A (97/100), H1 grade A (98.6/100), and D1 grade B (88.3/100). These are provider-reported historical scores, not an independent audit. The report also listed 2,942 M15 gaps, 66 H1 gaps, and 467 weekend D1 bars, alongside zero/missing spread warnings.
- The earlier fixed historical sample (2026-10-01 to 2026-10-03) returned 176 valid M15 rows, zero malformed rows, zero OHLC-bound violations, zero duplicate timestamps, 174 normal 15-minute deltas and one 75-minute gap. Its last returned timestamp was 2026-10-02 20:45:00, before the requested end date.
- BIQUOTE's latest completed bars were timestamped in UTC and passed its initial per-provider checks, but this alone does not establish independent upstream lineage. XAUS still failed the stricter timestamp-alignment/freshness checks: its daily chart advertised `data_state.age_seconds=0` while the source timestamp was about 47,876 seconds old at probe time.

**Decision:** AlgoSpecial remains historical-only and is not a candidate for live consensus at this time. The rolling-window zero-row result and quality catalog's October 30 cutoff make it unsuitable for current live validation; its historical sample may still be useful for offline research once its broker-server timezone is independently established. Do not repair the XAUS offsets by applying guessed timezone shifts. The existing live gate correctly remains `NO_TRADE`, with `signal_eligible=false` and `execution_enabled=false`.


## BIQUOTE upstream-source lineage review (2026-12-03)

The live provider probe's `/api/active` response identified the XAUUSD instrument with `source: "ScoreCM.com"`. BIQUOTE's own public documentation says its live ticks come from MetaTrader 5 feeds and shows the active-symbol response with ScoreCM.com as the XAUUSD source. This is more specific than the earlier generic description of BIQUOTE as a public quote API.

- BIQUOTE API documentation: https://biquote.io/docs/
- BIQUOTE product overview and feed description: https://biquote.io/
- ScoreCM's public site describes XAUUSD as a CFD/metals instrument and advertises MT5 trading: https://www.scorecm.com/en/metals

**Assessment:** BIQUOTE's observed XAUUSD feed is a broker MT5/CFD quote stream attributed to ScoreCM.com, not an exchange-centralized gold spot tape. The public evidence does not establish whether XAUS independently sources its prices or whether it has any shared upstream venue/broker relationship with ScoreCM. Therefore, the observed BIQUOTE source label is useful lineage metadata but is not sufficient to attest independence from XAUS.

**Implementation consequence:** Preserve BIQUOTE's source/exchange metadata in diagnostics and continue to report upstream independence as `UNVERIFIED`. Do not set `OHLC_PROVIDER_INDEPENDENCE_VERIFIED=true` based solely on price agreement or the ScoreCM source label. The current safety gate correctly remains fail-closed, and the production API smoke-test job was skipped on this PR run (the Worker tests, backend tests, Android debug APK build, and consensus gate all passed).


## SiftingIO XAUUSD aggregated-feed candidate (2026-12-03)

The official SiftingIO pages document a dedicated XAUUSD spot product with live REST/WebSocket quotes, bid/ask, Unix-millisecond engine timestamps, and historical OHLC bars from one minute upward. Its XAUUSD page describes the published value as an aggregate across multiple independent sources rather than a single broker feed. The free commodities tier is documented as including live and historical gold prices, 10,000 REST calls/month, 60 requests/minute, one WebSocket connection, and five symbol subscriptions; an account and API key are required.

**Potential value:** This is the strongest candidate found so far for a third *aggregated spot-reference* feed, because its stated product model differs from BIQUOTE's observed ScoreCM MT5 broker feed. Its UTC/Unix-millisecond event timestamp is also easier to age-check than XAUS chart timestamps or AlgoSpecial's unresolved broker-server time.

**Important limitations / unverified facts:**

- SiftingIO says source scores and per-source breakdowns remain internal; raw upstream names and upstream timestamps are not exposed on the public wire. Its public methodology describes independent venues, but we cannot independently verify which venues currently contribute to XAUUSD or prove that none overlaps XAUS's upstream.
- The provider's published timestamp is the SiftingIO engine production time, not each upstream venue's original event time. It is useful for measuring publication age, but does not independently establish upstream latency.
- Its XAUUSD history depth varies with source coverage. The general free-tier page says full available history, not a fixed guaranteed start date for XAUUSD; actual returned bars must be measured.
- A free account and API key are required. No key is currently configured in this repository, so no live API response, entitlement, rate-limit header, quote age, candle quality, or reconnect behavior has been tested.
- SiftingIO describes its data as aggregated/calculated third-party market data and disclaims guarantees of accuracy, completeness, and timeliness. Its terms and app-display permissions must be checked before public use.

**Decision:** CONDITIONAL_CANDIDATE_NOT_YET_VALIDATED. Do not add SiftingIO to the production consensus or signal engine yet. First run a read-only probe after a free key is deliberately provisioned in a server-side secret. Capture quote timestamp age, bid/ask sanity, cadence, WebSocket reconnects, and completed 15m/60m/1d bars over several sessions. Retain the source classification as an aggregated spot reference, distinct from BIQUOTE's broker CFD stream. Then compare price/time behavior against XAUS and BIQUOTE without assuming independence. A SiftingIO-vs-BIQUOTE agreement alone is not enough to attest independence because SiftingIO's raw venue list is not public.

**Safety:** Keep signal_eligible=false for the probe, keep the current consensus gate unchanged, and keep execution_enabled=false. No API key, account credential, or provider data was added to the repository.

Official references:
- XAUUSD product and endpoint semantics: https://sifting.io/symbols/commodities/XAUUSD
- Free market-data tier and commodities inclusion: https://sifting.io/free-market-data-api
- Data methodology and source opacity: https://sifting.io/data-methodology
- REST/WebSocket API quickstart: https://sifting.io/docs/quickstart
