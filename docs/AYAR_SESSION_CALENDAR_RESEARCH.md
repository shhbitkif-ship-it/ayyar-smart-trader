# AYAR session-calendar research and integration boundary

Date checked: 2026-12-28

## Instrument scope

AYAR is a commodity gold ETF, but the fact that its underlying assets and its exchange venue are commodity-market related does **not** by itself prove that its unit-trading session is identical to the session for every commodity certificate or derivative.

The current public research results are inconsistent:
- A recent instrument-specific market-data page describes AYAR as a commodity ETF and reports its session as Saturday–Wednesday, 09:00–12:30, with ISIN IRTKMOFD0001: https://alanchand.com/gold-fund/ayar
- General commodity-market reporting describes market-financial instruments' closing time as 18:00 and reports Thursday trading for certain commodity certificates and derivatives from 11:45 to 15:00: https://www.tasnimnews.ir/fa/news/1405/07/03/3705566/
- The report about the 18:00 close refers to commodity funds, certificates and other market-financial instruments as a group, but does not establish AYAR's exact session or its per-instrument calendar: https://www.tasnimnews.ir/fa/news/1405/05/19/3667489/

These secondary sources are useful leads, not an authoritative machine-readable session calendar for AYAR. No fixed weekly hours, Thursday inclusion, holiday rule, or intraday interval is hard-coded from them.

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
