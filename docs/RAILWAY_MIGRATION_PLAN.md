# AYAR Smart Trader — Railway migration plan

Status: preparation only. No Railway service has been created or deployed by this change.

## Current verified state

- Railway account access works.
- A Railway project named `Ayyar Smart Trader` exists.
- Its production environment currently has no services.
- Application source remains in GitHub; the Cloudflare Worker entrypoint is not used by the Railway container.
- FastAPI application is in `backend/app` and exposes `GET /health`.
- SQLite research history is opt-in and requires `AYAR_HISTORY_DB_PATH` to point to durable storage.
- Cloudflare D1 adapter and migration remain in the repository for historical reference; they are not part of the Railway runtime.

## Railway runtime files

- Root `Dockerfile`: builds FastAPI from the repository root.
- Root `railway.json`: selects Dockerfile builds, checks `/health`, and restarts on failure.
- Python dependencies are installed from `backend/requirements.txt`.

## Required before enabling persistent history

1. Attach a persistent Railway volume to the API service.
2. Mount it at `/data`.
3. Set `AYAR_HISTORY_DB_PATH=/data/ayar_history.sqlite3`.
4. Deploy and verify `/health`, then verify history write/read with fresh AYAR observations.
5. Confirm backups and restore procedure for the persistent volume.

Without the volume and environment variable, history endpoints must remain unavailable/fail-closed. Do not silently use an ephemeral filesystem for historical records.

## Safety and migration boundaries

- No Cloudflare resource is deleted or modified by this migration.
- No API keys, tokens, passwords, or secret values belong in Git.
- No paid data provider is introduced.
- AYAR data remains research-only until instrument identity, timestamp freshness, trading calendar, candle completeness, NAV units, liquidity, fees/slippage, and walk-forward gates pass.
- `signal_eligible=false` and `execution_enabled=false` remain mandatory until those gates are independently approved.
- Automated order execution remains disabled.
- Railway service creation, volume provisioning, and deployment are separate operational steps and require cost review before execution.

## Rollback

The source of truth remains the GitHub repository. Previous Cloudflare Worker source/configuration is retained in the repository. A rollback can reconnect the prior deployment without deleting the Railway project; do not remove either environment until data and service ownership are verified.
