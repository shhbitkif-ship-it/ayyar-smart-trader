# AYAR session-calendar research and integration boundary

Date checked: 2026-12-28

## Instrument scope

AYAR is a commodity gold ETF. Its unit-trading session must not be inferred from the schedule for commodity certificates or commodity derivatives. Those are distinct instruments even when they trade on the same exchange venue.

## Schedule evidence and conflicts

The previously recorded Mofid Securities notice (reproduced on its official Telegram channel) described commodity funds, including gold and silver funds, as trading 11:45–17:00 from 29 Ordibehesht 1405 until further notice. That is a broker-reproduced exchange notice, not a machine-readable instrument calendar.

A later report dated 16 Mehr 1405 says that, under a notice from the management of derivatives and new financial instruments at Iran Mercantile Exchange, the end of trading for commodity funds (including gold funds) moved from 17:00 to 18:00 effective 25 Mordad 1405. This is a material later change and supersedes the earlier 17:00 end-time lead, subject to confirmation from the primary exchange notice:
https://armaneghtesadi.com/977528/1405/07/16/

The same report says that from 9 Mehr 1405, Thursday sessions from 11:45 to 15:00 apply to commodity deposit certificates and commodity derivatives (with a stated exception for saffron deposit certificates). It does not say that gold ETF units such as AYAR trade on Thursdays. Do not extend the Thursday rule to AYAR.

Other public pages still show older or conflicting schedules. For example, an instrument-specific third-party page gives AYAR a 09:00–12:30 schedule, while a Tasnim report from 24 Esfand 1404 describes a temporary reopening window of 11:30–13:30. These are not sufficient to establish the current regular schedule:
- https://alanchand.com/gold-fund/ayar
- https://www.tasnimnews.ir/fa/news/1404/12/24/3540944/

A separate secondary page gives a 12:00–18:00 schedule for gold funds, but it is not the primary exchange source:
https://cfinance.ir/tool/bourse-hours/

## Newly observed broker notice (28 December 2026)

A post on the Agah Yaar Telegram channel says that trading hours for some market instruments will change from 8 Dey 1405. The post points users to the instrument status/session display in the broker platform, but the retrieved public post does not provide an AYAR-specific session definition or the underlying exchange notice. Therefore this is a freshness warning, not an authoritative AYAR calendar. Do not change AYAR hours based on it; obtain the full exchange notice and verify its instrument/market-segment scope and effective date first:
https://t.me/s/agah_yar

## 8 Dey 1405 market-hours update (checked 28 December 2026)

Agah Group's public channel announced that, from 8 Dey 1405, equities, rights and equity/mixed funds move to 09:00–13:00 (pre-open 08:45–09:00), and the closing auction for eligible listed equities runs 13:15–13:30. It separately states that commodity deposit certificates will also trade Thursdays 12:00–15:00 (pre-open 11:45–12:00). The announcement does not explicitly state a change to commodity gold ETF unit sessions such as AYAR, and the Thursday extension is expressly described for commodity deposit certificates, not AYAR ETF units. Therefore retain the existing research lead of 12:00–18:00 on Saturday–Wednesday for gold funds only as secondary evidence; do not add Thursday to AYAR. Require an official exchange notice explicitly covering the AYAR ETF or its exact market segment before runtime activation.

Sources checked:
- Agah Group announcement: https://t.me/s/agahcom?before=8681
- Secondary report on commodity gold-fund hours: https://armaneghtesadi.com/977528/1405/07/16/

## Current conclusion

- The later 18:00 end-time report is the strongest current public lead found for commodity gold funds.
- The current regular session start, pre-opening interval, exact effective notice, AYAR-specific Thursday status, and holiday/exception calendar are not yet verified from the primary exchange source.
- No fixed weekly hours or Thursday session are hard-coded.
- The evaluator must continue returning UNKNOWN unless it receives a fresh, provenance-complete, instrument-scoped schedule and a fresh live TSETMC quote.

## Required authoritative input

