# TSETMC REST API review for AYAR

Checked: 2026-12-29  
Scope: read-only research; no runtime source change.

## Executive decision

The public documentation portal at https://api.tsetmc.com/docs/ could not be retrieved by the available research browser during this review. Therefore this review does **not** certify that the portal is an official, currently supported contract, nor does it claim any endpoint is reachable from the project's cloud runner.

The endpoint inventory below comes from community reverse-engineering references, not an official TSETMC OpenAPI specification. Treat every path and response shape as a test candidate only. Do not generate live signals from an endpoint until an actual AYAR response has been captured, identity-checked, timestamp-checked, and reconciled.

## Candidate endpoint matrix

| Required data | Candidate path | What it may provide | Remaining proof |
|---|---|---|---|
| Instrument search / identity | `/api/Instrument/GetInstrumentSearch/{query}`, `GetInstrumentInfo/{insCode}`, `GetInstrumentIdentity/{insCode}` | Search results and instrument metadata | Exact AYAR identity and authoritative ISIN must be confirmed from a live payload and exchange reference |
| Live quote | `/api/ClosingPrice/GetClosingPriceInfo/{insCode}` | Current/closing price fields | Field semantics, exchange timestamp, units, freshness and market-state meaning |
| Order book | `/api/BestLimits/{insCode}` | Current best limits | Per-level timestamps, depth, two-sided integrity, AYAR identity |
| Fund / NAV | `/api/Fund/GetETFByInsCode/{insCode}` | ETF/fund information | NAV field names, rial/toman units, publication time, redemption/subscription meaning |
| Executed trades | `/api/Trade/GetTradeHistory/{insCode}/{date}/false` | Historical trade rows, if returned | Full-session coverage, unique trade ID, cancellations, timestamp semantics, reconciliation against official daily totals |
| Daily aggregates | `/api/ClosingPrice/GetClosingPriceDailyList/{insCode}/{top}` | Daily OHLC, volume, value, count | Exact field semantics and agreement with official daily totals |
| Calendar / session state | `/api/ClosingPrice/GetInstrumentCalendar/{insCode}`, `/api/MarketData/GetInstrumentState/{insCode}/{date}` | Possible instrument calendar or state information | AYAR-specific scope, effective dates, timezone, holidays and whether data is authoritative |

The paths and broad response categories are listed in community-maintained endpoint catalogues. Those catalogues explicitly describe the API as undocumented/reverse-engineered and report inconsistent or empty responses for some endpoints. See:
- https://github.com/mazaheriMahdi/fis-agent/blob/main/docs/domain/tsetmc-api.md
- https://github.com/amirziveh/tsetmc-skill/blob/master/references/tsetmc-api-endpoints.md

## Important findings

1. The endpoint inventory suggests that quote, order book, fund data and executed-trade history are separate calls. A successful quote call would not prove the trade-history feed is complete.
2. The current project correctly requests the `false` trade-history mode. Do not switch to `true` as a workaround for network or coverage problems.
3. Daily OHLC/volume/count endpoints are aggregate data. They cannot be expanded into authentic 1-minute or 5-minute candles.
4. The documented `GetInstrumentCalendar` and instrument-state candidates are not yet evidence of a complete AYAR trading calendar. No session hours or Thursday rules should be hard-coded from endpoint names alone.
5. The official-looking documentation hostname is not enough to establish availability, contractual support, or independent data provenance. The public endpoint catalogues are community evidence.

## Connectivity evidence

Latest pull-request CI run 1789 (2026-12-29):
- DNS for `cdn.tsetmc.com` resolved to three addresses.
- TCP/443 timed out to all three addresses.
- TLS and HTTP were not reached.
- The separate `webgw.tse.ir` probe timed out at instrument search.
- The executed-trade probe returned `SOURCE_UNAVAILABLE` at `INSTRUMENT_SEARCH`.
- Backend test suite: 476 passed, 1 third-party deprecation warning.
- Docker image build and API health smoke test passed.
- Android debug APK build passed; no installation occurred.
- Production API smoke test was skipped because no production service is deployed.

A green diagnostic job means the diagnostic program ran and safely reported the failure; it does not mean TSETMC returned market data. These tests run from GitHub-hosted infrastructure and do not test the user's phone VPN.

## Acceptance checklist before any adapter is enabled

- [ ] Retrieve the current official API contract or confirm the exact route with an authoritative TSETMC source.
- [ ] Capture actual responses for AYAR using instrument code `34144395039913458`.
- [ ] Confirm AYAR name, instrument identity and ISIN from an authoritative source; do not rely on a guessed ISIN.
- [ ] Verify quote and NAV units, exchange timestamps, timezone and freshness.
- [ ] Verify every visible order-book level has a fresh exchange timestamp.
- [ ] Verify executed-trade IDs, cancellation semantics, full-session coverage and daily count/volume reconciliation over multiple completed AYAR sessions.
- [ ] Verify official AYAR session calendar and exception/holiday rules.
- [ ] Keep provider provenance explicit; do not combine feeds to manufacture completeness.
- [ ] Complete walk-forward validation, fees, spread/slippage and liquidity checks.

## Runtime boundary

Until every required gate is satisfied:
- decision remains `WAIT`;
- `signal_eligible=false`;
- `execution_enabled=false`;
- entry, stop-loss and take-profit remain null;
- no broker or order endpoints are called;
- no deployment, paid data provider, or app installation is initiated.

## Next bounded step

When a lawful, authorized Iran-based read-only network route is available, repeat the exact AYAR endpoint matrix above and save sanitized response metadata plus payload hashes. Do not add a proxy, paid host, or Railway service without explicit approval.