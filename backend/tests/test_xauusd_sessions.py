from datetime import datetime, timezone

import pytest

from app.xauusd_sessions import (
    CALENDAR_VERSION,
    is_regular_session_open,
    session_calendar_metadata,
)


def test_winter_daily_break_uses_new_york_dst_rules():
    assert is_regular_session_open(datetime(2024, 1, 8, 21, 59, tzinfo=timezone.utc))
    assert not is_regular_session_open(datetime(2024, 1, 8, 22, 30, tzinfo=timezone.utc))
    assert is_regular_session_open(datetime(2024, 1, 8, 23, 0, tzinfo=timezone.utc))


def test_summer_daily_break_uses_new_york_dst_rules():
    assert is_regular_session_open(datetime(2024, 7, 8, 20, 59, tzinfo=timezone.utc))
    assert not is_regular_session_open(datetime(2024, 7, 8, 21, 30, tzinfo=timezone.utc))
    assert is_regular_session_open(datetime(2024, 7, 8, 22, 0, tzinfo=timezone.utc))


def test_weekly_open_and_close_boundaries():
    assert not is_regular_session_open(datetime(2024, 1, 7, 22, 59, tzinfo=timezone.utc))
    assert is_regular_session_open(datetime(2024, 1, 7, 23, 0, tzinfo=timezone.utc))
    assert not is_regular_session_open(datetime(2024, 1, 13, 12, 0, tzinfo=timezone.utc))


def test_naive_timestamps_are_rejected():
    with pytest.raises(ValueError):
        is_regular_session_open(datetime(2024, 1, 8, 12, 0))


def test_metadata_does_not_claim_holiday_or_admission_coverage():
    metadata = session_calendar_metadata()
    assert metadata["calendar_version"] == CALENDAR_VERSION
    assert metadata["holiday_calendar_included"] is False
    assert metadata["exceptional_closures_included"] is False
    assert metadata["dataset_admission_enabled"] is False
