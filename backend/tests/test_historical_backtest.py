from datetime import datetime, timedelta, timezone

import pytest

from app import historical_backtest
from app.historical_backtest import run_risk_managed_mtf_backtest
from app.schemas import Candle


def _candles(count=208):
    start = datetime(2025, 1, 1, tzinfo=timezone.utc)
    result = []
    for index in range(count):
        result.append(Candle(
            timestamp=start + timedelta(minutes=15 * index),
            open=100.0,
            high=101.0,
            low=99.0,
            close=100.0,
            volume=100.0,
        ))
    return result


def _mock_analysis(monkeypatch, direction, *, fill_high=101.0, fill_low=99.0):
    base = _candles()
    base[206] = base[206].model_copy(update={
        "high": fill_high,
        "low": fill_low,
        "close": (fill_high + fill_low) / 2,
    })
    monkeypatch.setattr(
        historical_backtest,
        "evaluate_historical_multi_timeframe_setups",
        lambda *args, **kwargs: {
            "policy_version": "1.0.0",
            "evaluated_setups": [{"signal_index": 205, "direction": direction}],
            "long_setups": int(direction == "LONG"),
            "short_setups": int(direction == "SHORT"),
            "no_setup": int(direction == "NONE"),
        },
    )
    monkeypatch.setattr(
        historical_backtest,
        "analyze_market_history",
        lambda candles: [{"index": index, "atr14": 2.0} for index in range(len(candles))],
    )
    return base


def _run(base):
    return run_risk_managed_mtf_backtest(
        base,
        [],
        signal_timeframe_minutes=15,
        confirmation_timeframe_minutes=60,
        starting_capital=10000,
        risk_pct=0.5,
        stop_atr_multiple=1.5,
        reward_risk_ratio=2,
        fee_bps=0,
        slippage_bps=0,
        spread_bps=0,
    )


def test_long_signal_enters_next_open_and_hits_take_profit(monkeypatch):
    base = _mock_analysis(monkeypatch, "LONG", fill_high=107.0, fill_low=99.0)
    result = _run(base)
    assert result["closed_trades"] == 1
    trade = result["trades"][0]
    assert trade["entry_time"] == base[206].timestamp.isoformat()
    assert trade["raw_entry_price"] == 100.0
    assert trade["exit_reason"] == "TAKE_PROFIT"
    assert trade["exit_reference_price"] == 106.0
    assert trade["net_pnl"] == pytest.approx(100.0)
    assert result["execution_enabled"] is False


def test_stop_is_assumed_first_when_both_barriers_hit_in_same_candle(monkeypatch):
    base = _mock_analysis(monkeypatch, "LONG", fill_high=107.0, fill_low=96.0)
    result = _run(base)
    trade = result["trades"][0]
    assert trade["exit_reason"] == "STOP_FIRST_BOTH_TOUCHED"
    assert trade["exit_reference_price"] == 97.0
    assert trade["net_pnl"] == pytest.approx(-50.0)


def test_short_direction_uses_symmetric_stop_and_target(monkeypatch):
    base = _mock_analysis(monkeypatch, "SHORT", fill_high=104.0, fill_low=93.0)
    result = _run(base)
    trade = result["trades"][0]
    assert trade["direction"] == "SHORT"
    assert trade["exit_reason"] == "STOP_FIRST_BOTH_TOUCHED"
    assert trade["exit_reference_price"] == 103.0
    assert trade["net_pnl"] == pytest.approx(-50.0)


def test_execution_costs_reduce_net_profit_and_are_reported(monkeypatch):
    base = _mock_analysis(monkeypatch, "LONG", fill_high=107.0, fill_low=99.0)
    result = run_risk_managed_mtf_backtest(
        base, [],
        signal_timeframe_minutes=15,
        confirmation_timeframe_minutes=60,
        fee_bps=10,
        slippage_bps=5,
        spread_bps=6,
    )
    trade = result["trades"][0]
    assert trade["net_pnl"] < trade["gross_pnl"]
    assert result["cost_model"]["total_entry_cost"] > 0
    assert result["cost_model"]["total_exit_cost"] > 0


@pytest.mark.parametrize(
    "kwargs",
    [
        {"risk_pct": 0},
        {"risk_pct": 2.1},
        {"stop_atr_multiple": 0},
        {"reward_risk_ratio": -1},
        {"fee_bps": float("nan")},
        {"spread_bps": 501},
    ],
)
def test_invalid_risk_or_cost_parameters_are_rejected(monkeypatch, kwargs):
    base = _mock_analysis(monkeypatch, "LONG")
    params = dict(
        signal_timeframe_minutes=15,
        confirmation_timeframe_minutes=60,
        starting_capital=10000,
        risk_pct=0.5,
        stop_atr_multiple=1.5,
        reward_risk_ratio=2,
        fee_bps=0,
        slippage_bps=0,
        spread_bps=0,
    )
    params.update(kwargs)
    with pytest.raises(ValueError):
        run_risk_managed_mtf_backtest(base, [], **params)


def test_live_policy_backtest_request_enforces_supported_timeframe_pair():
    from pydantic import ValidationError
    from app.historical_backtest import LivePolicyBacktestRequest

    base = _candles(206)
    confirmation = _candles(205)
    with pytest.raises(ValidationError, match="require 1h confirmation"):
        LivePolicyBacktestRequest(
            signal_candles=base,
            confirmation_candles=confirmation,
            signal_timeframe="15m",
            confirmation_timeframe="1d",
        )


def test_live_policy_backtest_endpoint_is_registered():
    from app.main import app
    assert any(
        getattr(route, "path", None) == "/v1/backtest/live-policy"
        for route in app.routes
    )


def test_bounded_oos_window_ignores_signals_before_and_after_fold(monkeypatch):
    base = _mock_analysis(monkeypatch, "LONG", fill_high=107.0, fill_low=99.0)
    monkeypatch.setattr(
        historical_backtest,
        "evaluate_historical_multi_timeframe_setups",
        lambda *args, **kwargs: {
            "policy_version": "1.0.0",
            "evaluated_setups": [
                {"signal_index": 204, "direction": "LONG"},
                {"signal_index": 205, "direction": "LONG"},
                {"signal_index": 206, "direction": "LONG"},
            ],
            "long_setups": 3,
            "short_setups": 0,
            "no_setup": 0,
        },
    )
    result = run_risk_managed_mtf_backtest(
        base, [],
        signal_timeframe_minutes=15,
        confirmation_timeframe_minutes=60,
        fee_bps=0,
        slippage_bps=0,
        spread_bps=0,
        start_signal_index=205,
        end_signal_index=205,
    )
    assert result["closed_trades"] == 1
    assert result["trades"][0]["entry_time"] == base[206].timestamp.isoformat()
