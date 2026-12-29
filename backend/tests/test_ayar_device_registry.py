import base64
from datetime import datetime, timezone

import pytest

from app.ayar_device_registry import (
    DevicePairingRejected, DeviceRegistryUnavailable, SQLiteDeviceRegistry,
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
