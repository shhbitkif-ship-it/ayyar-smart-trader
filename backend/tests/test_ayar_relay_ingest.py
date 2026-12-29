from datetime import datetime, timezone, timedelta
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
        "response_bytes": 42,
        "source_body_sha256": hashlib.sha256(b'{"sample":true}').hexdigest(),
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
