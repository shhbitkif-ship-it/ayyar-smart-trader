# Ayyar Smart Trader — Market Data Quality Snapshot (2026-11-29)

## Snapshot
- Repository: shhbitkif-ship-it/ayyar-smart-trader
- Snapshot branch: backup/market-data-quality-2026-11-29
- Source branch: improve-yahoo-provider-freshness-probe
- Source commit: bdb65434b878b69c2384a4562f1420321060d21f
- PR #38 targets main and remains a draft/open at snapshot time.
- PR #39 is merged into the PR #38 feature branch; PR #39 was not merged directly into main.

## Engineering changes in this snapshot
- Authenticated server-side OHLC ingestion for signal and higher-timeframe confirmation.
- Signal timeframe mapping: 15m -> 1h; 1h -> 1d.
- Confirmation freshness checks use the confirmation timeframe's own freshness window.
- Stale timestamps are classified separately from invalid/missing freshness metadata.
- Weekend market-session estimate can label MARKET_CLOSED only when both approved OHLC providers report stale data during the estimated weekend closure.
- Provider HTTP outages remain DEGRADED; malformed data, gaps, mismatched timestamps, and single-source data do not become signal-eligible.
- BIQUOTE active-symbol diagnostics were added to the scheduled data-quality gate.
- Android copy now distinguishes fresh indicative spot quotes from verified signal candles and explains that the displayed single-source health check does not authorize a signal.
- PR documentation and safety-gate diagnostics were updated.

## Live data observation at snapshot time
- The scheduled production data gate completed successfully by verifying fail-closed NO_TRADE behavior.
- Both approved OHLC sources were stale in the production probe: XAUS chart timestamps and BIQUOTE completed bars were last observed around Friday 2026-11-27 18:00–19:00 UTC.
- BIQUOTE /api/active returned 402 active symbols but no XAUUSD/GOLD symbol at that check.
- The check occurred during the estimated XAU weekend closure (New York Friday 17:00 to Sunday 17:00 reference window). This is a calendar estimate, not a guarantee of broker trading hours.
- The production gate's success means the safety behavior passed; it does not mean a live intraday OHLC feed was available.

## Validation
- Earlier application revision: backend tests, Cloudflare Worker tests, and live data gate passed.
- Latest combined CI run at snapshot creation was still running; confirm its final conclusion before merge.
- Production API smoke tests are skipped on pull-request events.
- No production deployment is included in this snapshot.

## Safety
- Broker execution remains disabled.
- No stale, synthetic, or single-source candles are promoted to valid directional signals.
- Do not treat the snapshot as a production release or as evidence of profitability.

## Backup note
This branch is a GitHub-side snapshot in the same account. Keep the separately downloaded ZIP and Google Drive copy as independent recovery copies; refresh them after a stable merge/release.