Before a calendar can be considered production-valid, the adapter must obtain an official exchange notice/calendar or authoritative instrument-specific trading-state feed and retain:
- exact instrument identifier / ISIN and market segment;
- effective-from and effective-to dates, timezone, and retrieval timestamp;
- explicit sessions (pre-open, continuous trading, closing auction, if applicable);
- exceptional sessions and exchange holidays;
- source URL or official notice identifier and version/hash.

A calendar for commodity certificates must not be silently reused for AYAR ETF units unless the official source explicitly scopes it to AYAR or the applicable market segment.

## Runtime behavior

The calendar validator is deliberately fail-closed. Missing calendar data, incomplete provenance, stale snapshots, invalid timezones, overlapping sessions, out-of-session candles, off-grid candles, or gaps inside a declared continuous session must block history validation. No synthetic candles are created.

The TSETMC executed-trade history remains research-only. This work does not enable signals, orders, or deployment.


## Executed-trade probe result (28 December 2026)

The scheduled diagnostic workflow completed successfully as a workflow, but the data probe itself returned SOURCE_UNAVAILABLE at INSTRUMENT_SEARCH: the GitHub Actions runner timed out while connecting to the TSETMC endpoint. No instrument match, daily rows, or executed-trade rows were obtained in this run. A successful workflow exit therefore means the diagnostic program handled the upstream failure safely; it does not mean market data was retrieved or validated.

Consequences:
- Do not infer current AYAR price, trading activity, candle completeness, or session hours from this probe.
- Keep signal_eligible=false, execution_enabled=false, and the decision at WAIT.
- Retry only as a diagnostic after network/source reachability is addressed; preserve the distinction between transport availability, instrument identity, and data-quality validation.

## Free-source fallback assessment (28 December 2026)

The source search found useful complementary sources, but no verified, permanently free, independent replacement for the executed-trade feed:

1. **TSETMC CDN mirror host (cdn10.tsetmc.com)** — community-maintained endpoint documentation lists it as a mirror of the TSETMC API host. It is the next low-cost transport experiment because it appears to expose the same exchange data without a new vendor or credential. It has not yet been probed by this project, and mirror equivalence, reachability from GitHub Actions, and AYAR trade-history coverage must be tested before adoption. The API remains unofficial/undocumented and has no stability guarantee.
   - https://github.com/BabakEslami/tse-market-data
   - https://github.com/mazaheriMahdi/fis-agent/blob/main/docs/domain/tsetmc-api.md

2. **Official webgw.tse.ir gateway** — community endpoint notes describe a gateway under the official tse.ir domain with live instrument/order-book and daily archive endpoints. The same notes report that it is reachable only from Iranian IPs in their tests. The documented endpoints are not a proven substitute for raw executed-trade prints. It may be revisited only if the runtime is lawfully hosted on a supported Iranian network and the exact instrument identity is confirmed.
   - https://github.com/BabakEslami/tse-market-data

3. **Shakhesban AYAR pages** — public pages currently show AYAR daily OHLC, volume, value, trade count, and some fund/order-flow summaries. This is useful as an independent daily aggregate cross-check, not as a source of timestamped individual executions. No public, stable, documented raw-trades API or redistribution permission was established in this review.
   - https://english.shakhesban.com/markets/fund/عیار/history
   - https://english.shakhesban.com/markets/fund/عیار

4. **FundAI API** — its developer documentation describes raw per-trade history (including time, price, quantity, trade number, and cancellation status), which is technically close to the missing input. However, each successful per-symbol/per-day raw-trades request costs 5 credits; new accounts receive 100 initial credits and later usage requires purchased credits. This is not a permanently free source, so it is excluded from the project's no-paid-API policy. Its documented live data is at least one minute delayed.
   - https://fundai.ir/developers

5. **Alanchand API** — the public API page advertises a three-day trial followed by paid subscription. It is excluded from the no-subscription/no-paid-API design. Its fund data may be useful for manual comparison during a trial, but it is not an approved runtime dependency.
   - https://alanchand.com/media/api

### Decision

