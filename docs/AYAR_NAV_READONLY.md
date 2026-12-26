# AYAR NAV read-only diagnostics

Endpoint: `GET /v1/market/ayar-nav`

The adapter resolves the exact AYAR ETF instrument code, then requests
`/Fund/GetETFByInsCode/{insCode}`.

## Current behavior

- Exposes the provider's `pRedTran` and `pSubTran` values as raw numeric
  fields only. Community-maintained TSETMC schemas describe these as
  redemption and subscription values, respectively; this meaning has not
  been independently confirmed against the official exchange UI.
- Preserves `iClose` as a raw field and does not interpret it.
- Requires matching `insCode`, positive finite NAV values, and a valid
  Asia/Tehran exchange date/time. Snapshots older than 15 minutes or too far
  in the future are not classified as fresh.
- Does not assume the source unit, convert the values, compare them with the
  traded quote, or calculate premium/discount.
- Always sets `premium_discount_calculated=false`,
  `signal_eligible=false`, and `execution_enabled=false`.

## Validation still required

Before calculating NAV premium/discount, compare repeated snapshots with
TSETMC's official instrument/fund page and the broker screen; establish the
raw unit and scaling; confirm whether `deven`/`hEven` represent NAV
publication time; verify whether `pRedTran` and `pSubTran` are current
redemption/subscription NAVs; and compare both values with contemporaneous
AYAR last-trade and closing prices. Do not infer a premium/discount when
timestamps are not sufficiently aligned.

This endpoint is unofficial and may change, be delayed, or be unavailable.
It is diagnostic only and is not connected to the signal engine.


## Timestamp provenance and historical limits

Each successful snapshot now carries two separate timestamps:

- `timestamp` / `exchange_timestamp`: the timestamp supplied by TSETMC for the last trade or NAV record.
- `retrieved_at`: the UTC time at which this backend received the provider response.

The response also identifies the endpoint template and the meaning assigned to
its provider timestamp. These fields must not be conflated: retrieval time does
not make an old exchange observation fresh. This adapter currently fetches one
current ETF payload; no historical NAV endpoint or archived NAV series has been
verified. The system must not synthesize historical NAV points by repeating a
current value. A future history store must append actual fetched snapshots and
preserve both timestamps, raw payload identity, and source metadata.
