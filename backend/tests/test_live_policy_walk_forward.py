from datetime import datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from app import live_policy_walk_forward as walk_forward
from app.live_policy_walk_forward import (
    LivePolicyWalkForwardRequest,
    run_live_policy_walk_forward,
)
from app.schemas import Candle


def _candles(count):
    start = datetime(2025, 1, 1, tzinfo=timezone.utc)
    return [
        Candle(
            timestamp=start + timedelta(minutes=15 * index),
            open=100.0,
            high=101.0,
            low=99.0,
            close=100.0,
            volume=100.0,
        )
        for index in range(count)
    ]


def test_walk_forward_uses_expanding_prefix_and_non_overlapping_oos_windows(monkeypatch):
    base = _candles(246)
    captured = []

    def fake_simulator(signal_history, confirmation_history, **kwargs):
        captured.append((len(signal_history), kwargs["start_signal_index"], kwargs["end_signal_index"]))
        starting = kwargs["starting_capital"]
        return {
            "final_equity": starting * 1.01,
            "closed_trades": 0,
            "win_rate_pct": 0.0,
            "profit_factor": None,
            "max_drawdown_pct": 0.0,
            "cost_model": {"total_entry_cost": 0.0, "total_exit_cost": 0.0},
            "trades": [],
        }

    monkeypatch.setattr(walk_forward, "run_risk_managed_mtf_backtest", fake_simulator)
    result = run_live_policy_walk_forward(
        base,
        [],
        signal_timeframe_minutes=15,
        confirmation_timeframe_minutes=60,
        initial_train_size=206,
        test_size=20,
        starting_capital=10000,
    )

    assert captured == [(226, 205, 224), (246, 225, 244)]
    assert result["fold_count"] == 2
    assert result["folds"][0]["starting_equity"] == 10000
    assert result["folds"][1]["starting_equity"] == pytest.approx(10100)
    assert result["final_equity"] == pytest.approx(10201)
    assert result["parameter_optimization"] is False
    assert result["execution_enabled"] is False
    assert result["mean_fold_return_pct"] == pytest.approx(1.0)
    assert result["median_fold_return_pct"] == pytest.approx(1.0)
    assert result["worst_fold_return_pct"] == pytest.approx(1.0)
    assert result["out_of_sample_candles"] == 40
    assert result["unused_tail_candles"] == 0


def test_walk_forward_rejects_insufficient_number_of_test_windows():
    with pytest.raises(ValueError, match="two complete"):
        run_live_policy_walk_forward(
            _candles(245),
            [],
            signal_timeframe_minutes=15,
            confirmation_timeframe_minutes=60,
            initial_train_size=206,
            test_size=20,
        )


def test_walk_forward_request_requires_matching_timeframes_and_two_windows():
    base = _candles(246)
    confirmation = _candles(205)
    with pytest.raises(ValidationError, match="require 1h confirmation"):
        LivePolicyWalkForwardRequest(
            signal_candles=base,
            confirmation_candles=confirmation,
            signal_timeframe="15m",
            confirmation_timeframe="1d",
        )


def test_walk_forward_endpoint_is_registered():
    from app.main import app

    assert any(
        getattr(route, "path", None) == "/v1/backtest/live-policy-walk-forward"
        for route in app.routes
    )
