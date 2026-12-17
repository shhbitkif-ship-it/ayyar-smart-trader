# AYAR Iranian Market-Data Provider Audit — 2026-12-17

## Decision

Keep TSETMC as the existing read-only AYAR source. Do not add Fundai or StreamData as a failover source yet. HedgeTech Data Engine is the strongest candidate for a genuinely useful second feed, but it requires an approved account and written confirmation that the exact AYAR instrument is available.

No provider in this audit is approved for signals or order execution. All new integrations must remain read-only and shadow-only.

## Provider findings

### 1. Fundai — not an independent TSETMC fallback

Official developer documentation: https://fundai.ir/developers

Verified facts:
- API supports company lookup, live quotes, depth, trade prints, and 1/5/15/60-minute intraday candles.
- Live market data is at least one minute delayed; responses expose `delay_minutes`, `stale`, and source-read timestamps.
- Successful requests consume credits. Live quote/depth streams cost 0.2 credits per symbol per trading day; trades cost 5 credits per symbol per day; intraday candles cost 2 credits per symbol per day. A one-time 100-credit trial requires a verified account/mobile.
- The documentation identifies the exchange website/TSETMC as the upstream source for live market data. It therefore cannot be treated as an independent fallback when TSETMC itself is unavailable.
- Terms restrict use to personal/internal work and prohibit display to others, resale, and redistribution.

Decision: Do not integrate as a fallback or scalp trigger. It may be reconsidered as a paid/credit-consuming comparison layer only if its marginal value justifies the cost and its terms fit the app's intended use. No account or credits have been created or consumed.

### 2. StreamData — AYAR coverage not verified

Public API documentation: https://streamdata.ir/api

Verified facts:
- REST and WebSocket are documented.
- The documented live endpoint example uses `FX_XAUUSD`; the public documentation does not identify an AYAR symbol, AYAR ISIN, or a symbol-discovery endpoint.
- The service advertises Iranian exchange/fund coverage, but exact AYAR quote/depth/trade coverage, upstream provenance, latency measurements, pricing, and personal-use/redistribution terms are not confirmed in the public documentation.
- A token is required from the provider.

Decision: Do not integrate until the provider confirms the exact AYAR instrument identifier, quote and depth channels, source timestamp semantics, measured latency, upstream source independence from TSETMC, pricing, limits, and permitted use in writing. Do not request or store a token yet.

### 3. HedgeTech Data Engine — best candidate, access still unconfirmed

Official public WebSocket documentation: https://github.com/HedgeTech-ir/HT_DataEngine_TSE-IFB_websocket

Verified facts:
- The documented TSE/IFB Data Engine supports stocks, funds, treasury bonds, stock options and futures.
- It documents both ISIN-based and symbol-name-based WebSocket subscriptions.
- Documented channels include best-limit, order-book, one-minute OHLCV and aggregate trade data.
- Access requires a JWT and an account approved by an administrator. The token is bound to the user's IP and browser fingerprint.
- The public documentation does not prove that the user's account is entitled to AYAR or specify AYAR-specific latency/fees.

Instrument identity caution:
- Public third-party pages disagree on the exact AYAR ISIN / instrument-group fields. Do not hard-code an ISIN from a secondary website.
- Prefer the documented symbol-name subscription for `عیار` during initial discovery, then require HedgeTech to confirm the exact instrument identity and whether it is the main board instrument.

Decision: Prioritize a read-only Data Engine access check, not EMS/order execution. Do not connect until credentials are issued and exact AYAR coverage, latency, costs, and permissions are confirmed.

## Contact status

The existing HedgeTech email thread received a request for name and phone on 2026-11-25. The user replied with the requested details on 2026-11-27. The thread contains no further response as of 2026-12-17. No follow-up email was sent in this audit.

## Safe integration gate

Before implementing any second feed:
1. Confirm exact AYAR identity from the provider itself (symbol, ISIN, market/board and instrument type).
2. Confirm source timestamp, market state, stale behavior, and measured end-to-end latency.
3. Confirm whether the upstream is independent of TSETMC.
4. Confirm API cost, rate limits, personal-use/display terms, and retention restrictions.
5. Use a separate read-only adapter and shadow endpoint; never merge provider data into the existing XAU/USD pipeline.
6. Keep `signal_eligible=false` and `execution_enabled=false` until several full trading sessions of reconciliation pass.
7. If any identity, timestamp, unit, source lineage or freshness check fails, return `UNAVAILABLE` and preserve `NO_TRADE`.

## Current action

No provider adapter is added in this change. The evidence does not justify spending credits on Fundai or requesting a StreamData token before AYAR coverage is verified. The next actionable dependency is HedgeTech's written response / approved Data Engine access. TSETMC remains in place and unchanged.
