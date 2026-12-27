# AYAR append-only snapshot history

## API

- `POST /v1/research/ayar-snapshot-history`: fetches the current TSETMC AYAR
  quote and NAV concurrently, then appends eligible observations.
- `GET /v1/research/ayar-snapshot-history?observation_type=QUOTE&limit=100`
  reads stored quote observations.
- Set `observation_type=NAV` to read NAV observations.

## Persistence configuration

Set `AYAR_HISTORY_DB_PATH` to a path on a persistent mounted volume, for
example `/var/data/ayar-history.sqlite3` on a service with a persistent disk.
If the variable is missing, capture/read endpoints return
`HISTORY_STORE_UNAVAILABLE` with a configuration reason; the application
does not silently write to an ephemeral directory.

This first adapter uses Python SQLite and is intended only for a runtime that
supports the standard `sqlite3` module and a mounted persistent filesystem.
The repository backend is configured for Cloudflare Workers Python; therefore
this SQLite adapter is not the production persistence path for that runtime.
SQLite is imported lazily so an unavailable SQLite extension cannot prevent
the API from starting. If SQLite is unavailable or its storage cannot be
opened, the history endpoints fail closed with a `SQLITE_RUNTIME_UNSUPPORTED`
or `SQLITE_STORAGE_UNAVAILABLE` reason. SQLite schema, read, and write
failures are also translated into explicit unavailable responses rather than
being reported as successful history operations. This is not a Cloudflare D1
adapter. A managed D1 binding and adapter must be implemented and configured
before snapshot history can be enabled on Workers.

## Integrity rules

- Only quote rows with status `LIVE` and NAV rows with
  `FRESH_UNITS_UNVERIFIED` are eligible for storage.
- Both provider exchange timestamp and backend retrieval timestamp must be
  timezone-aware and are stored separately.
- Only the exact AYAR instrument code `34144395039913458` and symbol
  `AYAR` are admitted; other instrument payloads are rejected.
- Quote/NAV source timestamps are checked against retrieval time again at
  persistence: quote age is capped at 180 seconds, NAV at 900 seconds, and
  future skew at 30 seconds.
- Quote price and both raw NAV values must be finite positive numbers.
- Exact duplicate observations are ignored by a SHA-256 content hash.
- Database triggers reject UPDATE and DELETE; the table is append-only.
- Quote and NAV are stored independently. One may be stored even if the other
  is stale or unavailable.
- The adapter stores normalized provenance-bearing fields only. It does not
  claim that TSETMC is an official/authoritative feed, verify NAV units, align
  quote and NAV for premium calculations, or create synthetic historical data.
- Stored history is research-only. `signal_eligible=false` and
  `execution_enabled=false` remain in every response.

Before deployment, configure and verify the persistent volume, exercise
restart/recovery, confirm the runtime supports SQLite, and validate backup and
retention procedures. Do not treat this local store as production durability
until those checks are complete.
