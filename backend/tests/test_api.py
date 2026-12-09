from fastapi.testclient import TestClient
from app.main import app
import app.market_data as market_data

client = TestClient(app)


def test_health_endpoint():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_quotes_provider_failure_never_fabricates_prices(monkeypatch):
    async def provider_unavailable():
        raise RuntimeError("provider unavailable")

    monkeypatch.setattr(market_data, "_fetch_provider_json", provider_unavailable)
    monkeypatch.setattr(market_data, "_cache", None)
    monkeypatch.setattr(market_data, "_cache_at", 0.0)

    response = client.get("/v1/market/quotes")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "UNAVAILABLE"
    assert all(quote["price"] is None for quote in body["quotes"])


def test_risk_policy_defaults_are_conservative():
    response = client.get("/v1/risk/policy")
    assert response.status_code == 200
    assert response.json()["default_risk_per_trade"] <= 0.01
    assert response.json()["execution_enabled"] is False


def _daily_candles(count=80):
    from datetime import datetime, timedelta, timezone
    start = datetime(2025, 1, 1, tzinfo=timezone.utc)
    candles = []
    for i in range(count):
        price = 3000 + (i if i < count // 2 else count - i)
        candles.append({
            "timestamp": (start + timedelta(days=i)).isoformat(),
            "open": price, "high": price + 2, "low": price - 2,
            "close": price, "volume": 100,
        })
    return candles


def test_backtest_endpoint_accepts_clean_timeframe_and_returns_quality():
    response = client.post("/v1/backtest/ema-crossover", json={"candles": _daily_candles(80), "timeframe": "1d"})
    assert response.status_code == 200
    body = response.json()
    assert body["strategy"] == "EMA20/EMA50 long-only crossover"
    assert body["cost_model"]["fee_bps_per_side"] == 10.0
    assert body["cost_model"]["slippage_bps_per_side"] == 5.0
    assert body["data_quality"]["status"] == "CLEAN"
    assert body["data_quality"]["timeframe"] == "1d"
    assert body["data_quality"]["interpolation_applied"] is False
    assert "max_drawdown_pct" in body


def test_backtest_endpoint_rejects_too_few_candles():
    response = client.post("/v1/backtest/ema-crossover", json={"candles": []})
    assert response.status_code == 422


def test_historical_data_quality_endpoint_reports_gaps_without_interpolation():
    from datetime import datetime, timedelta, timezone
    start = datetime(2026, 11, 2, tzinfo=timezone.utc)
    candles = []
    for minutes in (0, 15, 45, 60):
        candles.append({
            "timestamp": (start + timedelta(minutes=minutes)).isoformat(),
            "open": 3000, "high": 3002, "low": 2998, "close": 3001,
        })
    response = client.post("/v1/research/data-quality", json={"timeframe": "15m", "candles": candles})
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "GAPPED"
    assert body["missing_intervals"] == 1
    assert body["interpolation_applied"] is False


def test_backtest_endpoint_blocks_gapped_candles_without_interpolation():
    from datetime import datetime, timedelta, timezone
    start = datetime(2026, 11, 2, tzinfo=timezone.utc)
    candles = []
    for minutes in range(0, 15 * 80, 15):
        if minutes == 15 * 35:
            continue
        price = 3000 + (minutes // 15) % 10
        candles.append({
            "timestamp": (start + timedelta(minutes=minutes)).isoformat(),
            "open": price, "high": price + 2, "low": price - 2, "close": price,
        })
    response = client.post("/v1/backtest/ema-crossover", json={"candles": candles, "timeframe": "15m"})
    assert response.status_code == 422
    detail = response.json()["detail"]
    assert "not continuous" in detail["message"]
    assert detail["data_quality"]["status"] == "GAPPED"
    assert detail["data_quality"]["missing_intervals"] == 1
    assert detail["interpolation_applied"] is False


def test_backtest_endpoint_accepts_and_reports_full_spread():
    response = client.post("/v1/backtest/ema-crossover", json={
        "candles": _daily_candles(80), "timeframe": "1d", "spread_bps": 18,
    })
    assert response.status_code == 200
    assert response.json()["cost_model"]["spread_bps_full"] == 18
    assert response.json()["cost_model"]["spread_bps_per_side"] == 9


def _signal_request(symbol="XAUUSD"):
    from datetime import datetime, timedelta, timezone
    now = datetime.now(timezone.utc)
    candles = []
    for index in range(220):
        price = 3000 + index * 0.1
        candles.append({
            "timestamp": (now - timedelta(minutes=220-index)).isoformat(),
            "open": price, "high": price + 1, "low": price - 1,
            "close": price, "volume": 10,
        })
    return {"symbol": symbol, "timeframe": "1m", "candles": candles}


def test_signal_endpoint_does_not_use_slow_reference_snapshot_as_xauusd_gate(monkeypatch):
    async def forbidden_snapshot():
        raise AssertionError("NerkhAra reference snapshots must not qualify XAU/USD scalping signals")

    async def unavailable(symbol, timeframe):
        return {"status": "UNAVAILABLE", "reason": "unverified",
                "candles": [], "metadata": {"provenance_verified": False}}

    monkeypatch.setattr("app.main.market_snapshot", forbidden_snapshot)
    monkeypatch.setattr("app.main.fetch_server_verified_candles", unavailable)
    response = client.post("/v1/signals/evaluate", json=_signal_request())
    assert response.status_code == 200
    body = response.json()
    assert body["action"] == "NO_TRADE"
    assert body["status"] == "NO_SETUP"
    assert body["analysis"]["signal_blocked_by_data_quality"] is True
    assert body["analysis"]["market_data_status"] == "UNAVAILABLE_OR_UNVERIFIED"


def test_signal_endpoint_blocks_iranian_instruments_until_their_own_ohlc_is_verified(monkeypatch):
    async def forbidden_verified(symbol, timeframe):
        raise AssertionError("Unsupported instruments must be blocked before OHLC retrieval")

    monkeypatch.setattr("app.main.fetch_server_verified_candles", forbidden_verified)
    response = client.post("/v1/signals/evaluate", json=_signal_request(symbol="GOLD18"))
    assert response.status_code == 200
    body = response.json()
    assert body["action"] == "NO_TRADE"
    assert body["analysis"]["market_data_status"] == "UNSUPPORTED_INSTRUMENT"


def _server_verified_candles(count=80, interval_minutes=15):
    from datetime import datetime, timedelta, timezone
    now = datetime.now(timezone.utc)
    rows = []
    for index in range(count):
        price = 4000 + index * 0.1
        rows.append({
            "timestamp": now - timedelta(minutes=interval_minutes * (count - index)),
            "open": price, "high": price + 1, "low": price - 1, "close": price,
        })
    return rows


def test_signal_endpoint_uses_only_server_verified_multi_source_candles(monkeypatch):
    async def snapshot():
        return {
            "status": "LIVE",
            "quotes": [{
                "symbol": "XAUUSD", "status": "LIVE", "price": 3000,
                "meta": {"source_quality": "CONVERGED", "sources": 3, "spread_pct": 0.3},
            }],
        }

    async def verified(symbol, timeframe):
        assert symbol == "XAUUSD"
        assert timeframe in {"15m", "1h", "1d"}
        interval_minutes = {"15m": 15, "1h": 60, "1d": 1440}[timeframe]
        return {"status": "LIVE", "reason": None,
                "candles": _server_verified_candles(interval_minutes=interval_minutes),
                "metadata": {"provenance_verified": True, "source_independence_verified": True,
                             "source_independence_status": "VERIFIED", "source_quality": "CONVERGED",
                             "data_quality": {"status": "CLEAN"}}}

    called = {"value": False}
    def fake_evaluate(payload):
        called["value"] = True
        from app.schemas import SignalResponse
        from datetime import datetime, timezone
        assert len(payload.candles) == 80
        assert payload.candles[-1].close > 4000
        assert len(payload.confirmation_candles) == 80
        assert payload.confirmation_candles[-1].close > 4000
        return SignalResponse(
            symbol=payload.symbol, action="WAIT", status="VALID",
            reason="Test evaluator found a directional setup",
            evaluated_at=datetime.now(timezone.utc),
            analysis={"setup_direction": "LONG", "setup_detected": True, "signal_key": "test-fingerprint"},
        )

    monkeypatch.setattr("app.main.market_snapshot", snapshot)
    monkeypatch.setattr("app.main.fetch_server_verified_candles", verified)
    monkeypatch.setattr("app.main.evaluate", fake_evaluate)
    request = _signal_request()
    request["timeframe"] = "15m"
    response = client.post("/v1/signals/evaluate", json=request)
    assert response.status_code == 200
    assert called["value"] is True
    body = response.json()
    assert body["action"] == "WAIT"
    assert body["status"] == "VALID"
    assert body["analysis"]["market_data_quality"] == "CONVERGED"
    assert body["analysis"]["market_data_status"] == "VERIFIED_OHLC"
    assert body["analysis"]["market_data_source"] == "XAUS+BIQUOTE_PROVIDER_CONSENSUS"
    assert body["analysis"]["signal_blocked_by_data_quality"] is False
    assert body["analysis"]["candle_data_origin"] == "SERVER_PROVIDER_CONSENSUS"
    assert body["analysis"]["signal_blocked_by_candle_provenance"] is False
    assert body["analysis"]["client_candles_ignored"] is True
    assert body["analysis"]["client_confirmation_candles_ignored"] is True


def test_signal_endpoint_fails_closed_when_server_candle_auth_is_not_configured(monkeypatch):
    async def snapshot():
        return {
            "status": "LIVE",
            "quotes": [{
                "symbol": "XAUUSD", "status": "LIVE", "price": 3000,
                "meta": {"source_quality": "CONVERGED", "sources": 3, "spread_pct": 0.3},
            }],
        }

    async def unavailable(symbol, timeframe):
        return {"status": "UNAVAILABLE", "reason": "SERVER_OHLC_AUTH_NOT_CONFIGURED",
                "candles": [], "metadata": {"provenance_verified": False}}

    def forbidden_evaluate(_payload):
        raise AssertionError("Evaluator must not run without server-verified OHLC")

    monkeypatch.setattr("app.main.market_snapshot", snapshot)
    monkeypatch.setattr("app.main.fetch_server_verified_candles", unavailable)
    monkeypatch.setattr("app.main.evaluate", forbidden_evaluate)
    request = _signal_request()
    request["timeframe"] = "15m"
    response = client.post("/v1/signals/evaluate", json=request)
    assert response.status_code == 200
    body = response.json()
    assert body["action"] == "NO_TRADE"
    assert body["status"] == "NO_SETUP"
    assert body["analysis"]["signal_blocked_by_candle_provenance"] is True
    assert body["analysis"]["candle_data_reason"] == "SERVER_OHLC_AUTH_NOT_CONFIGURED"
    assert body["entry"] is None
    assert body["analysis"]["execution_enabled"] is False


def test_signal_endpoint_blocks_unknown_instrument_reference(monkeypatch):
    async def snapshot():
        return {"status": "LIVE", "quotes": []}

    monkeypatch.setattr("app.main.market_snapshot", snapshot)
    response = client.post("/v1/signals/evaluate", json=_signal_request("UNKNOWN"))
    assert response.status_code == 200
    body = response.json()
    assert body["action"] == "NO_TRADE"
    assert body["analysis"]["signal_blocked_by_data_quality"] is True


def test_server_verified_candle_client_accepts_only_authenticated_consensus_payload(monkeypatch):
    from datetime import datetime, timedelta, timezone
    import app.verified_market_data as verified_module

    monkeypatch.setenv("WORKER_CANDLES_URL", "https://worker.example")
    monkeypatch.setenv("BACKEND_CANDLES_TOKEN", "a" * 64)
    now = datetime.now(timezone.utc)
    candles = []
    for index in range(60):
        price = 4000 + index
        candles.append({
            "timestamp": (now - timedelta(minutes=15 * (59 - index))).isoformat(),
            "open": price, "high": price + 2, "low": price - 2, "close": price + 1,
        })
    payload = {
        "status": "LIVE", "analysis_ready": True, "origin": "SERVER_PROVIDER_CONSENSUS",
        "provenance_verified": True, "source_independence_verified": True, "source_quality": "CONVERGED",
        "source_consensus": {"status": "CONVERGED", "independence_status": "VERIFIED"}, "data_quality": {"status": "CLEAN"},
        "interval": "15m", "candles": candles, "provider": "XAUS+BIQUOTE",
    }

    class FakeResponse:
        status_code = 200
        def json(self):
            return payload

    class FakeClient:
        def __init__(self, **_kwargs):
            pass
        async def __aenter__(self):
            return self
        async def __aexit__(self, *_args):
            return False
        async def get(self, url, *, headers):
            assert url == "https://worker.example/v1/internal/market/candles?symbol=xau&interval=15m"
            assert headers["Authorization"] == "Bearer " + "a" * 64
            return FakeResponse()

    monkeypatch.setattr(verified_module.httpx, "AsyncClient", FakeClient)
    result = None
    import asyncio
    result = asyncio.run(verified_module.fetch_server_verified_candles("XAUUSD", "15m"))
    assert result["status"] == "LIVE"
    assert len(result["candles"]) == 60
    assert result["metadata"]["provenance_verified"] is True


def test_server_verified_candle_client_supports_all_confirmed_timeframes(monkeypatch):
    import asyncio
    from datetime import datetime, timedelta, timezone
    import app.verified_market_data as verified_module

    monkeypatch.setenv("WORKER_CANDLES_URL", "https://worker.example")
    monkeypatch.setenv("BACKEND_CANDLES_TOKEN", "c" * 64)

    for timeframe, interval, interval_minutes in (
        ("15m", "15m", 15),
        ("1h", "60m", 60),
        ("1d", "1d", 1440),
    ):
        now = datetime.now(timezone.utc)
        candles = []
        for index in range(60):
            price = 4000 + index
            candles.append({
                "timestamp": (now - timedelta(minutes=interval_minutes * (59 - index))).isoformat(),
                "open": price, "high": price + 2, "low": price - 2, "close": price + 1,
            })
        payload = {
            "status": "LIVE", "analysis_ready": True, "origin": "SERVER_PROVIDER_CONSENSUS",
            "provenance_verified": True, "source_independence_verified": True, "source_quality": "CONVERGED",
            "source_consensus": {"status": "CONVERGED", "independence_status": "VERIFIED"}, "data_quality": {"status": "CLEAN"},
            "interval": interval, "candles": candles, "provider": "XAUS+BIQUOTE",
        }

        class FakeResponse:
            status_code = 200
            def json(self):
                return payload

        class FakeClient:
            def __init__(self, **_kwargs):
                pass
            async def __aenter__(self):
                return self
            async def __aexit__(self, *_args):
                return False
            async def get(self, url, *, headers):
                assert url == f"https://worker.example/v1/internal/market/candles?symbol=xau&interval={interval}"
                assert headers["Authorization"] == "Bearer " + "c" * 64
                return FakeResponse()

        monkeypatch.setattr(verified_module.httpx, "AsyncClient", FakeClient)
        result = asyncio.run(verified_module.fetch_server_verified_candles("XAUUSD", timeframe))
        assert result["status"] == "LIVE"
        assert len(result["candles"]) == 60
        assert result["metadata"]["interval"] == interval
        assert (result["candles"][-1]["timestamp"] - result["candles"][-2]["timestamp"]).total_seconds() == interval_minutes * 60


def test_server_verified_candle_client_rejects_unconfirmed_or_malformed_worker_payload(monkeypatch):
    import app.verified_market_data as verified_module

    monkeypatch.setenv("WORKER_CANDLES_URL", "https://worker.example")
    monkeypatch.setenv("BACKEND_CANDLES_TOKEN", "b" * 64)
    payload = {
        "status": "UNCONFIRMED", "analysis_ready": False,
        "origin": "SERVER_PROVIDER_CONSENSUS", "provenance_verified": True,
        "source_quality": "SINGLE_SOURCE", "source_consensus": {"status": "UNCONFIRMED"},
        "data_quality": {"status": "CLEAN"}, "interval": "60m",
        "candles": [{"timestamp": "2026-11-28T00:00:00Z", "open": 1, "high": 2, "low": 0.5, "close": 1}],
    }

    class FakeResponse:
        status_code = 200
        def json(self):
            return payload

    class FakeClient:
        def __init__(self, **_kwargs):
            pass
        async def __aenter__(self):
            return self
        async def __aexit__(self, *_args):
            return False
        async def get(self, *_args, **_kwargs):
            return FakeResponse()

    monkeypatch.setattr(verified_module.httpx, "AsyncClient", FakeClient)
    import asyncio
    result = asyncio.run(verified_module.fetch_server_verified_candles("XAUUSD", "1h"))
    assert result["status"] == "UNAVAILABLE"
    assert result["candles"] == []
    assert result["reason"] == "SERVER_OHLC_PROVENANCE_OR_QUALITY_FAILED"



def test_backtest_endpoint_blocks_candles_outside_base_session_even_when_continuous():
    from datetime import datetime, timedelta, timezone
    start = datetime(2025, 1, 6, 0, 0, tzinfo=timezone.utc)
    candles = []
    for index in range(80):
        price = 3000 + (index % 13)
        candles.append({
            "timestamp": (start + timedelta(hours=index)).isoformat(),
            "open": price, "high": price + 2, "low": price - 2,
            "close": price + 1,
        })
    response = client.post(
        "/v1/backtest/ema-crossover",
        json={"candles": candles, "timeframe": "1h"},
    )
    assert response.status_code == 422
    detail = response.json()["detail"]
    assert "outside the approved base trading session" in detail["message"]
    assert detail["data_quality"]["status"] == "CLEAN"
    assert detail["session_audit"]["outside_base_session_count"] > 0
    assert detail["interpolation_applied"] is False


# Public risk API contract tests: verify request validation and safe response fields.
def test_position_size_api_returns_advisory_estimate_only():
    response = client.post("/v1/risk/position-size", json={
        "equity": 100_000_000, "entry": 3000, "stop_loss": 2990,
        "contract_value_per_price_unit": 1, "risk_fraction": 0.01,
    })
    assert response.status_code == 200
    body = response.json()
    assert body["allowed"] is True
    assert body["lots"] == 100_000
    assert body["estimated_loss_at_stop"] == 1_000_000
    assert "execution_enabled" not in body or body["execution_enabled"] is False


def test_position_size_api_blocks_daily_loss_and_drawdown():
    payload = {
        "equity": 100_000_000, "entry": 3000, "stop_loss": 2990,
        "contract_value_per_price_unit": 1,
    }
    daily = client.post("/v1/risk/position-size", json={**payload, "daily_loss_fraction": 0.03})
    drawdown = client.post("/v1/risk/position-size", json={**payload, "drawdown_fraction": 0.08})
    assert daily.status_code == 200 and daily.json()["allowed"] is False
    assert drawdown.status_code == 200 and drawdown.json()["allowed"] is False


def test_trade_plan_api_checks_direction_and_reward_risk():
    valid = client.post("/v1/risk/validate-trade-plan", json={
        "side": "LONG", "entry": 3000, "stop_loss": 2990,
        "take_profit": 3020, "minimum_risk_reward": 1.5,
    })
    assert valid.status_code == 200
    assert valid.json()["valid"] is True
    assert valid.json()["risk_reward"] == 2
    assert valid.json()["execution_enabled"] is False

    invalid = client.post("/v1/risk/validate-trade-plan", json={
        "side": "LONG", "entry": 3000, "stop_loss": 3010,
        "take_profit": 3020,
    })
    assert invalid.status_code == 422


def test_atr_trade_plan_api_builds_levels_without_execution():
    response = client.post("/v1/risk/atr-trade-plan", json={
        "side": "SHORT", "entry": 3000, "atr_value": 10,
        "stop_atr_multiple": 1.5, "reward_risk": 2,
    })
    assert response.status_code == 200
    body = response.json()
    assert body["valid"] is True
    assert body["stop_loss"] == 3015
    assert body["take_profit"] == 2970
    assert body["risk_reward"] == 2
    assert body["execution_enabled"] is False


def test_atr_trade_plan_api_rejects_non_positive_calculated_levels():
    response = client.post("/v1/risk/atr-trade-plan", json={
        "side": "LONG", "entry": 1, "atr_value": 2,
    })
    assert response.status_code == 200
    assert response.json()["valid"] is False
    assert response.json()["execution_enabled"] is False


# Portfolio risk endpoint used by the Android risk calculator.
def test_portfolio_check_allows_position_within_all_limits():
    response = client.post("/v1/risk/portfolio-check", json={
        "equity": 100_000_000, "day_start_equity": 100_000_000,
        "peak_equity": 100_000_000, "proposed_risk_fraction": 0.01,
        "max_open_risk_fraction": 0.02, "max_positions": 3,
        "open_positions": [{"risk_amount": 500_000}],
    })
    assert response.status_code == 200
    body = response.json()
    assert body["allowed"] is True
    assert body["open_risk_amount"] == 500_000
    assert body["proposed_risk_amount"] == 1_000_000
    assert body["aggregate_risk_amount"] == 1_500_000
    assert body["execution_enabled"] is False


def test_portfolio_check_blocks_daily_loss_and_drawdown_limits():
    daily = client.post("/v1/risk/portfolio-check", json={
        "equity": 97_000_000, "day_start_equity": 100_000_000,
        "peak_equity": 100_000_000, "open_positions": [],
    })
    assert daily.status_code == 200
    assert daily.json()["allowed"] is False
    assert daily.json()["daily_loss_fraction"] == 0.03

    drawdown = client.post("/v1/risk/portfolio-check", json={
        "equity": 92_000_000, "day_start_equity": 100_000_000,
        "peak_equity": 100_000_000, "open_positions": [],
    })
    assert drawdown.status_code == 200
    assert drawdown.json()["allowed"] is False
    assert drawdown.json()["drawdown_fraction"] == 0.08


def test_portfolio_check_blocks_excess_aggregate_risk_and_position_count():
    risk = client.post("/v1/risk/portfolio-check", json={
        "equity": 100_000_000, "day_start_equity": 100_000_000,
        "peak_equity": 100_000_000,
        "open_positions": [{"risk_amount": 1_500_000}],
    })
    assert risk.status_code == 200
    assert risk.json()["allowed"] is False
    assert risk.json()["aggregate_risk_amount"] == 2_500_000

    count = client.post("/v1/risk/portfolio-check", json={
        "equity": 100_000_000, "day_start_equity": 100_000_000,
        "peak_equity": 100_000_000,
        "open_positions": [{"risk_amount": 0}, {"risk_amount": 0}, {"risk_amount": 0}],
    })
    assert count.status_code == 200
    assert count.json()["allowed"] is False


def test_portfolio_check_rejects_client_attempt_to_raise_safety_limits():
    response = client.post("/v1/risk/portfolio-check", json={
        "equity": 100_000_000, "day_start_equity": 100_000_000,
        "peak_equity": 100_000_000, "proposed_risk_fraction": 0.05,
        "max_open_risk_fraction": 0.10, "max_positions": 10,
        "open_positions": [],
    })
    assert response.status_code == 422


def test_portfolio_check_rejects_peak_equity_below_current_equity():
    response = client.post("/v1/risk/portfolio-check", json={
        "equity": 101_000_000, "day_start_equity": 100_000_000,
        "peak_equity": 100_000_000, "open_positions": [],
    })
    assert response.status_code == 422
