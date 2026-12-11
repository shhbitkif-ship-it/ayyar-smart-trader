# Secure server-side OHLC ingestion

The signal API must never trust OHLC candles supplied by the Android client. The
Cloudflare Worker exposes `GET /v1/internal/market/candles`, which returns candles
only after XAUS and BIQUOTE both pass freshness, continuity, timestamp-alignment,
recent-overlap, and full-OHLC consensus checks.

## Required private configuration

Generate one random token locally (do not paste it into source control or chat):

```sh
openssl rand -hex 32
```

Set the same value as a Worker secret:

```sh
cd cloudflare
npx wrangler secret put BACKEND_CANDLES_TOKEN
```

Set these environment variables on the Render API service:

- `WORKER_CANDLES_URL`: the base HTTPS URL of the deployed Cloudflare Worker
  (origin only; do not append an API path).
- `BACKEND_CANDLES_TOKEN`: the exact same random token.

The Render Blueprint declares both variables as unsynced secrets so values are
never committed to this repository. Do not put the token in Android, public
configuration, query strings, logs, or a checked-in `vars` block.

## Supported signal input

The current private ingestion route supports only `XAUUSD` and the Worker
intervals `15m`, `60m`, and `1d` (the backend accepts `15m`, `1h`, and
`1d`). Other symbols/timeframes fail closed until their own verified provider
pipelines exist.

Client `candles` and `confirmation_candles` are ignored. The backend evaluates
only the authenticated Worker response, and it requires explicit provenance,
LIVE status, two-source convergence, CLEAN continuity, and at least 60 candles.
If either secret is absent, invalid, or the providers disagree, the API returns
`NO_TRADE`.

## Rollout

1. Merge/deploy the Worker change only after review; no production deployment is
   performed by this branch.
2. Configure the Worker secret and Render environment variables.
3. Restart/redeploy the Render API service.
4. Verify the internal endpoint with an authenticated server-side smoke test;
   never expose the token to a browser or mobile client.
5. Confirm the signal endpoint reports `SERVER_PROVIDER_CONSENSUS` before
   considering any directional signal eligible. Broker execution remains disabled.

## Higher-timeframe confirmation for signal evaluation

The backend obtains both the signal timeframe and its confirmation timeframe from the authenticated Worker consensus endpoint. Client-provided OHLC arrays are ignored.

| Signal timeframe | Required confirmation timeframe |
| --- | --- |
| 15m | 60m (1h) |
| 1h | 1d |

A response is eligible only when the Worker reports LIVE, analysis_ready: true, origin: SERVER_PROVIDER_CONSENSUS, provenance_verified: true, source_independence_verified: true, source_consensus.independence_status: VERIFIED, source_quality: CONVERGED, source_consensus.status: CONVERGED, data_quality.status: CLEAN, and the exact requested interval. Price agreement between feeds is not proof that their upstream market-data lineage is independent. The backend independently validates candle count, timezone-aware timestamps, finite positive OHLC values, OHLC bounds, and strictly increasing timestamps.

The evaluator applies the freshness limit of the confirmation timeframe, not twice the signal timeframe's limit. For example, 15m signals use the 1h confirmation limit; 1h signals use the daily confirmation limit. Missing, stale, future-dated, malformed, or unverified confirmation data returns NO_TRADE. Unsupported signal timeframes also remain fail-closed.

Broker execution remains disabled. A verified confirmation is a data-quality prerequisite, not a BUY/SELL instruction or proof of profitability.

Freshness is measured from the **bar close**, not the bar-open timestamp returned by providers. The evaluator adds the requested interval to the last completed candle's open timestamp before applying signal and confirmation age limits. This avoids rejecting a recently completed bar merely because its open time is one full interval older, while still rejecting future-dated or over-age completed bars.


## Upstream provider independence attestation

XAUS and BIQUOTE can be compared for timestamp and OHLC price agreement, but that comparison alone does not establish independent upstream data lineage. Their public descriptions do not provide enough verified lineage detail to prove independence. The Worker therefore reports price concordance separately from provider independence.

Provider price agreement is not proof of independent upstream data lineage. The Worker therefore ignores the legacy `OHLC_PROVIDER_INDEPENDENCE_VERIFIED` environment variable entirely. No secret, dashboard toggle, or manual operator attestation can promote matching prices to verified independence. The Worker may expose read-only diagnostics and price-concordance results, but it withholds server-verified candles and blocks signal eligibility until documentary evidence from the providers establishes separate upstream market-data lineage and the verification is implemented in reviewed code.

Broker execution remains disabled regardless of this setting.


## Optional SiftingIO third-source diagnostic

The Worker exposes an authenticated, read-only probe at `GET /v1/internal/market/siftingio-diagnostic`. It uses the optional Cloudflare secret `SIFTING_API_KEY` to validate the aggregated XAUUSD top-of-book quote and completed 15-minute OHLC bars. The probe checks the quote timestamp, response timestamp, OHLC bounds, duplicate timestamps, completed-bar freshness, and expected versus unexpected gaps.

If the secret is absent, the endpoint returns `NOT_CONFIGURED` without contacting the provider. A passing probe returns `PROBE_PASSED`, but it never sets `signal_eligible` or enables execution. The provider describes its commodity prices as multi-source aggregated reference values; this probe does not establish whether its underlying venues overlap with XAUS or BIQUOTE. The legacy `OHLC_PROVIDER_INDEPENDENCE_VERIFIED` setting is ignored; SiftingIO probe success cannot establish provider independence.

The SiftingIO free tier requires an API key and has a monthly request quota. Store the key as a Cloudflare Worker secret; never put it in source code, Android, logs, or chat.
