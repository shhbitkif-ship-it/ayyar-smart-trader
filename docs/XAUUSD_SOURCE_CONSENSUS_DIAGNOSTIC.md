# XAUUSD Source Consensus Diagnostic

The Cloudflare Worker exposes an authenticated, read-only diagnostic endpoint:

`GET /v1/internal/market/consensus-diagnostic`

## Authentication

Send the existing backend-only bearer token in the `Authorization` header:

`Authorization: Bearer <BACKEND_CANDLES_TOKEN>`

Never place this token in the Android app, browser code, logs, screenshots, or query parameters.

## Supported requests

The default request checks all required timeframes:

`?symbol=xau`

Optional repeated interval parameters may narrow a diagnostic request, for example:

`?symbol=xau&interval=15m&interval=60m`

Only `xau` and unique intervals from `15m`, `60m`, and `1d` are accepted. The aggregate status is `CONVERGED` only when all three required timeframes are live, analysis-ready, and converged; a narrowed request remains `UNCONFIRMED` at aggregate level.

## Diagnostic fields

For each interval the endpoint reports provider request status, failure class, candle count, latest completed candle timestamps, age and freshness limit, data-quality status, analysis readiness, overlap count, latest timestamp match, and maximum OHLC spread against the configured tolerance.

Provider exception text and candle payloads are intentionally not returned. Provider credentials are never included.

## Safety

This endpoint is diagnostic only. Every response explicitly sets `signal_eligible: false` and `execution_enabled: false`. It does not generate signals, alter signal history, fabricate candles, or place orders. A diagnostic pass does not prove that the public production API or broker execution path is healthy.

## Observed XAUS timestamp alignment investigation (2026-12-03)

The deployed read-only diagnostic collected the following rejected completed points:

- `60m`: four points were offset by exactly 30 minutes. The samples were `2026-11-27T14:30:00Z` through `2026-11-27T17:30:00Z`.
- `1d`: 63 points were rejected: 41 at +4 hours, 21 at +5 hours, and one at +14 hours 30 minutes relative to a UTC-midnight boundary.
- The +4h/+5h daily pattern is consistent with a possible New York midnight/DST convention, and the 60m +30m samples coincide with a possible US regular-session phase. These are hypotheses from timestamps, not provider-confirmed metadata.
- The single +14h30 daily point does not fit the two dominant daily offsets and remains anomalous.

XAUS's published `/api/v1/chart` contract describes OHLCV points but does not publish an exchange-timezone or candle-boundary convention. Therefore **do not normalize timestamps, accept a fixed phase, or infer a timezone from the observed offsets alone**. Keep the affected provider payload rejected until its upstream timezone/session semantics are independently confirmed and a strict, DST-aware rule is covered by tests. A rejected or removed point must still cause a gap/coverage failure where applicable; never fill or interpolate it.

The latest production smoke run passed its safety assertions, but source consensus remains unconfirmed because XAUS is rejected and BIQUOTE alone is not sufficient. `signal_eligible` and `execution_enabled` remain false.

The XAUS OpenAPI describes `/api/v1/chart` as a **Yahoo Finance proxy**. Its documented response exposes OHLCV points but not Yahoo chart metadata such as `exchangeTimezoneName`, `gmtoffset`, or `dataGranularity`. Those upstream fields would be needed to distinguish a legitimate exchange-local candle boundary from malformed or shifted timestamps. Until XAUS exposes or documents that metadata, the worker cannot safely derive the correct phase from the public response alone.


## TSETMC Ayar discovery connectivity investigation (2026-12-03)

The post-deployment production smoke test completed successfully at the HTTP/safety-check level, but the Ayar-specific TSETMC discovery request remained unavailable:

- GET /api/Instrument/GetInstrumentSearch/عیار timed out on both bounded attempts (10 seconds each).
- Because exact instrument identity was not returned, the worker correctly did not guess an insCode; quote, order book, NAV, and trade-tape requests were not attempted.
- The smoke run showed the generic XAUUSD spot quote as fresh, but this does not establish an Ayar ETF quote.
- Public community-maintained TSETMC API notes report that the CDN API may be geo-restricted outside Iran and that an Iran-based egress/proxy may be required. This is not an official TSETMC guarantee and does not prove that this particular timeout is geo-blocking; upstream outage, routing, or CDN behavior remain possible.
- A bounded diagnostic field now distinguishes UPSTREAM_TIMEOUT_OR_NETWORK_ROUTE_BLOCKED from other request failures and records the endpoint host, attempt count, and elapsed time. It does not expose credentials or invent an instrument code.

**Next infrastructure decision:** if repeat diagnostics continue to time out, route TSETMC requests through a controlled Iran-based egress relay (or obtain an approved TSETMC data feed). Do not use a public/open proxy, embed relay credentials in the Android app, or treat a third-party quote page as TSETMC confirmation. Keep all Ayar signal and execution gates closed until instrument identity, quote freshness, order book, NAV, and trade-tape validations pass.

The separate XAUS/BIQUOTE consensus issue also remains open; a working Ayar quote would not resolve XAUUSD candle-source consensus.


## TSETMC relay identity validation note (2026-12-03)