- Keep TSETMC as the primary source and do not silently substitute daily aggregates for trade prints.
- Next technical probe: test the documented TSETMC mirror host from the existing diagnostics runner, using the same read-only endpoints and bounded timeouts. Record transport status separately for the primary and mirror hosts.
- If the mirror also fails, use public AYAR daily aggregates only as a separately labeled reconciliation/reference input; do not generate 1m/5m candles or intraday signals from daily OHLC.
- Do not add FundAI or Alanchand as runtime dependencies unless the user explicitly changes the free-only policy.
- Keep all execution and signal gates closed until instrument identity, trade completeness, session calendar, NAV alignment, liquidity, costs, and walk-forward validation are independently satisfied.


## Trade-history request-mode audit (28 December 2026)

A focused code review confirmed that `backend/app/tsetmc_ayar_history_fetcher.py` requests:

```
Trade/GetTradeHistory/{insCode}/{date}/false
```

This is intentional. The community endpoint reference for `pytse-client` documents that the `true` variant returns only part of the trades, while `false` is the full-history request mode (including cancellation records, which the project separately classifies and excludes from executed OHLC). Do not change the request to `true` as a workaround for incomplete coverage.

The current builder independently compares unique transaction count and executed quantity against the daily aggregate fields, then compares the generated candle totals again. This is a conservative rejection mechanism, not proof that the upstream trade feed is complete: the same upstream source supplies both the raw rows and the daily totals, and community reports of undercoverage need AYAR-specific multi-day replication.

Source note:
- `https://github.com/Glyphack/pytse-client/blob/master/pytse_client/tse_settings.py` documents the `false` request URL.
- `https://github.com/Glyphack/pytse-client` documents the `true` mode as returning only part of the trades.

### Result and next bounded experiment

- Keep the existing `false` request mode and all reconciliation gates unchanged.
- Do not interpret a successful response or a one-day count/volume match as completeness certification.
- The next transport experiment should compare the primary CDN host and the documented mirror host using the same AYAR instrument/date/path, recording HTTP/transport outcome, payload row count, distinct transaction count, daily count/volume reconciliation, and payload hash. A mirror is only a transport alternative unless evidence proves independent data provenance.
- No signal, order, deployment, or paid data dependency is enabled by this audit.



## TSETMC mirror-host claim re-evaluated (28 December 2026)

A second review found conflicting community endpoint references:
- One registry lists `https://cdn10.tsetmc.com` as a mirror base but does not establish that the same REST API paths are served there.
- Another endpoint reference explicitly says the JSON API answers only on `cdn.tsetmc.com`.

Neither is an official TSETMC API contract. The previous experimental code that treated `https://cdn10.tsetmc.com/api/` as an approved API base has therefore been withdrawn. The runtime remains pinned to the known primary `https://cdn.tsetmc.com/api/` host; no silent host fallback or mixed-host data is allowed.

Sources reviewed:
- `https://github.com/mazaheriMahdi/fis-agent/blob/main/docs/domain/tsetmc-api.md` lists the mirror hostname but labels the API as undocumented.
- `https://github.com/solitraderbusiness/tsetmc-mcp/blob/main/docs/endpoints.md` says the JSON API only answers on the `cdn.` subdomain.

The mirror is not considered a validated alternate until a controlled live request verifies exact endpoint paths, response schema, AYAR identity, and day-level reconciliation. This documentation/code correction does not change any trading gate: WAIT, signal disabled, execution disabled.


## Independent-source investigation: legacy TSETMC surfaces (28 December 2026)

A fresh endpoint survey suggests TSETMC exposes more than one historical transport family:
- Current JSON CDN: `https://cdn.tsetmc.com/api/`.
- Legacy delimited-data surface: `http://old.tsetmc.com/tsev2/data/`.
- Legacy service host: `http://service.tsetmc.com/tsev2/data/`.

A separate endpoint catalogue also lists historical `Trade/GetTradeHistory/{insCode}/{date}/false`, daily closing-price history, and best-limit history, but labels these routes as reverse-engineered / undocumented. A newer community endpoint test script lists 55 known endpoint patterns, including the legacy market-watch Excel route; it is a survey, not an official availability guarantee.

