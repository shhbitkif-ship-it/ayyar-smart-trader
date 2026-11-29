# Ayyar Smart Trader — Release Candidate Snapshot (2026-11-29)

## Snapshot
- Repository: shhbitkif-ship-it/ayyar-smart-trader
- Snapshot branch: backup/release-candidate-2026-11-29
- Source branch: improve-yahoo-provider-freshness-probe
- Source commit: 519c7cff4b12620560ab29d78fe3c3cedc2f3a58
- PR #38: Harden market-data freshness and multi-timeframe confirmation.
- PR #39's higher-timeframe confirmation changes are included in PR #38's feature branch; PR #39 was not merged directly into main at snapshot time.

## Included engineering changes
- Authenticated server-side XAUS + BIQUOTE OHLC consensus for signal data.
- Confirmation mapping: 15m -> 1h; 1h -> 1d.
- Freshness measured from completed candle close time, not candle open time.
- Confirmation freshness uses the confirmation timeframe's own age window.
- Stale provider timestamps are distinguished from missing/invalid freshness metadata.
- Estimated weekend closure is reported separately from provider outage only when both approved OHLC feeds are stale; all signal safety checks remain in force.
- BIQUOTE active-symbol probe and richer data-consensus gate diagnostics.
- Android UI distinguishes fresh indicative spot quotes from signal-eligible candles and clarifies the single-source health card.
- Secure-ingestion documentation updated.

## Validation at snapshot time
- Backend tests: passed.
- Cloudflare Worker unit/integration tests and bundle validation: passed.
- Android debug APK build and artifact upload: passed.
- Live data-consensus gate: passed by confirming NO_TRADE with zero confidence while the production OHLC feeds were stale.
- Production API smoke tests: skipped for pull-request events; no production deployment was performed.

## Observed production data
- XAUS spot quote endpoint returned fresh spot data during the check.
- XAUS intraday chart data was still last updated on 2026-11-27 around 18:00 UTC.
- BIQUOTE completed OHLC bars were last observed around 2026-11-27 19:00 UTC.
- BIQUOTE active-symbol probe returned hundreds of active symbols but no XAUUSD/GOLD entry at the time; the XAUUSD quote endpoint returned HTTP 404.
- The check was during the estimated weekend closure. The data gate's success is a safety pass, not proof that live OHLC candles were available.

## Safety
- Broker execution remains disabled.
- No stale, synthetic, single-source, malformed, gapped, or unconfirmed candles are eligible for directional signals.
- This snapshot is not a production release and makes no claim about profitability.

## Backup limitation
This is a GitHub-side backup in the same account. Keep the local ZIP and Google Drive copy as independent recovery copies; refresh them from the final merged release.
