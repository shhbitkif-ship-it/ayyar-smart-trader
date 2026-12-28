# AYAR session-calendar research and integration boundary

Date checked: 2026-12-28

## Instrument scope

AYAR is a commodity gold ETF. Its unit-trading session must not be inferred from the schedule for commodity certificates or commodity derivatives. Those are distinct instruments even when they trade on the same exchange venue.

## Schedule evidence and conflicts

The previously recorded Mofid Securities notice (reproduced on its official Telegram channel) described commodity funds, including gold and silver funds, as trading 11:45–17:00 from 29 Ordibehesht 1405 until further notice. That is a broker-reproduced exchange notice, not a machine-readable instrument calendar.

A later report dated 16 Mehr 1405 says that, under a notice from the management of derivatives and new financial instruments at Iran Mercantile Exchange, the end of trading for commodity funds (including gold funds) moved from 17:00 to 18:00 effective 25 Mordad 1405. This is a material later change and supersedes the earlier 17:00 end-time lead, subject to confirmation from the primary exchange notice:
https://armaneghtesadi.com/977528/1405/07/16/

The same report says that from 9 Mehr 1405, Thursday sessions from 11:45 to 15:00 apply to commodity deposit certificates and commodity derivatives (with a stated exception for saffron deposit certificates). It does not say that gold ETF units such as AYAR trade on Thursdays. Do not extend the Thursday rule to AYAR.

Other public pages still show older or conflicting schedules. For example, an instrument-specific third-party page gives AYAR a 09:00–12:30 schedule, while a Tasnim report from 24 Esfand 1404 describes a temporary reopening window of 11:30–13:30. These are not sufficient to establish the current regular schedule:
- https://alanchand.com/gold-fund/ayar
- https://www.tasnimnews.ir/fa/news/1404/12/24/3540944/

A separate secondary page gives a 12:00–18:00 schedule for gold funds, but it is not the primary exchange source:
https://cfinance.ir/tool/bourse-hours/

## Newly observed broker notice (28 December 2026)

A post on the Agah Yaar Telegram channel says that trading hours for some market instruments will change from 8 Dey 1405. The post points users to the instrument status/session display in the broker platform, but the retrieved public post does not provide an AYAR-specific session definition or the underlying exchange notice. Therefore this is a freshness warning, not an authoritative AYAR calendar. Do not change AYAR hours based on it; obtain the full exchange notice and verify its instrument/market-segment scope and effective date first:
https://t.me/s/agah_yar

## 8 Dey 1405 market-hours update (checked 28 December 2026)

Agah Group's public channel announced that, from 8 Dey 1405, equities, rights and equity/mixed funds move to 09:00–13:00 (pre-open 08:45–09:00), and the closing auction for eligible listed equities runs 13:15–13:30. It separately states that commodity deposit certificates will also trade Thursdays 12:00–15:00 (pre-open 11:45–12:00). The announcement does not explicitly state a change to commodity gold ETF unit sessions such as AYAR, and the Thursday extension is expressly described for commodity deposit certificates, not AYAR ETF units. Therefore retain the existing research lead of 12:00–18:00 on Saturday–Wednesday for gold funds only as secondary evidence; do not add Thursday to AYAR. Require an official exchange notice explicitly covering the AYAR ETF or its exact market segment before runtime activation.

Sources checked:
- Agah Group announcement: https://t.me/s/agahcom?before=8681
- Secondary report on commodity gold-fund hours: https://armaneghtesadi.com/977528/1405/07/16/

## Current conclusion

- The later 18:00 end-time report is the strongest current public lead found for commodity gold funds.
- The current regular session start, pre-opening interval, exact effective notice, AYAR-specific Thursday status, and holiday/exception calendar are not yet verified from the primary exchange source.
- No fixed weekly hours or Thursday session are hard-coded.
- The evaluator must continue returning UNKNOWN unless it receives a fresh, provenance-complete, instrument-scoped schedule and a fresh live TSETMC quote.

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


## Executed-trade probe result (28 December 2026)

The scheduled diagnostic workflow completed successfully as a workflow, but the data probe itself returned `SOURCE_UNAVAILABLE` at `INSTRUMENT_SEARCH`: the GitHub Actions runner timed out while connecting to the TSETMC endpoint. No instrument match, daily rows, or executed-trade rows were obtained in this run. A successful workflow exit therefore means the diagnostic program handled the upstream failure safely; it does not mean market data was retrieved or validated.

Consequences:
- Do not infer current AYAR price, trading activity, candle completeness, or session hours from this probe.
- Keep `signal_eligible=false`, `execution_enabled=false`, and the decision at `WAIT`.
- Retry only as a diagnostic after network/source reachability is addressed; preserve the distinction between transport availability, instrument identity, and data-quality validation.
