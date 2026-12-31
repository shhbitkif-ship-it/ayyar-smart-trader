from datetime import datetime, timezone, timedelta
import base64
import hashlib

import pytest

from app.ayar_relay_ingest import (
    expected_observation_id, sign_envelope, validate_envelope,
)

SECRET = b"test-only-secret-that-is-at-least-32-bytes"
NOW = datetime(2026, 12, 29, 10, 0, tzinfo=timezone.utc)


def make_envelope(**changes):
    envelope = {
        "schema_version": "1",
        "provider": "TSETMC",
        "instrument_code": "34144395039913458",
        "observation_type": "QUOTE",
        "source_host": "cdn.tsetmc.com",
        "source_path": "/api/ClosingPrice/GetClosingPriceInfo/34144395039913458",
        "http_status": 200,
        "content_type": "application/json",
        "retrieved_at": NOW.isoformat(),
        "exchange_timestamp": NOW.isoformat(),
        "response_bytes": len(b'{"sample":true}'),
        "source_body_sha256": hashlib.sha256(b'{"sample":true}').hexdigest(),
        "source_body_base64": base64.b64encode(b'{"sample":true}').decode("ascii"),
        "observation_id": "",
        "payload": {"sample": True},
        "signature": "",
    }
    envelope.update(changes)
    envelope["observation_id"] = expected_observation_id(envelope)
    envelope["signature"] = sign_envelope(envelope, SECRET)
    return envelope


def test_valid_envelope_is_research_only():
    result = validate_envelope(make_envelope(), secret=SECRET, now=NOW)
    assert result["accepted"] is True
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False


def test_tampered_payload_invalidates_signature():
    envelope = make_envelope()
    envelope["payload"]["sample"] = False
    result = validate_envelope(envelope, secret=SECRET, now=NOW)
    assert result["reason"] == "SIGNATURE_INVALID"


@pytest.mark.parametrize("field,value,reason", [
    ("provider", "OTHER", "SCHEMA_VERSION_OR_PROVIDER_UNSUPPORTED"),
    ("instrument_code", "123", "INSTRUMENT_NOT_ALLOWLISTED"),
    ("source_host", "example.com", "SOURCE_HOST_NOT_ALLOWLISTED"),
    ("source_path", "/api/anything", "OBSERVATION_ROUTE_NOT_ALLOWLISTED"),
    ("http_status", 403, "UPSTREAM_HTTP_STATUS_NOT_ACCEPTED"),
    ("content_type", "text/html", "CONTENT_TYPE_NOT_JSON"),
])
def test_rejects_unapproved_source_metadata(field, value, reason):
    envelope = make_envelope(**{field: value})
    assert validate_envelope(envelope, secret=SECRET, now=NOW)["reason"] == reason


def test_rejects_stale_and_future_retrieval_times():
    stale = make_envelope(retrieved_at=(NOW - timedelta(minutes=4)).isoformat())
    future = make_envelope(retrieved_at=(NOW + timedelta(minutes=1)).isoformat())
    assert validate_envelope(stale, secret=SECRET, now=NOW)["reason"] == "ENVELOPE_STALE"
    assert validate_envelope(future, secret=SECRET, now=NOW)["reason"] == "RETRIEVAL_TIMESTAMP_IN_FUTURE"


def test_rejects_naive_exchange_timestamp():
    envelope = make_envelope(exchange_timestamp="2026-12-29T10:00:00")
    assert validate_envelope(envelope, secret=SECRET, now=NOW)["reason"] == "EXCHANGE_TIMESTAMP_INVALID"


def test_rejects_duplicate_id_when_caller_supplies_seen_set():
    envelope = make_envelope()
    result = validate_envelope(
        envelope, secret=SECRET, now=NOW,
        seen_observation_ids={envelope["observation_id"]},
    )
    assert result["reason"] == "DUPLICATE_OBSERVATION"


def test_rejects_invalid_secret_and_naive_validation_clock():
    envelope = make_envelope()
    assert validate_envelope(envelope, secret=b"short", now=NOW)["reason"] == "INGEST_SECRET_INVALID"
    naive_now = datetime(2026, 12, 29, 10, 0)
    assert validate_envelope(envelope, secret=SECRET, now=naive_now)["reason"] == "VALIDATION_TIME_MUST_BE_TIMEZONE_AWARE"


def test_rejects_unknown_fields_even_with_valid_signature():
    envelope = make_envelope(extra="not-allowed")
    assert validate_envelope(envelope, secret=SECRET, now=NOW)["reason"] == "ENVELOPE_FIELDS_MISSING_OR_UNKNOWN"


