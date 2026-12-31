# TSETMC client-pattern review and AYAR adoption

Checked: 2026-12-31  
Scope: read-only research and implementation; no deployment or trading.

## What other clients do

1. `ghodsizadeh/tehran-stocks` (Python SDK, MIT) documents direct use of TSETMC's JSON interface at `cdn.tsetmc.com`. It recommends reusing one synchronous/asynchronous client session, including HTTP/2 support in its documented usage, for quote/history calls and instrument resolution. Its README shows quote/history retrieval through the SDK and live integration tests against the CDN:
   https://github.com/ghodsizadeh/tehran-stocks
2. `m-ahmadi/tse-client` (Node/browser/CLI, MIT) documents the legacy TSETMC service and configurable intraday CDN nodes. Its examples explicitly use numbered nodes such as `cdn4.tsetmc.com` and `cdn8.tsetmc.com`, retry counts/delays, chunking and caching:
   https://github.com/m-ahmadi/tse-client
3. The community endpoint catalogue `BabakEslami/tse-market-data` documents the JSON API family at `cdn.tsetmc.com/api`, including instrument search and `ClosingPrice/GetClosingPriceInfo/{InsCode}`. It warns that the API is undocumented, requires a browser-like User-Agent, and browser-side requests can fail due to CORS/403, so a backend proxy is preferred. Its current catalogue separately reports GitHub Actions reachability for the CDN and Iran-IP-only reachability for `webgw.tse.ir`:
   https://github.com/BabakEslami/tse-market-data

Important scope distinction: `tse-client` explicitly documents numbered CDN nodes for its legacy intraday loader. That does not, by itself, prove every JSON `/api` route is mirrored on every numbered host. The numbered hosts are therefore bounded failover candidates, not certified alternate JSON origins. A host is accepted only if it returns valid JSON for the exact AYAR identity and quote contract.

## Changes made in this repository

- Backend AYAR read-only adapter now tries a fixed allow-list in order: `cdn.tsetmc.com`, `cdn4.tsetmc.com`, `cdn8.tsetmc.com`, then `tsetmc.com`.
- Each request includes `User-Agent`, `Accept`, `Referer`, and `Origin` headers documented by community endpoint research.
- Failover is bounded; arbitrary redirects/hosts are not accepted. Search must resolve one exact AYAR fund before quote retrieval.
- Android's direct read-only fallback uses the same fixed host allow-list, required headers, strict path allow-list, bounded response size and timeouts.
- Backend tests now simulate primary-CDN connection failure and a valid response from the next candidate, asserting the request headers and fail-closed trading flags.

## Verification and limits

- The code changes are committed on `feat/ayar-signal-engine-spec`.
- CI for the newest commit is queued; test/build results are not yet confirmed.
- No real response from the numbered CDN JSON routes has yet been captured in this project. Their inclusion is an experiment with a strict parser, not a claim that they currently work.
- `webgw.tse.ir` is not added as a fallback: community testing reports an Iran-IP restriction and its identifier/schema differ (ISIN rather than InsCode). Mixing it into this adapter without a verified AYAR ISIN and live contract would be unsafe.
- No scraping of third-party HTML pages, proxy, paid API, or new hosted service is introduced.
- All results remain display-only: `signal_eligible=false`, `execution_enabled=false`.

## References

- https://github.com/ghodsizadeh/tehran-stocks
- https://github.com/m-ahmadi/tse-client
- https://github.com/BabakEslami/tse-market-data
