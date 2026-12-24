from datetime import datetime, timezone, timedelta

from app.ayar_data_health import assess_ayar_quote_health, FRESHNESS_LIMIT_SECONDS
from app.council.data_integrity import AYAR_INSCODE

NOW = datetime(2026, 12, 24, 9, 0, tzinfo=timezone.utc)


def quote(*, age=20, status="LIVE", **overrides):
    stamp = (NOW - timedelta(seconds=age)).isoformat()
    value = {
        "symbol": "AYAR",
        "instrument_code": AYAR_INSCODE,
        "source": "TSETMC",
        "status": status,
        "timestamp": stamp,
        "price": 72500.0,
        "unit": "تومان/واحد",
    }
    value.update(overrides)
    return value


def test_fresh_exact_ayar_quote_is_healthy_but_never_signal_eligible():
    result = assess_ayar_quote_health(quote(), NOW)
    assert result["source_status"] == "OK"
    assert result["age_seconds"] == 20
    assert result["price"] == 72500.0
    assert result["signal_eligible"] is False
    assert result["live_eligible"] is False
    assert result["execution_enabled"] is False


def test_old_source_timestamp_is_stale_and_price_is_hidden():
    result = assess_ayar_quote_health(quote(age=FRESHNESS_LIMIT_SECONDS + 1), NOW)
    assert result["source_status"] == "STALE"
    assert result["price"] is None


def test_missing_or_malformed_timestamp_is_invalid():
    missing = quote()
    missing["timestamp"] = None
    malformed = quote(timestamp="not-a-time")
    assert assess_ayar_quote_health(missing, NOW)["source_status"] == "INVALID"
    assert assess_ayar_quote_health(malformed, NOW)["source_status"] == "INVALID"


def test_future_timestamp_beyond_clock_tolerance_is_invalid():
    result = assess_ayar_quote_health(quote(age=-31), NOW)
    assert result["source_status"] == "INVALID"
    assert result["price"] is None


def test_wrong_instrument_identity_is_invalid():
    result = assess_ayar_quote_health(quote(instrument_code="123"), NOW)
    assert result["source_status"] == "INVALID"
    assert result["instrument_identity_verified"] is False


def test_unavailable_and_nontradable_states_are_preserved():
    unavailable = assess_ayar_quote_health(quote(status="UNAVAILABLE"), NOW)
    nontradable = assess_ayar_quote_health(quote(status="MARKET_NOT_TRADABLE"), NOW)
    assert unavailable["source_status"] == "UNAVAILABLE"
    assert nontradable["source_status"] == "MARKET_NOT_TRADABLE"
    assert unavailable["price"] is None
    assert nontradable["price"] is None


def test_invalid_live_price_fails_closed():
    result = assess_ayar_quote_health(quote(price=float("nan")), NOW)
    assert result["source_status"] == "INVALID"
    assert result["price"] is None
