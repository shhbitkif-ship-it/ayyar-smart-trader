from datetime import datetime, timezone

import pytest

from app.xauusd_sessions import classify_gap_window


def test_weekend_gap_classified_outside_base_session_but_not_admitted():
    previous = datetime(2024, 1, 5, 21, 45, tzinfo=timezone.utc)
    current = datetime(2024, 1, 7, 23, 0, tzinfo=timezone.utc)
    assert classify_gap_window(previous, current, 15) == "outside_regular_session"


def test_gap_that_contains_open_market_candles_is_flagged():
    previous = datetime(2024, 1, 8, 12, 0, tzinfo=timezone.utc)
    current = datetime(2024, 1, 8, 13, 0, tzinfo=timezone.utc)
    assert classify_gap_window(previous, current, 15) == "overlaps_regular_session"


def test_gap_during_daily_break_is_outside_base_session():
    previous = datetime(2024, 1, 8, 21, 45, tzinfo=timezone.utc)
    current = datetime(2024, 1, 8, 23, 0, tzinfo=timezone.utc)
    assert classify_gap_window(previous, current, 15) == "outside_regular_session"


def test_gap_rejects_naive_or_unaligned_endpoints():
    with pytest.raises(ValueError):
        classify_gap_window(datetime(2024, 1, 8, 12), datetime(2024, 1, 8, 13, tzinfo=timezone.utc), 15)
    with pytest.raises(ValueError):
        classify_gap_window(datetime(2024, 1, 8, 12, tzinfo=timezone.utc), datetime(2024, 1, 8, 13, 7, tzinfo=timezone.utc), 15)
