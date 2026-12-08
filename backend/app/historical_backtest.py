from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from .historical_setups import evaluate_historical_multi_timeframe_setups
from .market_analysis import analyze_market_history
from .schemas import Candle


class LivePolicyBacktestRequest(BaseModel):
    signal_candles: list[Candle] = Field(min_length=206, max_length=5000)
    confirmation_candles: list[Candle] = Field(min_length=205, max_length=5000)
    signal_timeframe: Literal["15m", "1h"] = "15m"
    confirmation_timeframe: Literal["1h", "1d"] = "1h"
    starting_capital: float = Field(default=10000.0, gt=0, allow_inf_nan=False)
    risk_pct: float = Field(default=0.5, gt=0, le=2, allow_inf_nan=False)
    stop_atr_multiple: float = Field(default=1.5, gt=0, allow_inf_nan=False)
    reward_risk_ratio: float = Field(default=2.0, gt=0, allow_inf_nan=False)
    fee_bps: float = Field(default=10.0, ge=0, le=500, allow_inf_nan=False)
    slippage_bps: float = Field(default=5.0, ge=0, le=500, allow_inf_nan=False)
    spread_bps: float = Field(default=6.0, ge=0, le=500, allow_inf_nan=False)

    @model_validator(mode="after")
    def validate_timeframe_pair(self):
        expected = {"15m": "1h", "1h": "1d"}[self.signal_timeframe]
        if self.confirmation_timeframe != expected:
            raise ValueError(
                f"{self.signal_timeframe} signals require {expected} confirmation candles."
            )
        return self


def _validate_costs_and_risk(
    *,
    starting_capital: float,
    risk_pct: float,
    stop_atr_multiple: float,
    reward_risk_ratio: float,
    fee_bps: float,
    slippage_bps: float,
    spread_bps: float,
) -> None:
    values = {
        "starting_capital": starting_capital,
        "risk_pct": risk_pct,
        "stop_atr_multiple": stop_atr_multiple,
        "reward_risk_ratio": reward_risk_ratio,
        "fee_bps": fee_bps,
        "slippage_bps": slippage_bps,
        "spread_bps": spread_bps,
    }
    for name, value in values.items():
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(float(value)):
            raise ValueError(f"{name} must be a finite number.")
    if starting_capital <= 0:
        raise ValueError("starting_capital must be positive.")
    if not 0 < risk_pct <= 2:
        raise ValueError("risk_pct must be greater than 0 and no more than 2 percent.")
    if stop_atr_multiple <= 0 or reward_risk_ratio <= 0:
        raise ValueError("Stop ATR multiple and reward/risk ratio must be positive.")
    if any(value < 0 or value > 500 for value in (fee_bps, slippage_bps, spread_bps)):
        raise ValueError("Execution costs must be between 0 and 500 basis points.")


