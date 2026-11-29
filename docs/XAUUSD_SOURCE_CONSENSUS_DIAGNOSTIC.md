# XAUUSD Source Consensus Diagnostic

The Cloudflare Worker exposes an authenticated, read-only diagnostic endpoint:

`GET /v1/internal/market/consensus-diagnostic`

## Authentication

Send the existing backend-only bearer token in the `Authorization` header:

`Authorization: Bearer <BACKEND_CANDLES_TOKEN>`

Never place this token in the Android app, browser code, logs, screenshots, or query parameters.

## Supported requests

The default request checks all required timeframes:

`?symbol=xau`

Optional repeated interval parameters may narrow a diagnostic request, for example:

`?symbol=xau&interval=15m&interval=60m`

Only `xau` and unique intervals from `15m`, `60m`, and `1d` are accepted. The aggregate status is `CONVERGED` only when all three required timeframes are live, analysis-ready, and converged; a narrowed request remains `UNCONFIRMED` at aggregate level.

## Diagnostic fields

For each interval the endpoint reports provider request status, failure class, candle count, latest completed candle timestamps, age and freshness limit, data-quality status, analysis readiness, overlap count, latest timestamp match, and maximum OHLC spread against the configured tolerance.

Provider exception text and candle payloads are intentionally not returned. Provider credentials are never included.

## Safety

This endpoint is diagnostic only. Every response explicitly sets `signal_eligible: false` and `execution_enabled: false`. It does not generate signals, alter signal history, fabricate candles, or place orders. A diagnostic pass does not prove that the public production API or broker execution path is healthy.
