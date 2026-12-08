from __future__ import annotations

from collections.abc import Sequence
from datetime import timedelta

from .backtest import select_completed_confirmation_candle
from .market_analysis import analyze_market_history
from .schemas import Candle
from .strategy_policy import POLICY_VERSION, determine_setup_direction


def evaluate_historical_setup(
    *,
    signal_snapshot: dict,
    confirmation_snapshot: dict,
) -> str:
    """Apply the exact live LONG/SHORT/NONE policy to causal snapshots."""
    return determine_setup_direction(
        trend=signal_snapshot.get("trend"),
        signal_quality=signal_snapshot.get("signal_quality"),
        confirmation_fast=confirmation_snapshot.get("ema20"),
        confirmation_slow=confirmation_snapshot.get("ema50"),
        rsi_value=signal_snapshot.get("rsi14"),
    )


def evaluate_historical_multi_timeframe_setups(
    signal_candles: Sequence[Candle],
    confirmation_candles: Sequence[Candle],
    *,
    signal_timeframe_minutes: int,
    confirmation_timeframe_minutes: int,
) -> dict:
    """Audit historical setups using only fully closed base/confirmation candles.

    A setup is evaluated at the base candle close. The next base candle open is
    reported as an unadjusted reference price only; this function does not
    simulate fills, costs, exits, returns, or order execution.
    """
    for name, value in (
        ("signal_timeframe_minutes", signal_timeframe_minutes),
        ("confirmation_timeframe_minutes", confirmation_timeframe_minutes),
    ):
        if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
            raise ValueError(f"{name} must be a positive integer.")

    signal_history = list(signal_candles)
    confirmation_history = list(confirmation_candles)
    for label, history in (
        ("signal", signal_history),
        ("confirmation", confirmation_history),
    ):
        if any(c.timestamp.tzinfo is None or c.timestamp.utcoffset() is None for c in history):
            raise ValueError(f"{label} candle timestamps must be timezone-aware.")
        if any(history[i].timestamp >= history[i + 1].timestamp for i in range(len(history) - 1)):
            raise ValueError(f"{label} candle timestamps must be unique and strictly increasing.")

    for index in range(len(signal_history) - 1):
        signal_close = signal_history[index].timestamp + timedelta(minutes=signal_timeframe_minutes)
        if signal_history[index + 1].timestamp < signal_close:
            raise ValueError("Signal candles overlap: the next candle opens before the prior signal candle closes.")

    if len(signal_history) < 206:
        return {
            "policy_version": POLICY_VERSION,
            "evaluated_setups": [],
            "warning": "At least 206 base candles are required for indicators and a next-open reference.",
        }

    signal_snapshots = analyze_market_history(signal_history)
    confirmation_snapshots = analyze_market_history(confirmation_history)
    confirmation_by_time = {
        snapshot["timestamp"]: snapshot for snapshot in confirmation_snapshots
    }

    results = []
    for snapshot in signal_snapshots:
        signal_index = snapshot["index"]
        if signal_index >= len(signal_history) - 1:
            continue
        signal_candle = signal_history[signal_index]
        signal_close_time = signal_candle.timestamp + timedelta(
            minutes=signal_timeframe_minutes
        )
        selected_confirmation = select_completed_confirmation_candle(
            confirmation_history,
            signal_candle=signal_candle,
            signal_timeframe_minutes=signal_timeframe_minutes,
            confirmation_timeframe_minutes=confirmation_timeframe_minutes,
        )
        confirmation_snapshot = (
            confirmation_by_time.get(selected_confirmation.timestamp)
            if selected_confirmation is not None else None
        )

        direction = (
            evaluate_historical_setup(
                signal_snapshot=snapshot,
                confirmation_snapshot=confirmation_snapshot,
            )
            if confirmation_snapshot is not None
            else "NONE"
        )
        next_candle = signal_history[signal_index + 1]
        results.append({
            "signal_index": signal_index,
            "signal_candle_open_time": signal_candle.timestamp.isoformat(),
            "signal_close_time": signal_close_time.isoformat(),
            "direction": direction,
            "confirmation_candle_open_time": (
                selected_confirmation.timestamp.isoformat()
                if selected_confirmation is not None else None
            ),
            "confirmation_available": confirmation_snapshot is not None,
            "next_candle_open_time": next_candle.timestamp.isoformat(),
            "next_open_reference_price": float(next_candle.open),
            "fill_status": "REFERENCE_ONLY_NOT_SIMULATED",
        })

    return {
        "strategy": "Live multi-timeframe setup policy (historical causal audit)",
        "policy_version": POLICY_VERSION,
        "signal_timeframe_minutes": signal_timeframe_minutes,
        "confirmation_timeframe_minutes": confirmation_timeframe_minutes,
        "evaluated_setups": results,
        "long_setups": sum(item["direction"] == "LONG" for item in results),
        "short_setups": sum(item["direction"] == "SHORT" for item in results),
        "no_setup": sum(item["direction"] == "NONE" for item in results),
        "execution_enabled": False,
        "warning": (
            "Research signal audit only. Next-open prices are unadjusted references, "
            "not simulated fills. No PnL, fees, spread, slippage, stop-loss, or take-profit "
            "performance is calculated."
        ),
    }
