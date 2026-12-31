# AYAR D1 migration preparation

## Scope

`backend/migrations/0001_ayar_observations.sql` creates the append-only
research table intended for a dedicated Cloudflare D1 database. It mirrors
the current SQLite adapter's observation fields and integrity constraints.
It is deliberately only a migration artifact: it does not create a Cloudflare
database, configure a Worker binding, or switch the API to D1.

## Required deployment steps (not performed)

1. Create or identify a dedicated **staging** D1 database first.
2. Add a unique binding name and database ID to the actual Worker configuration
   after confirming its location and deployment environment. Do not copy a
   production database ID into local or staging configuration.
3. Apply this migration to staging using the documented Wrangler D1 migration
   workflow; local migration state does not update a remote database.
4. Verify the table, indexes, uniqueness constraint, and append-only triggers
   with staging-only read/write probes.
5. Run the D1 adapter unit tests and a real staging Worker smoke test using
   the `AYAR_HISTORY_DB` binding. The adapter uses the documented Python API
   (`prepare`, `bind`, `batch`, `run`); mocked tests do not replace a real D1
   integration test.
6. Only after staging validation, separately approve production database,
   binding, backup/retention, and deployment changes.

## Invariants

- The only admitted instrument is AYAR code `34144395039913458`.
- Observation types are restricted to `QUOTE` and `NAV`.
- Quote status is `LIVE`; NAV status remains
  `FRESH_UNITS_UNVERIFIED` until units are authoritatively verified.
- Payload JSON must be valid. The application remains responsible for
  validating symbol, timestamps, freshness, finite positive values, source
  provenance, and the content hash before insertion.
- Content hash is unique for idempotent append attempts.
- UPDATE and DELETE are rejected by database triggers.
- This table is research-only. It does not authorize signals or execution.

## Not yet verified

No D1 database or binding has been selected or provisioned. The adapter code
is present but has not been exercised against a real D1 database. The
migration has not been applied locally or remotely. No database operation
or deployment has been performed.
