# Historical XAU/USD pilot audit — 2024-01-02 to 2024-01-09

**Classification: HISTORICAL_RESEARCH only. Backtest admission: REJECTED (GAPPED). Live eligibility: NEVER.**

## Retrieval

- Provider path: Dukascopy public historical feed through `dukascopy-node` CLI
- Downloader version: `1.52.0`
- Instrument: `xauusd`
- Interval: M15
- Requested range: 2024-01-02 inclusive to 2024-01-09 exclusive
- Time handling: UTC, epoch milliseconds, candle-open timestamps, UTC offset 0
- Initial BID-only run: `47561288779`
- Paired BID/ASK run: `47606870213`
- Paired artifact ID: `15969751020`

## Raw file integrity

| Side | Bytes | Valid candles | SHA-256 |
|---|---:|---:|---|
| BID | 28,430 | 568 | `c6cc996b0d8dd20e8d8035de0714f056d0a379ee560cc145f4c8cafd33838849` |
| ASK | 28,430 | 568 | `7ba164ed52033f6346ae078d36f7880fc7820685e8d5763ad8ffd19e84b66003` |

Both sides cover `2024-01-02T00:00:00Z` through `2024-01-08T23:45:00Z`. The BID hash matches the initial BID-only pilot, so the paired retrieval did not silently replace it with a different BID file.

## Candle and continuity audit

| Check | BID | ASK |
|---|---:|---:|
| Valid candles | 568 | 568 |
| Duplicate timestamps | 0 | 0 |
| Out-of-order timestamps | 0 | 0 |
| Misaligned timestamps | 0 | 0 |
| Invalid OHLC rows | 0 | 0 |
| Gap windows | 1 | 1 |
| Missing M15 intervals | 104 | 104 |
| Interpolation / filling | None | None |
| Quality status | GAPPED | GAPPED |
| Backtest eligible | No | No |
| Live eligible | No | No |

### Exact observed gap (both sides)

- Previous candle open: `2024-01-05T21:45:00Z`
- Next candle open: `2024-01-07T00:00:00Z`
- Missing intervals: `104`
- Elapsed time between candle opens: `26h 15m`
- Base weekly-session annotation: `outside_regular_session`

The versioned, DST-aware base calendar maps this entire missing interval to the published weekly closure (Friday 17:00 New York until Sunday 18:00 New York). This is an explanatory annotation only. The calendar does not include holidays or exceptional closures, and it is not wired to dataset admission. The raw continuity audit therefore remains GAPPED; no missing candles are removed or assumed present.

## BID/ASK comparison

- Matched timestamps: 568
- BID-only timestamps: 0
- ASK-only timestamps: 0
- Negative close-spread observations: 0
- Close-spread proxy (ASK close minus BID close):
  - Minimum: approximately 0.230
  - Median: approximately 0.330
  - Maximum: approximately 0.817

This is a matched M15 close-to-close historical spread proxy, not tick-level spread, executable bid/ask, slippage, commissions, or a guaranteed trading cost. It must not be used as a live quote or as a substitute for execution-quality data.

## Decision

The paired retrieval and integrity checks succeeded, but both sides remain `GAPPED`. The sample is **not eligible for the current CLEAN-only backtest path**. Do not use it to calculate strategy profitability, tune parameters, or create a live signal. The session annotation does not waive continuity checks. No live-feed policy or signal gate was changed.

Next research step: expand H1 historical research in controlled windows and validate longer coverage before any strategy evaluation.

## Source notes

- Downloader documentation: https://www.dukascopy-node.app/quick-start
- CLI options and UTC offset semantics: https://www.dukascopy-node.app/config/cli
- Dukascopy published trading sessions: https://wiki.dukascopy.com/en/manuals/jforex4-desktop/trading-sessions
- The downloader is a third-party open-source tool and is not affiliated with or endorsed by Dukascopy Bank SA. Treat the result as a broker/OTC spot feed, not consolidated exchange data.


## H1 paired pilot — 2024-01-02 to 2024-01-09

**Workflow run:** [47672197358](https://github.com/shhbitkif-ship-it/ayyar-smart-trader/actions/runs/47672197358) — completed successfully.  
**Artifact:** `15997500552` (`xauusd-h1-both-2024-01-02-2024-01-09`).

| Side | Bytes | Valid candles | SHA-256 |
|---|---:|---:|---|
| BID | 8,430 | 168 | `e732ab281bed2e45fc60e2ead2da51a9ff21425a4b499722daa76e61684394c1` |
| ASK | 8,430 | 168 | `210b97dee52cb962efd26349c8615cbd30982d2731ddb1b658acab31a7493f1a` |

Both sides cover `2024-01-02T00:00:00Z` through `2024-01-08T23:00:00Z`. The two sides have 168 matched candle timestamps, zero BID-only or ASK-only timestamps, and zero negative close-spread observations. Each manifest reports zero duplicates, out-of-order rows, misaligned timestamps, invalid OHLC rows, and gaps. Both are marked `CLEAN`, `backtest_eligible=true`, and `live_eligible=false`.

### H1 BID/ASK close-spread proxy

- Minimum: approximately 0.230
- Median: approximately 0.340
- Maximum: approximately 0.780

This is only the ASK-close minus BID-close proxy on matched H1 candles; it is not tick-level executable spread or a guarantee of transaction costs. The paired spread report itself explicitly sets both `backtest_eligible=false` and `live_eligible=false`.

### H1 decision and limitations

The H1 sample passes only the original importer’s structural continuity checks. It is **not admitted** by the current policy: current imports always remain `backtest_eligible=false` until manual session, holiday, stale-quote, and execution-cost review is completed. This is a **one-week pilot only** (168 candles per side), not enough to validate a strategy or claim profitability. The spread report remains non-eligible by design, and the dataset is never live eligible. The base session calendar still excludes holiday and exceptional closure calendars and is not an admission override. Keep the M15 dataset rejected as GAPPED; do not transfer the H1 CLEAN result to M15.

## Next step

Expand historical research in controlled, separately audited date windows and intervals (H1 first), verify provenance and coverage over a longer sample, then build a reproducible backtest harness with conservative transaction-cost assumptions and out-of-sample separation. No live-feed policy, signal threshold, or execution gate is changed by these historical pilots.


## Policy supersession — 2026-12-06

The historical manifest statements above that say `backtest_eligible=true` describe the original pilot run only. The importer now explicitly sets both `backtest_eligible=false` and `automatic_backtest_admission=false`. The EMA and walk-forward API endpoints additionally block M15/H1 series with any candles outside the base weekly session or any zero-range candles. Re-run the historical audit workflow before using any old artifact; do not rely on its former eligibility flag.
