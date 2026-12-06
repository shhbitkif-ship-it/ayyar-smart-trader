from datetime import datetime, timezone

from app.xauusd_sessions import is_regular_session_open


def utc(year, month, day, hour, minute=0):
    return datetime(year, month, day, hour, minute, tzinfo=timezone.utc)


def test_sunday_open_boundary_tracks_new_york_dst_transition():
    # Before US DST: 18:00 New York is 23:00 UTC.
    assert not is_regular_session_open(utc(2024, 3, 3, 22, 59))
    assert is_regular_session_open(utc(2024, 3, 3, 23, 0))

    # After US DST: 18:00 New York is 22:00 UTC.
    assert not is_regular_session_open(utc(2024, 3, 10, 21, 59))
    assert is_regular_session_open(utc(2024, 3, 10, 22, 0))


def test_friday_close_boundary_tracks_new_york_dst_transition():
    # Before US DST: 17:00 New York is 22:00 UTC.
    assert is_regular_session_open(utc(2024, 3, 8, 21, 59))
    assert not is_regular_session_open(utc(2024, 3, 8, 22, 0))

    # After US DST: 17:00 New York is 21:00 UTC.
    assert is_regular_session_open(utc(2024, 3, 15, 20, 59))
    assert not is_regular_session_open(utc(2024, 3, 15, 21, 0))


def test_daily_break_remains_closed_on_both_sides_of_dst():
    # 17:00-18:00 local New York is the daily break.
    assert not is_regular_session_open(utc(2024, 3, 8, 22, 30))
    # After DST, 17:30 New York is 21:30 UTC.
    assert not is_regular_session_open(utc(2024, 3, 15, 21, 30))
