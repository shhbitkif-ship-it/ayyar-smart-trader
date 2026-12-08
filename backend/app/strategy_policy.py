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
