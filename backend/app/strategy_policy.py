"""Pure, deterministic signal policy shared by live evaluation and research tests.

This module deliberately contains no market-data fetching, clock access, broker
integration, or order execution. Callers must validate data provenance and
freshness before passing derived values into this policy.
"""
from __future__ import annotations

import math
from typing import Any

POLICY_VERSION = "1.0.0"


def determine_setup_direction(
    *,
    trend: str,
    signal_quality: str,
    confirmation_fast: float | None,
    confirmation_slow: float | None,
    rsi_value: float | None,
) -> str:
    """Return LONG, SHORT, or NONE from already-validated indicator values.

    The thresholds intentionally preserve the existing engine behavior:
    bullish trend + GOOD quality + fast confirmation EMA above slow EMA +
    RSI 50..68; bearish is the symmetric 32..50 rule.
    Invalid/non-finite inputs fail closed to NONE.
    """
    values: tuple[Any, ...] = (confirmation_fast, confirmation_slow, rsi_value)
    if any(
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(float(value))
        for value in values
    ):
        return "NONE"

    if trend == "BULLISH" and signal_quality == "GOOD":
        if confirmation_fast > confirmation_slow and 50 <= rsi_value <= 68:
            return "LONG"
    elif trend == "BEARISH" and signal_quality == "GOOD":
        if confirmation_fast < confirmation_slow and 32 <= rsi_value <= 50:
            return "SHORT"
    return "NONE"


def determine_ema_crossover_event(
    *,
    previous_fast: float | None,
    previous_slow: float | None,
    current_fast: float | None,
    current_slow: float | None,
) -> str:
    """Return BUY, SELL, or NONE for a close-confirmed EMA crossover.

    This is the explicitly named research backtest policy, not the live
    multi-timeframe setup policy above. All values must be finite numbers.
    """
    values = (previous_fast, previous_slow, current_fast, current_slow)
    if any(
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(float(value))
        for value in values
    ):
        return "NONE"
    was_above = previous_fast > previous_slow
    is_above = current_fast > current_slow
    if not was_above and is_above:
        return "BUY"
    if was_above and not is_above:
        return "SELL"
    return "NONE"
