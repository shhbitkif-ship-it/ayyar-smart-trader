from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from app.session_calendar import (
    SessionCalendar,
    SessionInterval,
    validate_session_calendar,
)

TEHRAN = ZoneInfo("Asia/Tehran")
NOW = datetime(2026, 12, 25, 12, 0, tzinfo=timezone.utc)
START = datetime(2026, 12, 25, 9, 0, tzinfo=TEHRAN)
END = datetime(2026, 12, 25, 12, 0, tzinfo=TEHRAN)


def calendar(intervals=None, retrieved_at=None):
    return SessionCalendar(
        timezone_name="Asia/Tehran",
        source="OFFICIAL_EXCHANGE_CALENDAR",
        version="test-version",
        retrieved_at=retrieved_at or NOW - timedelta(hours=1),
        sessions=intervals if intervals is not None else [SessionInterval(START, END)],
    )


def candle(at):
    return {"timestamp": at.isoformat(), "open": 100, "high": 101, "low": 99, "close": 100, "volume": 10}


def test_missing_calendar_fails_closed():
    reason, indices = validate_session_calendar([candle(START)], None, now=NOW)
    assert reason == "SESSION_CALENDAR_MISSING"
    assert indices == []


def test_valid_five_minute_candles_inside_declared_session():
    reason, indices = validate_session_calendar(
        [candle(START), candle(START + timedelta(minutes=5))],
        calendar(), now=NOW,
    )
    assert reason is None
    assert indices == [0, 0]


def test_rejects_candle_outside_session_and_end_boundary():
    reason, _ = validate_session_calendar([candle(END - timedelta(minutes=5))], calendar(), now=NOW)
    assert reason is None
    reason, _ = validate_session_calendar([candle(END)], calendar(), now=NOW)
    assert reason == "CANDLE_OUTSIDE_DECLARED_SESSION"


def test_rejects_missing_bar_inside_continuous_session():
    reason, _ = validate_session_calendar(
        [candle(START), candle(START + timedelta(minutes=10))],
        calendar(), now=NOW,
    )
    assert reason == "MISSING_CANDLE_INSIDE_CONTINUOUS_SESSION"


def test_rejects_off_grid_or_unparseable_candle_timestamp():
    reason, _ = validate_session_calendar(
        [candle(START + timedelta(minutes=1))], calendar(), now=NOW,
    )
    assert reason == "CANDLE_NOT_ALIGNED_TO_SESSION_BAR_GRID"
    reason, _ = validate_session_calendar([{"timestamp": "not-a-date"}], calendar(), now=NOW)
    assert reason == "CANDLE_TIMESTAMP_INVALID"


def test_rejects_stale_or_future_calendar_snapshot():
    stale = calendar(retrieved_at=NOW - timedelta(days=8))
    reason, _ = validate_session_calendar([], stale, now=NOW)
    assert reason == "SESSION_CALENDAR_STALE_OR_FUTURE_DATED"
    future = calendar(retrieved_at=NOW + timedelta(minutes=2))
    reason, _ = validate_session_calendar([], future, now=NOW)
    assert reason == "SESSION_CALENDAR_STALE_OR_FUTURE_DATED"


def test_rejects_overlapping_session_intervals():
    second = SessionInterval(START + timedelta(hours=2), END + timedelta(hours=1))
    reason, _ = validate_session_calendar([], calendar([SessionInterval(START, END), second]), now=NOW)
    assert reason == "SESSION_INTERVALS_OVERLAP"


def test_rejects_timezone_naive_session_boundaries():
    naive = SessionInterval(
        datetime(2026, 12, 25, 9, 0),
        datetime(2026, 12, 25, 12, 0),
    )
    reason, _ = validate_session_calendar([], calendar([naive]), now=NOW)
    assert reason == "SESSION_INTERVAL_TIMEZONE_INVALID"


def test_rejects_calendar_without_provenance():
    incomplete = SessionCalendar(
        timezone_name="Asia/Tehran", source="", version="v1",
        retrieved_at=NOW, sessions=[SessionInterval(START, END)],
    )
    reason, _ = validate_session_calendar([], incomplete, now=NOW)
    assert reason == "SESSION_CALENDAR_PROVENANCE_INCOMPLETE"