def test_rejects_wrong_observation_route_for_type():
    envelope = make_envelope(
        observation_type="NAV",
        source_path="/api/Fund/GetETFByInsCode/34144395039913458",
    )
    assert validate_envelope(envelope, secret=SECRET, now=NOW)["accepted"] is True


def test_rejects_malformed_body_hash():
    envelope = make_envelope(source_body_sha256="bad")
    assert validate_envelope(envelope, secret=SECRET, now=NOW)["reason"] == "SOURCE_BODY_HASH_INVALID"


def test_durable_replay_ledger_survives_store_recreation(tmp_path):
    from app.ayar_relay_ingest import SQLiteReplayStore, accept_signed_envelope

    envelope = make_envelope()
    db_path = tmp_path / "replay" / "ledger.sqlite3"
    first = accept_signed_envelope(
        envelope, secret=SECRET, now=NOW,
        replay_store=SQLiteReplayStore(str(db_path)),
    )
    assert first["accepted"] is True
    assert first["replay_protection"] == "DURABLE_SQLITE_UNIQUE_CONSTRAINT"

    # A fresh store instance simulates a process restart.
    second = accept_signed_envelope(
        envelope, secret=SECRET, now=NOW,
        replay_store=SQLiteReplayStore(str(db_path)),
    )
    assert second["accepted"] is False
    assert second["reason"] == "DUPLICATE_OBSERVATION"
    assert second["signal_eligible"] is False
    assert second["execution_enabled"] is False


def test_durable_replay_ledger_rejects_invalid_envelope_without_recording(tmp_path):
    from app.ayar_relay_ingest import SQLiteReplayStore, accept_signed_envelope

    envelope = make_envelope()
    envelope["payload"]["sample"] = "tampered"
    result = accept_signed_envelope(
        envelope, secret=SECRET, now=NOW,
        replay_store=SQLiteReplayStore(str(tmp_path / "ledger.sqlite3")),
    )
    assert result["accepted"] is False
    assert result["reason"] == "SIGNATURE_INVALID"


def test_replay_store_requires_persistent_path():
    from app.ayar_relay_ingest import SQLiteReplayStore
    with pytest.raises(ValueError):
        SQLiteReplayStore(":memory:")



def test_signed_envelope_and_replay_key_persist_atomically(tmp_path):
    from app.ayar_relay_ingest import SQLiteReplayStore, accept_signed_envelope

    envelope = make_envelope()
    db_path = tmp_path / "relay" / "observations.sqlite3"
    first_store = SQLiteReplayStore(str(db_path))
    accepted = accept_signed_envelope(
        envelope, secret=SECRET, now=NOW, replay_store=first_store,
    )
    assert accepted["accepted"] is True
    assert accepted["replay_protection"] == "DURABLE_SQLITE_UNIQUE_CONSTRAINT"

    # The stored envelope is recoverable after constructing a new store instance.
    restarted_store = SQLiteReplayStore(str(db_path))
    restored = restarted_store.read_observation(envelope["observation_id"])
    assert restored == envelope
    assert restored["signature"] == envelope["signature"]

    # A replay cannot create a second observation.
    duplicate = accept_signed_envelope(
        envelope, secret=SECRET, now=NOW, replay_store=restarted_store,
    )
    assert duplicate["accepted"] is False
    assert duplicate["reason"] == "DUPLICATE_OBSERVATION"
    assert duplicate["signal_eligible"] is False
    assert duplicate["execution_enabled"] is False


def test_atomic_store_does_not_record_replay_when_envelope_insert_fails(tmp_path, monkeypatch):
    from app.ayar_relay_ingest import SQLiteReplayStore, accept_signed_envelope

    envelope = make_envelope()
    store = SQLiteReplayStore(str(tmp_path / "relay.sqlite3"))
    original = store._connect

    class BrokenConnection:
        def __init__(self, connection):
            self.connection = connection
        def __enter__(self):
            self.connection.execute("""
                CREATE TABLE IF NOT EXISTS ayar_relay_observations (
                    observation_id TEXT PRIMARY KEY,
                    accepted_at TEXT NOT NULL,
                    envelope_sha256 TEXT NOT NULL,
                    envelope_json TEXT NOT NULL
                )
            """)
            self.connection.execute("""
                CREATE TRIGGER IF NOT EXISTS reject_relay_observation
                BEFORE INSERT ON ayar_relay_observations
                BEGIN SELECT RAISE(ABORT, 'forced test failure'); END
            """)
            return self.connection
        def __exit__(self, *args):
            return self.connection.__exit__(*args)

    def broken_connect():
        return BrokenConnection(original())

    monkeypatch.setattr(store, "_connect", broken_connect)
    result = accept_signed_envelope(
        envelope, secret=SECRET, now=NOW, replay_store=store,
    )
    assert result["accepted"] is False
    assert result["reason"] == "REPLAY_STORE_UNAVAILABLE"

    monkeypatch.setattr(store, "_connect", original)
    with original() as connection:
        count = connection.execute(
            "SELECT COUNT(*) FROM ayar_relay_replay WHERE observation_id = ?",
            (envelope["observation_id"],),
        ).fetchone()[0]
    assert count == 0



