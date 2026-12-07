# XAUUSD 2024 historical data review: gaps and flat candles

**Scope:** Dukascopy-node hourly XAUUSD BID and ASK exports, 2024-01-01 through 2025-01-01 (UTC), 8,724 rows per side. This is a descriptive review only; it does not admit the data to backtests or live trading.

## Integrity and alignment

- BID rows: 8,724; ASK rows: 8,724.
- Timestamp sequences match exactly between BID and ASK.
- Three timestamp gaps contain 58 absent hourly rows in total.
- No gap is filled and no candle is synthesized.

| Previous candle open (UTC) | Next candle open (UTC) | Missing hourly opens | Base-session opens among missing |
|---|---|---:|---:|
| 2024-05-31 20:00 | 2024-06-01 00:00 | 3 | 0 |
| 2024-08-30 20:00 | 2024-09-01 00:00 | 27 | 0 |
| 2024-11-29 19:00 | 2024-12-01 00:00 | 28 | 2 |

The first two gaps fall entirely outside the published weekly XAUUSD base session. The final gap includes two expected base-session hourly opens, 2024-11-29 20:00 and 21:00 UTC. These two rows are genuinely unresolved against the weekly schedule and must remain a data-quality exception. The other 56 missing hourly opens coincide with the weekly closed period.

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

This changes the interpretation of the earlier headline flat percentage: all 2,701 candles outside the base session are flat, so most of the 31.93% total is consistent with the scheduled weekly closure. The 85 in-session flat candles are the subset that needs closer review.

Four in-session flat runs meet the current three-candle review threshold:

| Start (UTC) | End (UTC) | Candles | Review note |
|---|---|---:|---|
| 2024-01-01 00:00 | 2024-01-01 21:00 | 22 | New Year's Day; holiday schedule confirmation needed |
| 2024-03-28 22:00 | 2024-03-29 20:00 | 23 | Overlaps the Good Friday closure notice |
| 2024-12-24 19:00 | 2024-12-24 21:00 | 3 | Christmas-period schedule confirmation needed |
| 2024-12-24 23:00 | 2024-12-25 21:00 | 23 | Overlaps Christmas Day closure notice |

A separate continuous same-price sequence spans 72 hourly rows from 2024-03-28 22:00 UTC to 2024-03-31 21:00 UTC. The session annotator splits it at the base-session boundary, which is why the longest in-session segment is 23 candles. This 72-row sequence is consistent with an Easter-period closure, but it is not proof of the precise provider schedule.

Dukascopy's 26 March 2024 notice says multiple markets would be closed on Good Friday 29 March and Easter Monday 1 April. Its 20 December 2024 notice warns of Christmas/New Year market closures, particularly 25 December. These notices support manual review of the date clusters; they do not supply the exact hourly XAUUSD trading schedule needed to automatically excuse each row.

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
- The two missing in-session hourly opens on 29 November 2024 and the four in-session flat runs require documented manual disposition.
- A complete date-specific XAUUSD holiday/early-close schedule and source-level confirmation are still required before historical admission.

## References

- Dukascopy, [Precious-metals trading sessions](https://wiki.dukascopy.com/en/manuals/jforex4-desktop/trading-sessions).
- Dukascopy, [Easter weekend market closures 2024](https://www.dukascopy.com/europe/english/about/ournews/), notice dated 26 March 2024.
- Dukascopy, [Market closures during X-mas and New Year](https://www.dukascopy.com/swiss/deutsch/about/ournews/market-closures-during-x-mas-and-new-year-dbl203022/), notice dated 20 December 2024.
- Dukascopy, [Trading breaks calendar](https://www.dukascopy.com/swiss/english/marketwatch/trading-breaks-calendar/); the provider notes schedules may be subject to change.

---
Generated from the archived BID/ASK CSV artifacts in workflow run 47685197433. Research annotation only; not a trading recommendation.
