# AYAR Smart Trader — Cloudflare Migration & Backup Manifest

**Snapshot prepared:** 2026-12-27  
**Repository:** `shhbitkif-ship-it/ayyar-smart-trader`  
**Branch inspected:** `feat/ayar-signal-engine-spec`  
**Inspected commit (before this document):** `7bd3092ba391f7e38039527fb1220fa14acc2d70`  
**Purpose:** make a future move to another Cloudflare account or hosting provider repeatable without exposing credentials.

> **Important status:** This is a code-and-documentation manifest, not a verified export of the live Cloudflare account. The Cloudflare connector previously returned `Requests scopes are not allowed for connector` for API-scope requests. A successful identity check, if available, does not prove permission to enumerate or export Workers, D1, KV, Durable Objects, routes, secrets, or deployments. Do not treat any unverified item below as a live-resource inventory.

## 1. Repository artifacts inspected

The following files were read from the development branch:

| Path | Purpose | Observed state |
|---|---|---|
| `backend/wrangler.jsonc` | Worker deployment configuration | Worker name `ayyar-smart-trader-api`, entrypoint `worker.py`, Python Workers flag; no D1/KV/DO bindings declared in this file |
| `backend/worker.py` | Python Workers entrypoint | ASGI entrypoint wrapping FastAPI app |
| `backend/migrations/0001_ayar_observations.sql` | D1 schema migration | Creates append-only `ayar_observations` table, indexes and no-update/no-delete triggers |
| `backend/app/ayar_d1_history_store.py` | D1 persistence adapter | Expects binding `AYAR_HISTORY_DB`; does not create schema automatically |
| `README.md` | Product/API operational notes | Describes deployed Worker URL, KV signal archive, Durable Object paper ledger, five-minute Cron monitor and optional Telegram secrets; those live bindings/settings were not verified from Cloudflare |

## 2. Known application identifiers

- Worker/service name in Wrangler config: `ayyar-smart-trader-api`
- Documented public Worker URL: `https://ayyar-smart-trader-api.ayyar-smart-trader.workers.dev`
- Python entrypoint: `backend/worker.py`
- ASGI application: `app.main:app`
- AYAR TSETMC instrument code used by the research store: `34144395039913458`
- D1 binding expected by adapter: `AYAR_HISTORY_DB`
- D1 table: `ayar_observations`

The public URL and names above are repository/documentation facts, not proof that the current deployment still exists or is healthy.

## 3. Cloudflare resource inventory — evidence status

| Resource | What repository documentation says | Live account verification |
|---|---|---|
| Workers script | `ayyar-smart-trader-api` | **Not verified** |
| Worker entrypoint | Python Workers / ASGI | Code verified; live deployed version **not verified** |
| Worker URL | `ayyar-smart-trader-api.ayyar-smart-trader.workers.dev` | Documented; DNS/deployment **not verified** |
| D1 | Planned history store; binding `AYAR_HISTORY_DB` | Database ID, name, region, tables and data **not verified** |
| KV | Signal history and monitor status described in README | Namespace IDs, binding names and contents **not verified** |
| Durable Objects | Paper accounts/ledger and scheduled monitor coordination described in README | Class names, namespace IDs, migrations and stored data **not verified** |
| Cron Triggers | README describes a five-minute monitor | Actual cron expressions and deployment attachment **not verified** |
| Routes / custom domains | No verified inventory in inspected config | **Not verified** |
| Environment variables / secrets | README mentions optional Telegram secrets and authenticated paper-account token use | Names/attachment/status should be exported; secret values must never be copied into this document |
| Deployments / versions | No live deployment history retrieved | **Not verified** |
| Queues / R2 / other services | No evidence in inspected files | **Unknown; do not assume absent** |

### Documented secret names (values intentionally excluded)

- `BOT_TOKEN` — optional Telegram bot token
- `SIGNAL_ALERT_CHAT_ID` — optional Telegram destination identifier
- `TELEGRAM_WEBHOOK_SECRET` — optional Telegram webhook verification secret

The README also describes Bearer authentication for paper-account endpoints, but the exact secret/binding name must be confirmed from the live Worker settings and code before migration. Never paste secret values into GitHub issues, this manifest, or chat.

## 4. D1 schema and migration

Migration file: `backend/migrations/0001_ayar_observations.sql`

It defines:
- `ayar_observations` with observation type restricted to `QUOTE` or `NAV`
- fixed AYAR instrument code `34144395039913458`
- exchange and retrieval timestamps, source, status, JSON payload and unique content hash
- index on observation type and descending exchange timestamp
- triggers rejecting UPDATE and DELETE, preserving append-only history

Adapter contract:
- Binding name: `AYAR_HISTORY_DB`
- Adapter: `backend/app/ayar_d1_history_store.py`
- The adapter intentionally fails closed if the binding is missing.
- The adapter expects the migration to have been applied separately; it does not auto-create tables.
- D1 persistence responses explicitly keep `signal_eligible=false` and `execution_enabled=false`.

