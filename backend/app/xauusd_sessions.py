"""Conservative XAUUSD base-session calendar.

This module describes Dukascopy's published regular precious-metals schedule only.
It deliberately does not model US holidays, exceptional closures, outages, or
provider-specific deviations. It is NOT wired into dataset admission: a scheduled
closure may explain a gap, but cannot by itself prove that a downloaded dataset is
complete or backtest-eligible.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

NEW_YORK = ZoneInfo("America/New_York")
CALENDAR_VERSION = "dukascopy-xauusd-base-session-v1"
SOURCE_URL = "https://wiki.dukascopy.com/en/manuals/jforex4-desktop/trading-sessions"


def is_regular_session_open(timestamp: datetime) -> bool:
    """Return whether a UTC-aware instant falls in the published weekly base session.

    Regular schedule in America/New_York:
    - Sunday opens at 18:00
    - Monday through Thursday: 00:00-17:00 and 18:00-24:00
    - Friday closes at 17:00
    - Daily break: 17:00-18:00
    - Saturday closed

    US holiday exceptions and special trading notices are intentionally unknown.
    """
    if timestamp.tzinfo is None or timestamp.utcoffset() is None:
        raise ValueError("timestamp must be timezone-aware")
    local = timestamp.astimezone(NEW_YORK)
    weekday = local.weekday()  # Monday=0 ... Sunday=6
    minute_of_day = local.hour * 60 + local.minute

    if weekday == 5:  # Saturday
        return False
    if weekday == 6:  # Sunday
        return minute_of_day >= 18 * 60
    if weekday == 4:  # Friday
        return minute_of_day < 17 * 60
    return minute_of_day < 17 * 60 or minute_of_day >= 18 * 60


def classify_gap_window(previous: datetime, current: datetime, interval_minutes: int) -> str:
    """Classify missing candle opens against the base weekly session, never admission."""
    if interval_minutes <= 0:
        raise ValueError("interval_minutes must be positive")
    if previous.tzinfo is None or previous.utcoffset() is None:
        raise ValueError("previous must be timezone-aware")
    if current.tzinfo is None or current.utcoffset() is None:
        raise ValueError("current must be timezone-aware")
    previous_utc = previous.astimezone(timezone.utc)
    current_utc = current.astimezone(timezone.utc)
    step = timedelta(minutes=interval_minutes)
    if current_utc <= previous_utc or (current_utc - previous_utc).total_seconds() % step.total_seconds():
        raise ValueError("gap endpoints must be increasing and interval-aligned")
    cursor = previous_utc + step
    while cursor < current_utc:
        if is_regular_session_open(cursor):
            return "overlaps_regular_session"
        cursor += step
    return "outside_regular_session"


def session_calendar_metadata() -> dict:
    """Return explicit provenance and limitations for audit manifests."""
    return {
        "calendar_version": CALENDAR_VERSION,
        "timezone": "America/New_York",
        "source_url": SOURCE_URL,
        "scope": "regular weekly XAUUSD precious-metals session only",
        "holiday_calendar_included": False,
        "exceptional_closures_included": False,
        "dataset_admission_enabled": False,
    }
