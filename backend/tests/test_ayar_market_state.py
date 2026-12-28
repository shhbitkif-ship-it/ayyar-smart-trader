from datetime import datetime, timezone, timedelta

from app.ayar_market_state import evaluate_ayar_trading_state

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
    later = NOW + timedelta(hours=2)\n    fresh_quote = quote()\n    fresh_quote["timestamp"] = later.isoformat()\n    result = evaluate_ayar_trading_state(fresh_quote, schedule(), now=later)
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