The first GitHub Actions relay probe successfully resolved one exact Ayar instrument code, but the `ClosingPrice/GetClosingPriceInfo/{insCode}` response returned `closingPriceInfo.insCode = "0"` while the ETF NAV response echoed the discovered code. This is a known response shape in community-maintained TSETMC examples for the closing-price endpoint; it must not be interpreted as a verified instrument identifier by itself. The relay therefore now calls `Instrument/GetInstrumentIdentity/{insCode}` separately and requires its `instrumentIdentity.insCode` and normalized Persian ticker to match the exact discovery result, while NAV must also echo the same code. A quote-side `insCode="0"` is accepted only when those independent identity and NAV checks both pass. Any other mismatch is rejected. This exception is limited to the read-only display relay and never authorizes signals or execution.


A follow-up read-only relay probe observed the same `insCode="0"` sentinel in the `Instrument/GetInstrumentIdentity/{insCode}` response, while its `lVal18AFC` correctly returned `عیار` and the ETF NAV endpoint echoed the discovered 17-digit code. The relay therefore treats zero as a provider sentinel only when (1) exact search discovery returns one code, (2) NAV echoes that exact code, and (3) the identity endpoint queried with that code returns the exact Persian ticker. Any nonzero code mismatch or ticker mismatch remains rejected. This is a bounded compatibility rule for the observed TSETMC ETF response, not a general relaxation of identity checks.


## GitHub Actions Ayar relay status (2026-12-03)

- GitHub Actions egress reached `cdn.tsetmc.com` with HTTP 200; the search returned seven rows and exactly one normalized Ayar ticker match.
- The relay independently checks the discovered instrument code against ETF NAV and the instrument-identity endpoint. It also checks the exact Persian ticker before accepting a quote whose own `insCode` field is the provider's observed zero sentinel.
- The first complete relay attempt passed the identity checks but was correctly skipped because quote/NAV timestamps were about 20 hours old. This was an out-of-session observation, not a live quote. No stale price was stored or shown as current.
- A GitHub Actions OIDC identity, scoped to this repository, main branch, and this workflow, authenticates the relay POST. No shared API token is placed in the repository or workflow file.
- The schedule is limited to the Tehran equity session (09:00–12:30 IRST, Saturday–Wednesday), every five minutes. Outside-session pushes/manual runs skip stale quote/NAV data.
- Cloudflare stores the latest accepted snapshot for 15 minutes; the public Ayar snapshot endpoint rechecks quote and NAV age at read time. It is explicitly `DISPLAY_ONLY`, `signal_eligible=false`, and `execution_enabled=false`. Trade-tape data is intentionally omitted from this lightweight relay; this does not meet full trading-readiness criteria.


The production OIDC authorization probe was also verified from GitHub Actions: the Worker returned the expected HTTP 422 `REJECTED` response to an intentionally empty payload, proving the signed workflow identity was accepted while writing no data. The subsequent full relay attempt passed discovery, NAV, quote, order-book, and ticker-identity checks, then exited successfully without storing a snapshot because quote/NAV ages were approximately 72,926/73,032 seconds. The Worker deployment containing the OIDC verifier and freshness-on-read checks passed Cloudflare Worker tests, production API smoke tests, backend tests, and Android debug APK build; the post-deployment live API diagnostic job also completed successfully.


The standard Android `/v1/market/quotes` feed now appends AYAR only when a relay record exists. Fresh records are emitted with status `DISPLAY_ONLY`, source `TSETMC (نمایشی)`, and Rial units; stale records show no price and status `STALE`. The Android quote card labels `DISPLAY_ONLY` as «نمایشی». When no relay record exists, the pre-existing quote list and counts remain unchanged. The Ayar quote is not counted as a LIVE signal source.


## Follow-up live XAUS probe (2026-12-03 15:03 UTC)

The scheduled read-only probe confirmed that the currently published response does not expose Yahoo chart metadata: top-level keys were only `currency`, `data_state`, `interval`, `label`, `points`, `range`, and `symbol`. There was no `meta` object or exchange-timezone field.

At that probe:
- `15m` and `60m` both reported their latest point at `2026-12-03T14:53:02Z`, while the HTTP request completed around 15:03 UTC. The point timestamp is therefore not a normal interval-open boundary for either declared interval.
- `1d` reported its latest point at `2026-12-03T05:00:00Z`; the provider's `data_state.as_of` matched that point, but it was already about 10 hours old at request time.
- The provider reported `data_state.age_seconds=0` even though the independent age computed from `data_state.as_of` was about 608 seconds for intraday and 36,191 seconds for daily. This metadata inconsistency means the provider age field cannot override timestamp-based freshness checks.
- Intraday responses also contained recurring session gaps, and the daily series contained multi-day gaps. These must be evaluated separately from timestamp phase and must not be filled.

The diagnostic workflow now records optional Yahoo metadata keys, exchange timezone hints, and timestamp-offset distributions for each interval. These are observability fields only: **no offset correction, timezone inference, or signal eligibility is introduced**. XAUS remains rejected for the affected candle intervals until the upstream provider documents and supplies trustworthy candle-boundary semantics and independently consistent freshness metadata.
