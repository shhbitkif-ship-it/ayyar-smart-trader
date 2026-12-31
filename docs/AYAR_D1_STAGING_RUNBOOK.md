# AYAR D1 staging runbook (no production changes)

**Prepared:** 2026-12-27  
**Branch:** `feat/ayar-signal-engine-spec`  
**Status:** Preparation only. No Cloudflare resource was created, modified, migrated, or deployed.

This runbook turns the existing D1 adapter and SQL migration into a controlled staging procedure. It intentionally uses placeholders for resource IDs. Never invent or reuse a production database ID in staging.

## Preconditions

- Cloudflare account access with permission to create and inspect D1 and deploy Workers.
- A confirmed staging environment and a dedicated staging D1 database.
- A local checkout of this repository at the reviewed branch/commit.
- Wrangler authenticated to the intended account. Verify account identity before every write operation.
- No secrets or account tokens committed to Git.

## 1. Verify the checkout and configuration

```bash
git status --short
git rev-parse HEAD
cd backend
npx wrangler --version
```

Review `wrangler.jsonc` and confirm the Worker name, entrypoint, compatibility date and flags. The currently inspected file has no D1 binding. Do not deploy the Worker with the D1 adapter enabled until the binding is configured.

## 2. Create or identify a staging-only D1 database

Use the Cloudflare dashboard or Wrangler interactively, after confirming the selected account and staging environment.

Example command (creates a resource; do not run without explicit approval):

```bash
npx wrangler d1 create ayyar-smart-trader-staging
```

Record the returned database name, UUID and jurisdiction in a restricted environment inventory. The database UUID is an identifier, not a secret, but should still be handled carefully.

## 3. Add the staging binding

After the database has been confirmed, add a staging-specific binding to the relevant Wrangler environment configuration. Example only:

```jsonc
{
  "d1_databases": [
    {
      "binding": "AYAR_HISTORY_DB",
      "database_name": "ayyar-smart-trader-staging",
      "database_id": "<STAGING_D1_DATABASE_UUID>",
      "migrations_dir": "migrations"
    }
  ]
}
```

Do not paste a production ID into this example. Keep staging and production configs separate. The binding name must match `BINDING_NAME = "AYAR_HISTORY_DB"` in `backend/app/ayar_d1_history_store.py`.

## 4. Apply and verify the migration

From the backend directory, first inspect pending migrations:

```bash
npx wrangler d1 migrations list ayyar-smart-trader-staging --remote
```

Apply the repository migration to staging only:

```bash
npx wrangler d1 migrations apply ayyar-smart-trader-staging --remote
```

Then inspect schema using D1 Studio or a read-only query. Confirm:
- `ayar_observations` exists.
- The index `idx_ayar_observations_type_time` exists.
- Both append-only triggers exist.
- The table has the unique `content_hash` constraint.
- No production database was selected.

The SQL migration is `backend/migrations/0001_ayar_observations.sql`.

## 5. Run local tests before any staging deploy

```bash
cd backend
python -m pytest -q tests/test_ayar_d1_history_store.py tests/test_ayar_history_store.py tests/test_ayar_history_adapter.py
```

Then run the complete backend test suite:

```bash
python -m pytest -q
```

A passing mocked unit test does not prove the real Cloudflare D1 runtime API works. Keep that distinction in the test report.

## 6. Staging Worker smoke test

Only after explicit approval to deploy staging:
- Deploy to the staging Worker/environment, not production.
- Confirm health endpoint responds.
- Call `GET /v1/research/ayar-snapshot-history` and verify an empty or valid history response.
- Call `POST /v1/research/ayar-snapshot-history` only if the user explicitly approves a write test; it fetches external market data and appends observations.
- Verify the inserted rows and payload timestamps in D1.
- Repeat the same capture request and confirm duplicate content hashes are ignored.
- Confirm all responses continue to report `signal_eligible=false` and `execution_enabled=false`.
- Test missing-binding behavior in a separate test environment; it must fail closed with `HISTORY_STORE_UNAVAILABLE`.

## 7. Backup and export checklist

Before production migration, export and retain:
- D1 schema and migration history.
- D1 data if retention requirements and user authorization permit it.
- Row counts and SHA-256 checksums for exported files.
- Worker source and active version metadata.
- Binding names and resource IDs.
- Cron schedules, routes, custom domains, KV and Durable Object dependencies.
- Variable names and secret attachment status (never secret values).

Store exports in an access-controlled backup location. Record every item as exported, unavailable, or not checked. A source-code backup is not a substitute for a database export.

## 8. Rollback

- Do not drop the D1 database as a rollback shortcut.
- Disable routing to the staging Worker if smoke tests fail.
- Keep the previous Worker deployment and original resources intact.
- Preserve failed test output and the exact commit SHA.
- Do not attempt destructive reverse migrations against append-only research history.

## 9. Release gate

Production D1 setup remains blocked until all of the following are separately approved and verified:
- Actual production account and database identity.
- Binding and environment mapping.
- Migration and backup/restore test.
- Worker runtime smoke test.
- Data retention and access policy.
- Rollback plan.

Even after D1 works, it is only an append-only research store. It does not make AYAR data signal-eligible and does not enable order execution. The safe default remains WAIT / NO_TRADE.
