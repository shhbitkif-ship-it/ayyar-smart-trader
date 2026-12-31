"""Fail-closed AYAR trading-state evaluator.

This module deliberately contains no default weekday or hour assumptions. A
caller must supply an authoritative, instrument-scoped schedule snapshot.
"""
from __future__ import annotations

from datetime import date, datetime, time, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def _aware(value):
    # API payloads commonly carry ISO-8601 timestamps as strings.
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        return None
    return value.astimezone(timezone.utc)


def evaluate_ayar_trading_state(quote: dict | None, schedule: dict | None, *, now: datetime, schedule_verifier=None) -> dict:
    quote = quote if isinstance(quote, dict) else {}
    schedule = schedule if isinstance(schedule, dict) else {}
    blockers = []

    now_utc = _aware(now)
    if now_utc is None:
        blockers.append("EVALUATION_TIME_INVALID")

    # Authority is a trust-boundary decision, not a caller-controlled boolean.
    # Production must inject a verifier backed by an allowlisted official source
    # and validated notice evidence. With no verifier, remain fail-closed.
    try:
        authority_ok = callable(schedule_verifier) and schedule_verifier(schedule) is True
    except Exception:
        authority_ok = False
    if not authority_ok:
        blockers.append("OFFICIAL_SCHEDULE_AUTHORITY_NOT_VERIFIED")
    if str(schedule.get("instrument_code", "")) != "34144395039913458":
        blockers.append("SCHEDULE_INSTRUMENT_ID_MISMATCH")
    for field in ("source", "version", "effective_from", "timezone"):
        if not isinstance(schedule.get(field), str) or not schedule[field].strip():
            blockers.append("SCHEDULE_PROVENANCE_INCOMPLETE")
            break

    retrieved = _aware(schedule.get("retrieved_at"))
    if retrieved is None or now_utc is None:
        blockers.append("SCHEDULE_RETRIEVAL_TIMESTAMP_INVALID")
    elif (now_utc - retrieved).total_seconds() < -30 or (now_utc - retrieved).total_seconds() > 7 * 86400:
        blockers.append("SCHEDULE_STALE_OR_FUTURE_DATED")

    # Do not parse a timezone until the required schedule metadata exists.
    # An absent schedule must return UNKNOWN rather than raising from ZoneInfo("").
    if blockers:
        return {
            "status": "UNKNOWN", "decision": "WAIT", "reason_codes": sorted(set(blockers)),
            "signal_eligible": False, "execution_enabled": False,
        }

    try:
        tz = ZoneInfo(schedule["timezone"])
    except (ZoneInfoNotFoundError, TypeError, ValueError):
        return {
            "status": "UNKNOWN", "decision": "WAIT",
            "reason_codes": ["SCHEDULE_TIMEZONE_INVALID"],
            "signal_eligible": False, "execution_enabled": False,
        }

    if quote.get("source") != "TSETMC" or quote.get("status") != "LIVE":
        blockers.append("LIVE_TSETMC_QUOTE_UNAVAILABLE")
    if str(quote.get("instrument_code", "")) != "34144395039913458":
        blockers.append("QUOTE_INSTRUMENT_ID_MISMATCH")
    quote_time = _aware(quote.get("timestamp"))
    if quote_time is None or now_utc is None or not 0 <= (now_utc - quote_time).total_seconds() <= 180:
        blockers.append("QUOTE_TIMESTAMP_STALE_OR_INVALID")
    market_state = quote.get("market_state")
    if not isinstance(market_state, str) or "مجاز" not in market_state or any(
        token in market_state for token in ("ممنوع", "متوقف", "تعلیق")
    ):
        blockers.append("INSTRUMENT_NOT_CONFIRMED_TRADABLE")

    # A stale or otherwise invalid quote must never be classified as OPEN/CLOSED
    # from the schedule alone; market state is unknown without a valid live quote.
    if blockers:
        return {
            "status": "UNKNOWN", "decision": "WAIT",
            "reason_codes": sorted(set(blockers)),
            "signal_eligible": False, "execution_enabled": False,
        }

    try:
        local_now = now_utc.astimezone(tz)
        effective_from = date.fromisoformat(schedule["effective_from"])
        effective_to = date.fromisoformat(schedule["effective_to"]) if schedule.get("effective_to") else None
        holidays = set(schedule.get("holidays", []))
        sessions = schedule.get("sessions")
        if not isinstance(sessions, list) or not sessions:
            raise ValueError("sessions")
        if local_now.date() < effective_from or (effective_to and local_now.date() > effective_to):
            raise ValueError("effective")
        if local_now.date().isoformat() in holidays:
            return {"status": "CLOSED", "decision": "WAIT", "reason_codes": ["OFFICIAL_HOLIDAY"],
                    "signal_eligible": False, "execution_enabled": False}
        matched = False
        for item in sessions:
            if not isinstance(item, dict):
                raise ValueError("session")
            day = item.get("weekday")
            start = time.fromisoformat(item["start"])
            end = time.fromisoformat(item["end"])
            if isinstance(day, bool) or not isinstance(day, int) or not 0 <= day <= 6 or end <= start:
                raise ValueError("session")
            if local_now.weekday() == day and start <= local_now.time().replace(tzinfo=None) < end:
                matched = True
                break
    except (KeyError, TypeError, ValueError):
        return {"status": "UNKNOWN", "decision": "WAIT", "reason_codes": ["SCHEDULE_SCHEMA_OR_EFFECTIVE_DATE_INVALID"],
                "signal_eligible": False, "execution_enabled": False}

    return {
        "status": "OPEN" if matched else "CLOSED",
        "decision": "WAIT",
        "reason_codes": [] if matched else ["OUTSIDE_DECLARED_SESSION"],
        "signal_eligible": False,
        "execution_enabled": False,
        "as_of": now_utc.isoformat(),
        "schedule_version": schedule["version"],
        "schedule_source": schedule["source"],
    }
