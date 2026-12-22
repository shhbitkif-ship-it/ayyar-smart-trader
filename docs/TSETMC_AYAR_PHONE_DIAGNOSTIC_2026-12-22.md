# TSETMC AYAR phone-side CDN diagnostic — 2026-12-22

## Scope and evidence

This note records manually observed, read-only responses opened by the user on an Android phone on 2026-12-22. These are device/network observations, not measurements from the GitHub runner or Cloudflare Worker. The responses were inspected manually; no raw response archive, response headers, request timings, or server timestamps were captured.

Instrument:
- Symbol: AYAR (عیار)
- `insCode`: `34144395039913458`
- Instrument name returned by instrument metadata: صندوق طلاي عيار مفيد

## Observed endpoints

| Endpoint | Observation | Interpretation |
|---|---|---|
| `/api/Instrument/GetInstrumentSearch/عیار` | Returned the AYAR search result and exact `insCode`. | Instrument discovery succeeded on the phone. |
| `/api/Instrument/GetInstrumentInfo/34144395039913458` | Returned metadata for AYAR, including `insCode`, `lVal18AFC`, `cIsin`, `instrumentID`, unit count and static thresholds. | Instrument metadata route succeeded. Keep `cIsin`, `instrumentID`, and numeric `insCode` as distinct identifiers. |
| `/api/ClosingPrice/GetClosingPriceDaily/34144395039913458/20261221` | Returned a daily record with matching `insCode`, `dEven=20261221`, `pClosing=653050`, `pDrCotVal=652807`, `zTotTran=91013`, `qTotTran5J=61112753`, and `qTotCap=39909683189788`. | Historical daily data for 2026-12-21 succeeded. This is not a live quote. |
| `/api/ClosingPrice/GetClosingPriceInfo/34144395039913458` | Returned `instrument=null`, `insCode="0"`, `zTotTran=0`, `qTotTran5J=0`, zero day range/first price, and `finalLastDate=20261221`; displayed close values matched the previous close. | Response is incomplete/default-shaped and must be rejected as a valid current AYAR quote. |
| `/api/BestLimits/34144395039913458` | Returned five bid/ask levels. Best bid 651900 (quantity 10); best ask 655000 (quantity 35). Rows had `insCode=null`; no source timestamp was present in the pasted payload. | Order-book-shaped data was returned, but identity binding and freshness cannot be independently validated from this payload. Do not treat it as a timestamped live book or signal input. |
| `/api/Trade/GetTrade/34144395039913458` | Returned `{"trade":[]}`. | No trade rows were returned by this request. This does not prove that no market trades occurred; empty response and endpoint/session behavior remain distinguishable only with more evidence. |
| `/api/Trade/GetTradeHistory/34144395039913458/20261221/false` | Returned a `tradeHistory` structure. User visually confirmed fields `hEven`, `pTran`, `qTitTran`, `nTran`, and `canceled`; a checked row showed `canceled=0`. | Historical trade-history response and expected field names were observed. Full row count, ordering, completeness, and all cancellation values were not captured. |
| `/api/Trade/GetTradeHistory/34144395039913458/20261222/false` | Returned a `tradeHistory` structure, but no `hEven` field/record was visible in the inspected response. | Treat as empty/no visible trade rows for this request, not proof of no trading. |

## Conclusions

1. The phone could reach several read-only CDN routes for AYAR: search, metadata, daily history, best limits, and trade history.
2. Successful HTTP/JSON responses do not establish that the quote is live, complete, or suitable for trading.
3. The current-quote route failed identity/data-integrity checks and must be classified `UNAVAILABLE` (or an equivalent fail-closed state), not `LIVE`.
4. The order book lacks an observable source timestamp and returned null instrument codes; it must remain diagnostic-only until freshness and instrument binding are validated.
5. The empty `trade` response and apparently empty current-day history must not be interpreted as definitive market inactivity.
6. These phone observations do not contradict the earlier GitHub-hosted runner timeouts: they test different network egress paths.

## Required application behavior

- Keep AYAR live quote status unavailable until a response includes a verified AYAR identity, valid positive prices, a trustworthy source/exchange timestamp, and coherent market/volume fields.
- Never refresh the source timestamp using local fetch time.
- Treat missing rows, malformed/default responses, null identity fields, stale timestamps, and HTTP/network failures as distinct diagnostic outcomes.
- Do not use the un-timestamped order book or historical daily close to satisfy the live-quote or signal gates.
- Preserve `WAIT / NO_TRADE`; keep `signal_eligible=false` and `execution_enabled=false`.
- Do not deploy or enable order execution as part of this diagnostic.

## Limitations

This is a user-observed manual diagnostic record, not a reproducible automated test fixture. It contains no secrets or personal identifiers. Follow-up work should add bounded, read-only schema validation and explicit freshness/identity classifications without assuming that GitHub-hosted network access matches the user's phone network.
