from datetime import datetime, timedelta, timezone

from app.market_analysis import analyze_market_history
from app.schemas import Candle


def _candles(count: int):
    start = datetime(2025, 1, 1, tzinfo=timezone.utc)
    values = []
    price = 2600.0
    for index in range(count):
        # Deterministic mixed trend/oscillation keeps all OHLC values valid.
        price += 0.18 if index % 17 < 11 else -0.07
        values.append(Candle(
            timestamp=start + timedelta(minutes=index),
            open=price - 0.03,
            high=price + 0.25,
            low=price - 0.25,
            close=price,
            volume=100.0,
        ))
    return values


def test_shared_market_analysis_produces_per_close_snapshots():
    candles = _candles(230)
    snapshots = analyze_market_history(candles)
    assert len(snapshots) == 230 - 204
    latest = snapshots[-1]
    assert latest["index"] == 229
    assert latest["ema20"] > 0
    assert latest["ema50"] > 0
    assert latest["ema100"] > 0
    assert latest["ema200"] > 0
    assert 0 <= latest["rsi14"] <= 100
    assert latest["atr14"] is not None
    assert latest["trend"] in {"BULLISH", "BEARISH", "SIDEWAYS", "UNKNOWN"}


def test_market_snapshot_is_invariant_to_appended_future_candles():
    candles = _candles(260)
    prefix_snapshot = analyze_market_history(candles[:230])[-1]
    full_snapshots = analyze_market_history(candles)
    same_timestamp_snapshot = next(
        item for item in full_snapshots
        if item["timestamp"] == prefix_snapshot["timestamp"]
    )
    fields = (
        "ema20", "ema50", "ema100", "ema200", "rsi14", "atr14",
        "trend", "trend_strength", "momentum_state", "signal_quality",
        "volatility_pct", "trend_spread_pct", "trend_slope_pct",
    )
    assert {key: prefix_snapshot[key] for key in fields} == {
        key: same_timestamp_snapshot[key] for key in fields
    }


def test_market_analysis_rejects_non_chronological_or_naive_history():
    candles = _candles(230)
    swapped = list(candles)
    swapped[10], swapped[11] = swapped[11], swapped[10]
    try:
        analyze_market_history(swapped)
    except ValueError as exc:
        assert "strictly increasing" in str(exc)
    else:
        raise AssertionError("out-of-order history must be rejected")

    naive = list(candles)
    naive[0] = naive[0].model_copy(update={
        "timestamp": naive[0].timestamp.replace(tzinfo=None)
    })
    try:
        analyze_market_history(naive)
    except ValueError as exc:
        assert "timezone-aware" in str(exc)
    else:
        raise AssertionError("naive timestamps must be rejected")
