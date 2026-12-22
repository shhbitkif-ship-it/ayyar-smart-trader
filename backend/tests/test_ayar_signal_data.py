from datetime import datetime, timezone

from app.ayar_signal_data import _blocked, _duplicate_summary


def test_blocked_ayar_payload_never_claims_signal_eligibility():
    result = _blocked("AYAR_TSETMC_SOURCE_UNREACHABLE_OR_INVALID_RESPONSE")
    assert result["status"] == "UNAVAILABLE"
    assert result["candles"] == []
    assert result["metadata"]["signal_eligible"] is False
    assert result["metadata"]["execution_enabled"] is False


def test_duplicate_trade_ids_are_detected_and_invalid_clocks_rejected():
    rows = [
        {"nTran": 10, "hEven": 120001},
        {"nTran": 10, "hEven": 120001},
        {"nTran": 11, "hEven": "bad"},
    ]
    result = _duplicate_summary(rows)
    assert result["duplicate_nTran_groups"] == 1
    assert result["invalid_clock_rows"] == 1


def test_ayar_signal_route_fails_closed_when_verified_trades_unavailable(monkeypatch):
    import app.main as main

    async def unavailable(_timeframe):
        return {
            "status": "UNAVAILABLE",
            "reason": "AYAR_TSETMC_SOURCE_UNREACHABLE_OR_INVALID_RESPONSE",
            "candles": [],
            "confirmation_candles": [],
            "metadata": {"signal_eligible": False, "execution_enabled": False},
        }

    monkeypatch.setattr(main, "fetch_verified_ayar_signal_candles", unavailable)
    from fastapi.testclient import TestClient
    client = TestClient(main.app)
    response = client.post("/v1/signals/evaluate", json={
        "symbol": "AYAR",
        "timeframe": "1m",
        "candles": [{
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "open": 1000, "high": 1001, "low": 999, "close": 1000,
        }],
    })
    assert response.status_code == 200
    body = response.json()
    assert body["action"] == "NO_TRADE"
    assert body["analysis"]["signal_blocked_by_data_quality"] is True
    assert body["analysis"]["client_candles_ignored"] is True
    assert body["analysis"]["execution_enabled"] is False



def test_ayar_signal_route_requires_independent_source_even_when_tsetmc_passes(monkeypatch):
    import app.main as main

    async def tsetmc_only(_timeframe):
        return {
            "status": "LIVE",
            "reason": None,
            "candles": [],
            "confirmation_candles": [],
            "metadata": {
                "signal_eligible": False,
                "execution_enabled": False,
                "independent_source_verified": False,
                "independent_source_status": "NOT_AVAILABLE",
            },
        }

    monkeypatch.setattr(main, "fetch_verified_ayar_signal_candles", tsetmc_only)
    from fastapi.testclient import TestClient
    client = TestClient(main.app)
    response = client.post("/v1/signals/evaluate", json={
        "symbol": "AYAR",
        "timeframe": "1m",
        "candles": [{
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "open": 1000, "high": 1001, "low": 999, "close": 1000,
        }],
    })
    assert response.status_code == 200
    body = response.json()
    assert body["action"] == "NO_TRADE"
    assert body["analysis"]["signal_blocked_by_data_quality"] is True
    assert body["analysis"]["execution_enabled"] is False
