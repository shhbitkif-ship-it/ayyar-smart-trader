from datetime import datetime, timedelta, timezone
import math
import pytest

from app.schemas import Candle
from app.independent_analysts import (
    analyze_market, analyze_trend, analyze_momentum, analyze_volatility, analyze_volume,
)


def candles(count=220, volume=True, slope=0.2, wick=0.3):
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    rows = []
    previous = 2500.0
    for i in range(count):
        close = 2500 + i * slope + math.sin(i * 0.4)
        rows.append(Candle(
            timestamp=start + timedelta(minutes=i),
            open=previous,
            high=max(previous, close) + wick,
            low=min(previous, close) - wick,
            close=close,
            volume=(100.0 if volume else None),
        ))
        previous = close
    return rows


def test_independent_analysts_return_separate_diagnostics():
    result = analyze_market(candles())
    assert [item["analyst"] for item in result["analysts"]] == [
        "trend", "momentum", "volatility", "volume"
    ]
    assert result["status"] == "RESEARCH_ONLY"
    assert result["decision_eligible"] is False
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False


def test_insufficient_history_fails_closed():
    result = analyze_market(candles(30))
    assert result["consensus"] == "WAIT"
    assert result["status"] == "INSUFFICIENT_OR_UNAVAILABLE"


def test_missing_volume_is_not_treated_as_zero_or_normal():
    result = analyze_volume(candles(volume=False))
    assert result["status"] == "UNAVAILABLE"
    assert result["opinion"] == "UNKNOWN"


def test_high_volatility_blocks_directional_watch():
    result = analyze_market(candles(wick=80))
    assert result["analysts"][2]["regime"] == "HIGH"
    assert result["consensus"] == "WAIT"


def test_invalid_ohlc_is_rejected():
    rows = candles()
    rows[-1] = rows[-1].model_copy(update={"high": rows[-1].low - 1})
    with pytest.raises(ValueError, match="inconsistent OHLC"):
        analyze_trend(rows)


@pytest.mark.parametrize("bad_open", [float("nan"), float("inf"), 0.0, -1.0])
def test_non_finite_or_non_positive_open_is_rejected(bad_open):
    rows = candles()
    rows[-1] = rows[-1].model_copy(update={"open": bad_open})
    with pytest.raises(ValueError, match="finite positive OHLC"):
        analyze_trend(rows)


def test_directional_consensus_never_emits_trade_actions():
    result = analyze_market(candles())
    assert result["consensus"] in {"WAIT", "WATCH_LONG", "WATCH_SHORT"}
    assert result["consensus"] not in {"BUY", "SELL"}
