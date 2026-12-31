from datetime import datetime, timezone, timedelta

from app.ayar_market_state import evaluate_ayar_trading_state as _evaluate_ayar_trading_state


def evaluate_ayar_trading_state(quote, schedule, *, now):
    # Unit-test-only trusted verifier injection. Production API intentionally
    # supplies no verifier until an official source adapter is implemented.
    return _evaluate_ayar_trading_state(
        quote, schedule, now=now,
        schedule_verifier=lambda candidate: isinstance(candidate, dict)
        and candidate.get("source_authority_verified") is True,
    )

NOW = datetime(2026, 12, 28, 9, 0, tzinfo=timezone.utc)
CODE = "34144395039913458"


def quote():
    return {"source": "TSETMC", "status": "LIVE", "instrument_code": CODE,
            "timestamp": NOW.isoformat(), "market_state": "مجاز-محفوظ"}


def schedule():
    # 12:30–13:30 Tehran = 09:00–10:00 UTC in winter.
    return {"source_authority_verified": True, "instrument_code": CODE,
            "source": "official-exchange-notice", "version": "v1",
            "effective_from": "2026-01-01", "timezone": "Asia/Tehran",
            "retrieved_at": NOW.isoformat(), "holidays": [],
            "sessions": [{"weekday": 0, "start": "12:30", "end": "13:30"}]}


def test_missing_schedule_fails_closed():
    result = evaluate_ayar_trading_state(quote(), None, now=NOW)
    assert result["status"] == "UNKNOWN"
    assert result["decision"] == "WAIT"
    assert result["execution_enabled"] is False


def test_open_only_inside_explicit_instrument_session():
    result = evaluate_ayar_trading_state(quote(), schedule(), now=NOW)
    assert result["status"] == "OPEN"
    assert result["signal_eligible"] is False


def test_outside_session_is_closed():
    later = NOW + timedelta(hours=2)
    fresh_quote = quote()
    fresh_quote["timestamp"] = later.isoformat()
    result = evaluate_ayar_trading_state(fresh_quote, schedule(), now=later)
    assert result["status"] == "CLOSED"
    assert result["reason_codes"] == ["OUTSIDE_DECLARED_SESSION"]


def test_holiday_is_closed_even_inside_weekly_session():
    data = schedule()
    data["holidays"] = ["2026-12-28"]
    result = evaluate_ayar_trading_state(quote(), data, now=NOW)
    assert result["status"] == "CLOSED"
    assert result["reason_codes"] == ["OFFICIAL_HOLIDAY"]


def test_unverified_authority_never_reports_open():
    data = schedule()
    data["source_authority_verified"] = False
    assert evaluate_ayar_trading_state(quote(), data, now=NOW)["status"] == "UNKNOWN"


def test_stale_quote_never_reports_open():
    data = quote()
    data["timestamp"] = (NOW - timedelta(minutes=4)).isoformat()
    assert evaluate_ayar_trading_state(data, schedule(), now=NOW)["status"] == "UNKNOWN"


def test_wrong_instrument_schedule_never_reports_open():
    data = schedule()
    data["instrument_code"] = "123"
    assert evaluate_ayar_trading_state(quote(), data, now=NOW)["status"] == "UNKNOWN"


def test_future_or_naive_evaluation_time_fails_closed():
    result = evaluate_ayar_trading_state(quote(), schedule(), now=datetime(2026, 12, 28, 9))
    assert result["status"] == "UNKNOWN"


def test_invalid_quote_never_reports_closed_from_schedule_only():
    later = NOW + timedelta(hours=2)
    stale = quote()
    stale["timestamp"] = (later - timedelta(minutes=4)).isoformat()
    result = evaluate_ayar_trading_state(stale, schedule(), now=later)
    assert result["status"] == "UNKNOWN"
    assert result["decision"] == "WAIT"
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False


def test_future_quote_timestamp_fails_closed():
    future = quote()
    future["timestamp"] = (NOW + timedelta(minutes=1)).isoformat()
    result = evaluate_ayar_trading_state(future, schedule(), now=NOW)
    assert result["status"] == "UNKNOWN"
    assert "QUOTE_TIMESTAMP_STALE_OR_INVALID" in result["reason_codes"]


def test_expired_schedule_fails_closed():
    data = schedule()
    data["effective_to"] = "2026-12-27"
    result = evaluate_ayar_trading_state(quote(), data, now=NOW)
    assert result["status"] == "UNKNOWN"
    assert result["reason_codes"] == ["SCHEDULE_SCHEMA_OR_EFFECTIVE_DATE_INVALID"]


def test_invalid_schedule_timezone_fails_closed():
    data = schedule()
    data["timezone"] = "Not/A_Real_Zone"
    result = evaluate_ayar_trading_state(quote(), data, now=NOW)
    assert result["status"] == "UNKNOWN"
    assert result["reason_codes"] == ["SCHEDULE_TIMEZONE_INVALID"]


def test_instrument_halted_state_never_reports_open():
    data = quote()
    data["market_state"] = "مجاز-متوقف"
    result = evaluate_ayar_trading_state(data, schedule(), now=NOW)
    assert result["status"] == "UNKNOWN"
    assert "INSTRUMENT_NOT_CONFIRMED_TRADABLE" in result["reason_codes"]



def test_self_asserted_authority_boolean_is_not_trusted_without_verifier():
    result = _evaluate_ayar_trading_state(quote(), schedule(), now=NOW)
    assert result["status"] == "UNKNOWN"
    assert result["decision"] == "WAIT"
    assert "OFFICIAL_SCHEDULE_AUTHORITY_NOT_VERIFIED" in result["reason_codes"]
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False



def test_schedule_verifier_exception_fails_closed():
    result = _evaluate_ayar_trading_state(
        quote(), schedule(), now=NOW,
        schedule_verifier=lambda candidate: (_ for _ in ()).throw(RuntimeError("verifier unavailable")),
    )
    assert result["status"] == "UNKNOWN"
    assert "OFFICIAL_SCHEDULE_AUTHORITY_NOT_VERIFIED" in result["reason_codes"]
    assert result["execution_enabled"] is False


def test_truthy_non_boolean_verifier_result_is_not_authority():
    result = _evaluate_ayar_trading_state(
        quote(), schedule(), now=NOW,
        schedule_verifier=lambda candidate: "verified",
    )
    assert result["status"] == "UNKNOWN"
    assert "OFFICIAL_SCHEDULE_AUTHORITY_NOT_VERIFIED" in result["reason_codes"]
    assert result["signal_eligible"] is False
