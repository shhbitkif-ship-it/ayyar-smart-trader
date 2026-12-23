from app.council.challenger import challenge_ayar_council
from app.council.data_integrity import AYAR_INSCODE


def good_data():
    return {
        "status": "VALID_FOR_DISPLAY", "instrument": "AYAR",
        "instrument_code": AYAR_INSCODE, "source": "TSETMC",
        "unit": "IRR_PER_UNIT", "source_age_seconds": 4,
    }


def good_analyst():
    return {
        "agent_id": "test_analyst", "status": "FEATURES_ONLY",
        "instrument": "AYAR", "candidate": "WAIT",
        "signal_eligible": False, "execution_enabled": False,
        "blockers": [],
    }


def test_challenger_finds_missing_risk_and_never_clears():
    result = challenge_ayar_council(
        data_audit=good_data(), analyst_results=[good_analyst()]
    )
    assert "INDEPENDENT_RISK_EVIDENCE_MISSING" in result["findings"]
    assert result["cleared"] is False
    assert result["candidate"] == "WAIT"
    assert result["signal_eligible"] is False


def test_challenger_detects_wrong_instrument_and_unresolved_blockers():
    analyst = {**good_analyst(), "instrument": "XAUUSD", "blockers": ["NO_OHLC"]}
    result = challenge_ayar_council(
        data_audit=good_data(), analyst_results=[analyst],
        risk_result={"cleared": False, "signal_eligible": False, "execution_enabled": False},
    )
    assert "ANALYST_0_INSTRUMENT_MISMATCH" in result["findings"]
    assert "ANALYST_0_HAS_UNRESOLVED_BLOCKERS" in result["findings"]
    assert "RISK_NOT_CLEARED" in result["findings"]


def test_challenger_rejects_bad_data_audit_and_empty_analysts():
    result = challenge_ayar_council(
        data_audit={"status": "STALE"}, analyst_results=[], risk_result={}
    )
    assert "DATA_AUDIT_NOT_VALID_FOR_DISPLAY" in result["findings"]
    assert "ANALYST_EVIDENCE_MISSING" in result["findings"]
    assert result["cleared"] is False
