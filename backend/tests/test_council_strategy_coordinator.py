from datetime import datetime, timedelta, timezone

from app.council.coordinator import coordinate_ayar_council
from app.council.data_integrity import AYAR_INSCODE
from app.council.strategy_evaluator import evaluate_registered_ema_strategy
from app.schemas import Candle

NOW = datetime(2026, 12, 22, 10, 0, tzinfo=timezone.utc)
PROVENANCE = {
    "symbol": "AYAR", "instrument_code": AYAR_INSCODE,
    "source": "TSETMC", "provenance_verified": True,
    "data_status": "HISTORICAL_VALIDATED", "ohlc_type": "COMPLETED_CANDLES",
}


def make_candles(count=500):
    rows = []
    start = NOW - timedelta(minutes=count - 1)
    for i in range(count):
        # Deterministic oscillating series for test coverage only.
        close = 650000 + i * 8 + (1200 if (i // 18) % 2 else -1200)
        rows.append(Candle(
            timestamp=start + timedelta(minutes=i), open=close - 2,
            high=close + 10, low=close - 10, close=close, volume=1000,
        ))
    return rows


def test_strategy_evaluator_is_research_only_and_cost_aware():
    result = evaluate_registered_ema_strategy(
        make_candles(), PROVENANCE, timeframe="1m",
        fee_bps_per_side=10, slippage_bps_per_side=5, now=NOW,
    )
    assert result["candidate"] == "WAIT"
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False
    assert result["status"] in {"RESEARCH_METRICS_ONLY", "NO_TRADES_IN_HOLDOUT"}
    if result["status"] == "RESEARCH_METRICS_ONLY":
        assert result["metrics"]["fee_bps_per_side"] == 10
        assert result["metrics"]["slippage_bps_per_side"] == 5
        assert result["metrics"]["holdout_fraction"] == 0.30


def test_strategy_evaluator_rejects_non_ayar_or_unverified_data():
    result = evaluate_registered_ema_strategy(
        make_candles(), {**PROVENANCE, "instrument_code": "0"},
        timeframe="1m", fee_bps_per_side=0, slippage_bps_per_side=0, now=NOW,
    )
    assert result["status"] == "BLOCKED"
    assert result["candidate"] == "WAIT"


def test_strategy_evaluator_rejects_invalid_cost_assumptions():
    result = evaluate_registered_ema_strategy(
        make_candles(), PROVENANCE, timeframe="1m",
        fee_bps_per_side=-1, slippage_bps_per_side=5, now=NOW,
    )
    assert result["status"] == "BLOCKED"


def test_coordinator_vetoes_missing_data_audit():
    result = coordinate_ayar_council(data_audit={}, analyst_results=[])
    assert result["status"] == "VETOED"
    assert result["candidate"] == "WAIT"
    assert result["signal_eligible"] is False


def test_coordinator_never_converts_analyst_votes_to_live_signal():
    audit = {"status": "VALID_FOR_DISPLAY", "instrument": "AYAR", "instrument_code": AYAR_INSCODE}
    analyst = {"instrument": "AYAR", "candidate": "WAIT", "signal_eligible": False,
               "execution_enabled": False, "blockers": ["FEATURES_ONLY"]}
    result = coordinate_ayar_council(
        data_audit=audit, analyst_results=[analyst],
        risk_clearance={"cleared": True}, challenger_clearance={"cleared": True},
    )
    assert result["status"] == "REVIEW_ONLY"
    assert result["candidate"] == "WAIT"
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False
    assert "COUNCIL_RELEASE_POLICY_IS_WAIT_ONLY" in result["blockers"]


def test_coordinator_rejects_malformed_clearance_objects():
    audit = {"status": "VALID_FOR_DISPLAY", "instrument": "AYAR", "instrument_code": AYAR_INSCODE}
    analyst = {"instrument": "AYAR", "candidate": "WAIT", "signal_eligible": False,
               "execution_enabled": False, "blockers": []}
    result = coordinate_ayar_council(
        data_audit=audit, analyst_results=[analyst],
        risk_clearance="yes", challenger_clearance=[],
    )
    assert result["status"] == "REVIEW_ONLY"
    assert "INDEPENDENT_RISK_CLEARANCE_MISSING" in result["blockers"]
    assert "INDEPENDENT_CHALLENGER_CLEARANCE_MISSING" in result["blockers"]
    assert result["execution_enabled"] is False
