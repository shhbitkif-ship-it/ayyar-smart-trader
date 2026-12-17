from __future__ import annotations

import math
from collections.abc import Sequence

from .schemas import Candle
from .indicators import ema, rsi


def classify_market_regime(
    e20: Sequence[float],
    e50: Sequence[float],
    e100: Sequence[float],
    e200: Sequence[float],
    closes: Sequence[float],
    momentum: Sequence[float],
    atr_current: float | None,
) -> dict:
    """Shared live/research trend classifier. Inputs contain history through the evaluation close only."""
    if any(len(series) < 6 for series in (e20, e50, e100, e200, closes, momentum)):
        return {
            "trend": "UNKNOWN", "trend_strength": "UNKNOWN",
            "momentum_state": "UNKNOWN", "volatility_pct": None,
            "volatility_regime": "UNKNOWN", "trend_spread_pct": None,
            "trend_slope_pct": None, "signal_quality": "INSUFFICIENT",
        }
    price = closes[-1]
    if (
        price <= 0 or atr_current is None
        or not math.isfinite(float(atr_current)) or atr_current < 0
    ):
        return {
            "trend": "UNKNOWN", "trend_strength": "UNKNOWN",
            "momentum_state": "UNKNOWN", "volatility_pct": None,
            "volatility_regime": "UNKNOWN", "trend_spread_pct": None,
            "trend_slope_pct": None, "signal_quality": "INSUFFICIENT",
        }
    spread_pct = abs(e20[-1] - e200[-1]) / price * 100
    slope_pct = (e20[-1] - e20[-6]) / price * 100
    volatility_pct = atr_current / price * 100
    volatility_regime = (
        "HIGH" if volatility_pct > 2.0
        else "LOW" if volatility_pct < 0.015
        else "NORMAL"
    )
    bullish_stack = e20[-1] > e50[-1] > e100[-1] > e200[-1]
    bearish_stack = e20[-1] < e50[-1] < e100[-1] < e200[-1]
    if bullish_stack and slope_pct > 0.01 and spread_pct >= 0.05:
        trend = "BULLISH"
    elif bearish_stack and slope_pct < -0.01 and spread_pct >= 0.05:
        trend = "BEARISH"
    else:
        trend = "SIDEWAYS"
    strength = (
        "STRONG" if spread_pct >= 0.50
        else "MODERATE" if spread_pct >= 0.15
        else "WEAK"
    )
    momentum_state = (
        "OVERBOUGHT" if momentum[-1] >= 70
        else "OVERSOLD" if momentum[-1] <= 30
        else "BULLISH" if momentum[-1] > 55
        else "BEARISH" if momentum[-1] < 45
        else "NEUTRAL"
    )
    quality = "GOOD"
    if trend == "SIDEWAYS" or strength == "WEAK" or volatility_regime != "NORMAL":
        quality = "WEAK"
    return {
        "trend": trend, "trend_strength": strength,
        "momentum_state": momentum_state,
        "volatility_pct": round(volatility_pct, 5),
        "volatility_regime": volatility_regime,
        "trend_spread_pct": round(spread_pct, 5),
        "trend_slope_pct": round(slope_pct, 5),
        "signal_quality": quality,
    }


def analyze_market_history(candles: Sequence[Candle]) -> list[dict]:
    """Build per-close snapshots using only candles at or before each snapshot.

    Output starts when EMA200 and the six-point slope history are available.
    The same EMA/RSI/ATR calculations and regime classifier are used by live
    evaluation and historical research. No future candle is read for a row.
    """
    ordered = list(candles)
    if any(c.timestamp.tzinfo is None or c.timestamp.utcoffset() is None for c in ordered):
        raise ValueError("Candle timestamps must be timezone-aware.")
    if any(ordered[i].timestamp >= ordered[i + 1].timestamp for i in range(len(ordered) - 1)):
        raise ValueError("Candle timestamps must be unique and strictly increasing.")
    if len(ordered) < 205:
        return []

    closes = [float(c.close) for c in ordered]
    highs = [float(c.high) for c in ordered]
    lows = [float(c.low) for c in ordered]
    e20, e50, e100, e200 = [ema(closes, period) for period in (20, 50, 100, 200)]
    momentum = rsi(closes, 14)

    true_ranges = [
        max(highs[i] - lows[i], abs(highs[i] - closes[i - 1]), abs(lows[i] - closes[i - 1]))
        for i in range(1, len(ordered))
    ]
    snapshots = []
    for index in range(204, len(ordered)):
        atr_window = true_ranges[max(0, index - 14):index]
        atr_current = sum(atr_window) / 14 if len(atr_window) == 14 else None
        e20_index, e50_index = index - 19, index - 49
        e100_index, e200_index = index - 99, index - 199
        rsi_index = index - 14
        regime = classify_market_regime(
            e20[max(0, e20_index - 5):e20_index + 1],
            e50[max(0, e50_index - 5):e50_index + 1],
            e100[max(0, e100_index - 5):e100_index + 1],
            e200[max(0, e200_index - 5):e200_index + 1],
            closes[max(0, index - 5):index + 1],
            momentum[max(0, rsi_index - 5):rsi_index + 1],
            atr_current,
        )
        snapshots.append({
            "index": index,
            "timestamp": ordered[index].timestamp,
            "close": closes[index],
            "ema20": e20[e20_index],
            "ema50": e50[e50_index],
            "ema100": e100[e100_index],
            "ema200": e200[e200_index],
            "rsi14": momentum[rsi_index],
            "atr14": atr_current,
            **regime,
        })
    return snapshots
