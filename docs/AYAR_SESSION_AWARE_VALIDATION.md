# AYAR analysis: session-aware validation gate

## Current status

The AYAR technical analyzer is research-only. It accepts a contiguous sequence of 5-minute bars, calculates technical diagnostics, and always returns `WAIT`. It does not fetch market data and does not establish that any input came from the official AYAR instrument.

The current `MAX_GAP=7m30s` rule is intentionally conservative but is not a valid production session model: it rejects normal overnight, holiday, halt, and any officially scheduled break between trading sessions. Do not relax this threshold globally to make multi-day history pass.

## Required session-calendar contract

Before multi-session AYAR candles can be accepted, provide a separately tested calendar adapter backed by an authoritative, versioned exchange schedule. The adapter must expose:

- Exact instrument identity for AYAR (official symbol and stable instrument identifier).
- Exchange timezone and explicit session dates.
- Each date's scheduled continuous-trading intervals, including any breaks and auction phases when relevant.
- Official holidays, exceptional closures, suspensions, and intraday halts.
- Source URL/identifier, retrieval timestamp, schedule version/effective date, and a verifiable provenance record.

No session hours, holidays, or breaks may be hard-coded from memory or inferred from candle gaps. If the calendar is missing, stale, ambiguous, or cannot explain a gap, validation must fail closed.

## Candle validation rules

1. Keep timestamps timezone-aware and normalize comparisons to UTC; preserve the exchange-local timestamp/session date for audit.
2. Require strictly increasing timestamps and exact 5-minute bar alignment according to the exchange's documented bar convention.
3. Validate each bar against the calendar interval it belongs to.
4. A gap is acceptable only when the calendar explicitly says the market was not in continuous trading for that interval. A missing bar inside a scheduled continuous interval is a data-quality failure.
5. Reject bars inside closed periods, unexplained gaps, overlapping sessions, duplicate bars, and bars crossing session boundaries.
6. Verify expected bar count per continuous interval against the official schedule. Account for the exchange's documented treatment of opening/closing auctions; do not silently count auction records as continuous-trading candles.
7. Verify the newest bar is fully closed using exchange time and the bar convention, then apply freshness limits. Future or still-forming bars must be rejected before gap diagnostics.
8. Preserve source completeness and daily official trade-volume/value reconciliation as independent gates; a calendar match alone does not prove a complete feed.

## Indicator corrections required before signal eligibility

- VWAP must be calculated from the current official trading session only, with an explicit reset at each session boundary. The current analyzer's VWAP over the entire supplied 200-bar window must not be labelled session VWAP.
- EMA/RSI/MACD/ATR warm-up history may span prior valid sessions, but only after every intervening closure is explained by the calendar and all in-session bars are complete.
- Never synthesize missing bars or forward-fill OHLCV.
- Keep the confluence score explicitly non-probabilistic and diagnostic.

## Required tests

Add deterministic tests using a fake, explicitly supplied calendar (not live exchange assumptions) for:

- Ordinary overnight closure accepted when fully explained by the calendar.
- Official holiday and exceptional closure accepted only when present in the fixture calendar.
- Scheduled intraday break accepted; an unexplained gap of the same duration rejected.
- Missing 5-minute bar inside a continuous session rejected.
- Duplicate, out-of-order, misaligned, overlapping, and closed-session candles rejected.
- Halt interval accepted only when the authoritative calendar/status feed identifies it.
- Stale or missing calendar provenance rejected.
- Session VWAP resets at the new session and excludes prior-session volume.
- Latest forming/future candle rejected before gap classification.

## Safety state

Until calendar provenance, exact AYAR identity, source completeness, official daily reconciliation, NAV alignment, order-book/liquidity checks, fee/slippage model, and out-of-sample walk-forward validation are implemented and reviewed:

- `decision` remains `WAIT`.
- `signal_eligible` remains `false`.
- `execution_enabled` remains `false`.
- Entry, stop-loss, and take-profit remain null.
- No live trading or production deployment is authorized by this specification.

## AYAR-specific schedule caution (reviewed 2026-12-25)

A Tehran Stock Exchange schedule change reported for 1405/10/08 (2026-12-29) extends continuous trading to 13:00 for specified market groups. The published list names equity markets I/II, professional investment, equity/mixed-fund markets, and derivatives; it does not establish that the AYAR gold fund follows that schedule. Do not apply the general TSE hours or the 13:00 close to AYAR without an authoritative instrument-to-market-segment mapping and a schedule notice explicitly covering that segment.

Research references reviewed:
- https://www.tgju.org/news/4039187/
- https://www.porsoud.ir/news/tehran-trading-hours-13-8-dey-1405

These are secondary reports of the exchange notice, not a machine-readable official calendar. They are evidence that schedules can change, not an acceptable production calendar source. The runtime calendar must remain supplied from a versioned authoritative source; until that exists, AYAR session validation stays blocked.

## Instrument identifier provenance warning (reviewed 2026-12-25)

The code currently expects `IRTKMOFD0001` as AYAR's ISIN. This value must not be treated as authoritatively verified yet. Public secondary references reviewed during this change disagree about the identifier fields: one market-data page lists `IRTKMOFD0001` as the instrument identifier, while another instrument specification displays `IRTKMOFD0006` as the ISIN and `IRTKMOFD0001` as a symbol-group value. These may represent different identifier fields rather than a true contradiction, but the available secondary pages do not settle the mapping.

Until the official TSETMC/IME instrument-reference payload for the exact AYAR instrument is retrieved and its field semantics are verified:

- Do not change the expected ISIN based only on a secondary website.
- Do not claim that `IRTKMOFD0001` has been authoritatively verified.
- Keep the exact-identity gate fail-closed.
- Record the raw field names and values from the authoritative reference response, the endpoint, retrieval time, and response provenance before approving any identifier mapping.
- Keep all market-data, calendar, signal, and execution gates blocked.

References reviewed (secondary only):
- https://alanchand.com/gold-fund/ayar
- https://english.shakhesban.com/markets/fund/عیار/specification

Neither reference substitutes for the official instrument master or a validated TSETMC/IME response.