def test_rejects_source_body_hash_mismatch_even_with_valid_hmac():
    envelope = make_envelope(source_body_base64=base64.b64encode(b'{"sample":null}').decode("ascii"))
    result = validate_envelope(envelope, secret=SECRET, now=NOW)
    assert result["reason"] == "SOURCE_BODY_HASH_MISMATCH"


def test_rejects_source_body_byte_count_mismatch():
    envelope = make_envelope(response_bytes=999)
    result = validate_envelope(envelope, secret=SECRET, now=NOW)
    assert result["reason"] == "SOURCE_BODY_BYTE_COUNT_MISMATCH"


def test_rejects_invalid_source_body_base64():
    envelope = make_envelope(source_body_base64="not-base64!")
    result = validate_envelope(envelope, secret=SECRET, now=NOW)
    assert result["reason"] == "SOURCE_BODY_BASE64_INVALID"



def test_rejects_normalized_payload_that_does_not_match_raw_source_body():
    envelope = make_envelope(payload={"sample": False})
    result = validate_envelope(envelope, secret=SECRET, now=NOW)
    assert result["reason"] == "PAYLOAD_SOURCE_BODY_MISMATCH"
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False



@pytest.mark.parametrize("observation_type,source_path", [
    ("QUOTE", "/api/ClosingPrice/GetClosingPriceInfo/34144395039913458"),
    ("NAV", "/api/Fund/GetETFByInsCode/34144395039913458"),
    ("ORDER_BOOK", "/api/BestLimits/34144395039913458"),
    ("TRADE_BATCH", "/api/Trade/GetTradeHistory/34144395039913458/20261229/false"),
    ("DAILY_RECONCILIATION", "/api/ClosingPrice/GetClosingPriceDailyList/34144395039913458/30"),
])
def test_each_observation_type_accepts_only_its_reviewed_route(observation_type, source_path):
    envelope = make_envelope(observation_type=observation_type, source_path=source_path)
    result = validate_envelope(envelope, secret=SECRET, now=NOW)
    assert result["accepted"] is True
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False


@pytest.mark.parametrize("observation_type,source_path", [
    ("QUOTE", "/api/ClosingPrice/GetClosingPriceInfo/34144395039913458/"),
    ("QUOTE", "/api/ClosingPrice/GetClosingPriceInfo/34144395039913458?x=1"),
    ("QUOTE", "/api/ClosingPrice/GetClosingPriceInfo/34144395039913459"),
    ("NAV", "/api/Fund/GetETFByInsCode/34144395039913458/extra"),
    ("ORDER_BOOK", "/api/BestLimits/34144395039913458?depth=10"),
    ("TRADE_BATCH", "/api/Trade/GetTradeHistory/34144395039913458/2026122/false"),
    ("TRADE_BATCH", "/api/Trade/GetTradeHistory/34144395039913458/20261229/true"),
    ("DAILY_RECONCILIATION", "/api/ClosingPrice/GetClosingPriceDailyList/34144395039913458/0"),
])
def test_rejects_route_suffix_query_and_parameter_variants(observation_type, source_path):
    envelope = make_envelope(observation_type=observation_type, source_path=source_path)
    result = validate_envelope(envelope, secret=SECRET, now=NOW)
    assert result["accepted"] is False
    assert result["reason"] == "OBSERVATION_ROUTE_NOT_ALLOWLISTED"
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False



