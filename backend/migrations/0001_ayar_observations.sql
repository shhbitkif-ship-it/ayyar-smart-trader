-- AYAR research snapshot history, migration 0001.
-- Apply only to a dedicated D1 database after verifying the target binding.
-- No signal or execution state is persisted by this schema.

CREATE TABLE IF NOT EXISTS ayar_observations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    observation_type TEXT NOT NULL
        CHECK (observation_type IN ('QUOTE', 'NAV')),
    instrument_code TEXT NOT NULL
        CHECK (instrument_code = '34144395039913458'),
    exchange_timestamp TEXT NOT NULL,
    retrieved_at TEXT NOT NULL,
    source TEXT NOT NULL,
    status TEXT NOT NULL
        CHECK (
            (observation_type = 'QUOTE' AND status = 'LIVE')
            OR
            (observation_type = 'NAV' AND status = 'FRESH_UNITS_UNVERIFIED')
        ),
    payload_json TEXT NOT NULL
        CHECK (json_valid(payload_json)),
    content_hash TEXT NOT NULL UNIQUE
);

CREATE INDEX IF NOT EXISTS idx_ayar_observations_type_time
    ON ayar_observations(observation_type, exchange_timestamp DESC, id DESC);

CREATE TRIGGER IF NOT EXISTS ayar_observations_no_update
BEFORE UPDATE ON ayar_observations
BEGIN
    SELECT RAISE(ABORT, 'AYAR observations are append-only');
END;

CREATE TRIGGER IF NOT EXISTS ayar_observations_no_delete
BEFORE DELETE ON ayar_observations
BEGIN
    SELECT RAISE(ABORT, 'AYAR observations are append-only');
END;
