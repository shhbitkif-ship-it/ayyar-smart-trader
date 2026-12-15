from app.central_decision import evaluate_research_decision


def market_report(trend="BULLISH", momentum="BULLISH", volatility="RISK_NORMAL"):
    return {
        "status": "RESEARCH_ONLY",
        "analysts": [
            {"analyst": "trend", "status": "READY", "opinion": trend},
            {"analyst": "momentum", "status": "READY", "opinion": momentum},
            {"analyst": "volatility", "status": "READY", "opinion": volatility},
            {"analyst": "volume", "status": "READY", "opinion": "NORMAL"},
        ]
    }


def risk_report(allowed=True, verified=True):
    return {
        "status": "READY",
        "allowed_by_limits": allowed,
        "portfolio_inputs_verified": verified,
        "execution_enabled": False,
    }


def verified_data():
    return {
        "symbol": "AYAR",
        "symbol_verified": True,
        "source_verified": True,
        "freshness_verified": True,
        "price_unit_verified": True,
        "ohlc_verified": True,
    }


def test_missing_reports_fail_closed():
    result = evaluate_research_decision(None, risk_report(), verified_data())
    assert result["classification"] == "WAIT"
    assert result["execution_enabled"] is False


def test_unverified_market_data_always_blocks_watch():
    data = verified_data()
    data["source_verified"] = False
    result = evaluate_research_decision(market_report(), risk_report(), data)
    assert result["classification"] == "WAIT"


def test_wrong_symbol_blocks_watch():
    data = verified_data()
    data["symbol"] = "XAUUSD"
    result = evaluate_research_decision(market_report(), risk_report(), data)
    assert result["classification"] == "WAIT"


def test_market_analyst_disagreement_blocks_watch():
    result = evaluate_research_decision(
        market_report(momentum="BEARISH"), risk_report(), verified_data()
    )
    assert result["classification"] == "WAIT"


def test_high_volatility_blocks_watch():
    result = evaluate_research_decision(
        market_report(volatility="RISK_HIGH"), risk_report(), verified_data()
    )
    assert result["classification"] == "WAIT"


def test_missing_analyst_blocks_watch():
    report = market_report()
    report["analysts"].pop()
    result = evaluate_research_decision(report, risk_report(), verified_data())
    assert result["classification"] == "WAIT"


def test_duplicate_analyst_blocks_watch():
    report = market_report()
    report["analysts"].append(dict(report["analysts"][0]))
    result = evaluate_research_decision(report, risk_report(), verified_data())
    assert result["classification"] == "WAIT"


def test_non_research_ready_market_report_blocks_watch():
    report = market_report()
    report["status"] = "INSUFFICIENT_OR_UNAVAILABLE"
    result = evaluate_research_decision(report, risk_report(), verified_data())
    assert result["classification"] == "WAIT"


def test_portfolio_risk_block_blocks_watch():
    result = evaluate_research_decision(
        market_report(), risk_report(allowed=False), verified_data()
    )
    assert result["classification"] == "WAIT"


def test_unverified_portfolio_inputs_block_watch():
    result = evaluate_research_decision(
        market_report(), risk_report(verified=False), verified_data()
    )
    assert result["classification"] == "WAIT"


def test_all_checks_can_only_produce_non_trading_watch():
    result = evaluate_research_decision(
        market_report(), risk_report(), verified_data()
    )
    assert result["classification"] == "WATCH_LONG"
    assert result["status"] == "RESEARCH_ONLY"
    assert result["decision_eligible"] is False
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False


def test_bearish_consensus_produces_watch_short_not_sell():
    result = evaluate_research_decision(
        market_report(trend="BEARISH", momentum="BEARISH"),
        risk_report(), verified_data()
    )
    assert result["classification"] == "WATCH_SHORT"
    assert result["classification"] != "SELL"
    assert result["execution_enabled"] is False
