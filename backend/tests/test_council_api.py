from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from app import main
from app.council.data_integrity import AYAR_INSCODE


def _live_quote():
    now = datetime.now(timezone.utc)
    return {
        "symbol": "AYAR",
        "instrument_code": AYAR_INSCODE,
        "status": "LIVE",
        "price": 65305.0,
        "unit": "تومان/واحد",
        "source": "TSETMC",
        "timestamp": (now - timedelta(seconds=5)).isoformat(),
        "signal_eligible": False,
        "execution_enabled": False,
    }


def _live_microstructure():
    now = datetime.now(timezone.utc).isoformat()
    return {
        "status": "LIVE",
        "symbol": "عیار",
        "instrument_code": AYAR_INSCODE,
        "order_book": {
            "status": "LIVE",
            "exchange_timestamp": now,
            "timestamp_quality": "EXCHANGE",
            "levels": [{
                "bid_price_toman": 65300.0,
                "bid_volume_units": 1200.0,
                "ask_price_toman": 65310.0,
                "ask_volume_units": 900.0,
            }],
        },
        "trade_tape": {
            "status": "LIVE",
            "exchange_timestamp": now,
            "timestamp_quality": "EXCHANGE",
            "trades": [{
                "price_toman_per_unit": 65305.0,
                "volume_units": 100.0,
                "cancel_state": "NOT_CANCELLED",
                "exchange_timestamp": now,
            }],
        },
    }


def test_ayar_council_endpoint_runs_reviewers_but_never_authorizes_trade(monkeypatch):
    async def quote():
        return _live_quote()

    async def microstructure():
        return _live_microstructure()

    monkeypatch.setattr(main, "fetch_ayar_shadow_quote", quote)
    monkeypatch.setattr(main, "fetch_ayar_microstructure", microstructure)

    response = TestClient(main.app).get("/v1/council/ayar")
    assert response.status_code == 200
    result = response.json()

    assert result["data_audit"]["status"] == "VALID_FOR_DISPLAY"
    assert result["status"] == "REVIEW_ONLY"
    assert result["candidate"] == "WAIT"
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False
    assert result["risk_audit"]["cleared"] is False
    assert result["challenger"]["cleared"] is False

    analysts = {item["agent_id"]: item for item in result["analysts"]}
    assert analysts["technical_analyst"]["candidate"] == "WAIT"
    assert analysts["technical_analyst"]["status"] == "BLOCKED"
    assert analysts["microstructure_analyst"]["status"] == "OBSERVATION_ONLY"
    assert analysts["microstructure_analyst"]["features"]["spread_bps"] > 0
    assert result["source_observations"]["quote_status"] == "LIVE"
    assert result["source_observations"]["microstructure_status"] == "LIVE"
    assert len(result["snapshot_sha256"]) == 64


def test_ayar_council_endpoint_vetoes_unavailable_quote(monkeypatch):
    async def quote():
        return {
            "symbol": "AYAR",
            "instrument_code": AYAR_INSCODE,
            "status": "UNAVAILABLE",
            "price": None,
            "unit": "تومان/واحد",
            "source": "TSETMC",
            "timestamp": None,
        }

    async def microstructure():
        return {"status": "UNAVAILABLE", "symbol": "عیار", "instrument_code": AYAR_INSCODE}

    monkeypatch.setattr(main, "fetch_ayar_shadow_quote", quote)
    monkeypatch.setattr(main, "fetch_ayar_microstructure", microstructure)

    response = TestClient(main.app).get("/v1/council/ayar")
    assert response.status_code == 200
    result = response.json()
    assert result["status"] == "VETOED"
    assert result["candidate"] == "WAIT"
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False
    assert result["data_audit"]["status"] == "INVALID"
