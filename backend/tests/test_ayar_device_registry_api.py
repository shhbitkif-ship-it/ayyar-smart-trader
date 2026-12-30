import base64

from fastapi.testclient import TestClient

from app.main import app

PAIRING = "one-time-pairing-token-that-is-at-least-32-bytes"
PUBLIC_KEY = base64.b64encode(bytes(range(32))).decode("ascii")


def test_device_registration_consumes_pairing_token_once(tmp_path, monkeypatch):
    monkeypatch.setenv("AYAR_DEVICE_PAIRING_TOKEN", PAIRING)
    monkeypatch.setenv("AYAR_DEVICE_PAIRING_EXPIRES_AT", "2099-12-31T23:59:59Z")
    monkeypatch.setenv("AYAR_RELAY_DB_PATH", str(tmp_path / "relay.sqlite3"))
    client = TestClient(app)

    response = client.post("/v1/relay/devices/register", json={
        "pairing_token": PAIRING,
        "public_key": PUBLIC_KEY,
    })
    assert response.status_code == 200
    assert response.json()["status"] == "REGISTERED"
    assert response.json()["signal_eligible"] is False
    assert response.json()["execution_enabled"] is False

    duplicate = client.post("/v1/relay/devices/register", json={
        "pairing_token": PAIRING,
        "public_key": PUBLIC_KEY,
    })
    assert duplicate.status_code == 401
    assert duplicate.json()["detail"] == "PAIRING_TOKEN_ALREADY_USED"


def test_device_registration_fails_closed_when_not_configured(tmp_path, monkeypatch):
    monkeypatch.delenv("AYAR_DEVICE_PAIRING_TOKEN", raising=False)
    monkeypatch.setenv("AYAR_RELAY_DB_PATH", str(tmp_path / "relay.sqlite3"))
    response = TestClient(app).post("/v1/relay/devices/register", json={
        "pairing_token": PAIRING,
        "public_key": PUBLIC_KEY,
    })
    assert response.status_code == 503


    
def test_device_registration_rejects_expired_pairing_token(tmp_path, monkeypatch):
    monkeypatch.setenv("AYAR_DEVICE_PAIRING_TOKEN", PAIRING)
    monkeypatch.setenv("AYAR_DEVICE_PAIRING_EXPIRES_AT", "2000-01-01T00:00:00Z")
    monkeypatch.setenv("AYAR_RELAY_DB_PATH", str(tmp_path / "relay.sqlite3"))
    response = TestClient(app).post("/v1/relay/devices/register", json={
        "pairing_token": PAIRING,
        "public_key": PUBLIC_KEY,
    })
    assert response.status_code == 410


def test_device_registration_rejects_extra_fields(tmp_path, monkeypatch):
    monkeypatch.setenv("AYAR_DEVICE_PAIRING_TOKEN", PAIRING)
    monkeypatch.setenv("AYAR_DEVICE_PAIRING_EXPIRES_AT", "2099-12-31T23:59:59Z")
    monkeypatch.setenv("AYAR_DEVICE_PAIRING_EXPIRES_AT", "2099-12-31T23:59:59Z")
    monkeypatch.setenv("AYAR_RELAY_DB_PATH", str(tmp_path / "relay.sqlite3"))
    response = TestClient(app).post("/v1/relay/devices/register", json={
        "pairing_token": PAIRING,
        "public_key": PUBLIC_KEY,
        "backend_url": "https://attacker.example",
    })
    assert response.status_code == 400



def test_device_revocation_requires_operator_token_and_revokes_key(tmp_path, monkeypatch):
    from app.ayar_device_registry import SQLiteDeviceRegistry

    admin = "operator-admin-token-that-is-at-least-32-bytes"
    monkeypatch.setenv("AYAR_DEVICE_ADMIN_TOKEN", admin)
    monkeypatch.setenv("AYAR_RELAY_DB_PATH", str(tmp_path / "relay.sqlite3"))
    registry = SQLiteDeviceRegistry(str(tmp_path / "relay.sqlite3"))
    registered = registry.register_once(
        pairing_token=PAIRING,
        expected_token=PAIRING,
        public_key_b64=PUBLIC_KEY,
    )
    client = TestClient(app)

    denied = client.post(f"/v1/relay/devices/{registered['device_id']}/revoke")
    assert denied.status_code == 401

    revoked = client.post(
        f"/v1/relay/devices/{registered['device_id']}/revoke",
        headers={"X-AYAR-Admin-Token": admin},
    )
    assert revoked.status_code == 200
    assert revoked.json()["status"] == "REVOKED"
    assert registry.get_active_public_key(registered["device_id"]) is None


def test_device_revocation_fails_closed_without_admin_configuration(tmp_path, monkeypatch):
    monkeypatch.delenv("AYAR_DEVICE_ADMIN_TOKEN", raising=False)
    monkeypatch.setenv("AYAR_RELAY_DB_PATH", str(tmp_path / "relay.sqlite3"))
    response = TestClient(app).post("/v1/relay/devices/device-unknown/revoke")
    assert response.status_code == 503
