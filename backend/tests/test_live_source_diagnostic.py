import asyncio

from app import live_source_diagnostic


def _payload():
    return {
        "status": "UNCONFIRMED",
        "intervals": [
            {
                "interval": interval, "status": "LIVE", "source_quality": "CONVERGED",
                "analysis_ready": True, "candle_count": 100,
                "last_candle_at": "2026-12-09T10:00:00+00:00", "data_quality": "CLEAN",
                "providers": [{"provider": "XAUS", "request_status": "OK",
                    "failure_class": None, "candle_count": 100,
                    "last_candle_close_at": "2026-12-09T10:15:00+00:00",
                    "age_seconds": 5, "freshness_limit_seconds": 120,
                    "data_quality": "CLEAN"}],
                "consensus": {"status": "CONVERGED", "overlap_candles": 99,
                    "latest_timestamp_match": True,
                    "latest_common_candle_at": "2026-12-09T10:00:00+00:00",
                    "max_ohlc_spread_pct": 0.02, "tolerance_pct": 0.1,
                    "independence_status": "UNVERIFIED",
                    "independence_evidence": "NOT_ATTESTED"},
            } for interval in ("15m", "60m", "1d")
        ],
    }


def test_live_source_diagnostic_keeps_unverified_independence_blocked(monkeypatch):
    monkeypatch.setenv("WORKER_CANDLES_URL", "https://worker.example")
    monkeypatch.setenv("BACKEND_CANDLES_TOKEN", "x" * 40)
    async def fake_request(url, token):
        assert "interval=15m" in url and "interval=60m" in url and "interval=1d" in url
        assert token == "x" * 40
        return _payload()
    monkeypatch.setattr(live_source_diagnostic, "_request_worker_diagnostic", fake_request)
    result = asyncio.run(live_source_diagnostic.get_live_source_diagnostic())
    assert result["status"] == "UNCONFIRMED", result
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False
    assert result["source_independence_verified"] is False
    assert all(row["consensus"]["independence_status"] == "UNVERIFIED"
        for row in result["intervals"])
    assert "price" not in result["intervals"][0]


def test_live_source_diagnostic_fails_closed_when_worker_auth_is_missing(monkeypatch):
    monkeypatch.setenv("WORKER_CANDLES_URL", "https://worker.example")
    monkeypatch.delenv("BACKEND_CANDLES_TOKEN", raising=False)
    result = asyncio.run(live_source_diagnostic.get_live_source_diagnostic())
    assert result["status"] == "UNAVAILABLE"
    assert result["reason"] == "SOURCE_DIAGNOSTIC_AUTH_NOT_CONFIGURED"
    assert result["intervals"] == []


def test_live_source_diagnostic_rejects_incomplete_worker_payload(monkeypatch):
    monkeypatch.setenv("WORKER_CANDLES_URL", "https://worker.example")
    monkeypatch.setenv("BACKEND_CANDLES_TOKEN", "x" * 40)
    async def fake_request(url, token):
        return {"intervals": []}
    monkeypatch.setattr(live_source_diagnostic, "_request_worker_diagnostic", fake_request)
    result = asyncio.run(live_source_diagnostic.get_live_source_diagnostic())
    assert result["status"] == "UNAVAILABLE"
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False


def test_live_source_diagnostic_endpoint_is_registered():
    from app.main import app
    assert any(getattr(route, "path", None) == "/v1/research/live-source-diagnostic"
        for route in app.routes)
