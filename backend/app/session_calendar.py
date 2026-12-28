"""Explicit, provenance-bearing exchange session calendar validation.

No exchange hours or holidays are assumed. Callers must supply an authoritative
calendar snapshot; missing or ambiguous calendar data fails closed.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Sequence
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

BAR_SIZE = timedelta(minutes=5)
MAX_CALENDAR_AGE = timedelta(days=7)
FUTURE_TOLERANCE = timedelta(seconds=30)


@dataclass(frozen=True)
class SessionInterval:
    start: datetime
    end: datetime


@dataclass(frozen=True)
class SessionCalendar:
    timezone_name: str
    source: str
    version: str
    retrieved_at: datetime
    sessions: Sequence[SessionInterval]


def _candle_timestamp(candle: Any) -> datetime | None:
    raw = candle.get("timestamp") if isinstance(candle, dict) else getattr(candle, "timestamp", None)
    if isinstance(raw, str):
        try:
            raw = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except ValueError:
            return None
    if not isinstance(raw, datetime) or raw.tzinfo is None or raw.utcoffset() is None:
        return None
    return raw.astimezone(timezone.utc)


def validate_session_calendar(
    candles: Sequence[Any],
    calendar: SessionCalendar | None,
    *,
    now: datetime,
) -> tuple[str | None, list[int]]:
    """Return (blocking reason, session index per candle).

    Intervals are start-inclusive/end-exclusive. Candle timestamps are bar-open
    times. Every accepted candle must fit wholly inside exactly one declared
    session and align to its five-minute grid. No gaps are synthesized.
    """
    if calendar is None:
        return "SESSION_CALENDAR_MISSING", []
    if not isinstance(calendar.timezone_name, str) or not calendar.timezone_name.strip():
        return "SESSION_CALENDAR_PROVENANCE_INCOMPLETE", []
    if not isinstance(calendar.source, str) or not calendar.source.strip():
        return "SESSION_CALENDAR_PROVENANCE_INCOMPLETE", []
    if not isinstance(calendar.version, str) or not calendar.version.strip():
        return "SESSION_CALENDAR_PROVENANCE_INCOMPLETE", []
    if not isinstance(calendar.retrieved_at, datetime):
        return "SESSION_CALENDAR_PROVENANCE_INCOMPLETE", []
    if not isinstance(calendar.sessions, Sequence) or isinstance(calendar.sessions, (str, bytes)) or not calendar.sessions:
        return "SESSION_CALENDAR_PROVENANCE_INCOMPLETE", []
    try:
        exchange_tz = ZoneInfo(calendar.timezone_name)
    except (ZoneInfoNotFoundError, TypeError):
        return "SESSION_CALENDAR_TIMEZONE_INVALID", []
    if not isinstance(now, datetime) or now.tzinfo is None or now.utcoffset() is None:
        return "EVALUATION_TIME_MUST_BE_TIMEZONE_AWARE", []
    retrieved = calendar.retrieved_at
    if retrieved.tzinfo is None or retrieved.utcoffset() is None:
        return "SESSION_CALENDAR_TIMESTAMP_INVALID", []
    age = now.astimezone(timezone.utc) - retrieved.astimezone(timezone.utc)
    if age < -FUTURE_TOLERANCE or age > MAX_CALENDAR_AGE:
        return "SESSION_CALENDAR_STALE_OR_FUTURE_DATED", []

    normalized: list[tuple[datetime, datetime]] = []
    try:
        for interval in calendar.sessions:
            start, end = interval.start, interval.end
            if not isinstance(start, datetime) or not isinstance(end, datetime):
                return "SESSION_CALENDAR_MALFORMED", []
            if start.tzinfo is None or start.utcoffset() is None or end.tzinfo is None or end.utcoffset() is None:
                return "SESSION_INTERVAL_TIMEZONE_INVALID", []
            # Require interval boundaries to carry the declared exchange zone.
            if start.astimezone(exchange_tz).utcoffset() != start.utcoffset() or end.astimezone(exchange_tz).utcoffset() != end.utcoffset():
                return "SESSION_INTERVAL_NOT_IN_DECLARED_TIMEZONE", []
            start_utc, end_utc = start.astimezone(timezone.utc), end.astimezone(timezone.utc)
            if end_utc <= start_utc:
                return "SESSION_INTERVAL_INVALID", []
            normalized.append((start_utc, end_utc))
    except (AttributeError, TypeError, ValueError):
        return "SESSION_CALENDAR_MALFORMED", []

    normalized.sort(key=lambda item: item[0])
    for index in range(1, len(normalized)):
        if normalized[index][0] < normalized[index - 1][1]:
            return "SESSION_INTERVALS_OVERLAP", []

    indices: list[int] = []
    previous_ts: datetime | None = None
    previous_session: int | None = None
    for candle in candles:
        ts = _candle_timestamp(candle)
        if ts is None:
            return "CANDLE_TIMESTAMP_INVALID", []
        close_time = ts + BAR_SIZE
        matches = [
            i for i, (start, end) in enumerate(normalized)
            if start <= ts and close_time <= end
        ]
        if len(matches) != 1:
            return "CANDLE_OUTSIDE_DECLARED_SESSION", []
        session_index = matches[0]
        start, _ = normalized[session_index]
        if (ts - start) % BAR_SIZE != timedelta(0):
            return "CANDLE_NOT_ALIGNED_TO_SESSION_BAR_GRID", []
        if previous_ts is not None:
            if ts <= previous_ts:
                return "CANDLE_TIMESTAMPS_MUST_BE_STRICTLY_INCREASING", []
            if session_index == previous_session and ts - previous_ts != BAR_SIZE:
                return "MISSING_CANDLE_INSIDE_CONTINUOUS_SESSION", []
        indices.append(session_index)
        previous_ts, previous_session = ts, session_index
    return None, indices