Potential next research path:
1. Inspect legacy data/service response formats and determine whether they expose per-execution AYAR trades (not only daily OHLC or snapshots).
2. If they do, compare one closed AYAR session against official daily `qTotTran5J`, `qTotCap`, and `zTotTran`.
3. Require transaction identifiers or another defensible deduplication key, cancellation semantics, instrument identity, timestamps, and full-session coverage before treating it as independent evidence.
4. Keep each provider's rows separate; never add two feeds together to manufacture completeness.
5. Until the source is directly probed and reconciled, it is only a research candidate and cannot change readiness.

References reviewed:
- `https://github.com/amirziveh/tsetmc-skill/blob/master/CLAUDE.md` (legacy data/service surfaces; explicitly reverse-engineered).
- `https://github.com/amirziveh/tsetmc-skill/blob/master/references/tsetmc-api-endpoints.md` (endpoint catalogue; reverse-engineered).
- `https://github.com/BabakEslami/tse-market-data/blob/main/scripts/test_active_tsetmc_endpoints.py` (community endpoint survey).

Important distinction: these legacy hosts are still within the TSETMC ecosystem, so they are not yet an independent market-data authority. They may offer transport redundancy or a different representation, but independent completeness evidence remains unproven. Current engine state remains WAIT; signal and execution disabled.


## Legacy execution-export candidate identified (28 December 2026)

The endpoint catalogue contains a more promising candidate than the previously noted daily-history route:

`http://old.tsetmc.com/tsev2/data/Export-txt.aspx?a=InsTrade&InsCode={insCode}&DateFrom={date}&DateTo={date}&b=0`

The catalogue describes this as an 11-column CSV export with headers, in contrast to `InstTradeHistory.aspx`, which is explicitly daily OHLC/volume/count summary data and is not a per-execution feed.

This distinction matters:
- `InstTradeHistory.aspx` cannot be used to construct intraday candles; it contains daily aggregates.
- `Export-txt.aspx?a=InsTrade` is a candidate for per-execution records, but the exact 11-column schema, timestamp semantics, transaction ID availability, cancellation flags, date inclusivity, pagination/row caps, and AYAR coverage have not yet been verified from a real response.
- The legacy endpoint is documented with HTTP, not HTTPS, in the community catalogue. It must not be used for production/live signals unless transport integrity and source authenticity are addressed. A successful response alone is not proof of completeness.
- The endpoint remains TSETMC-origin data, so it is an alternate representation/transport, not an independent market-data authority.

Next validation sequence:
1. Obtain a real closed-session AYAR response for a single date, read-only.
2. Record status, content type, byte count, header row, row count, and a redacted sample (no secrets).
3. Identify unique trade key, date/time, price, quantity, cancellation status and any row cap.
4. Reconcile unique rows, executed volume and trade count against official daily `qTotTran5J`, `qTotCap`, and `zTotTran`.
5. Compare against CDN `Trade/GetTradeHistory/{insCode}/{date}/false` as a separate feed. Never combine rows or claim independence merely because URLs differ.

No parser or runtime integration is enabled until these facts are confirmed. Trading readiness remains blocked (WAIT, signal disabled, execution disabled).


## CI verification and transport boundary (28 December 2026)

The pull-request verification for the current research change completed:
- Backend: 454 tests passed (one third-party deprecation warning).
- Railway Docker image build and container health smoke test: passed.
- Cloudflare Worker code tests: passed; this was a test job only, not a deployment.
- Android debug APK build: passed; no APK was installed or distributed.
- Production API smoke test: skipped as expected for a pull request.
- The separate read-only AYAR history diagnostic completed but could not pass instrument search: `URLError` caused by a network timeout. This is evidence that this GitHub Actions runner could not reach the current TSETMC search route during that run; it is not evidence that AYAR has no trades or that the endpoint is permanently unavailable.

The legacy `Export-txt.aspx?a=InsTrade` candidate remains documented only over HTTP in the reviewed community references. It is therefore not safe to wire into the production market-data path: cleartext transport does not provide authenticated integrity, and no HTTPS equivalent or official contract has been verified. Do not disable TLS verification or silently downgrade to HTTP to work around the CDN timeout.

