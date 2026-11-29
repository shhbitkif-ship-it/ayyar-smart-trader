# Ayyar Smart Trader — Backup & Handoff Notes
Backup date: 2026-11-29

## Repository
- Repository: https://github.com/shhbitkif-ship-it/ayyar-smart-trader
- Default branch: main
- Main snapshot branch: backup/main-2026-11-29
- Working snapshot branch: backup/pr39-confirmation-candles-2026-11-29

## Important code checkpoint
The working snapshot is based on branch `fix-server-confirmation-candles`, which contains the three commits below:
1. `d7bad3b4c6d6138ef3db6d40a635e79e30c162ce` — fetch higher-timeframe confirmation candles server-side in backend/app/main.py; 15m maps to 1h and 1h maps to 1d; unsupported/unverified confirmation fails closed.
2. `be138d5a6964d7c812268af9f4cb10d6f288dfcc` — adjust daily confirmation freshness age for hourly signals in backend/app/engine.py.
3. `4d4c6a46403b87e6acdbfdceedc2f136243cd432` — add API regression coverage in backend/tests/test_api.py.

## Pull request status at backup time
- PR #39: https://github.com/shhbitkif-ship-it/ayyar-smart-trader/pull/39
- Title: Fetch authenticated higher-timeframe confirmation candles
- State: open, draft, not merged.
- Base: improve-yahoo-provider-freshness-probe (the PR #38 work branch)
- Head: fix-server-confirmation-candles
- PR description says CI validation was awaiting; do not assume tests passed.
- Do not merge until base dependency / PR #38 status and CI are checked.

## Safety behavior intended by this change
- Client-supplied confirmation candles are not trusted.
- Missing, stale, unconfirmed, or malformed confirmation data must result in NO_TRADE.
- Broker execution remains disabled.
- No live-trading readiness or profitability is implied.

## Product goals and constraints
- Android app / backend for Iran-focused gold and gold-fund analysis, including Ayar (عیار) and global gold context.
- User executes trades manually; no automatic broker orders.
- Priorities: reliable real-time market data, freshness/consensus validation, robust signal engine, risk controls (entry/stop/target), and transparent NO_TRADE behavior.
- Never fabricate or silently reuse stale prices. If live data cannot be verified, explicitly report unavailable and do not produce a trade signal.
- Persian RTL interface, dark/black and gold visual direction, organized into tabs.
- User prefers free-first infrastructure and minimal manual setup.
- Historical issue: prices were sometimes delayed by about an hour and UI could show fresh prices while also saying live price unavailable; this needs explicit reconciliation and end-to-end verification.
- Backend health endpoint previously returned: status=ok, service=ayyar-smart-trader-api, version=1.0.0. This is a historical observation, not proof of current deployment health.
- Render workspace inspection previously returned no services; do not assume a Render service is currently deployed.

## Next engineering priorities
1. Re-check PR #38 / its base branch and PR #39 CI before merging anything.
2. Fix/verify the test fixture: the prior review noted the fake confirmation-candle helper may use 15-minute timestamp spacing even when an hourly timeframe is requested. Ensure 1h and 1d fixtures have correct spacing and test stale/weekend behavior.
3. Verify the Worker/provider actually supports 1h and 1d confirmation requests and returns authenticated, confirmed candles.
4. Add tests for missing, stale, malformed, unconfirmed, and unsupported confirmation data; all should fail closed to NO_TRADE.
5. Reconcile price freshness indicators end-to-end (provider timestamp, server receipt time, candle close time, UI status).
6. Keep broker execution disabled until data quality, strategy validation, and risk controls are independently verified.

## Backup limitations
These are Git branches inside the same GitHub repository/account, not an independent off-site backup. For account-level resilience, periodically download a repository archive or maintain a private mirror in a separate trusted account/provider. Never put API keys, passwords, access tokens, recovery codes, or production secrets in this repository or this backup note.
