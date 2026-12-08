from datetime import datetime, timedelta, timezone

import pytest

from app.historical_setups import (
    evaluate_historical_multi_timeframe_setups,
    evaluate_historical_setup,
)
from app.schemas import Candle


def _series(count: int, start: datetime, step_minutes: int, drift: float):
    candles = []
    price = 2400.0
    for index in range(count):
        price += drift if index % 19 < 12 else -drift * 0.35
        candles.append(Candle(
            timestamp=start + timedelta(minutes=index * step_minutes),
            open=price - 0.02,
            high=price + 0.30,
            low=price - 0.30,
            close=price,
            volume=100.0,
        ))
    return candles


def _histories(signal_count=230):
    confirmation_start = datetime(2025, 1, 1, tzinfo=timezone.utc)
    confirmation = _series(270, confirmation_start, 60, 0.35)
    signal_start = confirmation_start + timedelta(hours=205)
    signal = _series(signal_count, signal_start, 15, 0.12)
    return signal, confirmation


@pytest.mark.parametrize(
    "signal,confirmation,expected",
    [
        (
            {"trend": "BULLISH", "signal_quality": "GOOD", "rsi14": 60},
            {"ema20": 105, "ema50": 100},
            "LONG",
        ),
        (
            {"trend": "BEARISH", "signal_quality": "GOOD", "rsi14": 40},
            {"ema20": 95, "ema50": 100},
            "SHORT",
        ),
        (
            {"trend": "BULLISH", "signal_quality": "WEAK", "rsi14": 60},
            {"ema20": 105, "ema50": 100},
            "NONE",
        ),
        (
            {"trend": "BULLISH", "signal_quality": "GOOD", "rsi14": 72},
            {"ema20": 105, "ema50": 100},
            "NONE",
        ),
    ],
)
def test_historical_setup_uses_exact_shared_live_policy(signal, confirmation, expected):
    assert evaluate_historical_setup(
        signal_snapshot=signal,
        confirmation_snapshot=confirmation,
    ) == expected


def test_historical_mtf_evaluator_uses_only_completed_confirmation_candles():
    signal, confirmation = _histories()
    result = evaluate_historical_multi_timeframe_setups(
        signal, confirmation,
        signal_timeframe_minutes=15,
        confirmation_timeframe_minutes=60,
    )
    assert result["execution_enabled"] is False
    assert result["policy_version"] == "1.0.0"
    assert result["evaluated_setups"]
    for item in result["evaluated_setups"]:
        if item["confirmation_candle_open_time"] is not None:
            confirmation_open = datetime.fromisoformat(item["confirmation_candle_open_time"])
            signal_close = datetime.fromisoformat(item["signal_close_time"])
            assert confirmation_open + timedelta(hours=1) <= signal_close
        assert item["fill_status"] == "REFERENCE_ONLY_NOT_SIMULATED"
        assert datetime.fromisoformat(item["next_candle_open_time"]) >= datetime.fromisoformat(item["signal_close_time"])


def test_historical_mtf_results_are_invariant_to_future_base_candles():
    signal, confirmation = _histories(235)
    prefix = evaluate_historical_multi_timeframe_setups(
        signal[:225], confirmation,
        signal_timeframe_minutes=15,
        confirmation_timeframe_minutes=60,
    )
    full = evaluate_historical_multi_timeframe_setups(
        signal, confirmation,
        signal_timeframe_minutes=15,
        confirmation_timeframe_minutes=60,
    )
    assert prefix["evaluated_setups"] == full["evaluated_setups"][:len(prefix["evaluated_setups"])]


def test_historical_mtf_rejects_bad_timeframes_and_unsorted_history():
    signal, confirmation = _histories()
    with pytest.raises(ValueError, match="positive integer"):
        evaluate_historical_multi_timeframe_setups(
            signal, confirmation,
            signal_timeframe_minutes=True,
            confirmation_timeframe_minutes=60,
        )
    broken = list(signal)
    broken[3], broken[4] = broken[4], broken[3]
    with pytest.raises(ValueError, match="strictly increasing"):
        evaluate_historical_multi_timeframe_setups(
            broken, confirmation,
            signal_timeframe_minutes=15,
            confirmation_timeframe_minutes=60,
        )


def test_historical_mtf_rejects_overlapping_signal_candles():
    signal, confirmation = _histories()
    signal[10] = signal[10].model_copy(update={
        "timestamp": signal[9].timestamp + timedelta(minutes=5)
    })
    with pytest.raises(ValueError, match="overlap"):
        evaluate_historical_multi_timeframe_setups(
            signal, confirmation,
            signal_timeframe_minutes=15,
            confirmation_timeframe_minutes=60,
        )
