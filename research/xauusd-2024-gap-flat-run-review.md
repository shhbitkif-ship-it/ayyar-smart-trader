# XAUUSD 2024 historical data review: gaps and flat candles

**Scope:** Dukascopy-node hourly XAUUSD BID and ASK exports, 2024-01-01 through 2025-01-01 (UTC), 8,724 rows per side. Descriptive research only; this does not admit the data to backtests or live trading.

## Integrity and alignment

- BID rows: 8,724; ASK rows: 8,724.
- BID and ASK timestamp sequences match exactly.
- Three timestamp gaps contain 58 absent hourly rows in total.
- No gap is filled and no candle is synthesized.

| Previous candle open (UTC) | Next candle open (UTC) | Missing hourly opens | Base-session opens among missing |
|---|---|---:|---:|
| 2024-05-31 20:00 | 2024-06-01 00:00 | 3 | 0 |
| 2024-08-30 20:00 | 2024-09-01 00:00 | 27 | 0 |
| 2024-11-29 19:00 | 2024-12-01 00:00 | 28 | 2 |

The first two gaps fall entirely outside the published weekly XAUUSD base session. The final gap contains two hourly opens that the base weekly calendar considers open: 2024-11-29 20:00 and 21:00 UTC. Both fall on Friday 29 November, which overlaps Dukascopy's 27 November 2024 Thanksgiving notice warning of special market closures on Thursday and Friday. This makes the gap holiday-consistent, but the notice does not provide the exact hourly XAUUSD schedule, so the two rows are not automatically cleared. The other 56 missing hourly opens coincide with the weekly closed period.

## Flat-candle review

A flat candle is defined strictly as open = high = low = close.

| Metric | BID | ASK |
|---|---:|---:|
| Flat candles | 2,786 | 2,786 |
| Flat share of all rows | 31.93% | 31.93% |
| Candles inside the weekly base session | 6,023 | 6,023 |
| Flat candles inside the weekly base session | 85 | 85 |
| In-session flat share | 1.41% | 1.41% |
| Candles outside the weekly base session | 2,701 | 2,701 |
| Flat candles outside the weekly base session | 2,701 | 2,701 |

All 2,701 candles outside the base session are flat. Therefore most of the headline 31.93% flat share is consistent with the scheduled weekly closure. The 85 in-session flat candles form 11 runs, all on dates associated with major holidays or holiday-period notices:

| Start (UTC) | End (UTC) | Candles | Date/event to cross-check |
|---|---|---:|---|
| 2024-01-01 00:00 | 2024-01-01 21:00 | 22 | New Year's Day |
| 2024-01-15 20:00 | 2024-01-15 21:00 | 2 | Martin Luther King Jr. Day |
| 2024-02-19 20:00 | 2024-02-19 21:00 | 2 | Presidents' Day |
| 2024-03-28 22:00 | 2024-03-29 20:00 | 23 | Good Friday / Easter weekend |
| 2024-05-27 19:00 | 2024-05-27 20:00 | 2 | Memorial Day |
| 2024-06-19 19:00 | 2024-06-19 20:00 | 2 | Juneteenth |
| 2024-07-04 19:00 | 2024-07-04 20:00 | 2 | US Independence Day |
| 2024-09-02 19:00 | 2024-09-02 20:00 | 2 | Labor Day |
| 2024-11-28 20:00 | 2024-11-28 21:00 | 2 | Thanksgiving |
| 2024-12-24 19:00 | 2024-12-24 21:00 | 3 | Christmas-period schedule |
| 2024-12-24 23:00 | 2024-12-25 21:00 | 23 | Christmas Day |

The seven two-candle runs are not automatically errors: Dukascopy published special CFD/bullion trading-break notices for US holidays including Martin Luther King Jr. Day, Presidents' Day, Memorial Day, Juneteenth, Independence Day, Labor Day and Thanksgiving. The Good Friday and Christmas clusters also overlap Dukascopy's published Easter and Christmas/New Year closure notices. The notices confirm that special schedules existed, but the exact historical hourly XAUUSD schedule for every row is not available in the evidence collected here. These runs are therefore **holiday-consistent candidates**, not automatically cleared data.

A continuous same-price sequence spans 72 hourly rows from 2024-03-28 22:00 UTC to 2024-03-31 21:00 UTC. The session annotator splits this sequence at the base-session boundary; its longest in-session segment is 23 candles. The 72-row sequence is consistent with an Easter-period closure, but does not prove the exact provider schedule.

## BID/ASK close spread (descriptive only)

Using matched hourly candle closes, ASK close minus BID close:

- Median: 0.410 USD
- Mean: 0.593 USD
- 95th percentile: 1.462 USD
- 99th percentile: 1.940 USD
- Maximum: 3.225 USD
- Minimum: 0.185 USD

These are historical candle-close differences, not executable tick spreads and not a substitute for broker-specific spread, commission, slippage, or fill modelling.

