# AYAR read-only Iran-egress relay contract

Status: design specification only (2026-12-29). No relay, Railway service, volume, proxy, credential, or deployment has been created.

## 1. Purpose and trust boundary

The current GitHub-hosted diagnostics resolve the TSETMC CDN but cannot establish TCP/443. A separate TSE WebGW probe also times out before receiving an HTTP response. The proposed relay is a narrowly scoped, read-only data collector running on a network that is lawfully authorized and demonstrably able to reach the official source.

The relay is **not** a general-purpose proxy. It must not accept arbitrary URLs, hostnames, paths, query strings, or caller-supplied instrument IDs. It must never access broker login pages, order-entry endpoints, account balances, trading credentials, or execution APIs.

Data flow:

1. Relay polls only pre-approved read-only TSETMC endpoints for the fixed AYAR instrument code.
2. Relay records source response metadata and the untouched response body hash.
3. Relay validates basic schema and timestamps without upgrading data to signal-eligible.
4. Relay sends a bounded, normalized observation envelope to the Railway API over HTTPS.
5. Railway verifies the message signature, freshness, source identity, schema version and replay/idempotency controls before persisting it as research-only evidence.
6. Existing readiness gates continue to decide whether any observation is usable. A relay message alone can never enable signals or execution.

## 2. Fixed scope

- Instrument code: `34144395039913458` only.
- Allowed source host: `cdn.tsetmc.com` only, HTTPS only.
- Allowed routes: exact, reviewed read-only routes from `docs/TSETMC_REST_API_AYAR_REVIEW.md`.
- Initial data types: instrument identity, quote, fund/NAV, order book, executed trades and daily aggregate reconciliation.
- No silent host fallback. No legacy HTTP endpoints.
- No third-party paid API or data subscription.
- No order, cancel, amend, portfolio, account, or broker authentication routes.

Any change to this allowlist requires a code review and new evidence. A caller cannot expand it at runtime.

## 3. Relay collection behavior

- Polling intervals must be bounded and conservative; do not hammer the exchange.
- Use explicit connection/read timeouts, response-size caps, and limited retries with backoff.
- Preserve the exact source URL path, HTTP status, content type, retrieval time (UTC), exchange timestamp (if present), response byte count and SHA-256 body hash.
- Never interpret the relay machine's clock as the exchange timestamp.
- Never fill missing candles, trade rows, timestamps, prices or order-book levels.
- Never merge rows from different sources or hosts.
- A timeout, DNS error, TLS error, HTTP error, invalid JSON, empty response or schema drift must be reported as a distinct failure, not as an empty market session.
- Do not persist secrets, cookies, browser sessions, user credentials or authorization headers in logs.

## 4. Signed delivery envelope

The relay sends one JSON envelope per bounded observation batch:

```json
{
  "schema_version": "1",
  "provider": "TSETMC",
  "instrument_code": "34144395039913458",
  "observation_type": "QUOTE|NAV|ORDER_BOOK|TRADE_BATCH|DAILY_RECONCILIATION",
  "source_host": "cdn.tsetmc.com",
  "source_path": "/api/...",
  "http_status": 200,
  "content_type": "application/json",
  "retrieved_at": "2026-12-29T00:00:00Z",
  "exchange_timestamp": null,
  "response_bytes": 1234,
  "source_body_sha256": "<64 lowercase hex characters>",
  "source_body_base64": "<base64 of exact upstream response bytes>",
  "observation_id": "<stable idempotency key>",
  "payload": {},
  "signature": "<hex HMAC-SHA256>"
}
```

This is a contract example, not a live payload. The actual source path and payload schema must be validated before an observation type is accepted.

For this first contract version, `payload` must be the exact JSON value decoded from those raw bytes; normalization is deferred to a separately versioned parser after archival. The receiver rejects any mismatch between `payload` and the parsed source body.

The receiver requires `source_body_base64` to contain the exact upstream response bytes. It independently decodes those bytes, checks `response_bytes`, recomputes `source_body_sha256`, and confirms the source body is valid UTF-8 JSON before accepting the envelope. A normalized `payload` alone is not sufficient evidence of the original upstream response. The raw body is size-bounded and stored with the signed envelope for later audit.