Decision:
1. Keep runtime source pinned to the existing HTTPS CDN endpoint.
2. Keep the legacy export as a research-only candidate until a secure transport and actual schema are verified.
3. Next diagnostic work should separate DNS, TCP/TLS, HTTP status, and response parsing for the HTTPS CDN route, with bounded timeouts and no credentials. A transport failure must remain distinct from an empty/invalid market-data response.
4. No live-signal eligibility, trade execution, installation, deployment, paid service, or PR merge is authorized by these CI results.


## WebGW connectivity probe and deployment-region constraint (28 December 2026)

A read-only GitHub Actions probe was added for the TSE WebGW route. On run 1765, the job completed with diagnostic output:
- webgw.tse.ir request failed with URLError after approximately 11.1 seconds.
- No search response, ISIN, quote, or order-book payload was received. Therefore the search endpoint schema and AYAR identity were not validated by this run.
- The diagnostic job's green CI status means the probe ran and reported its failure safely; it does not mean WebGW was reachable.
- In the same run, the TSETMC CDN host resolved in DNS but all three TCP/443 connections timed out. TLS and HTTP were consequently not tested.
- The raw executed-trade diagnostic also timed out at instrument search. No evidence of missing AYAR trades was obtained.

Community endpoint documentation reports that WebGW is an exchange-site gateway using full ISINs and that its server access was observed to be restricted to Iranian IP addresses. This is reverse-engineered community evidence, not an official service guarantee. See the tse-market-data endpoint reference and its access notes.

Decision:
1. Do not treat WebGW as a working fallback from GitHub Actions or a typical non-Iran deployment region.
2. Do not hardcode a candidate AYAR ISIN or integrate WebGW responses until the exact AYAR instrument is resolved and payload identity, quote timestamps, and order-book fields are verified.
3. Do not route production traffic through an unverified proxy or ask the user to expose credentials. Any future Iran-region probe must be read-only, authorized, and separately reviewed for hosting cost and data integrity.
4. Keep both data-source adapters fail-closed. Signal remains WAIT; signal_eligible=false; execution_enabled=false.



## Readiness microstructure freshness gate and CI run 1768 (28 December 2026)

The readiness gate now independently checks the order-book and trade-tape observations rather than trusting a provider's `status: LIVE` label alone. Both observations must:
- carry the exact AYAR instrument code `34144395039913458` at the enclosing microstructure payload;
- identify their expected TSETMC payload source (`TSETMC BestLimits` for the book and `TSETMC Trade` for the tape);
- include an exchange timestamp that is timezone-aware, not future-dated beyond the allowed skew, and no older than 180 seconds at evaluation time.

Missing timestamps, stale observations, mismatched instrument identity, or unexpected source labels leave readiness blocked. This is a conservative observation gate; it does not prove source completeness or exchange authority.

Added regression tests cover stale book/tape timestamps, missing timestamps, and a wrong AYAR instrument code. Pull-request CI run 1768 on head `9ec9e99e57628e8153bd9bb98b812817b9f13628` reported:
- Backend: 457 passed, one third-party deprecation warning.
- Railway Docker image build and `/health` smoke test: passed.
- Cloudflare Worker unit/integration/bundle tests: passed (code tests only; no deployment).
- WebGW probe job completed but its diagnostic outcome was a network timeout at instrument search; no AYAR ISIN, quote, or L1 book was received.
- TSETMC CDN transport diagnostic: DNS succeeded, but TCP/443 timed out to all three resolved addresses; TLS and HTTP were not tested.
- Executed-trade history diagnostic: `SOURCE_UNAVAILABLE` at `INSTRUMENT_SEARCH` due to timeout. No conclusion about AYAR trade availability or feed completeness can be drawn.
- Android debug APK build was still running when this note was recorded; no APK installation or distribution occurred.
- Production API smoke tests were skipped for this pull request.

The green status of a diagnostic job indicates that the diagnostic script ran successfully and reported its result; it does not mean the external source was reachable. Keep signal decision at WAIT, with signal and execution disabled. No deployment, PR merge, paid service, or user installation is authorized.
