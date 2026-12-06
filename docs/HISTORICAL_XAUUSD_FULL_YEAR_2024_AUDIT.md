# Full-year XAU/USD H1 data audit — 2024

**Decision: REJECTED for backtesting. Historical research only. Never live eligible.**

- Workflow run: [47673166058](https://github.com/shhbitkif-ship-it/ayyar-smart-trader/actions/runs/47673166058)
- Artifact: `xauusd-h1-both-2024-01-01-2025-01-01` (ID `15997108764`)
- Provider path: Dukascopy via dukascopy-node 1.52.0
- Instrument: XAU/USD spot (broker/OTC feed; not consolidated exchange data)
- Interval: H1, UTC epoch milliseconds, candle-open timestamps
- Requested range: 2024-01-01 inclusive to 2025-01-01 exclusive

## File integrity and basic structure

| Check | BID | ASK |
|---|---:|---:|
| CSV bytes | 436,122 | 436,118 |
| Rows / candles | 8,724 | 8,724 |
| Unique timestamps | 8,724 | 8,724 |
| First timestamp | 2024-01-01 00:00 UTC | 2024-01-01 00:00 UTC |
| Last timestamp | 2024-12-31 21:00 UTC | 2024-12-31 21:00 UTC |
| Duplicate timestamps | 0 | 0 |
| Out-of-order rows | 0 | 0 |
| Null fields | 0 | 0 |
| Non-positive OHLC values | 0 | 0 |
| Impossible OHLC bounds | 0 | 0 |
| Internal gap windows | 3 | 3 |
| Missing internal H1 intervals | 58 | 58 |
| Importer status | GAPPED | GAPPED |
| Backtest eligible | No | No |
| Live eligible | No | No |

SHA-256:
- BID: `6312503119e5238cedd8717c3ef1f8fcd5f0594e035bf8de12614d2630886565`
- ASK: `c08621cfae5f2f2cf60ae7b426f7b7eadb5757bb2f130987fb8b3f69be74f407`

The 58 missing intervals are internal gaps. In addition, the requested hourly grid has two terminal timestamps after the final supplied candle (22:00 and 23:00 UTC on 2024-12-31); these are not counted as internal gap windows by the importer and require session/holiday context before interpretation.

## Internal gap windows

Both BID and ASK report the same windows:

| Previous candle open (UTC) | Next candle open (UTC) | Missing H1 intervals | Base-calendar annotation |
|---|---|---:|---|
| 2024-05-31 20:00 | 2024-06-01 00:00 | 3 | outside_regular_session |
| 2024-08-30 20:00 | 2024-09-01 00:00 | 27 | outside_regular_session |
| 2024-11-29 19:00 | 2024-12-01 00:00 | 28 | overlaps_regular_session |

The first two windows fall outside the configured weekly base session. The third overlaps the base weekly session and cannot be waived using the current calendar. The calendar explicitly excludes holidays and exceptional closures and is not an admission override. No gap was filled or interpolated.

## Additional raw-series anomaly: flat candles

A separate raw-CSV inspection found a material issue not represented in the current importer manifest:

- BID contains 2,786 candles with `open = high = low = close` (31.93% of all rows).
- All 1,200 Saturday rows are flat (100%).
- 1,162 of 1,248 Sunday rows are flat (93.11%).
- The weekend flat candles frequently repeat the same unchanged price over long consecutive runs, including runs spanning more than two calendar days.
- These rows appear consistent with provider output carrying a stale/unchanged quote through closed-market periods. This is an observed data pattern, not proof of the provider's internal generation method.
- Some weekday flat candles also exist (424 rows); they must not automatically be discarded because a zero-range candle can occur legitimately.

This is a critical caveat: timestamp continuity alone is insufficient to establish that every row represents an executable market observation. The importer currently accepts structurally valid zero-range OHLC bars and does not apply a session-aware stale-price/flat-run audit. Do not treat weekend flat rows as real tradable candles or use them to calculate strategy performance until a separately tested session-aware normalization and exclusion policy is implemented.

## BID/ASK comparison

All 8,724 timestamps match exactly; no BID-only or ASK-only timestamps were found. No negative spread observations were found.

Close-spread proxy (ASK close minus BID close, matched H1 candles):
- Minimum: 0.185
- Median: 0.410
- 95th percentile: 1.462
- 99th percentile: 1.940
- Maximum: 3.225

Other close/open/high/low spread proxies were also positive in this sample. These are bar-level quote differences, not tick-level executable spread, slippage, commissions, or guaranteed trading costs.

## Final admission decision

The files pass basic CSV/OHLC integrity checks and BID/ASK timestamp matching, but fail dataset admission because:
1. Both sides contain unresolved internal gaps and the requested range has two terminal hourly timestamps not present.
2. One gap overlaps the current regular-session calendar and there is no approved holiday/exceptional-closure calendar.
3. A substantial proportion of rows are flat, including every Saturday row and most Sunday rows; the importer does not yet detect or classify stale/closed-session bars.

Therefore:
- Keep the dataset classified as `HISTORICAL_RESEARCH`.
- Do not use this full-year artifact in the strategy backtest or parameter tuning.
- Do not loosen the CLEAN-only gate or interpolate/fill any missing prices.
- Do not enable live signals or order execution from this dataset.

## Next engineering task

Implement a separately tested, DST-aware session/holiday and flat-run audit that:
1. preserves and hashes the raw source files unchanged;
2. labels each candle by regular-session status without silently deleting source rows;
3. flags long unchanged/zero-range runs, distinguishing scheduled closures from unexplained flat runs;
4. reports missing expected session candles and terminal coverage separately;
5. emits a derived research dataset plus a provenance manifest that records every exclusion and reason;
6. admits a dataset only when all in-session coverage and data-quality checks pass.

Only after that gate passes should a distinct historical backtest harness be run with conservative spread/slippage assumptions and out-of-sample separation.

## Re-run with current importer — 2026-12-06

**Workflow run:** [47685197433](https://github.com/shhbitkif-ship-it/ayyar-smart-trader/actions/runs/47685197433) — completed successfully.  
**Artifact:** `16002680939` (`xauusd-h1-both-2024-01-01-2025-01-01`; retained until 2027-01-05).  
**Raw files:** the BID and ASK CSV byte sizes and SHA-256 values match the original full-year retrieval listed above. This confirms the rerun produced byte-identical source CSVs for both sides.

The current importer and session audit now explicitly record:
- BID and ASK each contain 8,724 valid H1 candles; 8,724 timestamps match exactly.
- Both manifests remain `GAPPED`, with 3 internal gap windows and 58 missing internal H1 intervals.
- Both manifests set `backtest_eligible=false`, `automatic_backtest_admission=false`, and `live_eligible=false`.
- 6,023 candles are inside the configured base weekly session and 2,701 are outside it.
- 2,786 candles (31.93%) are zero-range across the entire raw series. All 2,701 outside-base-session candles are zero-range. There are also 85 zero-range candles inside the base session (1.41% of in-session rows); these are retained and flagged, not silently deleted.
- The session audit identifies 272 flat runs overall, with a maximum run length of 50 H1 candles.
- Rechecking the timestamps against the base weekly calendar identifies two missing expected in-session H1 opens in the 2024-11-29 to 2024-12-01 gap (2024-11-29 20:00 and 21:00 UTC). The current calendar does not include US holidays or exceptional early closes, so these must remain unresolved rather than be waived.
- The supplied series ends at 2024-12-31 21:00 UTC; the 2024-12-31 23:00 UTC hourly open is absent and falls inside the base session. Terminal coverage is therefore incomplete.
- The paired H1 close-spread proxy remains: minimum 0.185, median 0.410, maximum 3.225; zero negative observations and 8,724 matched timestamps. It is not tick-level executable spread.

### Updated admission decision

The rerun confirms the original rejection and adds explicit session/flat-run evidence. **Do not run the EMA or walk-forward backtest on this 2024 series.** Do not remove the 85 in-session flat bars or waive the two missing in-session bars without a separately reviewed provider/holiday policy. A filtered subset would require a session-aware, segmented backtest implementation; it must not be forced through the ordinary continuous-candle endpoint.

The artifact is a reproducible research input, not a validated trading dataset. The next admissible research step is to obtain a reviewed holiday/early-close calendar, reconcile the in-session anomalies, and implement a session-segmented backtest that models daily breaks without filling gaps. No live signal or execution gate is enabled.