Signature input must be a canonical UTF-8 serialization of all envelope fields except `signature`, with deterministic key ordering and separators. HMAC-SHA256 uses a dedicated relay-to-ingest secret stored only in the relay and Railway secret stores. Compare signatures in constant time. Never place the secret in source control, logs, diagnostic output, screenshots, or the payload.

The receiver must reject:
- missing or malformed signature;
- unknown schema version/provider/instrument/type;
- any source host/path outside the fixed allowlist;
- HTTP status other than an accepted success status;
- payload or source-body hash mismatch, missing raw source body, or response byte-count mismatch;
- message timestamps outside a small configured freshness window;
- duplicate observation IDs or replayed signed envelopes;
- payloads exceeding strict byte/row/depth limits.

The HMAC proves possession of the relay secret and message integrity; it does **not** prove TSETMC authorship, source correctness, or completeness. Preserve that distinction in the API response and database.

## 5. Replay protection and idempotency

- Every envelope has a deterministic `observation_id` derived from provider, instrument, observation type, source timestamp/date and source-body hash.
- Receiver stores accepted IDs with retention long enough to cover the maximum replay window.
- A duplicate may return an explicit `DUPLICATE_IGNORED` result but must not create another observation.
- Enforce a strict timestamp window using UTC-aware timestamps and reject future timestamps outside configured clock skew.
- A body hash is evidence of byte identity, not proof that the upstream response was complete.

## 6. Railway receiver requirements

When implementation is approved, add a dedicated endpoint (proposed: `POST /v1/ingest/ayar-observation`) that:
- is separate from public quote/read endpoints;
- requires HMAC authentication;
- accepts only the fixed provider/instrument/type allowlist;
- validates payload schemas per observation type;
- enforces request-size and rate limits;
- rejects stale/future messages and replayed IDs;
- writes append-only research observations to durable storage;
- returns accepted/rejected reason codes without echoing secrets;
- always returns `signal_eligible=false` and `execution_enabled=false`.

Do not create a generic fetch endpoint. Do not expose the HMAC secret to Android/mobile clients. The relay-to-Railway secret must never be embedded in the app.

## 7. Operational safety

- Relay must run as an unprivileged process with outbound access restricted to the approved TSETMC HTTPS host and inbound access restricted to administration from an authorized operator.
- No public SOCKS/HTTP proxy, open forward proxy, browser automation, or arbitrary tunnel.
- Keep host clock synchronized; record clock health.
- Rotate the HMAC secret by supporting a short overlap window with key IDs, without logging key material.
- Monitor request counts, failures, latency, response sizes, freshness, and schema changes.
- Retain sanitized diagnostics only; protect raw data according to source terms and applicable law.
- Stop polling automatically on repeated upstream errors or unexpected responses.

## 8. Acceptance tests before any live deployment

- Signature valid/invalid, missing signature, altered payload, unknown key ID.
- Replay and duplicate idempotency.
- Stale, future, naive and malformed timestamps.
- Wrong instrument, provider, source host, source path and observation type.
- Route allowlist boundary cases: query strings, trailing slashes, extra path segments, wrong instrument code, invalid trade date/mode and invalid daily-history limits.
- Oversized request, oversized trade batch, malformed JSON and schema drift.
- Empty HTTP 200 response distinguished from network failure and legitimate no-trade session.
- Wrong source-body hash and mismatched payload metadata.
- Append-only persistence across process restart and duplicate suppression.
- All responses keep `signal_eligible=false`, `execution_enabled=false`.

## 9. Explicit non-goals and approval gates

This specification does not authorize:
- creation of a Railway service or persistent volume;
- purchasing an Iran-based VPS, proxy, API or subscription;
- asking the user to provide a server password, private key or broker credential;
- enabling an unknown public relay or proxy;
- changing the app UI or asking the user to install an APK;
- merging PR #174;
- enabling live buy/sell signals or automatic trading.

Before implementation or deployment, separately confirm a lawful, authorized, no-cost Iran-egress environment and review the exact data terms. If no such environment exists, leave the relay unconfigured and keep the system fail-closed.

## 10. Current state

The relay contract is a future integration boundary only. The project still has no verified live AYAR feed, no official instrument-specific calendar, no verified NAV units, and no proven full-session 5-minute history. The decision remains WAIT; signal eligibility and execution remain disabled.
