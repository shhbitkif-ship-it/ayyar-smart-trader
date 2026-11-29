# Ayyar Smart Trader — Backup State (2026-11-29)

## Snapshot
- Repository: shhbitkif-ship-it/ayyar-smart-trader
- Snapshot branch: backup/combined-data-quality-2026-11-29
- Source branch head: 58dfbcba2416ca162e94fbd265b264fe9e301c9c
- Snapshot includes the merged higher-timeframe confirmation work and its tests.

## Pull requests
- PR #39, "Fetch authenticated higher-timeframe confirmation candles": merged into PR #38's feature branch (not into main).
- PR #38, "Improve upstream Yahoo gold data freshness diagnostics": remains open and draft, based on main.
- PR #39 validation run 46225360603 completed successfully (backend tests, Cloudflare Worker tests, and Android debug APK build all passed; production smoke was skipped on PR events).
- PR #38 latest combined CI run 46225544008 was still running when this note was refreshed; backend tests and Cloudflare Worker tests had succeeded, Android debug APK build was still running.
- PR #38 live-data gate run 46225544000 completed successfully and confirmed fail-closed NO_TRADE behavior with unavailable/stale OHLC.
- Live data consensus gate run 46225526765 completed successfully by correctly returning NO_TRADE when the production OHLC sources were stale/unavailable.

## Engineering changes in this snapshot
- Authenticated server-side OHLC retrieval for both signal and higher-timeframe confirmation.
- Signal timeframe mapping: 15m -> 1h; 1h -> 1d.
- Fail-closed behavior for unavailable, unconfirmed, malformed, stale, future-dated, or unsupported confirmation data.
- Confirmation freshness now uses the confirmation timeframe's freshness window.
- Regression tests cover authenticated 15m, 1h and 1d interval mapping and confirmation freshness windows.
- Documentation updated in docs/SECURE_CANDLE_INGESTION.md.

## Production safety status
- Broker execution remains disabled.
- The current production live-data gate reported XAU OHLC unavailable across 15m, 60m and 1d because provider candles were stale; the API correctly returned NO_TRADE.
- This snapshot has not been deployed to production. The deployed Cloudflare Worker version observed during inspection was version 57 (last deployed 2026-11-28 04:30 UTC).

## Backup limitation
This branch is another snapshot inside the same GitHub repository/account. Keep the separate local ZIP and Google Drive copy as independent recovery copies, and refresh those copies after the next stable release.
