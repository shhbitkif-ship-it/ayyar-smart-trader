from app.council.risk_auditor import audit_ayar_risk


def valid_args():
    return {
        "capital": 1_000_000,
        "entry_price": 100,
        "stop_loss": 95,
        "take_profit": 112,
        "risk_pct": 1,
        "max_daily_loss_pct": 2,
        "daily_loss_pct": 0.5,
        "current_drawdown_pct": 1,
        "max_drawdown_pct": 10,
        "round_trip_cost_bps": 20,
    }


def test_risk_auditor_calculates_hypothetical_size_but_never_clears():
    result = audit_ayar_risk(**valid_args())
    assert result["status"] == "RESEARCH_ONLY"
    assert result["metrics"]["position_units_hypothetical"] > 0
    assert result["cleared"] is False
    assert result["candidate"] == "WAIT"
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False


def test_risk_auditor_rejects_invalid_long_setup():
    args = valid_args()
    args["stop_loss"] = args["entry_price"]
    result = audit_ayar_risk(**args)
    assert result["status"] == "INVALID"
    assert "LONG_SETUP_REQUIRES_STOP_BELOW_ENTRY_BELOW_TARGET" in result["blockers"]


def test_risk_auditor_blocks_when_daily_loss_limit_is_reached():
    args = valid_args()
    args["daily_loss_pct"] = args["max_daily_loss_pct"]
    result = audit_ayar_risk(**args)
    assert "DAILY_LOSS_LIMIT_REACHED" in result["blockers"]
    assert result["metrics"]["position_units_hypothetical"] == 0


def test_risk_auditor_rejects_non_finite_inputs():
    args = valid_args()
    args["capital"] = float("nan")
    result = audit_ayar_risk(**args)
    assert result["status"] == "INVALID"
    assert result["cleared"] is False


def test_risk_auditor_caps_position_by_available_capital():
    args = valid_args()
    args["risk_pct"] = 2
    args["stop_loss"] = 99.99
    result = audit_ayar_risk(**args)
    assert result["metrics"]["capital_required"] <= args["capital"]
