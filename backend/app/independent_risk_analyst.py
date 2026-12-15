"""Independent portfolio-risk reviewer.

This reviewer wraps the existing deterministic portfolio guard. Its inputs
are user-supplied and unverified; a passing result is informational only and
never authorizes a signal or order.
"""
from __future__ import annotations

from .risk import PortfolioRiskRequest, evaluate_portfolio_risk


def analyze_portfolio_risk(request: PortfolioRiskRequest | None) -> dict:
    if request is None:
        return {
            "analyst": "portfolio_risk",
            "status": "UNAVAILABLE",
            "opinion": "UNKNOWN",
            "allowed_by_limits": False,
            "portfolio_inputs_verified": False,
            "decision_eligible": False,
            "signal_eligible": False,
            "execution_enabled": False,
            "reason": "Portfolio equity and open-position data were not supplied.",
        }

    result = evaluate_portfolio_risk(request)
    blocked = not result["allowed"]
    return {
        "analyst": "portfolio_risk",
        "status": "READY",
        "opinion": "RISK_BLOCKED" if blocked else "RISK_WITHIN_LIMITS",
        "allowed_by_limits": result["allowed"],
        "metrics": {
            "daily_loss_fraction": result["daily_loss_fraction"],
            "drawdown_fraction": result["drawdown_fraction"],
            "open_risk_amount": result["open_risk_amount"],
            "proposed_risk_amount": result["proposed_risk_amount"],
            "aggregate_risk_amount": result["aggregate_risk_amount"],
            "open_positions_count": result["open_positions_count"],
            "max_positions": result["max_positions"],
        },
        "portfolio_inputs_verified": False,
        "decision_eligible": False,
        "signal_eligible": False,
        "execution_enabled": False,
        "reason": result["reason"],
    }
