from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_ayar_trading_state_never_confuses_authorized_symbol_with_open_session(monkeypatch):
    async def quote():
        return {
            "status": "LIVE",
            "market_state": "مجاز-محفوظ",
            "instrument_code": "34144395039913458",
        }

    monkeypatch.setattr("app.main.fetch_ayar_shadow_quote", quote)
    response = client.get("/v1/market/ayar-trading-state")
    assert response.status_code == 200
    body = response.json()
    assert body["instrument_state"] == "AUTHORIZED"
    assert body["quote_status"] == "LIVE"
    assert body["session_state"] == "UNKNOWN"
    assert body["decision"] == "WAIT"
    assert body["schedule_connected"] is False
    assert body["signal_eligible"] is False
    assert body["execution_enabled"] is False


def test_ayar_trading_state_reports_unknown_when_instrument_state_is_missing(monkeypatch):
    async def quote():
        return {"status": "UNAVAILABLE", "market_state": None}

    monkeypatch.setattr("app.main.fetch_ayar_shadow_quote", quote)
    response = client.get("/v1/market/ayar-trading-state")
    assert response.status_code == 200
    body = response.json()
    assert body["instrument_state"] == "STOPPED_OR_UNKNOWN"
    assert body["session_state"] == "UNKNOWN"
    assert body["decision"] == "WAIT"
