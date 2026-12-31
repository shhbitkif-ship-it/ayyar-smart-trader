"""AYAR-only, fail-closed technical analysis primitives.

This module deliberately returns WAIT for every input. It is a research diagnostic,
not a live signal source; it does not fetch data, infer missing bars, or create orders.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import math
from typing import Any, Sequence

from .indicators import atr, ema, macd, rsi, vwap
from .instrument_identity import InstrumentIdentity, validate_ayar_identity
from .session_calendar import SessionCalendar, validate_session_calendar


SUPPORTED_TIMEFRAME = "5m"
MIN_CANDLES = 200
MAX_AGE = timedelta(minutes=10)


def _blocked(reason: str, *, count: int = 0) -> dict[str, Any]:
    return {
        "symbol": "AYAR",
        "status": "BLOCKED",
        "decision": "WAIT",
        "candidate_direction": "NONE",
        "reason": reason,
        "candles_used": count,
        "technical_confluence_score": None,
        "score_is_probability": False,
        "signal_eligible": False,
        "execution_enabled": False,
        "entry": None,
        "stop_loss": None,
        "take_profit": None,
    }


def analyze_ayar_candles(
    candles: Sequence[Any],
    *,
    symbol: str = "AYAR",
    timeframe: str = SUPPORTED_TIMEFRAME,
    now: datetime | None = None,
    calendar: SessionCalendar | None = None,
    identity: InstrumentIdentity | None = None,
) -> dict[str, Any]:
    """Analyze verified-shape AYAR 5m candles; always fail closed to WAIT.

    Candle objects must expose timestamp, open, high, low, close, and volume.
    Identity must be supplied from a verified reference-data payload. The current
    allowlist is a strict gate, not proof that any market feed is live or official.
    """
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None or now.utcoffset() is None:
        return _blocked("EVALUATION_TIME_MUST_BE_TIMEZONE_AWARE")
    if symbol.strip().upper() != "AYAR":
        return _blocked("ONLY_AYAR_INSTRUMENT_IS_SUPPORTED")
    identity_error = validate_ayar_identity(identity)
    if identity_error:
        return _blocked(identity_error, count=len(candles))
    if timeframe != SUPPORTED_TIMEFRAME:
        return _blocked("ONLY_5M_RESEARCH_INTERVAL_IS_SUPPORTED")
    if len(candles) < MIN_CANDLES:
        return _blocked("INSUFFICIENT_AYAR_INTRADAY_HISTORY", count=len(candles))

    rows = list(candles)
    timestamps = []
    opens, highs, lows, closes, volumes = [], [], [], [], []
    try:
        for row in rows:
            ts = row.timestamp
            if ts.tzinfo is None or ts.utcoffset() is None:
                return _blocked("CANDLE_TIMESTAMP_MUST_BE_TIMEZONE_AWARE", count=len(rows))
            values = [row.open, row.high, row.low, row.close, row.volume]
            if any(value is None or isinstance(value, bool) or not math.isfinite(float(value)) for value in values):
                return _blocked("OHLC_AND_VOLUME_MUST_BE_FINITE_AND_PRESENT", count=len(rows))
            o, h, low, close, volume = map(float, values)
            if min(o, h, low, close) <= 0 or volume < 0 or h < max(o, low, close) or low > min(o, h, close):
                return _blocked("INVALID_OHLC_OR_VOLUME", count=len(rows))
            timestamps.append(ts.astimezone(timezone.utc))
            opens.append(o); highs.append(h); lows.append(low); closes.append(close); volumes.append(volume)
    except (AttributeError, TypeError, ValueError, OverflowError):
        return _blocked("MALFORMED_CANDLE_RECORD", count=len(rows))

    if any(timestamps[i] >= timestamps[i + 1] for i in range(len(timestamps) - 1)):
        return _blocked("CANDLE_TIMESTAMPS_MUST_BE_STRICTLY_INCREASING", count=len(rows))
    latest_close_time = timestamps[-1] + timedelta(minutes=5)
    current = now.astimezone(timezone.utc)
    # Check whether the newest bar is still forming before gap checks. A future
    # final timestamp is the primary blocker even when it also creates a large gap.
    if latest_close_time > current + timedelta(seconds=30):
        return _blocked("LATEST_CANDLE_IS_NOT_COMPLETED", count=len(rows))
    calendar_error, session_indices = validate_session_calendar(rows, calendar, now=current)
    if calendar_error:
        return _blocked(calendar_error, count=len(rows))
    if current - latest_close_time > MAX_AGE:
        return _blocked("LATEST_AYAR_CANDLE_IS_STALE", count=len(rows))

    e9, e21, e50 = ema(closes, 9), ema(closes, 21), ema(closes, 50)
    momentum = rsi(closes, 14)
    macd_values = macd(closes)
    atr_value = atr(highs, lows, closes, 14)
    latest_session = session_indices[-1]
    current_session_rows = [i for i, session_index in enumerate(session_indices) if session_index == latest_session]
    session_vwap = vwap(
        [highs[i] for i in current_session_rows],
        [lows[i] for i in current_session_rows],
        [closes[i] for i in current_session_rows],
        [volumes[i] for i in current_session_rows],
    )
    if not all((e9, e21, e50, momentum, macd_values, atr_value is not None, session_vwap is not None)):
        return _blocked("INDICATOR_HISTORY_INCOMPLETE", count=len(rows))

    price = closes[-1]
    atr_pct = atr_value / price * 100
    avg_volume = sum(volumes[-20:]) / 20
    volume_ratio = volumes[-1] / avg_volume if avg_volume > 0 else None
    bullish = e9[-1] > e21[-1] > e50[-1] and momentum[-1] >= 52 and macd_values.get("histogram", 0) > 0 and price > session_vwap
    bearish = e9[-1] < e21[-1] < e50[-1] and momentum[-1] <= 48 and macd_values.get("histogram", 0) < 0 and price < session_vwap
    score = 0
    score += 25 if e9[-1] > e21[-1] > e50[-1] or e9[-1] < e21[-1] < e50[-1] else 0
    score += 20 if (momentum[-1] >= 52 or momentum[-1] <= 48) else 0
    score += 20 if macd_values.get("histogram", 0) != 0 else 0
    score += 15 if (price > session_vwap or price < session_vwap) else 0
    score += 10 if volume_ratio is not None and volume_ratio >= 1.2 else 0
    score += 10 if 0.02 <= atr_pct <= 1.5 else 0

    return {
        "symbol": "AYAR",
        "status": "RESEARCH_ONLY",
        "decision": "WAIT",
        "candidate_direction": "LONG" if bullish else "SHORT" if bearish else "NONE",
        "reason": "AYAR-specific data provenance, NAV alignment, market microstructure, session, fee and slippage gates are not yet approved.",
        "candles_used": len(rows),
        "latest_completed_candle": latest_close_time.isoformat(),
        "indicators": {
            "ema_9": round(e9[-1], 6),
            "ema_21": round(e21[-1], 6),
            "ema_50": round(e50[-1], 6),
            "rsi_14": round(momentum[-1], 4),
            "macd": {key: round(value, 8) for key, value in macd_values.items()},
            "atr_14": round(atr_value, 6),
            "atr_pct": round(atr_pct, 5),
            "vwap": round(session_vwap, 6),
            "volume_ratio_20": round(volume_ratio, 4) if volume_ratio is not None else None,
        },
        "technical_confluence_score": score,
        "score_is_probability": False,
        "signal_eligible": False,
        "execution_enabled": False,
        "entry": None,
        "stop_loss": None,
        "take_profit": None,
    }
