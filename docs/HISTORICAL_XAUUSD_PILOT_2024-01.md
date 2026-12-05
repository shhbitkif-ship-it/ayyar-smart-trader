# Historical XAU/USD pilot audit — 2024-01-02 to 2024-01-09

**Classification: HISTORICAL_RESEARCH only. Backtest admission: REJECTED (GAPPED). Live eligibility: NEVER.**

## Retrieval

- Provider path: Dukascopy public historical feed through `dukascopy-node` CLI
- Downloader version: `1.52.0`
- Instrument: `xauusd`
- Side: BID
- Interval: M15
- Requested range: 2024-01-02 inclusive to 2024-01-09 exclusive
- Time handling: UTC, epoch milliseconds, candle-open timestamps, UTC offset 0
- GitHub Actions run: `47561288779`
- Artifact: `xauusd-m15-bid-2024-01-02-2024-01-09`
- Raw CSV size: 28,430 bytes
- SHA-256: `c6cc996b0d8dd20e8d8035de0714f056d0a379ee560cc145f4c8cafd33838849`

## Audit results

| Check | Result |
|---|---:|
| Valid candles | 568 |
| First candle open | 2024-01-02 00:00 UTC |
| Last candle open | 2024-01-08 23:45 UTC |
| Duplicate timestamps | 0 |
| Out-of-order timestamps | 0 |
| Misaligned timestamps | 0 |
| Malformed / invalid OHLC rows | 0 |
| Gap windows | 1 |
| Missing M15 intervals | 104 |
| Interpolation / filling | None |

## Exact observed gap

- Previous candle open: `2024-01-05T21:45:00Z`
- Next candle open: `2024-01-07T00:00:00Z`
- Missing M15 intervals: `104`
- Elapsed time between candle opens: `26h 15m`

The gap overlaps weekend calendar days, but this audit does **not** declare it a valid market closure. A versioned, DST-aware session calendar and its authoritative provenance are still required before such gaps can be excluded from continuity checks.

## Decision

The downloader and importer pipeline completed successfully on real historical rows. The dataset itself is `GAPPED`, so it is **not eligible for the current CLEAN-only backtest path**. Do not use this sample to calculate strategy profitability, tune parameters, or create a live signal. The next research task is to compare an H1 and ASK-side sample, then establish a separately reviewed session-calendar policy without weakening live-feed continuity checks.

## Source notes

- Downloader documentation: https://www.dukascopy-node.app/quick-start
- CLI options and UTC offset semantics: https://www.dukascopy-node.app/config/cli
- The downloader is a third-party open-source tool and is not affiliated with or endorsed by Dukascopy Bank SA. Treat the result as a broker/OTC spot feed, not consolidated exchange data.