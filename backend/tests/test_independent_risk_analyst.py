import pytest
from pydantic import ValidationError

from app.risk import PortfolioRiskRequest, OpenPositionRisk
from app.independent_risk_analyst import analyze_portfolio_risk


def test_missing_portfolio_data_fails_closed():
    result = analyze_portfolio_risk(None)
    assert result["status"] == "UNAVAILABLE"
    assert result["opinion"] == "UNKNOWN"
    assert result["allowed_by_limits"] is False
    assert result["execution_enabled"] is False


def test_daily_loss_limit_blocks_portfolio_risk():
    request = PortfolioRiskRequest(
        equity=9700, day_start_equity=10000, peak_equity=10000,
    )
    result = analyze_portfolio_risk(request)
    assert result["opinion"] == "RISK_BLOCKED"
    assert result["allowed_by_limits"] is False
    assert result["signal_eligible"] is False


def test_aggregate_open_risk_limit_blocks():
    request = PortfolioRiskRequest(
        equity=10000, day_start_equity=10000, peak_equity=10000,
        open_positions=[OpenPositionRisk(risk_amount=150)],
    )
    result = analyze_portfolio_risk(request)
    assert result["opinion"] == "RISK_BLOCKED"
    assert result["metrics"]["aggregate_risk_amount"] > 200


def test_clear_limits_are_informational_not_trade_authorization():
    request = PortfolioRiskRequest(
        equity=10000, day_start_equity=10000, peak_equity=10000,
    )
    result = analyze_portfolio_risk(request)
    assert result["opinion"] == "RISK_WITHIN_LIMITS"
    assert result["allowed_by_limits"] is True
    assert result["portfolio_inputs_verified"] is False
    assert result["decision_eligible"] is False
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False


def test_invalid_portfolio_values_are_rejected():
    with pytest.raises(ValidationError):
        PortfolioRiskRequest(
            equity=float("inf"), day_start_equity=10000, peak_equity=10000,
        )
