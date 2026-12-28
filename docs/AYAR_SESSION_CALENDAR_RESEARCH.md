# AYAR session-calendar research and integration boundary

Date checked: 2026-12-28

## Instrument scope

AYAR is a commodity gold ETF, but the fact that its underlying assets and its exchange venue are commodity-market related does **not** by itself prove that its unit-trading session is identical to the session for every commodity certificate or derivative.

A public notice reproduced by Mofid Securities' official Telegram channel says that, from 29 Ordibehesht 1405 until further notice, commodity-exchange commodity funds (including gold and silver funds) trade 11:45–17:00, with pre-opening 11:45–12:00. This is the strongest time-window lead found so far for AYAR because it explicitly includes commodity funds: https://t.me/s/mofidsecuritiesofficial?before=958

However, the public instrument-specific data page currently reports 09:00–12:30, Saturday–Wednesday, for AYAR: https://alanchand.com/gold-fund/ayar. This conflicts with the later general commodity-fund schedule. A separate report on the April 2025 extension says gold funds trade 11:30–18:00: https://www.tasnimnews.ir/fa/news/1404/01/18/3286862/

These sources establish that schedules changed and that AYAR must not be assigned a static schedule from stale pages. The Mofid notice is a useful current lead, but it is a broker's reproduction of an exchange notice rather than the exchange's own machine-readable instrument calendar. It does not by itself prove holiday exceptions, later amendments, or whether the AYAR order-book session has any instrument-specific variation. No fixed weekly hours are hard-coded.
## Required authoritative input

Before a calendar can be considered production-valid, the adapter must obtain an official exchange notice/calendar or authoritative instrument-specific trading-state feed and retain:
- exact instrument identifier / ISIN and market segment;
- effective-from and effective-to dates, timezone, and retrieval timestamp;
- explicit sessions (pre-open, continuous trading, closing auction, if applicable);
- exceptional sessions and exchange holidays;
- source URL or official notice identifier and version/hash.

A calendar for commodity certificates must not be silently reused for AYAR ETF units unless the official source explicitly scopes it to AYAR or the applicable market segment.

## Runtime behavior

The calendar validator is deliberately fail-closed. Missing calendar data, incomplete provenance, stale snapshots, invalid timezones, overlapping sessions, out-of-session candles, off-grid candles, or gaps inside a declared continuous session must block history validation. No synthetic candles are created.

The TSETMC executed-trade history remains research-only. This work does not enable signals, orders, or deployment.
