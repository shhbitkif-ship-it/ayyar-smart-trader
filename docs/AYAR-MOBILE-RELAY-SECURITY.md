# AYAR mobile relay security decision

Status: design decision only; no deployment or credential configuration is authorized.

## Current verified topology

- Android `BuildConfig.API_BASE_URL` defaults to the Cloudflare Worker origin.
- `cloudflare/worker.js` exports `worker_core.js`; the Worker currently has no backend-origin proxy for `POST /v1/ingest/ayar-observation`.
- FastAPI defines that ingestion route and persists signed envelopes with a durable SQLite replay ledger when configured.
- The current envelope authenticator is a shared HMAC secret. It must never be embedded in the Android APK.
- The current Android TSETMC fallback is display-only and does not submit observations.

## Decision: device signatures, not a shared APK secret

Do not make the Worker sign arbitrary anonymous phone submissions with its server-side HMAC key. That would turn the public Worker into a signing oracle and would prove only that the Worker forwarded a request, not that TSETMC produced the bytes.

The proposed mobile path is:

1. Android generates a per-install Ed25519 key pair using Android Keystore where supported. The private key never leaves the device.
2. A separately authorized, short-lived, single-use pairing code registers the public key with the backend. Pairing codes must be provisioned out-of-band by an authenticated operator; no public self-registration endpoint.
3. Backend stores the registered public key, device status, creation/revocation timestamps, and a key identifier in persistent storage.
4. Android fetches only fixed allowlisted TSETMC GET routes, retains the exact response bytes, and signs a canonical envelope containing the device ID, key ID, nonce/observation ID, retrieval time, source host/path, HTTP status, content type, byte count, and SHA-256 digest.
5. Cloudflare Worker proxies only the exact relay/register and relay/observation paths to a configured HTTPS backend origin. It must not accept arbitrary target URLs, add a signing identity, or log request bodies/secrets.
6. Backend verifies the device signature against an active registered public key, validates the exact allowlisted route and source metadata, enforces freshness/size limits, and atomically persists the observation and replay key.
7. Revocation immediately blocks future submissions from that device. Duplicate submissions are idempotently rejected.

## Trust boundaries and limitations

- A valid device signature proves possession of a registered device key; it does **not** cryptographically prove that the payload truly came from TSETMC. A rooted or compromised phone can fabricate observations.
- Therefore mobile-relayed observations remain `research_only`, `signal_eligible=false`, and `execution_enabled=false`. They cannot independently authorize a trade or override server-side market-data checks.
- Where a trusted server-side TSETMC source is reachable, compare observations and record provenance. Disagreement or missing corroboration keeps the data ineligible.
- The Worker-to-backend hop uses HTTPS. Backend origin and device-pairing configuration are deployment secrets/settings, never source constants.
- Persistent replay storage is mandatory. In-memory replay caches are not acceptable.
- Apply per-device and per-IP rate limits, strict body limits, short timestamp windows, nonce uniqueness, and audit events without recording secrets or full payloads in logs.

## Required implementation and test gates

- Ed25519 signing/verification test vectors and malformed-signature tests.
- Pairing-code expiry, single-use, brute-force throttling, and revoked-device tests.
- Replay, stale/future timestamp, clock-skew, route allowlist, host allowlist, body-size, and content-hash tests.
- Worker tests proving only fixed paths/methods are proxied and no arbitrary URL can be supplied.
- Backend tests proving a device signature is required and the old shared-HMAC path is not exposed to mobile clients.
- Persistence restart/concurrency tests for device registry, observations, and replay keys.
- End-to-end test through Worker to a test backend before any production configuration.
- Explicit operator approval before adding secrets, backend bindings, persistent volumes, routes, or deployment changes.

## Current safe state

No Android-to-Worker ingestion call is enabled. No shared secret is present in the APK. No production endpoint, secret, persistent volume, or deployment has been configured. All ingestion remains research-only and trading execution remains disabled.

## Implementation progress (2026-12-29)

Implemented in the repository (not deployed):
- A persistent SQLite device registry stores 32-byte Ed25519 public keys only.
- A single operator-provisioned pairing token with a required timezone-aware expiry (`AYAR_DEVICE_PAIRING_EXPIRES_AT`) can register exactly one device; token consumption and device insertion share a transaction.
- The registration route is `POST /v1/relay/devices/register`; it is not exposed through the Worker.
- The FastAPI registration endpoint is bounded, accepts only the exact JSON fields, fails closed when the pairing token or persistent DB path is absent, and returns research-only flags.
- Tests cover successful registration, restart persistence, duplicate token use, invalid token/key, missing configuration, and unexpected request fields.

Still not implemented:
- Signed-observation ingestion that composes device signature verification with the full TSETMC envelope validation and durable replay store.
- Device pairing-token brute-force throttling, admin-token rotation/re-pairing procedure, and operational audit controls.
- Worker fixed-path proxy and backend-origin binding.
- Android Keystore key generation and registration UI/client.
- Rate limiting and end-to-end Worker-to-test-backend verification.

