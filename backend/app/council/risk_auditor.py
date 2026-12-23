"""Fail-closed position sizing and capital-risk audit for AYAR research.

Calculations are hypothetical and use caller-supplied values. This module has
no broker/account connection and never grants live trading clearance.
"""
from __future__ import annotations

import math

from .data_integrity import AYAR_INSCODE, AYAR_SYMBOL


def audit_ayar_risk(
    *,
    capital: float,
    entry_price: float,
    stop_loss: float,
    take_profit: float,
    risk_pct: float = 1.0,
    max_daily_loss_pct: float = 2.0,
    daily_loss_pct: float = 0.0,
    current_drawdown_pct: float = 0.0,
    max_drawdown_pct: float = 10.0,
    round_trip_cost_bps: float = 0.0,
) -> dict:
    """Return conservative hypothetical sizing; never authorizes execution.

    Prices and capital must use the same currency unit. Long-only model.
    Costs are charged against the risk budget; no account equity is verified.
    """
    base = {
        "agent_id": "risk_auditor",
        "agent_version": "0.1.0",
        "instrument": AYAR_SYMBOL,
        "instrument_code": AYAR_INSCODE,
        "candidate": "WAIT",
        "signal_eligible": False,
        "execution_enabled": False,
        "cleared": False,
    }
    values = {
        "capital": capital, "entry_price": entry_price,
        "stop_loss": stop_loss, "take_profit": take_profit,
        "risk_pct": risk_pct, "max_daily_loss_pct": max_daily_loss_pct,
        "daily_loss_pct": daily_loss_pct,
        "current_drawdown_pct": current_drawdown_pct,
        "max_drawdown_pct": max_drawdown_pct,
        "round_trip_cost_bps": round_trip_cost_bps,
    }
    for name, value in values.items():
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            return {**base, "status": "INVALID", "blockers": [f"{name.upper()}_MUST_BE_FINITE_NUMBER"]}
    if capital <= 0 or entry_price <= 0 or stop_loss <= 0 or take_profit <= 0:
        return {**base, "status": "INVALID", "blockers": ["CAPITAL_AND_PRICES_MUST_BE_POSITIVE"]}
    if not stop_loss < entry_price < take_profit:
        return {**base, "status": "INVALID", "blockers": ["LONG_SETUP_REQUIRES_STOP_BELOW_ENTRY_BELOW_TARGET"]}
    if not 0 < risk_pct <= 2:
        return {**base, "status": "INVALID", "blockers": ["RISK_PERCENT_MUST_BE_WITHIN_0_TO_2"]}
    if not 0 < max_daily_loss_pct <= 5 or daily_loss_pct < 0:
        return {**base, "status": "INVALID", "blockers": ["DAILY_LOSS_LIMIT_OR_CURRENT_LOSS_INVALID"]}
    if not 0 < max_drawdown_pct <= 20 or current_drawdown_pct < 0:
        return {**base, "status": "INVALID", "blockers": ["DRAWDOWN_LIMIT_OR_CURRENT_DRAWDOWN_INVALID"]}
    if not 0 <= round_trip_cost_bps <= 500:
        return {**base, "status": "INVALID", "blockers": ["ROUND_TRIP_COST_ASSUMPTION_INVALID"]}

    blockers = []
    remaining_daily_pct = max_daily_loss_pct - daily_loss_pct
    remaining_drawdown_pct = max_drawdown_pct - current_drawdown_pct
    if remaining_daily_pct <= 0:
        blockers.append("DAILY_LOSS_LIMIT_REACHED")
    if remaining_drawdown_pct <= 0:
        blockers.append("MAX_DRAWDOWN_REACHED")

    risk_budget = capital * risk_pct / 100
    distance = entry_price - stop_loss
    cost_per_unit = entry_price * round_trip_cost_bps / 10000
    risk_per_unit = distance + cost_per_unit
    units_by_trade_risk = math.floor(risk_budget / risk_per_unit)
    units_by_capital = math.floor(capital / entry_price)
    units_by_daily_limit = math.floor(capital * max(0.0, remaining_daily_pct) / 100 / risk_per_unit)
    units_by_drawdown = math.floor(capital * max(0.0, remaining_drawdown_pct) / 100 / risk_per_unit)
    units = max(0, min(units_by_trade_risk, units_by_capital, units_by_daily_limit, units_by_drawdown))
    risk_amount = units * risk_per_unit
    reward_per_unit = take_profit - entry_price - cost_per_unit
    reward_risk = reward_per_unit / risk_per_unit if reward_per_unit > 0 else 0.0
    if units == 0:
        blockers.append("CALCULATED_POSITION_SIZE_IS_ZERO")
    if reward_risk < 1.5:
        blockers.append("REWARD_TO_RISK_BELOW_1_5")

    return {
        **base,
        "status": "RESEARCH_ONLY",
        "blockers": sorted(set(blockers + [
            "ACCOUNT_EQUITY_AND_OPEN_POSITIONS_NOT_VERIFIED",
            "NO_LIVE_RISK_CLEARANCE_IN_THIS_RELEASE",
        ])),
        "assumptions": {
            "currency_unit": "same unit for capital and prices; not inferred",
            "position_direction": "LONG_ONLY",
            "risk_pct": float(risk_pct),
            "max_daily_loss_pct": float(max_daily_loss_pct),
            "max_drawdown_pct": float(max_drawdown_pct),
            "round_trip_cost_bps": float(round_trip_cost_bps),
        },
        "metrics": {
            "risk_budget": risk_budget,
            "risk_per_unit_including_cost": risk_per_unit,
            "position_units_hypothetical": units,
            "capital_required": units * entry_price,
            "worst_case_trade_risk_estimate": risk_amount,
            "reward_to_risk_after_cost": reward_risk,
            "remaining_daily_loss_pct": max(0.0, remaining_daily_pct),
            "remaining_drawdown_pct": max(0.0, remaining_drawdown_pct),
        },
        "explanation": "Hypothetical sizing only. No account state is verified and this result cannot authorize a trade.",
    }
