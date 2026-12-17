from __future__ import annotations

from collections.abc import Sequence
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from .historical_backtest import run_risk_managed_mtf_backtest
from .schemas import Candle
from .strategy_policy import POLICY_VERSION


class LivePolicyWalkForwardRequest(BaseModel):
    signal_candles: list[Candle] = Field(min_length=246, max_length=5000)
    confirmation_candles: list[Candle] = Field(min_length=205, max_length=5000)
    signal_timeframe: Literal["15m", "1h"] = "15m"
    confirmation_timeframe: Literal["1h", "1d"] = "1h"
    initial_train_size: int = Field(default=206, ge=206, le=4000)
    test_size: int = Field(default=40, ge=20, le=1000)
    starting_capital: float = Field(default=10000.0, gt=0, allow_inf_nan=False)
    risk_pct: float = Field(default=0.5, gt=0, le=2, allow_inf_nan=False)
    stop_atr_multiple: float = Field(default=1.5, gt=0, allow_inf_nan=False)
    reward_risk_ratio: float = Field(default=2.0, gt=0, allow_inf_nan=False)
    fee_bps: float = Field(default=10.0, ge=0, le=500, allow_inf_nan=False)
    slippage_bps: float = Field(default=5.0, ge=0, le=500, allow_inf_nan=False)
    spread_bps: float = Field(default=6.0, ge=0, le=500, allow_inf_nan=False)

    @model_validator(mode="after")
    def validate_timeframes_and_windows(self):
        expected = {"15m": "1h", "1h": "1d"}[self.signal_timeframe]
        if self.confirmation_timeframe != expected:
            raise ValueError(
                f"{self.signal_timeframe} signals require {expected} confirmation candles."
            )
        if len(self.signal_candles) < self.initial_train_size + 2 * self.test_size:
            raise ValueError("At least two complete out-of-sample windows are required.")
        return self