**Current conclusion:** the D1 adapter and SQL migration exist in source control, but the inspected Wrangler config does not yet declare a `d1_databases` binding. No live D1 database ID or applied-migration evidence was obtained. Do not create or bind a database during a backup-only operation.

## 5. Safe export checklist for a future authorized Cloudflare snapshot

Perform read-only inventory first. Record timestamp, account ID, account name, resource IDs, names, locations, bindings and export status. Do not alter or deploy resources during inventory.

1. **Account**
   - Record account ID and account display name.
   - Record which identity performed the export and the permission/scope limitations.
2. **Workers**
   - Export script source for every relevant environment/version where available.
   - Record active deployment/version IDs, compatibility date/flags, placement, usage model and observability settings.
   - Export bindings, including binding type, binding name and referenced resource ID.
   - Record routes, custom domains, workers.dev setting, build/deploy configuration and schedules.
3. **D1**
   - Record database name, UUID, location and binding name.
   - Export schema and migration history.
   - If data backup is authorized and required, export rows separately and record row counts and checksums. Keep personal or account data protected.
4. **KV**
   - Record namespace names/IDs and Worker binding names.
   - Export keys and values only when explicitly required and permitted; preserve TTL/metadata where possible.
5. **Durable Objects**
   - Record class names, namespace IDs, script association and migration tags.
   - Identify whether state can be exported using application-level export routines. Do not assume SQLite-backed state is included in Worker source exports.
6. **Triggers and routing**
   - Export Cron schedules, routes, custom domains, DNS dependencies and any queue consumers/producers.
7. **Secrets and variables**
   - Export variable **names** and whether each is plain text or secret; do not export secret values into the manifest.
   - Re-enter secrets securely in the destination account and rotate them if exposure is suspected.
8. **Other dependencies**
   - Check Queues, R2, Analytics Engine, AI bindings, service bindings, Access policies, email routing and external API dependencies. Mark each present, absent or not checked.
9. **Integrity**
   - Store timestamped exports in a restricted backup location.
   - Calculate SHA-256 checksums for every exported file.
   - Record failed exports and missing permissions explicitly; never label a partial export as complete.

## 6. Restore / migration sequence

1. Create or select the destination Cloudflare account and confirm required plan/features.
2. Recreate D1, KV, Durable Objects, Queues, R2 and other required resources from the verified inventory.
3. Apply D1 migrations in order; verify schema and row counts before routing traffic.
4. Configure Worker bindings using the destination resource IDs. In particular, only add `AYAR_HISTORY_DB` after the destination D1 database and migration have been verified.
5. Re-enter secrets through the Cloudflare dashboard or a secure secret manager. Never put values in Wrangler config committed to Git.
6. Deploy the Worker from the pinned Git commit and verify the deployed version.
7. Recreate Cron schedules, routes, custom domains and DNS only after testing the Worker on a staging URL.
8. Run read-only health checks and application smoke tests. Confirm stale or invalid market data still fails closed.
9. Verify paper-account state and historical archives before switching production traffic.
10. Keep the old deployment available for rollback until the new deployment has passed the agreed observation period.

## 7. Validation gates before enabling any AYAR signal

- Source identity and instrument code must match AYAR.
- Exchange timestamps and retrieval timestamps must be valid and fresh.
- Historical records must not be silently interpolated or treated as live.
- D1 persistence is research history only; it is not evidence that live signal inputs are trustworthy.
- Until all live source and quality gates are independently proven, keep `signal_eligible=false`, `execution_enabled=false`, and show WAIT/NO_TRADE.
- No automated live order execution is part of this migration.

## 8. What remains outstanding

- [ ] Resolve Cloudflare connector read-scope authorization, or use a user-authorized Cloudflare Dashboard export.
- [ ] Capture actual account ID and resource inventory.
- [ ] Export deployed Worker source/version/settings/bindings.
- [ ] Verify KV namespaces, Durable Object namespaces/migrations and Cron schedules.
- [ ] Verify D1 existence and whether migration 0001 has been applied.
- [ ] Export routes, custom domains and DNS dependencies.
- [ ] Record variable names and secret attachment status without secret values.
- [ ] Export required data/state and produce SHA-256 checksums.
- [ ] Store the completed snapshot in a restricted backup location and test restore instructions.

## 9. Snapshot completeness statement

**Status: PARTIAL — repository configuration and selected source files inspected; live Cloudflare resource snapshot not obtained.**

This document is intentionally explicit about unknowns. It must not be used as proof that the current Cloudflare deployment, databases, namespaces, routes, schedules or stored data have been backed up. No Cloudflare resources were created, modified, deployed or deleted as part of preparing this manifest.
