# TSETMC official REST API migration investigation

Date: 2026-12-30
Status: investigation only; no endpoint migration or live-data claim.

## Confirmed announcement

TSETMC announced a new REST API on 1404-10-06 (2025-12-27). The announcement says:
- The new REST API is available at the official documentation URL: https://api.tsetmc.com/docs/
- The previous SOAP service and the new REST service will both remain supported until further notice.
- Future development is intended to be delivered on the REST API.

Announcement source: https://www.tasnimnews.ir/fa/news/1404/10/06/3481080/
The announcement is also reproduced by the Iran Capital Market News Agency report: https://armaneghtesadi.com/954797/1404/10/06/

## What this means for this repository

The current AYAR read-only adapter in `backend/app/tsetmc_ayar.py` calls the public legacy-style JSON host `https://cdn.tsetmc.com/api`. Community endpoint catalogs describe that host and its routes, but those catalogs are not the official contract for the newly announced REST service.

Do not assume that:
- `api.tsetmc.com` uses the same paths or response schemas as `cdn.tsetmc.com`;
- the new service has no authentication, API key, subscription, or IP restrictions;
- an instrument identifier or ISIN found in an unofficial example is authoritative;
- a successful HTTP response alone makes a quote fresh, tradable, or suitable for signals.

## Documentation retrieval result

The official documentation URL was requested through the available web retrieval path on 2026-12-30, but the documentation host returned an inaccessible/internal retrieval error. Search results confirmed the announcement and documentation URL, but did not expose an OpenAPI/Swagger schema or concrete endpoint definitions.

Therefore no endpoint paths, authentication scheme, response fields, or data semantics for the new REST API are recorded here. They must be extracted from the official documentation or an authoritative response before implementation.

## Network diagnosis distinction

The previously recorded CI probes for `cdn.tsetmc.com` and `webgw.tse.ir` failed at TCP connection establishment from GitHub-hosted runners. That is a network-path failure before TLS/HTTP; it is not evidence that an endpoint path, request headers, JSON parser, or API authentication is wrong.

The new official host `api.tsetmc.com` has not yet been independently verified from the CI runner. Do not treat the old-host timeout as proof that the new official host is unreachable.

## Required migration gates

1. Retrieve the official OpenAPI/Swagger document and preserve its version/date or content hash.
2. Identify documented operations for exact instrument search, current quote, instrument/trading state, historical daily candles, and (if provided) executed trades/order book.
3. Establish authentication, rate limits, permitted use, and any IP/geographic restrictions from official documentation.
4. Resolve AYAR by official ticker + full fund name + provider instrument identifier; independently confirm the identifier against a second authoritative field/source. Do not rely on the candidate ISIN until confirmed.
5. Build a separate adapter for the official REST service. Keep the existing CDN adapter as a distinct legacy provider; do not silently change its base URL or mix schemas.
6. Add contract fixtures from documented examples and tests for missing fields, wrong symbol/identifier, invalid timestamps, stale data, market state, rate limiting, and provider errors.
7. Run read-only shadow comparison between the official REST adapter and the existing sources. Record source timestamps, retrieval times, units, and disagreements.
8. Keep all data research-only until freshness, units, market-state semantics, identity, and independent reconciliation are proven.

## Safety state

- No new API key or paid service has been configured.
- No endpoint migration has been made.
- No new live-data success is claimed.
- Signal eligibility and execution remain disabled; fail-closed WAIT/NO_TRADE behavior must remain in force.
- No deployment or app installation is required for this investigation.


## CI discovery result — 2026-12-30

The new read-only discovery workflow completed in GitHub Actions run 3 (run ID 52798337704), and the main CI workflow completed in run 1861 (run ID 52798337626), both for PR head 26efcdd169de7e4293759e42993bf7c0bbbe4a93.

Observed from the GitHub-hosted runner:
- DNS for `api.tsetmc.com` succeeded and resolved to `212.16.75.250`.
- TCP/443 to that address timed out.
- HTTPS requests to `/docs/`, `/openapi.json`, `/swagger.json`, and `/swagger/v1/swagger.json` all timed out.
- No OpenAPI schema or HTTP response was obtained. This is a transport reachability failure, not evidence that these paths are invalid or that the service requires authentication.
- The legacy `cdn.tsetmc.com` probe in the same CI run resolved three addresses; TCP/443 timed out to all three. TLS and HTTP were not reached.
- The independent `webgw.tse.ir` instrument-search probe also timed out at the network layer.
- Backend tests passed: 572 passed, 1 warning. The workflow's Docker build/smoke test, Android debug APK build, and Cloudflare Worker tests completed successfully; production API smoke tests were skipped because no production deployment is configured.

Interpretation: the official REST host has now been independently probed from GitHub Actions, and the same pre-HTTP connectivity failure is observed there. This strengthens the diagnosis of a runner-to-Iran-network-path reachability problem, but does not identify which network operator or policy is responsible. It does not prove that the API is down or that access from an Iran-based client/mobile network fails.

Next gate: do not implement a guessed adapter. Obtain the official OpenAPI contract and a sanitized AYAR response through an authorized reachable read-only route, then validate identity, timestamps, units, and coverage before shadow comparison. Until then all signal and execution gates remain disabled.