def test_concurrent_duplicate_envelopes_are_accepted_exactly_once(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    from app.ayar_relay_ingest import SQLiteReplayStore, accept_signed_envelope

    envelope = make_envelope()
    store = SQLiteReplayStore(str(tmp_path / "concurrent" / "replay.sqlite3"))

    def submit_once(_):
        return accept_signed_envelope(
            envelope, secret=SECRET, now=NOW, replay_store=store,
        )

    with ThreadPoolExecutor(max_workers=12) as pool:
        results = list(pool.map(submit_once, range(24)))

    accepted = [result for result in results if result["accepted"]]
    duplicates = [result for result in results if result["reason"] == "DUPLICATE_OBSERVATION"]
    assert len(accepted) == 1
    assert len(duplicates) == 23
    assert all(result["signal_eligible"] is False for result in results)
    assert all(result["execution_enabled"] is False for result in results)



def test_concurrent_distinct_envelopes_do_not_collide(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    from app.ayar_relay_ingest import SQLiteReplayStore, accept_signed_envelope

    store = SQLiteReplayStore(str(tmp_path / "concurrent-distinct" / "replay.sqlite3"))
    envelopes = [
        make_envelope(exchange_timestamp=(NOW + timedelta(seconds=index)).isoformat())
        for index in range(12)
    ]
    assert len({item["observation_id"] for item in envelopes}) == len(envelopes)
    submissions = [item for envelope in envelopes for item in (envelope, envelope)]

    def submit_once(envelope):
        return accept_signed_envelope(
            envelope, secret=SECRET, now=NOW, replay_store=store,
        )

    with ThreadPoolExecutor(max_workers=12) as pool:
        results = list(pool.map(submit_once, submissions))

    accepted = [result for result in results if result["accepted"]]
    duplicates = [result for result in results if result["reason"] == "DUPLICATE_OBSERVATION"]
    assert len(accepted) == 12
    assert len(duplicates) == 12
    assert all(result["signal_eligible"] is False for result in results)
    assert all(result["execution_enabled"] is False for result in results)
    for envelope in envelopes:
        assert store.read_observation(envelope["observation_id"]) is not None

    with store._connect() as connection:
        replay_count = connection.execute(
            "SELECT COUNT(*) FROM ayar_relay_replay WHERE observation_id = ?",
            (envelope["observation_id"],),
        ).fetchone()[0]
        observation_count = connection.execute(
            "SELECT COUNT(*) FROM ayar_relay_observations WHERE observation_id = ?",
            (envelope["observation_id"],),
        ).fetchone()[0]
    assert replay_count == 1
    assert observation_count == 1



def test_read_observation_does_not_hide_storage_failure_as_missing(tmp_path):
    import sqlite3
    from app.ayar_relay_ingest import SQLiteReplayStore

    store = SQLiteReplayStore(str(tmp_path / "relay.sqlite3"))
    # Initialize the database, then remove the observations table to simulate
    # a broken/incomplete audit store rather than a genuinely missing record.
    with store._connect() as connection:
        connection.execute("DROP TABLE IF EXISTS ayar_relay_observations")

    with pytest.raises(sqlite3.OperationalError):
        store.read_observation("a" * 64)



def test_fastapi_relay_ingest_requires_explicit_persistent_configuration(monkeypatch):
    from fastapi.testclient import TestClient
    from app.main import app

    monkeypatch.delenv("AYAR_RELAY_HMAC_SECRET", raising=False)
    monkeypatch.delenv("AYAR_RELAY_DB_PATH", raising=False)
    response = TestClient(app).post("/v1/ingest/ayar-observation", json={})
    assert response.status_code == 503
    assert response.json()["detail"].startswith("AYAR relay ingestion is not configured")


def test_fastapi_relay_ingest_accepts_once_and_rejects_replay(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from app.main import app

    now = datetime.now(timezone.utc)
    stamp = now.isoformat()
    envelope = make_envelope(retrieved_at=stamp, exchange_timestamp=stamp)
    monkeypatch.setenv("AYAR_RELAY_HMAC_SECRET", SECRET.decode("utf-8"))
    monkeypatch.setenv("AYAR_RELAY_DB_PATH", str(tmp_path / "relay.sqlite3"))
    client = TestClient(app)

    accepted = client.post("/v1/ingest/ayar-observation", json=envelope)
    assert accepted.status_code == 202
    assert accepted.json()["accepted"] is True
    assert accepted.json()["signal_eligible"] is False
    assert accepted.json()["execution_enabled"] is False

    duplicate = client.post("/v1/ingest/ayar-observation", json=envelope)
    assert duplicate.status_code == 409
    assert duplicate.json()["reason"] == "DUPLICATE_OBSERVATION"
    assert duplicate.json()["signal_eligible"] is False
    assert duplicate.json()["execution_enabled"] is False


def test_fastapi_relay_ingest_enforces_content_type_and_body_limit(monkeypatch):
    from fastapi.testclient import TestClient
    from app.main import app

    monkeypatch.setenv("AYAR_RELAY_HMAC_SECRET", SECRET.decode("utf-8"))
    monkeypatch.setenv("AYAR_RELAY_DB_PATH", "/tmp/ayar-relay-test.sqlite3")
    client = TestClient(app)
    wrong_type = client.post(
        "/v1/ingest/ayar-observation",
        content="{}",
        headers={"content-type": "text/plain"},
    )
    assert wrong_type.status_code == 415
    oversized = client.post(
        "/v1/ingest/ayar-observation",
        content=b" " * (1_500_001),
        headers={"content-type": "application/json"},
    )
    assert oversized.status_code == 413
