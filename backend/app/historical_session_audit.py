"""Session-aware descriptive audit for historical XAUUSD candles.

This module annotates data for research only. It does not remove candles,
fill gaps, or grant backtest/live eligibility. The weekly session calendar is
a base schedule only; holidays and exceptional closures remain unknown.
"""
from __future__ import annotations

from datetime import timedelta, timezone
from typing import Sequence

from .schemas import Candle
from .xauusd_sessions import is_regular_session_open

TIMEFRAME_MINUTES = {"m15": 15, "h1": 60}
LONG_FLAT_RUN_THRESHOLD = 3


def audit_session_candles(candles: Sequence[Candle], timeframe: str) -> dict:
    """Describe base-session membership and contiguous zero-range candle runs."""
    if timeframe not in TIMEFRAME_MINUTES:
        raise ValueError("Unsupported timeframe; expected m15 or h1.")
    interval = timedelta(minutes=TIMEFRAME_MINUTES[timeframe])
    if not candles:
        return {
            "calendar_version": "dukascopy-xauusd-base-session-v1",
            "timeframe": timeframe, "candle_count": 0,
            "inside_base_session_count": 0, "outside_base_session_count": 0,
            "flat_candle_count": 0, "flat_candle_ratio": 0.0,
            "flat_run_count": 0, "max_flat_run_candles": 0,
            "in_session_long_flat_run_count": 0, "flat_runs": [],
            "live_eligible": False, "backtest_eligible": False,
        }

    session_flags, flat_flags = [], []
    previous_timestamp = None
    for candle in candles:
        stamp = candle.timestamp
        if stamp.tzinfo is None or stamp.utcoffset() is None:
            raise ValueError("All candle timestamps must be timezone-aware.")
        if previous_timestamp is not None and stamp <= previous_timestamp:
            raise ValueError("Candle timestamps must be unique and strictly increasing.")
        if stamp.astimezone(timezone.utc).timestamp() % interval.total_seconds() != 0:
            raise ValueError("Candle timestamps must align to the requested UTC interval.")
        previous_timestamp = stamp
        session_flags.append(is_regular_session_open(stamp))
        flat_flags.append(candle.open == candle.high == candle.low == candle.close)

    runs = []
    run_start = run_end = None
    run_length = 0
    run_session = None

    def finish_run():
        if run_length:
            outside = not run_session
            classification = (
                "outside_base_session_consistent_with_closure" if outside
                else "in_session_flat_run_requires_review"
                if run_length >= LONG_FLAT_RUN_THRESHOLD
                else "in_session_short_flat_run"
            )
            runs.append({
                "start_utc": run_start.astimezone(timezone.utc).isoformat(),
                "end_utc": run_end.astimezone(timezone.utc).isoformat(),
                "candles": run_length,
                "base_session_class": "inside_base_session" if run_session else "outside_base_session",
                "classification": classification,
                "requires_review": not outside and run_length >= LONG_FLAT_RUN_THRESHOLD,
            })

    for index, candle in enumerate(candles):
        contiguous = index > 0 and candle.timestamp - candles[index - 1].timestamp == interval
        same_session = index > 0 and session_flags[index] == session_flags[index - 1]
        if flat_flags[index]:
            if run_length and contiguous and same_session and session_flags[index] == run_session:
                run_end = candle.timestamp
                run_length += 1
            else:
                finish_run()
                run_start = run_end = candle.timestamp
                run_length = 1
                run_session = session_flags[index]
        else:
            finish_run()
            run_start = run_end = None
            run_length = 0
            run_session = None
    finish_run()

    flat_count = sum(flat_flags)
    in_session_long_runs = [run for run in runs if run["requires_review"]]
    return {
        "calendar_version": "dukascopy-xauusd-base-session-v1",
        "timezone": "America/New_York",
        "timeframe": timeframe,
        "candle_count": len(candles),
        "inside_base_session_count": sum(session_flags),
        "outside_base_session_count": len(candles) - sum(session_flags),
        "flat_candle_count": flat_count,
        "flat_candle_ratio": flat_count / len(candles),
        "flat_run_count": len(runs),
        "max_flat_run_candles": max((run["candles"] for run in runs), default=0),
        "long_flat_run_threshold_candles": LONG_FLAT_RUN_THRESHOLD,
        "in_session_long_flat_run_count": len(in_session_long_runs),
        "flat_runs": runs[:100],
        "flat_runs_truncated": len(runs) > 100,
        "holiday_calendar_included": False,
        "exceptional_closures_included": False,
        "candles_removed": 0,
        "interpolation_applied": False,
        "live_eligible": False,
        "backtest_eligible": False,
        "note": (
            "Descriptive research annotation only. Outside-base-session is merely "
            "consistent with a scheduled closure and does not prove a holiday; "
            "long in-session flat runs require review. Flat candles are never removed."
        ),
    }
