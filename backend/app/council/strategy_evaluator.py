"""Pre-registered EMA crossover research evaluator; never a live signal source.

Uses next-candle open execution and explicit round-trip costs. It reports
chronological holdout metrics only and never emits a BUY/SELL recommendation.
No parameter search or optimization is performed in this module.
"""
from __future__ import annotations

from datetime import datetime, timezone
import math
from typing import Sequence

from ..schemas import Candle
from .data_integrity import AYAR_INSCODE, AYAR_SYMBOL

STRATEGY_ID = "EMA20_50_CROSSOVER_V1"


def _ema(values: Sequence[float], period: int) -> list[float]:
    alpha = 2.0 / (period + 1)
    out = [sum(values[:period]) / period]
    for value in values[period:]:
        out.append(alpha * value + (1 - alpha) * out[-1])
    return out


def evaluate_registered_ema_strategy(
    candles: Sequence[Candle], provenance: dict, *, timeframe: str,
    fee_bps_per_side: float, slippage_bps_per_side: float,
    now: datetime | None = None,
) -> dict:
    """Evaluate one fixed EMA rule on a chronological holdout segment.

    This is offline research only. It does not create live orders, signals,
    position sizes, or claims about future profitability.
    """
    base = {
        "agent_id": "strategy_evaluator", "agent_version": "0.1.0",
        "strategy_id": STRATEGY_ID, "instrument": AYAR_SYMBOL,
        "timeframe": timeframe, "candidate": "WAIT",
        "signal_eligible": False, "execution_enabled": False,
    }
    if not isinstance(provenance, dict) or provenance.get("symbol") != AYAR_SYMBOL or str(provenance.get("instrument_code")) != AYAR_INSCODE:
        return {**base, "status": "BLOCKED", "blockers": ["AYAR_INSTRUMENT_IDENTITY_NOT_VERIFIED"]}
    if provenance.get("source") != "TSETMC" or provenance.get("provenance_verified") is not True or provenance.get("ohlc_type") != "COMPLETED_CANDLES":
        return {**base, "status": "BLOCKED", "blockers": ["VERIFIED_AYAR_OHLC_REQUIRED"]}
    if provenance.get("data_status") != "HISTORICAL_VALIDATED":
        return {**base, "status": "BLOCKED", "blockers": ["VALIDATED_HISTORICAL_DATA_REQUIRED"]}
    if timeframe not in {"1m", "5m", "15m", "30m", "1h", "4h", "1d"}:
        return {**base, "status": "BLOCKED", "blockers": ["TIMEFRAME_UNSUPPORTED"]}
    if isinstance(fee_bps_per_side, bool) or isinstance(slippage_bps_per_side, bool) or not all(isinstance(x, (int, float)) and math.isfinite(x) and 0 <= x <= 100 for x in (fee_bps_per_side, slippage_bps_per_side)):
        return {**base, "status": "BLOCKED", "blockers": ["COST_ASSUMPTIONS_INVALID"]}
    if len(candles) < 300:
        return {**base, "status": "INSUFFICIENT_DATA", "blockers": ["AT_LEAST_300_CANDLES_REQUIRED"]}

    previous = None
    for candle in candles:
        stamp = candle.timestamp
        if stamp.tzinfo is None or stamp.utcoffset() is None:
            return {**base, "status": "INVALID", "blockers": ["CANDLE_TIMESTAMP_INVALID"]}
        if previous is not None and stamp <= previous:
            return {**base, "status": "INVALID", "blockers": ["CANDLE_ORDER_OR_DUPLICATE_INVALID"]}
        previous = stamp
        if not all(math.isfinite(float(x)) and float(x) > 0 for x in (candle.open, candle.high, candle.low, candle.close)):
            return {**base, "status": "INVALID", "blockers": ["CANDLE_PRICE_INVALID"]}

    current = now or datetime.now(timezone.utc)
    if current.tzinfo is None or current.utcoffset() is None:
        return {**base, "status": "INVALID", "blockers": ["AUDIT_CLOCK_NOT_TIMEZONE_AWARE"]}
    interval = {"1m": 60, "5m": 300, "15m": 900, "30m": 1800, "1h": 3600, "4h": 14400, "1d": 86400}[timeframe]
    age = (current.astimezone(timezone.utc) - candles[-1].timestamp.astimezone(timezone.utc)).total_seconds()
    if age < -30 or age > interval * 3:
        return {**base, "status": "STALE", "blockers": ["LATEST_CANDLE_STALE_OR_FUTURE"]}

    split = int(len(candles) * 0.70)
    closes = [float(c.close) for c in candles]
    opens = [float(c.open) for c in candles]
    fast, slow = _ema(closes, 20), _ema(closes, 50)
    # EMA arrays begin at different offsets; align them by original candle index.
    fast_by_index = {i + 19: value for i, value in enumerate(fast)}
    slow_by_index = {i + 49: value for i, value in enumerate(slow)}
    common = sorted(set(fast_by_index).intersection(slow_by_index))
    cost = 2 * (float(fee_bps_per_side) + float(slippage_bps_per_side)) / 10000
    position = 0
    entry = None
    returns = []
    for index in common:
        if index < split - 1 or index + 1 >= len(candles):
            continue
        prior = index - 1
        if prior not in fast_by_index or prior not in slow_by_index:
            continue
        crossed_up = fast_by_index[prior] <= slow_by_index[prior] and fast_by_index[index] > slow_by_index[index]
        crossed_down = fast_by_index[prior] >= slow_by_index[prior] and fast_by_index[index] < slow_by_index[index]
        next_open = opens[index + 1]
        if position == 0 and crossed_up:
            position = 1
            entry = next_open * (1 + cost / 2)
        elif position == 1 and crossed_down and entry:
            exit_price = next_open * (1 - cost / 2)
            returns.append(exit_price / entry - 1)
            position, entry = 0, None
    if position == 1 and entry:
        exit_price = closes[-1] * (1 - cost / 2)
        returns.append(exit_price / entry - 1)

    if not returns:
        return {**base, "status": "NO_TRADES_IN_HOLDOUT", "blockers": ["NO_COMPLETED_HOLDOUT_TRADES"], "holdout_start_index": split}
    wins = [value for value in returns if value > 0]
    losses = [value for value in returns if value < 0]
    gross_factor = math.prod(1 + value for value in returns)
    peak = 1.0
    equity = 1.0
    max_drawdown = 0.0
    for value in returns:
        equity *= 1 + value
        peak = max(peak, equity)
        max_drawdown = max(max_drawdown, (peak - equity) / peak)
    return {
        **base,
        "status": "RESEARCH_METRICS_ONLY",
        "blockers": ["HISTORICAL_BACKTEST_IS_NOT_A_LIVE_SIGNAL", "NO_WALK_FORWARD_OR_REGIME_VALIDATION_YET"],
        "metrics": {
            "holdout_fraction": 0.30,
            "holdout_start_index": split,
            "completed_trades": len(returns),
            "win_rate": len(wins) / len(returns),
            "net_compounded_return": gross_factor - 1,
            "max_drawdown": max_drawdown,
            "average_trade_return": sum(returns) / len(returns),
            "fee_bps_per_side": float(fee_bps_per_side),
            "slippage_bps_per_side": float(slippage_bps_per_side),
        },
        "explanation": "Fixed EMA20/50 research rule evaluated on the chronological holdout with next-open fills and explicit costs; not evidence of future profitability.",
    }
