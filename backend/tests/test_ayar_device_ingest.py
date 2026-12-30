from datetime import datetime, timezone, timedelta
import base64
import hashlib

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from app.ayar_device_registry import SQLiteDeviceRegistry, canonical_device_message
from app.ayar_relay_ingest import (
    SQLiteReplayStore, accept_device_signed_envelope, expected_observation_id,
)

NOW = datetime(2026, 12, 29, 10, 0, tzinfo=timezone.utc)
PAIRING = "one-time-device-pairing-token-with-at-least-32-bytes"


def build_device_envelope(private_key, device_id, **changes):
    body = b'{"sample":true}'
    envelope = {
        "device_id": device_id,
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
        "response_bytes": len(body),
        "source_body_sha256": hashlib.sha256(body).hexdigest(),
        "source_body_base64": base64.b64encode(body).decode("ascii"),
        "observation_id": "",
        "payload": {"sample": True},
        "signature": "",
    }
    envelope.update(changes)
    envelope["observation_id"] = expected_observation_id(envelope)
    envelope["signature"] = base64.b64encode(
        private_key.sign(canonical_device_message(envelope))
    ).decode("ascii")
    return envelope


def setup_device(tmp_path):
    private = Ed25519PrivateKey.generate()
    public = private.public_key().public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    registry = SQLiteDeviceRegistry(str(tmp_path / "relay.sqlite3"))
    registered = registry.register_once(
        pairing_token=PAIRING, expected_token=PAIRING,
        public_key_b64=base64.b64encode(public).decode("ascii"), now=NOW,
    )
    return private, public, registry, registered["device_id"], str(tmp_path / "relay.sqlite3")


def test_accepts_registered_device_and_persists_signed_envelope(tmp_path):
    private, public, registry, device_id, path = setup_device(tmp_path)
    envelope = build_device_envelope(private, device_id)
    result = accept_device_signed_envelope(
        envelope, registry=registry, replay_store=SQLiteReplayStore(path), now=NOW,
    )
    assert result["accepted"] is True
    assert result["device_id"] == device_id
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False
    assert SQLiteReplayStore(path).read_observation(envelope["observation_id"]) == envelope


def test_rejects_tampered_payload_and_signature(tmp_path):
    private, _, registry, device_id, path = setup_device(tmp_path)
    envelope = build_device_envelope(private, device_id)
    envelope["payload"] = {"sample": False}
    result = accept_device_signed_envelope(
        envelope, registry=registry, replay_store=SQLiteReplayStore(path), now=NOW,
    )
    assert result["reason"] == "DEVICE_SIGNATURE_INVALID"


def test_rejects_unknown_and_revoked_device(tmp_path):
    private, _, registry, device_id, path = setup_device(tmp_path)
    unknown = build_device_envelope(private, "not-registered")
    result = accept_device_signed_envelope(
        unknown, registry=registry, replay_store=SQLiteReplayStore(path), now=NOW,
    )
    assert result["reason"] == "DEVICE_UNKNOWN_OR_REVOKED"
    assert registry.revoke(device_id, now=NOW)
    revoked = build_device_envelope(private, device_id)
    result = accept_device_signed_envelope(
        revoked, registry=registry, replay_store=SQLiteReplayStore(path), now=NOW,
    )
    assert result["reason"] == "DEVICE_UNKNOWN_OR_REVOKED"


def test_rejects_stale_device_observation_before_persistence(tmp_path):
    private, _, registry, device_id, path = setup_device(tmp_path)
    envelope = build_device_envelope(
        private, device_id, retrieved_at=(NOW - timedelta(minutes=4)).isoformat(),
    )
    result = accept_device_signed_envelope(
        envelope, registry=registry, replay_store=SQLiteReplayStore(path), now=NOW,
    )
    assert result["reason"] == "ENVELOPE_STALE"
    with SQLiteReplayStore(path)._connect() as connection:
        count = connection.execute(
            "SELECT COUNT(*) FROM ayar_relay_replay WHERE observation_id = ?",
            (envelope["observation_id"],),
        ).fetchone()[0]
    assert count == 0


def test_rejects_duplicate_device_observation_across_store_instances(tmp_path):
    private, _, registry, device_id, path = setup_device(tmp_path)
    envelope = build_device_envelope(private, device_id)
    first = accept_device_signed_envelope(
        envelope, registry=registry, replay_store=SQLiteReplayStore(path), now=NOW,
    )
    second = accept_device_signed_envelope(
        envelope, registry=registry, replay_store=SQLiteReplayStore(path), now=NOW,
    )
    assert first["accepted"] is True
    assert second["reason"] == "DUPLICATE_OBSERVATION"
    assert second["signal_eligible"] is False
    assert second["execution_enabled"] is False


def test_rejects_jsonp_content_type_even_with_valid_device_signature(tmp_path):
    private, _, registry, device_id, path = setup_device(tmp_path)
    envelope = build_device_envelope(
        private, device_id, content_type="application/jsonp",
    )
    result = accept_device_signed_envelope(
        envelope, registry=registry, replay_store=SQLiteReplayStore(path), now=NOW,
    )
    assert result["accepted"] is False
    assert result["reason"] == "CONTENT_TYPE_NOT_JSON"
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False


def test_canonical_device_message_matches_cross_language_golden_vector():
    import json

    value = json.loads(
        r'{"z":"پسته","a":[1,1.0,0.0001,0.00001,1e15,1e16],"nested":{"b":"line\\nbreak","a":"slash/quote\\""}}'
    )
    expected = (
        '{"a":[1,1.0,0.0001,1e-05,1000000000000000.0,1e+16],'
        '"nested":{"a":"slash/quote\\"","b":"line\\nbreak"},"z":"پسته"}'
    ).encode("utf-8")
    assert canonical_device_message(value) == expected
