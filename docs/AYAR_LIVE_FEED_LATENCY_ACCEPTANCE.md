# AYAR Live Feed Latency Acceptance Plan

Status: specification only. No provider connection, credential, API key, paid account, signal, or order is enabled by this document.

## Why this test is necessary

A WebSocket transport does not itself prove real-time market data. A message can arrive quickly after the provider has already cached or delayed the underlying exchange event. Measure both the provider's event timestamp and local receive time, and record source lineage separately.

Fundai is excluded from scalp-trigger eligibility: its official documentation states live market data is at least one minute delayed. It may be used for historical/reference checks only, and it is not an independent fallback if it consumes the same exchange/TSETMC upstream.

HedgeTech documents JWT-authenticated WebSocket subscriptions by symbol name or ISIN and channels including `best-limit`, `order-book`, `ohlcv-last-1m`, and `aggregate`. This is a technical capability statement, not proof of AYAR entitlement, event freshness, source independence, or a service-level guarantee.

## Candidate status

- TSETMC: retain as the current read-only source; existing parser/data-quality checks remain authoritative for its own feed.
- HedgeTech Data Engine: first candidate for a controlled read-only shadow test after written AYAR coverage and account authorization are confirmed.
- Fundai: do not use for scalp triggers or as an independent failover; documented minimum one-minute delay.
- StreamData: no integration until AYAR instrument coverage, provenance, latency, costs, and usage rights are confirmed.

## Required provider confirmations before credentials

Obtain written answers from HedgeTech:
1. Does the account include the exact AYAR ETF currently traded on TSE? Confirm Persian symbol, ISIN, market/board, instrument type and any symbol aliases.
2. Are `timestamp` values exchange-event timestamps, provider-ingest timestamps, or message-generation timestamps? State timezone and precision.
3. What is the upstream source for each channel? Is it independent of TSETMC/exchange website data, and what happens during upstream outages?
4. What are measured p50/p95/p99 delays during active trading, including congestion and reconnect behavior?
5. What are subscription limits, fees, trial availability, rate limits, retention rules and permitted personal-use terms?
6. Can a read-only test account be enabled without EMS/order-routing permissions?

Do not send credentials, passwords, phone numbers, or API tokens to the repository. Never commit JWTs or provider secrets.

## Shadow measurement protocol

Run only after authorized credentials are provided. Do not start a live connection until the account and exact instrument are confirmed.

For every received message, persist a bounded, sanitized sample with:
- provider and channel;
- canonical instrument identity returned by provider;
- provider timestamp exactly as received;
- local UTC receive timestamp from a synchronized server clock;
- local monotonic receive timestamp for interval measurement;
- sequence/update identifier, if supplied;
- parsed best bid/ask and sizes, if supplied;
- connection state, reconnect count, and parse/validation outcome.

Never log Authorization headers, JWTs, passwords, account identifiers, or raw messages that may contain secrets.

Calculate:
- `provider_age_ms = received_at_utc - provider_timestamp_utc`, only if the provider confirms timestamp semantics and timezone;
- inter-arrival gap and message rate per channel;
- p50, p95 and p99 provider age by channel and by market session;
- out-of-order, duplicate, malformed, missing-timestamp and stale-message counts;
- reconnect duration and time to first valid message after reconnect;
- quote spread and price/size differences against TSETMC, without assuming the two feeds are independent.

If timestamp semantics are unknown, report age as `UNVERIFIED`; do not relabel network round-trip or local inter-arrival time as exchange-to-client latency.

## Proposed acceptance thresholds

These are internal engineering gates, not provider guarantees:
- Target: p95 provider age <= 2,000 ms for best-limit/order-book/aggregate.
- Hard ceiling: p99 provider age <= 5,000 ms.
- Any individual valid message older than 5 seconds is stale for signal purposes.
- Missing/ambiguous timestamps, wrong instrument identity, invalid price/size, out-of-order sequence that cannot be reconciled, or source-unavailable status => `UNAVAILABLE`.
- Any disconnect or stale gap => suppress signal until a fresh valid update arrives and the feed passes validation again.
- Do not extrapolate or synthesize missing prices, order-book levels, trades, or candles.
- If the provider cannot disclose timestamp semantics and source lineage, it cannot pass the acceptance gate regardless of observed socket speed.

## Minimum observation window

- At least 3 complete trading sessions, including active and quieter periods.
- Prefer 5 sessions if any session has a disconnect, stale period, or significant discrepancy.
- Report p50/p95/p99, max age, stale percentage, reconnects, missing/out-of-order messages and comparison discrepancies per channel.
- A successful test only permits a later review of shadow data quality. It does not activate signals or execution.

## Fail-closed integration contract

Until every gate is passed:
- `signal_eligible=false`
- `execution_enabled=false`
- `provider_status=UNVERIFIED` or `UNAVAILABLE`
- central decision remains `WAIT` / `NO_TRADE`

Even after passing, require explicit review and approval before any production integration or signal activation. TSETMC remains configured and is not removed by this plan.