def run_risk_managed_mtf_backtest(
    signal_candles: Sequence[Candle],
    confirmation_candles: Sequence[Candle],
    *,
    signal_timeframe_minutes: int,
    confirmation_timeframe_minutes: int,
    starting_capital: float = 10000.0,
    risk_pct: float = 0.5,
    stop_atr_multiple: float = 1.5,
    reward_risk_ratio: float = 2.0,
    fee_bps: float = 10.0,
    slippage_bps: float = 5.0,
    spread_bps: float = 6.0,
    start_signal_index: int = 0,
    end_signal_index: int | None = None,
) -> dict:
    """Simulate the shared live MTF policy with explicit next-open execution.

    Risk is budgeted as a percentage of current equity. Position notional is
    capped at equity (no leverage). Stop/target are ATR-based. If both barriers
    are touched in one candle, stop-loss is assumed first (conservative).
    Costs are adverse per-side price adjustments: fee + slippage + half-spread.
    This is research simulation, not broker execution or a profitability claim.
    """
    _validate_costs_and_risk(
        starting_capital=starting_capital,
        risk_pct=risk_pct,
        stop_atr_multiple=stop_atr_multiple,
        reward_risk_ratio=reward_risk_ratio,
        fee_bps=fee_bps,
        slippage_bps=slippage_bps,
        spread_bps=spread_bps,
    )
    base = list(signal_candles)
    confirmation = list(confirmation_candles)
    if len(base) < 206:
        raise ValueError("At least 206 base candles are required.")
    if isinstance(start_signal_index, bool) or not isinstance(start_signal_index, int) or start_signal_index < 0:
        raise ValueError("start_signal_index must be a non-negative integer.")
    if end_signal_index is not None and (
        isinstance(end_signal_index, bool)
        or not isinstance(end_signal_index, int)
        or end_signal_index < start_signal_index
    ):
        raise ValueError("end_signal_index must be an integer no earlier than start_signal_index.")
    effective_end_signal_index = len(base) - 2 if end_signal_index is None else min(end_signal_index, len(base) - 2)
    if start_signal_index > effective_end_signal_index:
        raise ValueError("The selected evaluation window contains no executable signal candles.")
    for label, history in (("signal", base), ("confirmation", confirmation)):
        if any(c.timestamp.tzinfo is None or c.timestamp.utcoffset() is None for c in history):
            raise ValueError(f"{label} candle timestamps must be timezone-aware.")
        if any(history[i].timestamp >= history[i + 1].timestamp for i in range(len(history) - 1)):
            raise ValueError(f"{label} candles must be unique and strictly increasing.")

    audit = evaluate_historical_multi_timeframe_setups(
        base,
        confirmation,
        signal_timeframe_minutes=signal_timeframe_minutes,
        confirmation_timeframe_minutes=confirmation_timeframe_minutes,
    )
    signals = {item["signal_index"]: item["direction"] for item in audit["evaluated_setups"]}
    snapshots = {item["index"]: item for item in analyze_market_history(base)}

    cost_rate = (fee_bps + slippage_bps + spread_bps / 2.0) / 10000.0
    equity = float(starting_capital)
    peak_equity = equity
    max_drawdown = 0.0
    max_drawdown_at = None
    trades: list[dict] = []
    position = None
    equity_curve = [{"timestamp": base[0].timestamp.isoformat(), "equity": round(equity, 2)}]
    total_entry_cost = 0.0
    total_exit_cost = 0.0

    def close_position(exit_reference: float, exit_time: str, reason: str) -> None:
        nonlocal equity, position, total_exit_cost
        pos = position
        if pos is None:
            return
        if pos["direction"] == "LONG":
            exit_fill = exit_reference * (1.0 - cost_rate)
            gross_pnl = pos["quantity"] * (exit_reference - pos["raw_entry"])
            exit_cost = pos["quantity"] * (exit_reference - exit_fill)
            net_pnl = pos["quantity"] * (exit_fill - pos["entry_fill"])
        else:
            exit_fill = exit_reference * (1.0 + cost_rate)
            gross_pnl = pos["quantity"] * (pos["raw_entry"] - exit_reference)
            exit_cost = pos["quantity"] * (exit_fill - exit_reference)
            net_pnl = pos["quantity"] * (pos["entry_fill"] - exit_fill)
        equity += net_pnl
        total_exit_cost += exit_cost
        trades.append({
            "direction": pos["direction"],
            "entry_time": pos["entry_time"],
            "exit_time": exit_time,
            "raw_entry_price": round(pos["raw_entry"], 6),
            "entry_fill_price": round(pos["entry_fill"], 6),
            "exit_reference_price": round(exit_reference, 6),
            "exit_fill_price": round(exit_fill, 6),
            "stop_price": round(pos["stop"], 6),
            "target_price": round(pos["target"], 6),
            "exit_reason": reason,
            "quantity": round(pos["quantity"], 8),
            "gross_pnl": round(gross_pnl, 4),
            "entry_cost": round(pos["entry_cost"], 4),
            "exit_cost": round(exit_cost, 4),
            "net_pnl": round(net_pnl, 4),
            "return_on_equity_pct": round(net_pnl / pos["equity_at_entry"] * 100.0, 4),
            "risk_budget": round(pos["risk_budget"], 4),
        })
        position = None

    for bar_index in range(1, len(base)):
        candle = base[bar_index]
        had_position_at_open = position is not None
        exited_this_bar = False

        if had_position_at_open:
            pos = position
            opened = float(candle.open)
            if pos["direction"] == "LONG":
                stop_hit = float(candle.low) <= pos["stop"]
                target_hit = float(candle.high) >= pos["target"]
                if opened <= pos["stop"]:
                    close_position(opened, candle.timestamp.isoformat(), "STOP_GAP")
                    exited_this_bar = True
                elif opened >= pos["target"]:
                    close_position(pos["target"], candle.timestamp.isoformat(), "TAKE_PROFIT")
                    exited_this_bar = True
                elif stop_hit:
                    close_position(pos["stop"], candle.timestamp.isoformat(), "STOP_LOSS" if not target_hit else "STOP_FIRST_BOTH_TOUCHED")
                    exited_this_bar = True
                elif target_hit:
                    close_position(pos["target"], candle.timestamp.isoformat(), "TAKE_PROFIT")
                    exited_this_bar = True
            else:
                stop_hit = float(candle.high) >= pos["stop"]
                target_hit = float(candle.low) <= pos["target"]
                if opened >= pos["stop"]:
                    close_position(opened, candle.timestamp.isoformat(), "STOP_GAP")
                    exited_this_bar = True
                elif opened <= pos["target"]:
                    close_position(pos["target"], candle.timestamp.isoformat(), "TAKE_PROFIT")
                    exited_this_bar = True
                elif stop_hit:
                    close_position(pos["stop"], candle.timestamp.isoformat(), "STOP_LOSS" if not target_hit else "STOP_FIRST_BOTH_TOUCHED")
                    exited_this_bar = True
                elif target_hit:
                    close_position(pos["target"], candle.timestamp.isoformat(), "TAKE_PROFIT")
                    exited_this_bar = True

        # Signals from the prior candle close are filled no earlier than this
        # candle's open. Never re-enter on a bar that began with an open position.
        if position is None and not had_position_at_open and not exited_this_bar:
            signal_index = bar_index - 1
            direction = (
                signals.get(signal_index, "NONE")
                if start_signal_index <= signal_index <= effective_end_signal_index
                else "NONE"
            )
            snapshot = snapshots.get(signal_index)
            atr_value = snapshot.get("atr14") if snapshot else None
            if direction in {"LONG", "SHORT"} and isinstance(atr_value, (int, float)) and math.isfinite(float(atr_value)) and atr_value > 0 and equity > 0:
                raw_entry = float(candle.open)
                entry_fill = raw_entry * (1.0 + cost_rate if direction == "LONG" else 1.0 - cost_rate)
                stop_distance = float(atr_value) * stop_atr_multiple
                estimated_round_trip_cost = 2.0 * raw_entry * cost_rate
                risk_budget = equity * risk_pct / 100.0
                risk_per_unit = stop_distance + estimated_round_trip_cost
                quantity = min(risk_budget / risk_per_unit, equity / entry_fill)
                if quantity > 0 and math.isfinite(quantity):
                    stop = raw_entry - stop_distance if direction == "LONG" else raw_entry + stop_distance
                    target_distance = stop_distance * reward_risk_ratio
                    target = raw_entry + target_distance if direction == "LONG" else raw_entry - target_distance
                    entry_cost = quantity * abs(entry_fill - raw_entry)
                    total_entry_cost += entry_cost
                    position = {
                        "direction": direction,
                        "entry_time": candle.timestamp.isoformat(),
                        "raw_entry": raw_entry,
                        "entry_fill": entry_fill,
                        "entry_cost": entry_cost,
                        "quantity": quantity,
                        "stop": stop,
                        "target": target,
                        "equity_at_entry": equity,
                        "risk_budget": risk_budget,
                    }
                    # Entry bar is eligible for stop/target checks after its open.
                    if direction == "LONG":
                        stop_hit = float(candle.low) <= stop
                        target_hit = float(candle.high) >= target
                        if stop_hit:
                            close_position(stop, candle.timestamp.isoformat(), "STOP_FIRST_BOTH_TOUCHED" if target_hit else "STOP_LOSS")
                        elif target_hit:
                            close_position(target, candle.timestamp.isoformat(), "TAKE_PROFIT")
                    else:
                        stop_hit = float(candle.high) >= stop
                        target_hit = float(candle.low) <= target
                        if stop_hit:
                            close_position(stop, candle.timestamp.isoformat(), "STOP_FIRST_BOTH_TOUCHED" if target_hit else "STOP_LOSS")
                        elif target_hit:
                            close_position(target, candle.timestamp.isoformat(), "TAKE_PROFIT")

        if position is None:
            marked_equity = equity
            adverse_equity = equity
        else:
            pos = position
            if pos["direction"] == "LONG":
                marked_exit = float(candle.close) * (1.0 - cost_rate)
                adverse_exit = float(candle.low) * (1.0 - cost_rate)
                marked_equity = equity + pos["quantity"] * (marked_exit - pos["entry_fill"])
                adverse_equity = equity + pos["quantity"] * (adverse_exit - pos["entry_fill"])
            else:
                marked_exit = float(candle.close) * (1.0 + cost_rate)
                adverse_exit = float(candle.high) * (1.0 + cost_rate)
                marked_equity = equity + pos["quantity"] * (pos["entry_fill"] - marked_exit)
                adverse_equity = equity + pos["quantity"] * (pos["entry_fill"] - adverse_exit)

        peak_equity = max(peak_equity, marked_equity)
        if peak_equity > 0:
            drawdown = (peak_equity - adverse_equity) / peak_equity
            if drawdown > max_drawdown:
                max_drawdown = drawdown
                max_drawdown_at = candle.timestamp.isoformat()
        equity_curve.append({"timestamp": candle.timestamp.isoformat(), "equity": round(marked_equity, 2)})

    if position is not None:
        close_position(float(base[-1].close), base[-1].timestamp.isoformat(), "END_OF_DATA")
        equity_curve[-1]["equity"] = round(equity, 2)

    wins = [trade for trade in trades if trade["net_pnl"] > 0]
    losses = [trade for trade in trades if trade["net_pnl"] < 0]
    gross_profit = sum(trade["net_pnl"] for trade in wins)
    gross_loss = abs(sum(trade["net_pnl"] for trade in losses))
    profit_factor = gross_profit / gross_loss if gross_loss > 0 else (None if gross_profit == 0 else "infinity")
    return {
        "strategy": "Shared live multi-timeframe policy with ATR risk management",
        "policy_version": audit["policy_version"],
        "execution_model": "Signal at candle close; entry at next candle open; stop/target evaluated from OHLC thereafter",
        "risk_model": {
            "risk_pct_of_equity": risk_pct,
            "stop_atr_multiple": stop_atr_multiple,
            "reward_risk_ratio": reward_risk_ratio,
            "max_notional_leverage": 1.0,
            "one_position_at_a_time": True,
        },
        "cost_model": {
            "fee_bps_per_side": fee_bps,
            "slippage_bps_per_side": slippage_bps,
            "spread_bps_full": spread_bps,
            "spread_bps_per_side": spread_bps / 2.0,
            "total_entry_cost": round(total_entry_cost, 4),
            "total_exit_cost": round(total_exit_cost, 4),
        },
        "starting_capital": round(starting_capital, 2),
        "final_equity": round(equity, 2),
        "net_return_pct": round((equity / starting_capital - 1.0) * 100.0, 4),
        "closed_trades": len(trades),
        "win_rate_pct": round(len(wins) / len(trades) * 100.0, 2) if trades else 0.0,
        "profit_factor": round(profit_factor, 4) if isinstance(profit_factor, float) else profit_factor,
        "max_drawdown_pct": round(max_drawdown * 100.0, 4),
        "max_drawdown_at": max_drawdown_at,
        "open_position": position is not None,
        "trades": trades,
        "equity_curve": equity_curve,
        "signal_audit": {
            "long_setups": audit["long_setups"],
            "short_setups": audit["short_setups"],
            "no_setup": audit["no_setup"],
        },
        "execution_enabled": False,
        "warning": (
            "Research-only simulation. If stop and target are both touched in one OHLC candle, "
            "the stop is assumed first. Costs are modeled as adverse price adjustments. "
            "Taxes, funding, market impact, broker constraints, and real intrabar price paths are excluded. "
            "These assumptions do not establish future profitability."
        ),
    }
