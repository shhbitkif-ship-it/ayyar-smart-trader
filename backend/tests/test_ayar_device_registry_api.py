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