The registration endpoint alone does not establish a trusted data relay. Do not configure `AYAR_DEVICE_PAIRING_TOKEN`, expose the endpoint through the Worker, or enable mobile ingestion until the remaining controls and end-to-end tests are complete and explicitly approved.


## Follow-up implementation (2026-12-30)

Implemented in the repository (not deployed):
- Added a pinned `cryptography` dependency and an Ed25519 detached-signature verifier. It verifies canonical JSON bytes (all envelope fields except `signature`) against the registered 32-byte public key.
- Added tests for valid signatures, payload tampering, wrong public keys, malformed signatures, and invalid key lengths.
- Added persistent device revocation in SQLite. Revoked keys are no longer returned by active-key lookup.
- Added an operator-authenticated revocation endpoint, guarded by a separately provisioned `AYAR_DEVICE_ADMIN_TOKEN`; it is not exposed through the Worker.
- Added API tests for authorized/unauthorized revocation and fail-closed behavior when admin configuration is absent.

Important remaining gate:
- The Ed25519 verifier is currently a tested primitive, not yet connected to a complete signed-observation ingest route. The existing HMAC ingestion endpoint remains server-to-server only; do not send mobile device signatures to it.
- No Worker proxy, Android Keystore signer, rate limiter, or end-to-end relay has been implemented.
- No pairing/admin secrets have been configured and no deployment has been performed.


## Follow-up implementation (2026-12-30, Cloudflare bridge)

Implemented in the repository (not deployed):
- FastAPI now exposes POST /v1/relay/devices/{device_id}/observations. It resolves only active registered Ed25519 public keys, verifies the signature over the canonical envelope, reuses the strict TSETMC host/path/body/freshness checks, and persists the accepted envelope with the durable replay ledger.
- Unknown/revoked devices, invalid signatures, stale/future data, malformed source metadata, and duplicate observations are rejected. The response always sets signal_eligible=false and execution_enabled=false.
- Cloudflare Worker now proxies only POST /v1/relay/devices/register and UUID-scoped POST /v1/relay/devices/{device_id}/observations to AYAR_BACKEND_ORIGIN.
- The Worker accepts only a plain HTTPS origin, enforces route-specific streaming body limits, strips caller headers other than JSON content type, refuses redirects, applies a 10-second upstream timeout, and never accepts a caller-supplied target URL.
- The Worker deliberately does not proxy the privileged device-revocation route.
- Added Worker tests for exact destination paths, byte-preserving forwarding, non-HTTPS/invalid origin rejection, method/query/body-size checks, redirect refusal, and keeping revocation private.

Not yet complete / not approved for production:
- Set AYAR_BACKEND_ORIGIN in the Cloudflare Worker environment only after an operator confirms the actual backend's HTTPS origin. It is not configured in source and no deployment has been performed.
- Configure Cloudflare edge rate limits for the registration path before exposing it. The one-time pairing token must be short-lived, high-entropy, and provisioned out-of-band; the API currently enforces expiry and one-time use but does not itself provide brute-force throttling.
- Configure the backend's persistent AYAR_RELAY_DB_PATH and short-lived AYAR_DEVICE_PAIRING_TOKEN plus AYAR_DEVICE_PAIRING_EXPIRES_AT only during an approved pairing window. Never place these values in the Worker source, Android app, or repository.
- Android Keystore key generation, pairing client, signed-observation submission, and an end-to-end Worker-to-test-backend test are still outstanding.
- The Worker proxy is a code path only; CI success does not prove a live backend is reachable or configured.
- Mobile observations remain research-only. No signals, trades, or execution are authorized.


## Verification update (2026-12-30, CI run 1857)

Verified on the current pull-request head:
- Android `testDebugUnitTest` and `assembleDebug` completed successfully.
- Backend test suite completed successfully: 572 passed.
- Cloudflare Worker tests completed successfully.
- Railway Docker image build/smoke test completed successfully; this is a build check only and did not deploy a service.
- Shared Kotlin/Python canonical-JSON golden vector passed in both test suites, covering Persian text, nested keys, escaped newline, integer/float forms, and Python-compatible exponent formatting.
- Android and backend now require the exact JSON media type (parameters such as charset are allowed); `application/jsonp` is rejected.

Still blocked:
- CI diagnostics continue to resolve DNS for `cdn.tsetmc.com` but time out on TCP/443 to all returned addresses. TLS and HTTP therefore cannot be tested from the runner. The `webgw.tse.ir` instrument-search probe also times out.
- Historical-candle and executed-trade diagnostics report source unavailable at instrument search; successful workflow completion means the diagnostic ran, not that market data was retrieved.
- No physical Android device test has verified Keystore Ed25519 generation/signing on API 33+, and no live registration or signed observation has been sent through a configured Worker/backend.
- Production API smoke tests remain skipped. No production configuration, pairing secrets, deployment, signal eligibility, or execution has been enabled.

The debug APK and Android unit-test report were produced as CI artifacts only; no installation is requested or required at this stage.
