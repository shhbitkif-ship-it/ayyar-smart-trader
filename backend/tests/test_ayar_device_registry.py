import base64
from datetime import datetime, timezone

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from app.ayar_device_registry import (
    DevicePairingRejected, DeviceRegistryUnavailable, SQLiteDeviceRegistry,
    canonical_device_message, verify_device_signature,
)

PAIRING = "one-time-pairing-token-that-is-at-least-32-bytes"
NOW = datetime(2026, 12, 29, 10, 0, tzinfo=timezone.utc)
PUBLIC_KEY = base64.b64encode(bytes(range(32))).decode("ascii")


def test_registers_public_key_once_and_survives_registry_restart(tmp_path):
    path = str(tmp_path / "device" / "registry.sqlite3")
    first = SQLiteDeviceRegistry(path)
    registered = first.register_once(
        pairing_token=PAIRING, expected_token=PAIRING,
        public_key_b64=PUBLIC_KEY, now=NOW,
    )
    assert registered["status"] == "REGISTERED"
    assert first.get_active_public_key(registered["device_id"]) == bytes(range(32))
    restarted = SQLiteDeviceRegistry(path)
    assert restarted.get_active_public_key(registered["device_id"]) == bytes(range(32))


def test_pairing_token_is_single_use_across_instances(tmp_path):
    path = str(tmp_path / "registry.sqlite3")
    first = SQLiteDeviceRegistry(path)
    first.register_once(pairing_token=PAIRING, expected_token=PAIRING,
                        public_key_b64=PUBLIC_KEY, now=NOW)
    with pytest.raises(DevicePairingRejected, match="ALREADY_USED"):
        SQLiteDeviceRegistry(path).register_once(
            pairing_token=PAIRING, expected_token=PAIRING,
            public_key_b64=PUBLIC_KEY, now=NOW,
        )


def test_rejects_wrong_pairing_token_and_short_server_token(tmp_path):
    registry = SQLiteDeviceRegistry(str(tmp_path / "registry.sqlite3"))
    with pytest.raises(DevicePairingRejected, match="INVALID"):
        registry.register_once(pairing_token="wrong", expected_token=PAIRING,
                               public_key_b64=PUBLIC_KEY, now=NOW)
    with pytest.raises(DeviceRegistryUnavailable, match="NOT_CONFIGURED"):
        registry.register_once(pairing_token="x", expected_token="short",
                               public_key_b64=PUBLIC_KEY, now=NOW)


@pytest.mark.parametrize("value", ["not-base64!", base64.b64encode(b"short").decode()])
def test_rejects_invalid_ed25519_public_key(value, tmp_path):
    with pytest.raises(DevicePairingRejected, match="PUBLIC_KEY_INVALID"):
        SQLiteDeviceRegistry(str(tmp_path / "registry.sqlite3")).register_once(
            pairing_token=PAIRING, expected_token=PAIRING,
            public_key_b64=value, now=NOW,
        )


def test_rejects_naive_registration_time(tmp_path):
    with pytest.raises(ValueError, match="timezone-aware"):
        SQLiteDeviceRegistry(str(tmp_path / "registry.sqlite3")).register_once(
            pairing_token=PAIRING, expected_token=PAIRING,
            public_key_b64=PUBLIC_KEY, now=datetime(2026, 12, 29, 10, 0),
        )


def test_registry_requires_persistent_path():
    with pytest.raises(ValueError):
        SQLiteDeviceRegistry(":memory:")



def _device_keypair():
    private_key = Ed25519PrivateKey.generate()
    public_key = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    return private_key, public_key


def test_ed25519_signature_verifies_for_registered_device_key():
    private_key, public_key = _device_keypair()
    envelope = {"device_id": "device-1", "observation_id": "abc123", "value": 654321}
    envelope["signature"] = base64.b64encode(
        private_key.sign(canonical_device_message(envelope))
    ).decode("ascii")
    assert verify_device_signature(envelope, public_key) is True


def test_ed25519_rejects_tampered_payload_and_wrong_device_key():
    private_key, public_key = _device_keypair()
    _, other_public_key = _device_keypair()
    envelope = {"device_id": "device-1", "observation_id": "abc123", "value": 654321}
    envelope["signature"] = base64.b64encode(
        private_key.sign(canonical_device_message(envelope))
    ).decode("ascii")
    tampered = {**envelope, "value": 654322}
    assert verify_device_signature(tampered, public_key) is False
    assert verify_device_signature(envelope, other_public_key) is False


@pytest.mark.parametrize("signature", ["", "not-base64!", base64.b64encode(b"short").decode()])
def test_ed25519_rejects_malformed_signature(signature):
    assert verify_device_signature({"device_id": "device-1", "signature": signature}, bytes(range(32))) is False


def test_ed25519_rejects_invalid_public_key_length():
    assert verify_device_signature({"signature": base64.b64encode(bytes(64)).decode()}, b"short") is False



def test_revoked_device_key_is_no_longer_active(tmp_path):
    registry = SQLiteDeviceRegistry(str(tmp_path / "registry.sqlite3"))
    registered = registry.register_once(
        pairing_token=PAIRING, expected_token=PAIRING,
        public_key_b64=PUBLIC_KEY, now=NOW,
    )
    assert registry.get_active_public_key(registered["device_id"]) == bytes(range(32))
    assert registry.revoke(registered["device_id"], now=NOW) is True
    assert registry.get_active_public_key(registered["device_id"]) is None
    assert registry.revoke(registered["device_id"], now=NOW) is False
