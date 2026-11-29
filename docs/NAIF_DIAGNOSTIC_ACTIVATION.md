# Naif diagnostic activation runbook

This diagnostic is deliberately read-only. A successful probe is **not** approval for live signals or order execution.

## Current implementation

- Worker: `ayyar-smart-trader-api`
- Internal route: `GET /v1/internal/market/naif-diagnostic`
- Authentication: `Authorization: Bearer <BACKEND_CANDLES_TOKEN>`
- Provider credential: `NAIF_KEY`
- The response must remain `signal_eligible: false` and `execution_enabled: false`.
- Expected provider result is diagnostic-only (`PROBE_PASSED` or `UNCONFIRMED`); it must never bypass the existing provider-consensus gate.

## Required secrets and environment

Configure these in the Cloudflare Worker dashboard under **Settings → Variables and Secrets**. Use **Secret**, not plain text:

1. `NAIF_KEY`: the Naif API key. Never commit it, put it in a URL, or send it in chat.
2. `BACKEND_CANDLES_TOKEN`: a randomly generated high-entropy token (at least 32 characters). This protects the internal diagnostic route.

Configure the backend service environment separately:

- `WORKER_CANDLES_URL=https://ayyar-smart-trader-api.ayyar-smart-trader.workers.dev`
- `BACKEND_CANDLES_TOKEN`: the exact same token value configured as the Worker secret.

Do not reuse a short password. Keep the token only in the two secret stores and rotate both sides together.

## Safe activation sequence

1. Confirm the two Worker secrets exist by checking their **names only**. Never read or print secret values.
2. Confirm the backend has both environment variables configured; do not expose them in logs or API responses.
3. Deploy the reviewed `main` revision to the existing Worker, preserving the existing `PAPER_ACCOUNTS` Durable Object and `SIGNAL_HISTORY` KV bindings.
4. Verify the deployed version and 100% traffic assignment.
5. Call the internal diagnostic route only from a trusted server-side environment with the bearer token.
6. Verify the response reports the provider timestamp, quote age, stale flag, USD/oz units, and completed one-minute candles. A current/forming candle must be excluded.
7. Verify no key or bearer token appears in logs or response fields.
8. Keep `signal_eligible=false` and `execution_enabled=false`, regardless of probe result.

## Stop conditions

Stop and leave the provider untrusted if credentials are missing, authentication fails, the rate is stale or future-dated, units/instrument identity are unclear, fewer than three completed candles are returned, OHLC is malformed, or timestamps are inconsistent.

The free Naif plan is limited to minute candles and its data must be treated as a diagnostic candidate only. Do not promote it to a live signal source without a separate documented review of latency, source independence, terms, and reliability.

## Rollback

If the deployed Worker fails health/safety smoke tests, immediately roll traffic back to the last known-good Worker version using the Cloudflare dashboard. Do not delete or recreate the Worker, Durable Object namespace, or KV namespace as a rollback method.
