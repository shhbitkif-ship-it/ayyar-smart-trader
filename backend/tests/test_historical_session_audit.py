from datetime import datetime, timedelta, timezone

import pytest

from app.historical_session_audit import audit_session_candles
from app.schemas import Candle


def candle(stamp, price=3000):
    return Candle(timestamp=stamp, open=price, high=price, low=price, close=price)


def test_audit_counts_flat_runs_without_removing_candles():
    start = datetime(2024, 1, 8, 15, 0, tzinfo=timezone.utc)
    candles = [
        candle(start), candle(start + timedelta(hours=1)),
        Candle(timestamp=start + timedelta(hours=2), open=3001, high=3003, low=2999, close=3002),
        candle(start + timedelta(hours=3)),
    ]
    result = audit_session_candles(candles, "h1")
    assert result["candle_count"] == 4
    assert result["flat_candle_count"] == 3
    assert result["flat_run_count"] == 2
    assert result["max_flat_run_candles"] == 2
    assert result["candles_removed"] == 0
    assert result["interpolation_applied"] is False
    assert result["backtest_eligible"] is False


def test_audit_separates_weekend_flat_run_from_regular_session():
    start = datetime(2024, 1, 13, 12, 0, tzinfo=timezone.utc)
    result = audit_session_candles([candle(start), candle(start + timedelta(hours=1))], "h1")
    assert result["outside_base_session_count"] == 2
    assert result["flat_runs"][0]["base_session_class"] == "outside_base_session"
    assert result["flat_runs"][0]["classification"] == "outside_base_session_consistent_with_closure"
    assert result["flat_runs"][0]["requires_review"] is False


def test_long_in_session_flat_run_is_flagged_for_review():
    start = datetime(2024, 1, 8, 10, 0, tzinfo=timezone.utc)
    result = audit_session_candles([candle(start + timedelta(hours=i)) for i in range(3)], "h1")
    assert result["in_session_long_flat_run_count"] == 1
    assert result["flat_runs"][0]["classification"] == "in_session_flat_run_requires_review"
    assert result["flat_runs"][0]["requires_review"] is True
    assert result["candles_removed"] == 0


def test_timestamp_gap_splits_flat_runs():
    start = datetime(2024, 1, 8, 10, 0, tzinfo=timezone.utc)
    result = audit_session_candles([candle(start), candle(start + timedelta(hours=2))], "h1")
    assert result["flat_run_count"] == 2


def test_audit_requires_aware_timestamps():
    with pytest.raises(ValueError):
        audit_session_candles([candle(datetime(2024, 1, 8, 12, 0))], "h1")


def test_audit_rejects_duplicate_or_descending_timestamps():
    start = datetime(2024, 1, 8, 12, 0, tzinfo=timezone.utc)
    with pytest.raises(ValueError):
        audit_session_candles([candle(start), candle(start)], "h1")
    with pytest.raises(ValueError):
        audit_session_candles([candle(start + timedelta(hours=1)), candle(start)], "h1")


def test_audit_rejects_unsupported_timeframe():
    with pytest.raises(ValueError):
        audit_session_candles([], "m5")


def test_audit_rejects_interval_misaligned_timestamps():
    start = datetime(2024, 1, 8, 12, 30, tzinfo=timezone.utc)
    with pytest.raises(ValueError):
        audit_session_candles([candle(start)], "h1")
