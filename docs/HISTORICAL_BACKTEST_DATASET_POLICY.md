# Historical XAU/USD dataset admission policy

**Purpose:** controlled research/backtesting only. Historical imports never become live quotes and never authorize orders or live signals.

## Selected sources

1. **Primary candidate — Dukascopy historical XAU/USD through dukascopy-node.** The public catalogue documents XAU/USD history, UTC timestamps, and OHLC intervals from M1 through monthly. The tool exposes bid/ask selection and CSV/JSON output. Treat this as one broker/OTC spot feed, not a consolidated exchange tape.
2. **Secondary format/coverage cross-check — EV Trading Labs.** Its public catalogue says its XAU/USD files are aggregated from Dukascopy ticks, with closed-year M5/M15/H1/H4/D1 files available without sign-up. Timestamps are Unix seconds in UTC and bars are stamped at interval open. Because it also derives from Dukascopy, it is a transformation/implementation cross-check, **not an independent market-data source**.
3. **Do not use** a community-uploaded GitHub dataset as the authoritative source of record unless the exact upstream, license, completeness, and file hashes are independently verified.

Public references:
- https://www.dukascopy-node.app/instrument/xauusd
- https://www.dukascopy-node.app/quick-start
- https://evtradelabs.com/data

## Pilot scope

Start with closed calendar years **2024 and 2025**, XAU/USD, **M15 and H1**, BID candles, and a separately downloaded ASK sample for spread/cost validation. Add M5 only after the M15/H1 pipeline passes. Do not start with M1 because of its larger volume and higher sensitivity to missing minutes and feed-specific microstructure.

## Admission checks (all required)

- Record provider, exact instrument, bid/ask side, quote convention, interval, source URL, retrieval time, source file name, byte size, and SHA-256.
- Preserve raw files unchanged. Parsing/normalization produces a separate derived dataset; never overwrite source data.
- Parse source timestamps as UTC only according to the provider's documented format. Dukascopy-node returns UTC epoch milliseconds; EV Trading Labs uses UTC epoch seconds. Never infer a timezone from observed offsets.
- Confirm bars are stamped at interval open and preserve that convention in metadata. Convert to the app's canonical candle timestamp only in a named, tested transformation; do not silently shift timestamps.
- Reject duplicate, descending, non-finite, non-positive, malformed OHLC rows and impossible high/low bounds.
- Report every gap and its exact UTC window. Do not fill, interpolate, forward-fill, or silently skip gaps.
- Do not mark weekend/session gaps as valid closures unless a separately versioned, DST-aware official session calendar confirms the exact interval. Until that calendar exists, the historical series remains GAPPED and cannot enter the current CLEAN-only backtest path.
- Keep BID and ASK series separate. Never invent spread from an unrelated provider. Tick volume is not exchange-traded volume.
- Store a manifest with row count, first/last UTC timestamps, interval, gap/duplicate counts, SHA-256, and validation status.

## Backtest controls

- The imported data is labelled HISTORICAL_RESEARCH, never LIVE.
- Only a fully admitted, continuity-clean dataset can be passed to an OOS/walk-forward research run.
- Strategy parameters are frozen before the holdout period. Report transaction costs, spread, slippage, sample size, trade count, drawdown, and benchmark.
- A result with zero trades or insufficient observations is INCONCLUSIVE, not a strategy pass.
- No imported dataset may satisfy the live XAUS/BIQUOTE consensus gate.
- execution_enabled remains false; all real orders remain manual and outside this system.

## Pilot results and updated decision (2026-12-06)

- **M15 BID/ASK pilot (2024-01-02 through 2024-01-09): REJECTED for backtesting.** Both sides have 568 rows and the same 104-interval weekend gap; the raw series remain `GAPPED`. A session-calendar annotation is explanatory only and does not waive the gap gate.
- **H1 BID/ASK pilot (same dates): structurally CLEAN.** Each side has 168 candles, exact matched timestamps, no duplicate/out-of-order/misaligned/invalid rows, and no observed gaps. Each individual manifest is marked `backtest_eligible=true` and `live_eligible=false`.
- The H1 sample is only a one-week pipeline pilot. It is not a meaningful strategy-performance sample and must not be used to claim an edge or profitability. The paired close-spread report is explicitly non-backtest-eligible and is not executable tick spread.
- No holiday/exceptional-closure calendar has been approved; the base weekly session calendar is not an admission override. Keep all raw continuity and provenance checks strict.
- **Next approved data task:** expand H1 BID/ASK to a full closed calendar year (2024), audit the artifact and manifests, then decide whether the larger dataset is suitable for a separate historical backtest harness. M15 remains blocked pending independent resolution of its gap coverage.

## Current decision

The sources are selected for a pilot, **not yet approved as clean backtest input**. The first engineering task is to import a small 2024/2025 sample, produce an auditable manifest, and inspect the gaps before considering a session calendar. Do not relax live candle continuity checks to make historical data pass.
## Import command

After downloading a closed-period CSV with `dukascopy-node` (instrument `xauusd`, UTC offset `0`, `m15` or `h1`, and explicit `bid`/`ask` side), validate it from the backend directory:

```bash
PYTHONPATH=. python -m app.historical_import ./path/to/xauusd.csv \
  --timeframe m15 --price-side bid \
  --source-url https://www.dukascopy-node.app/quick-start
```

The command writes a sibling `.manifest.json` file. It does not change the CSV, infer missing candles, or make the data live. The current importer accepts only M15/H1 pilot intervals. It always sets backtest_eligible=false and automatic_backtest_admission=false; structural cleanliness and candle count alone are not sufficient. A production-scale 2024–2025 dataset still needs downloading and separate audit before use.
## Automated download workflow

GitHub Actions now includes a manual workflow at `.github/workflows/historical-xauusd.yml`. It downloads one selected interval and one quote side per run, using `dukascopy-node@1.52.0`, UTC offset `0`, conservative request pacing, retries, and cache. The default run is a small one-week M15/BID pilot (`2024-01-02` through exclusive `2024-01-09`). After the pilot is inspected, run separate jobs for the full 2024–2025 range, H1, and ASK-side cross-checks. Each run uploads the unchanged CSV and its generated manifest as a 30-day artifact.

To start it: GitHub repository → Actions → **Historical XAUUSD download and audit** → Run workflow. No API key is required. Do not publish the downloaded data as live prices or enable live signals from this artifact.

## Additional admission gate (2026-12-06)

The EMA crossover and walk-forward API endpoints now apply a second session-aware gate for M15 and H1 input:
- The ordinary continuity/OHLC audit must be CLEAN.
- No candle timestamp may fall outside the versioned New York base weekly session.
- No zero-range (O=H=L=C) candles are admitted; these require source-level investigation.
- The response includes the session audit when admitted or blocked.
- The session calendar remains a base weekly schedule only; it does not certify US holidays, exceptional closures, provider outages, or executable market availability.
- Daily and other timeframes without an approved session mapping do not receive this additional session gate; they still require the existing structural quality checks.

This gate is intentionally conservative and may reject a dataset that includes legitimate provider maintenance bars or session-boundary candles. Do not remove or shift those rows to force admission. First inspect the provider's timestamp convention and obtain a reviewed, versioned policy for any exception.

A CLEAN result from the structural continuity audit is not proof of trading-session validity. Imported manifests remain research-only and cannot enable live signals or orders.
