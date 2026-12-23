"""Deterministic, advisory-only AYAR technical feature analyst.

This module requires an independently verified AYAR OHLC provenance envelope.
Current quote-only TSETMC data cannot satisfy that requirement. No BUY/SELL
signal is produced here; the module returns WAIT for every input.
"""
from __future__ import annotations

from datetime import datetime, timezone
import math
from typing import Sequence

from ..schemas import Candle
from .data_integrity import AYAR_INSCODE, AYAR_SYMBOL


def _ema(values: Sequence[float], period: int) -> list[float]:
    if len(values) < period:
        return []
    alpha = 2.0 / (period + 1)
    result = [sum(values[:period]) / period]
    for value in values[period:]:
        result.append(alpha * value + (1 - alpha) * result[-1])
    return result


def _rsi(values: Sequence[float], period: int = 14) -> float | None:
    if len(values) <= period:
        return None
    changes = [values[i] - values[i - 1] for i in range(1, len(values))]
    gains = [max(change, 0.0) for change in changes]
    losses = [max(-change, 0.0) for change in changes]
    avg_gain = sum(gains[:period]) / period
    avg_loss = sum(losses[:period]) / period
    for gain, loss in zip(gains[period:], losses[period:]):
        avg_gain = (avg_gain * (period - 1) + gain) / period
        avg_loss = (avg_loss * (period - 1) + loss) / period
    if avg_loss == 0:
        return 100.0 if avg_gain > 0 else 50.0
    rs = avg_gain / avg_loss
    return 100.0 - 100.0 / (1.0 + rs)


def analyze_ayar_candles(
    candles: Sequence[Candle],
    provenance: dict,
    *,
    timeframe: str,
    now: datetime | None = None,
) -> dict:
    """Return reproducible features only when AYAR OHLC provenance is verified.

    This is deliberately not wired into the live signal endpoint. A valid
    single quote, order book, reference gold price, or XAUUSD candle set is
    never accepted as AYAR candle history.
    """
    base = {
        "agent_id": "technical_analyst",
        "agent_version": "0.1.0",
        "instrument": AYAR_SYMBOL,
        "timeframe": timeframe,
        "candidate": "WAIT",
        "signal_eligible": False,
        "execution_enabled": False,
    }
    if not isinstance(provenance, dict):
        return {**base, "status": "BLOCKED", "blockers": ["PROVENANCE_ENVELOPE_MISSING"]}
    if provenance.get("symbol") != AYAR_SYMBOL or str(provenance.get("instrument_code")) != AYAR_INSCODE:
        return {**base, "status": "BLOCKED", "blockers": ["AYAR_INSTRUMENT_IDENTITY_NOT_VERIFIED"]}
    if provenance.get("source") != "TSETMC" or provenance.get("provenance_verified") is not True:
        return {**base, "status": "BLOCKED", "blockers": ["AYAR_OHLC_PROVENANCE_NOT_VERIFIED"]}
    if provenance.get("data_status") != "LIVE" or provenance.get("ohlc_type") != "COMPLETED_CANDLES":
        return {**base, "status": "BLOCKED", "blockers": ["LIVE_COMPLETED_AYAR_OHLC_REQUIRED"]}
    if timeframe not in {"1m", "5m", "15m", "30m", "1h", "4h", "1d"}:
        return {**base, "status": "BLOCKED", "blockers": ["TIMEFRAME_UNSUPPORTED"]}
    if len(candles) < 200:
        return {**base, "status": "INSUFFICIENT_DATA", "blockers": ["AT_LEAST_200_CANDLES_REQUIRED"]}

    current = now or datetime.now(timezone.utc)
    if current.tzinfo is None or current.utcoffset() is None:
        return {**base, "status": "BLOCKED", "blockers": ["AUDIT_CLOCK_NOT_TIMEZONE_AWARE"]}
    previous = None
    for candle in candles:
        stamp = candle.timestamp
        if stamp.tzinfo is None or stamp.utcoffset() is None:
            return {**base, "status": "INVALID", "blockers": ["CANDLE_TIMESTAMP_NOT_TIMEZONE_AWARE"]}
        if previous is not None and stamp <= previous:
            return {**base, "status": "INVALID", "blockers": ["CANDLE_ORDER_OR_DUPLICATE_INVALID"]}
        previous = stamp

    closes = [float(c.close) for c in candles]
    highs = [float(c.high) for c in candles]
    lows = [float(c.low) for c in candles]
    if not all(math.isfinite(x) and x > 0 for x in closes + highs + lows):
        return {**base, "status": "INVALID", "blockers": ["CANDLE_VALUES_INVALID"]}
    last_stamp = candles[-1].timestamp.astimezone(timezone.utc)
    interval_minutes = {"1m": 1, "5m": 5, "15m": 15, "30m": 30, "1h": 60, "4h": 240, "1d": 1440}[timeframe]
    age_seconds = (current.astimezone(timezone.utc) - last_stamp).total_seconds()
    if age_seconds < -30 or age_seconds > max(120, interval_minutes * 60 * 3):
        return {**base, "status": "STALE", "blockers": ["LATEST_AYAR_CANDLE_STALE_OR_FUTURE"]}

    e20, e50, e100, e200 = (_ema(closes, p) for p in (20, 50, 100, 200))
    rsi14 = _rsi(closes, 14)
    if not all((e20, e50, e100, e200)) or rsi14 is None:
        return {**base, "status": "INSUFFICIENT_DATA", "blockers": ["INDICATOR_HISTORY_INCOMPLETE"]}
    true_ranges = []
    for index in range(1, len(candles)):
        true_ranges.append(max(
            highs[index] - lows[index],
            abs(highs[index] - closes[index - 1]),
            abs(lows[index] - closes[index - 1]),
        ))
    atr14 = sum(true_ranges[-14:]) / 14 if len(true_ranges) >= 14 else None
    last = closes[-1]
    spread_pct = abs(e20[-1] - e200[-1]) / last * 100
    slope_pct = (e20[-1] - e20[-6]) / last * 100 if len(e20) >= 6 else 0.0
    if e20[-1] > e50[-1] > e100[-1] > e200[-1] and slope_pct > 0.01 and spread_pct >= 0.05:
        trend = "BULLISH"
    elif e20[-1] < e50[-1] < e100[-1] < e200[-1] and slope_pct < -0.01 and spread_pct >= 0.05:
        trend = "BEARISH"
    else:
        trend = "SIDEWAYS"
    return {
        **base,
        "status": "FEATURES_ONLY",
        "blockers": ["COUNCIL_NOT_YET_VALIDATED_FOR_LIVE_SIGNALS"],
        "features": {
            "last_close": last,
            "ema20": e20[-1], "ema50": e50[-1],
            "ema100": e100[-1], "ema200": e200[-1],
            "rsi14": rsi14, "atr14": atr14,
            "trend": trend,
            "trend_spread_pct": spread_pct,
            "trend_slope_pct": slope_pct,
            "candle_count": len(candles),
            "last_candle_at": last_stamp.isoformat(),
            "source_age_seconds": age_seconds,
        },
        "explanation": "Deterministic features only; no directional trading signal is authorized.",
    }