def run_live_policy_walk_forward(
    signal_candles: Sequence[Candle],
    confirmation_candles: Sequence[Candle],
    *,
    signal_timeframe_minutes: int,
    confirmation_timeframe_minutes: int,
    initial_train_size: int = 206,
    test_size: int = 40,
    starting_capital: float = 10000.0,
    risk_pct: float = 0.5,
    stop_atr_multiple: float = 1.5,
    reward_risk_ratio: float = 2.0,
    fee_bps: float = 10.0,
    slippage_bps: float = 5.0,
    spread_bps: float = 6.0,
) -> dict:
    """Run expanding-history, strictly sequential out-of-sample folds.

    No parameter fitting occurs: the live setup policy and risk parameters are
    fixed before the first fold. Each fold receives only the signal candles up
    to that fold's end. Indicator warm-up uses the expanding prefix, while
    trades are enabled only inside the fold's test window. Equity compounds
    between folds; positions are marked closed at each fold boundary.
    """
    base = list(signal_candles)
    confirmation = list(confirmation_candles)
    if isinstance(initial_train_size, bool) or not isinstance(initial_train_size, int) or initial_train_size < 206:
        raise ValueError("initial_train_size must be an integer of at least 206.")
    if isinstance(test_size, bool) or not isinstance(test_size, int) or test_size < 20:
        raise ValueError("test_size must be an integer of at least 20.")
    if len(base) < initial_train_size + 2 * test_size:
        raise ValueError("At least two complete out-of-sample windows are required.")
    for label, history in (("signal", base), ("confirmation", confirmation)):
        if any(c.timestamp.tzinfo is None or c.timestamp.utcoffset() is None for c in history):
            raise ValueError(f"{label} candle timestamps must be timezone-aware.")
        if any(history[i].timestamp >= history[i + 1].timestamp for i in range(len(history) - 1)):
            raise ValueError(f"{label} candles must be unique and strictly increasing.")

    equity = float(starting_capital)
    folds = []
    all_trades = []
    max_drawdown = 0.0
    fold_start = initial_train_size
    fold_number = 0
    while fold_start < len(base):
        fold_end = min(fold_start + test_size, len(base))
        if fold_end - fold_start < test_size:
            break
        fold_number += 1
        # The prior candle close generates the signal for the first test bar.
        # The simulator can only fill at that test bar's open.
        result = run_risk_managed_mtf_backtest(
            base[:fold_end],
            confirmation,
            signal_timeframe_minutes=signal_timeframe_minutes,
            confirmation_timeframe_minutes=confirmation_timeframe_minutes,
            starting_capital=equity,
            risk_pct=risk_pct,
            stop_atr_multiple=stop_atr_multiple,
            reward_risk_ratio=reward_risk_ratio,
            fee_bps=fee_bps,
            slippage_bps=slippage_bps,
            spread_bps=spread_bps,
            start_signal_index=fold_start - 1,
            end_signal_index=fold_end - 2,
        )
        equity_before = equity
        equity = result["final_equity"]
        max_drawdown = max(max_drawdown, result["max_drawdown_pct"])
        all_trades.extend(result["trades"])
        folds.append({
            "fold": fold_number,
            "training_candles": fold_start,
            "test_candles": fold_end - fold_start,
            "test_start": base[fold_start].timestamp.isoformat(),
            "test_end": base[fold_end - 1].timestamp.isoformat(),
            "starting_equity": round(equity_before, 2),
            "ending_equity": round(equity, 2),
            "net_return_pct": round((equity / equity_before - 1.0) * 100.0, 4),
            "closed_trades": result["closed_trades"],
            "win_rate_pct": result["win_rate_pct"],
            "profit_factor": result["profit_factor"],
            "max_drawdown_pct": result["max_drawdown_pct"],
            "long_trades": sum(trade["direction"] == "LONG" for trade in result["trades"]),
            "short_trades": sum(trade["direction"] == "SHORT" for trade in result["trades"]),
            "entry_cost": result["cost_model"]["total_entry_cost"],
            "exit_cost": result["cost_model"]["total_exit_cost"],
            "trades": result["trades"],
        })
        fold_start = fold_end

    wins = [trade for trade in all_trades if trade["net_pnl"] > 0]
    losses = [trade for trade in all_trades if trade["net_pnl"] < 0]
    net_profit = equity - starting_capital
    gross_profit = sum(trade["net_pnl"] for trade in wins)
    gross_loss = abs(sum(trade["net_pnl"] for trade in losses))
    profit_factor = gross_profit / gross_loss if gross_loss else (None if not gross_profit else "infinity")
    fold_returns = [fold["net_return_pct"] for fold in folds]
    sorted_returns = sorted(fold_returns)
    if sorted_returns:
        middle = len(sorted_returns) // 2
        median_fold_return = (
            sorted_returns[middle]
            if len(sorted_returns) % 2
            else (sorted_returns[middle - 1] + sorted_returns[middle]) / 2.0
        )
        mean_fold_return = sum(fold_returns) / len(fold_returns)
        worst_fold_return = min(fold_returns)
    else:
        median_fold_return = mean_fold_return = worst_fold_return = None
    return {
        "strategy": "Fixed live multi-timeframe policy — expanding walk-forward",
        "policy_version": POLICY_VERSION,
        "method": "Expanding historical prefix; sequential non-overlapping out-of-sample test windows",
        "parameter_optimization": False,
        "fold_count": len(folds),
        "initial_train_size": initial_train_size,
        "test_size": test_size,
        "starting_capital": round(starting_capital, 2),
        "final_equity": round(equity, 2),
        "net_return_pct": round((equity / starting_capital - 1.0) * 100.0, 4),
        "net_profit": round(net_profit, 4),
        "closed_trades": len(all_trades),
        "win_rate_pct": round(len(wins) / len(all_trades) * 100.0, 2) if all_trades else 0.0,
        "profit_factor": round(profit_factor, 4) if isinstance(profit_factor, float) else profit_factor,
        "max_fold_drawdown_pct": round(max_drawdown, 4),
        "mean_fold_return_pct": round(mean_fold_return, 4) if mean_fold_return is not None else None,
        "median_fold_return_pct": round(median_fold_return, 4) if median_fold_return is not None else None,
        "worst_fold_return_pct": round(worst_fold_return, 4) if worst_fold_return is not None else None,
        "long_trades": sum(trade["direction"] == "LONG" for trade in all_trades),
        "short_trades": sum(trade["direction"] == "SHORT" for trade in all_trades),
        "total_entry_cost": round(sum(fold.get("entry_cost", 0.0) for fold in folds), 4),
        "total_exit_cost": round(sum(fold.get("exit_cost", 0.0) for fold in folds), 4),
        "out_of_sample_candles": sum(fold["test_candles"] for fold in folds),
        "unused_tail_candles": len(base) - (initial_train_size + len(folds) * test_size),
        "folds": folds,
        "trades": all_trades,
        "execution_enabled": False,
        "warning": (
            "Research-only out-of-sample simulation. Policy/risk parameters are fixed, not optimized. "
            "Equity compounds between folds and any open position is closed at each fold boundary. "
            "OHLC ambiguity is resolved stop-first; taxes, funding, market impact, broker constraints, "
            "and real intrabar paths are excluded. Results depend on validated historical data and "
            "do not establish future profitability."
        ),
    }
