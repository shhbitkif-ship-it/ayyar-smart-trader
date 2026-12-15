"""Independent, deterministic market analysts.

These modules are research diagnostics only. They do not validate market-data
provenance and must never authorize a trade or order.
"""
from __future__ import annotations

from collections.abc import Sequence
import math

from .indicators import atr, ema, rsi


MIN_TREND_CANDLES = 200
MIN_MOMENTUM_CANDLES = 15
MIN_VOLATILITY_CANDLES = 15
MIN_VOLUME_CANDLES = 20


def _series(candles):
    opens = [float(c.open) for c in candles]
    closes = [float(c.close) for c in candles]
    highs = [float(c.high) for c in candles]
    lows = [float(c.low) for c in candles]
    volumes = [c.volume for c in candles]
    ohlc = opens + highs + lows + closes
    if not closes or any(not math.isfinite(v) or v <= 0 for v in ohlc):
        raise ValueError("Candles must contain finite positive OHLC values.")
    if any(
        h < max(o, c, l) or l > min(o, c, h)
        for h, l, c, o in zip(highs, lows, closes, opens, strict=True)
    ):
        raise ValueError("Candles contain inconsistent OHLC values.")
    return closes, highs, lows, volumes


def analyze_trend(candles: Sequence) -> dict:
    if len(candles) < MIN_TREND_CANDLES:
        return {"analyst": "trend", "status": "INSUFFICIENT_DATA", "opinion": "UNKNOWN"}
    closes, _, _, _ = _series(candles)
    fast, medium, slow = (ema(closes, p)[-1] for p in (20, 50, 200))
    if fast > medium > slow:
        opinion = "BULLISH"
    elif fast < medium < slow:
        opinion = "BEARISH"
    else:
        opinion = "NEUTRAL"
    return {"analyst": "trend", "status": "READY", "opinion": opinion,
            "ema20": fast, "ema50": medium, "ema200": slow}


def analyze_momentum(candles: Sequence) -> dict:
    if len(candles) < MIN_MOMENTUM_CANDLES:
        return {"analyst": "momentum", "status": "INSUFFICIENT_DATA", "opinion": "UNKNOWN"}
    closes, _, _, _ = _series(candles)
    value = rsi(closes, 14)[-1]
    opinion = "BULLISH" if value >= 55 else "BEARISH" if value <= 45 else "NEUTRAL"
    return {"analyst": "momentum", "status": "READY", "opinion": opinion, "rsi14": value}


def analyze_volatility(candles: Sequence) -> dict:
    if len(candles) < MIN_VOLATILITY_CANDLES:
        return {"analyst": "volatility", "status": "INSUFFICIENT_DATA", "opinion": "UNKNOWN"}
    closes, highs, lows, _ = _series(candles)
    value = atr(highs, lows, closes, 14)
    if value is None or closes[-1] <= 0:
        return {"analyst": "volatility", "status": "INSUFFICIENT_DATA", "opinion": "UNKNOWN"}
    pct = value / closes[-1] * 100
    regime = "HIGH" if pct >= 2 else "LOW" if pct <= 0.015 else "NORMAL"
    return {"analyst": "volatility", "status": "READY", "opinion": "RISK_HIGH" if regime == "HIGH" else "RISK_NORMAL",
            "atr14": value, "atr_pct": pct, "regime": regime}


def analyze_volume(candles: Sequence) -> dict:
    if len(candles) < MIN_VOLUME_CANDLES:
        return {"analyst": "volume", "status": "INSUFFICIENT_DATA", "opinion": "UNKNOWN"}
    _, _, _, volumes = _series(candles)
    window = volumes[-MIN_VOLUME_CANDLES:]
    if any(v is None or not math.isfinite(float(v)) or float(v) < 0 for v in window):
        return {"analyst": "volume", "status": "UNAVAILABLE", "opinion": "UNKNOWN"}
    baseline = sum(float(v) for v in window[:-1]) / (len(window) - 1)
    current = float(window[-1])
    ratio = current / baseline if baseline > 0 else None
    if ratio is None:
        opinion = "UNKNOWN"
    elif ratio >= 1.5:
        opinion = "ABOVE_AVERAGE"
    elif ratio <= 0.5:
        opinion = "BELOW_AVERAGE"
    else:
        opinion = "NORMAL"
    return {"analyst": "volume", "status": "READY" if ratio is not None else "UNAVAILABLE",
            "opinion": opinion, "relative_volume": ratio}


def analyze_market(candles: Sequence) -> dict:
    """Run independent analysts and return a fail-closed, non-trading summary."""
    analysts = [
        analyze_trend(candles),
        analyze_momentum(candles),
        analyze_volatility(candles),
        analyze_volume(candles),
    ]
    directional = [item["opinion"] for item in analysts[:2]]
    ready = all(item["status"] == "READY" for item in analysts)
    risk_high = analysts[2]["opinion"] == "RISK_HIGH"
    aligned = directional[0] in {"BULLISH", "BEARISH"} and directional[0] == directional[1]
    if not ready or risk_high or not aligned:
        consensus = "WAIT"
    else:
        consensus = "WATCH_LONG" if directional[0] == "BULLISH" else "WATCH_SHORT"
    return {
        "status": "RESEARCH_ONLY" if ready else "INSUFFICIENT_OR_UNAVAILABLE",
        "analysts": analysts,
        "consensus": consensus,
        "consensus_rule": "Trend and momentum must agree; all analysts must be ready; high volatility blocks directional watch.",
        "market_data_provenance_verified": False,
        "decision_eligible": False,
        "signal_eligible": False,
        "execution_enabled": False,
    }