## Admission decision

- `live_eligible = false`
- `backtest_eligible = false`
- `automatic_backtest_admission = false`
- Do not delete, interpolate, or silently relabel any flat or missing rows.
- The two missing hourly opens on 29 November 2024 overlap Dukascopy's Thanksgiving-period special-closures notice, but still require exact XAUUSD schedule confirmation.
- The 85 in-session flat candles align with holiday dates and published special-hours notices, but still need exact schedule confirmation before being excluded from quality concerns.
- A complete date-specific XAUUSD holiday/early-close schedule and source-level confirmation are required before historical admission.

## References

- Dukascopy, [Precious-metals trading sessions](https://wiki.dukascopy.com/en/manuals/jforex4-desktop/trading-sessions).
- Dukascopy, [Martin Luther King Jr. Day market-closure notice](https://www.dukascopy.com/europe/deutsch/about/ournews/market-closures-on-martin-luther-king-day-dbl202768/), 8 January 2024.
- Dukascopy, [2024 company news archive: Presidents' Day, Memorial Day, Juneteenth and Easter notices](https://www.dukascopy.com/europe/english/about/ournews/?page=6).
- Dukascopy, [2024 company news archive: Independence Day, Labor Day, Thanksgiving and Christmas notices](https://www.dukascopy.com/europe/english/about/ournews/?page=5).
- Dukascopy, [Market closures during X-mas and New Year](https://www.dukascopy.com/swiss/deutsch/about/ournews/market-closures-during-x-mas-and-new-year-dbl203022/), 20 December 2024.
- Dukascopy, [Trading breaks calendar](https://www.dukascopy.com/swiss/english/marketwatch/trading-breaks-calendar/); schedules may be subject to change.

---
Generated from the archived BID/ASK CSV artifacts in workflow run 47685197433. Research annotation only; not a trading recommendation.


## Follow-up: exact Thanksgiving schedule verification (2026-12-07)

The official Dukascopy notice dated 27 November 2024 explicitly says that Thanksgiving was on Thursday 28 November and directs clients to the Trading Breaks Calendar for special market closures on Thursday and Friday. This independently confirms that a special-hours schedule applied to the period containing Friday 29 November.

The linked official Trading Breaks Calendar states that it presents special trading hours in GMT and warns that holiday hours are not guaranteed and may change. However, the publicly retrievable page content available for this review exposes the calendar description but not the historical date-specific rows or the XAUUSD/Bullion instrument schedule for 29 November 2024. Consequently, the two missing expected hourly opens (20:00 and 21:00 UTC) cannot be matched to an exact published closure interval from the evidence currently accessible.

**Disposition unchanged:** classify the 29 November gap as *holiday-consistent but unverified*. Do not mark the two missing bars as expected closures, do not synthesize them, and do not promote the dataset to backtest/live eligibility. Exact confirmation would require an archived date-specific calendar export or written confirmation from Dukascopy support identifying the 29 November 2024 Bullion/XAUUSD trading hours in GMT.

The same limitation applies to other holiday-aligned flat runs: general holiday notices establish that special schedules existed, but are not enough to prove the exact hourly XAUUSD closure intervals.

Additional evidence:
- Dukascopy, [Thanksgiving Day in the US](https://www.dukascopy.com/europe/english/about/ournews/thanksgiving-day-in-the-us-dbl202994/), published 27 November 2024; directs clients to the Trading Breaks Calendar for Thursday and Friday special closures.
- Dukascopy, [Trading Breaks Calendar](https://www.dukascopy.com/swiss/english/marketwatch/trading-breaks-calendar/); describes its schedule as special trading hours in GMT and cautions that holiday hours may change.


## Follow-up: independent-provider shortlist (2026-12-07)

A provider is only useful as an independent cross-check if its underlying quote feed is not simply a repackaging of Dukascopy. A different website or file format alone is not independence.

| Candidate | What the public documentation establishes | Decision for this audit |
|---|---|---|
| EV Trading Labs | Its historical OHLC catalogue explicitly says the candles are aggregated from Dukascopy ticks, including bid/ask. | **Reject as independent.** It may be useful for checking aggregation/export reproducibility, but not for independent market-feed validation. |
| AlgoSpecial XAUUSD API | Advertises free XAUUSD OHLC access, H1 and other timeframes, a 366-day maximum request window, up to 50,000 rows, and broker-server timestamps. The public guide does not identify the underlying broker/feed in the material reviewed. | **Best next candidate to test, not yet accepted.** Need retrieve the 2024 H1 file and establish the source broker and timezone/DST convention before comparing. |
| MetalCharts XAU/USD | Describes its own spot series and says hourly data exists from 2020, but its public downloadable hourly CSV covers only the latest 30 days; the API documentation says historical intraday access requires a paid plan. The reviewed public page does not identify the underlying quote contributor. | **Not usable for a free full-year 2024 H1 cross-check at this stage.** Could be revisited if a free historical export or documented source becomes available. |

### Next validation protocol

1. Obtain the AlgoSpecial XAUUSD H1 2024 dataset (one request is within its stated 366-day limit) without changing the existing Dukascopy files.
2. Record the provider's source broker, timestamp timezone and DST rule. If provenance cannot be established, label the feed *unknown-origin* and do not call it independent.
3. Convert timestamps to UTC only after confirming the server-time offset history; never assume a fixed offset.
4. Compare overlapping bars by timestamp and OHLC with explicit tolerances. Report matched rows, unmatched timestamps, price deltas, gaps, flat bars and holiday clusters separately.
5. Keep the original data's eligibility flags unchanged until provenance, alignment and discrepancies have been reviewed.

**Current outcome:** no independent 2024 H1 dataset has yet been downloaded or compared. EV Trading Labs is explicitly Dukascopy-derived, and the other two candidates have access/provenance limitations. The existing dataset remains research-only: `live_eligible=false`, `backtest_eligible=false`, `automatic_backtest_admission=false`.


## Follow-up: AlgoSpecial API access and provenance gate (2026-12-07)

A fresh review of the provider's current public API documentation corrects an important assumption in the earlier shortlist:

- The anonymous API is a **preview**, not a free full-history export: maximum 2,000 rows and a maximum 31-day date range per request. Full CSV/ZIP/Parquet history is paid.
- The XAUUSD endpoint documents H1 support and a maximum 366-day date range at the API/product level, but that does not override the free preview's 31-day and 2,000-row limits.
- Timestamps are broker-server time, not UTC. The public documentation reviewed does not identify the upstream broker/feed or document the server's historical UTC/DST offset schedule.
- The provider's published H1 quality report (57,080 rows, 2017-01-19 to 2026-10-30) is a provider-generated summary, not independent evidence of feed provenance or of the specific 2024 rows.

Accordingly, the free API may permit **small monthly preview samples** (subject to the 2,000-row cap), but it does not provide a confirmed free full-year 2024 H1 comparison. A 30-day H1 preview is roughly 720 rows and should fit the documented row cap; a full-year request must not be assumed available on the free tier.

**Execution status:** no AlgoSpecial OHLC payload was successfully retrieved and no row-level comparison was performed in this step. Do not treat the provider's quality grade as validation of the Dukascopy file.

### Revised next step

If proceeding without paying, request a single 30-day H1 preview around the 29 November 2024 gap, first capture the raw response and metadata, then obtain written/source documentation for the underlying broker and historical server-time offset. If those provenance details remain undisclosed, label the sample *unknown-origin / non-independent* and use it only as a rough discrepancy signal, not as an independent validation dataset.

Provider documentation reviewed:
- [Free OHLC Preview & Data Quality API](https://www.algospecial.com/data-api/): anonymous preview limits, 2,000 rows, 31-day maximum, broker-server timestamps.
- [XAUUSD Historical Data API](https://www.algospecial.com/data-api/xauusd/): H1 support and XAUUSD schema; timestamps are broker-server time.
- [XAUUSD H1 Data Quality Report](https://www.algospecial.com/historical-data/data-quality/xauusd-h1/): provider-reported dataset coverage and structural quality metrics.
- [Custom Data Builder](https://www.algospecial.com/historical-data/custom-data-builder.php): full CSV/JSON/Parquet downloads are paid.


## Follow-up: reproducible historical preview probe added (2026-12-07)

A manual GitHub Actions workflow was added at `.github/workflows/algospecial-historical-probe.yml`. Its default request targets XAUUSD H1 from 2024-11-01 through 2024-11-30, within the 31-calendar-day / 2,000-row free-preview limits stated on the provider's main API page. It preserves the raw OHLC response, raw quality response, response hashes, row counts, timestamp samples, duplicate/invalid/flat-candle counts and rate-limit headers as a downloadable Actions artifact. It deliberately does **not** convert broker-server timestamps to UTC or assert that the provider is independent.

**Important documentation inconsistency:** the main Free Preview page states 2,000 rows and 31 days, while a separate Rate Limits page states 50,000 rows and 366 days. The probe intentionally follows the more restrictive limits until a live response or provider clarification establishes otherwise.

The workflow is committed on this research branch but has not been run: the PR remains open and Draft, and GitHub's manual workflow dispatch requires the workflow to be present on the default branch. No merge or promotion was performed. The runtime network in this review environment could not resolve the provider host, so no direct API response was captured here.

Sources:
- [Free OHLC Preview & Data Quality API](https://www.algospecial.com/data-api/) (2,000 rows / 31 days).
- [OHLC API Rate Limits & Error Codes](https://www.algospecial.com/data-api/rate-limits/) (50,000 rows / 366 days; conflicting published limit).
- [XAUUSD Historical Data API](https://www.algospecial.com/data-api/xauusd/) (H1 support; broker-server timestamps).
