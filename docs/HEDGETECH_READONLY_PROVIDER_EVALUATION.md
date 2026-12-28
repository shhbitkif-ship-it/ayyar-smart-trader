# HedgeTech read-only provider evaluation

Date: 2026-12-28

## Decision

HedgeTech Data Engine is the strongest documented alternative to the blocked public TSETMC route for a future AYAR read-only adapter. It is a candidate only, not an approved live source yet.

No account has been connected, no credentials have been requested or stored, and no market data has been received from this provider. The SDK documentation requires an approved HedgeTech account. Public documentation does not establish that the Data Engine is free, so it does not yet satisfy the project's no-paid-services constraint.

References:
- PyPI SDK documentation: https://pypi.org/project/HedgeTech/
- Provider WebSocket documentation: https://github.com/HedgeTech-ir/HT_DataEngine_TSE-IFB_websocket

## Documented capabilities relevant to AYAR

The published TSE-IFB Data Engine documents:
- Instrument search and static metadata lookup by symbol or ISIN.
- Live best-limit snapshots (six levels), full order book, aggregate market data, fund information/NAV, and last one-minute OHLCV.
- WebSocket channels for best-limit, order-book, aggregate, one-minute OHLCV, and fund-info.
- Historical OHLCV resolutions including 1m, 5m, 15m, 30m, 1h, daily, weekly, and monthly.
- WebSocket message timestamps as ISO-formatted strings; REST response envelope includes a server timestamp.

These are provider-documented capabilities, not proof that the exact AYAR instrument is available to a particular account or that every field is exchange-originated.

## Required read-only pilot

Before writing a production adapter, confirm all of the following with the provider/account owner:

1. Data Engine access is enabled for the user's account.
2. The exact Ayar ETF is searchable and returns a unique official ISIN and symbol identity.
3. Read-only market-data access is available without EMS/order permissions.
4. The Data Engine's price, order-book, trade/aggregate, NAV, and candle fields include documented source timestamps and units.
5. The 1m/5m history and live WebSocket channels are enabled for the exact Ayar ETF.
6. Fees, quotas, latency, redistribution/display permissions, and retention terms are confirmed in writing.
7. A no-cost plan or free allowance exists and is sufficient for the intended read-only pilot. Until confirmed, classify cost as UNKNOWN and do not integrate it as an active dependency.

## Security boundary

- Never place provider passwords, JWTs, cookies, or tokens in source code, GitHub files, logs, or chat.
- If access is approved later, use a dedicated read-only account and runtime secret storage; never enable EMS.
- Do not use the SDK's decoded `Permissions` property as an authorization decision; the published docs say it is decoded without signature/expiry verification.
- Keep TLS verification enabled.
- Do not infer exchange time from local receive time.
- Do not allow this provider to place orders or enable execution.

## Acceptance tests before any signal use

- Resolve the exact AYAR ISIN from the provider, with no ambiguous matches.
- Verify timestamps are timezone-aware, monotonic where applicable, and within strict instrument-specific freshness limits.
- Reconcile provider aggregates/candles against a separate authoritative daily source where possible.
- Validate missing intervals, duplicates, corporate actions, session calendar, NAV units and timestamps.
- Observe multiple complete trading sessions in shadow mode and compare snapshots against the official market display.
- Keep the existing readiness gate fail-closed until every required gate passes.

## Current project status

- TSETMC CDN: DNS resolves from GitHub Actions, but TCP/443 to all returned addresses timed out in the latest diagnostic; TLS/HTTP were not reached.
- TSE WebGW: request timed out during instrument search; quote and order-book stages were not reached.
- These results describe the GitHub runner's network path and do not prove the providers themselves are down.
- Current AYAR signals remain WAIT / not eligible; execution remains disabled.
- No deployment, service creation, paid subscription, account connection, or app installation is authorized by this evaluation.


## CI verification update (28 December 2026)

Latest verified PR workflow: run #1777, merge checkout `3335fa5262928c8b4a5d210c1bf5e603a180dcc9`.

- Backend: 465 tests passed, 1 warning.
- Android debug APK: Gradle build succeeded; APK artifact uploaded to the CI run. This is a build verification only; the user has not been asked to install it.
- Railway Docker image: build and `/health` smoke test passed; no Railway service was created and nothing was deployed.
- Worker unit/integration/bundle checks: passed; these are code checks, not a Cloudflare deployment.
- TSETMC CDN transport: DNS succeeded, but TCP/443 timed out to all three resolved addresses; TLS and HTTP were not reached.
- TSE WebGW: timed out at instrument search; AYAR ISIN, quote, and order book were therefore not obtained.
- Executed-trade history diagnostic: source unavailable at instrument search due to timeout.
- Production API smoke tests were skipped as expected for this draft PR.

The successful workflow/job conclusions describe CI job execution. The source diagnostics themselves remain unavailable and must not be interpreted as successful market-data retrieval. The PR remains open, draft, and unmerged. Signal and execution eligibility remain false; no live order or signal is authorized.
