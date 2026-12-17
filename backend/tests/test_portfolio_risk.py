import pytest
from pydantic import ValidationError

from app.risk import (
    MAX_OPEN_POSITIONS,
    MAX_OPEN_RISK_FRACTION,
    PortfolioRiskRequest,
    evaluate_portfolio_risk,
)


def make_request(**overrides):
    values = {
        "equity": 100_000,
        "day_start_equity": 100_000,
        "peak_equity": 100_000,
    }
    values.update(overrides)
    return PortfolioRiskRequest(**values)


def test_portfolio_risk_allows_request_within_all_limits():
    result = evaluate_portfolio_risk(make_request(
        open_positions=[{"risk_amount": 500}],
    ))

    assert result["allowed"] is True
    assert result["open_risk_amount"] == 500
    assert result["proposed_risk_amount"] == 1_000
    assert result["aggregate_risk_amount"] == 1_500
    assert result["execution_enabled"] is False


def test_portfolio_risk_blocks_at_daily_loss_limit():
    result = evaluate_portfolio_risk(make_request(
        equity=97_000,
        day_start_equity=100_000,
        peak_equity=100_000,
    ))

    assert result["allowed"] is False
    assert "Daily loss limit reached" in result["reason"]
    assert result["execution_enabled"] is False


def test_portfolio_risk_blocks_at_maximum_drawdown():
    result = evaluate_portfolio_risk(make_request(
        equity=92_000,
        day_start_equity=100_000,
        peak_equity=100_000,
    ))

    assert result["allowed"] is False
    assert "Maximum drawdown limit reached" in result["reason"]


def test_portfolio_risk_blocks_when_position_count_is_at_limit():
    result = evaluate_portfolio_risk(make_request(
        open_positions=[{"risk_amount": 0}] * MAX_OPEN_POSITIONS,
    ))

    assert result["allowed"] is False
    assert "Maximum number of open positions reached" in result["reason"]


def test_portfolio_risk_blocks_when_combined_risk_exceeds_cap():
    result = evaluate_portfolio_risk(make_request(
        open_positions=[{"risk_amount": 1_001}],
    ))

    assert result["allowed"] is False
    assert "exceeds the portfolio risk limit" in result["reason"]


def test_portfolio_risk_allows_combined_risk_exactly_at_cap():
    # Existing risk plus the proposed 1% risk equals the 2% portfolio cap.
    result = evaluate_portfolio_risk(make_request(
        open_positions=[{"risk_amount": 1_000}],
    ))

    assert result["allowed"] is True
    assert result["aggregate_risk_amount"] == 2_000


@pytest.mark.parametrize(
    "overrides",
    [
        {"proposed_risk_fraction": 0.010001},
        {"max_open_risk_fraction": MAX_OPEN_RISK_FRACTION + 0.000001},
        {"max_positions": MAX_OPEN_POSITIONS + 1},
        {"open_positions": [{"risk_amount": -1}]},
        {"open_positions": [{"risk_amount": float("nan")}]},
    ],
)
def test_portfolio_risk_rejects_unsafe_configuration_and_positions(overrides):
    with pytest.raises(ValidationError):
        make_request(**overrides)


def test_portfolio_risk_rejects_peak_equity_below_current_equity():
    with pytest.raises(ValidationError):
        make_request(equity=101_000, peak_equity=100_000)


def test_portfolio_risk_fails_closed_on_numeric_overflow():
    result = evaluate_portfolio_risk(make_request(
        equity=1e308,
        day_start_equity=1e308,
        peak_equity=1e308,
        open_positions=[{"risk_amount": 1e308}, {"risk_amount": 1e308}],
    ))

    assert result["allowed"] is False
    assert result["execution_enabled"] is False
