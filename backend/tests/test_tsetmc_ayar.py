from datetime import datetime, timezone, timedelta
from app.tsetmc_ayar import normalize_ayar_quote, _date_time_stamp, _find_ayar_instrument

NOW = datetime(2026, 12, 2, 8, 0, 0, tzinfo=timezone.utc)
SEARCH = {"instrumentSearch": [{
    "insCode": "12345678901234567",
    "lVal18AFC": "عیار",
    "lVal30": "صندوق طلای عیار مفید",
}]}


def _quote(*, age_seconds=2, state="مجاز", price=700000):
    stamp = NOW - timedelta(seconds=age_seconds)
    tehran = stamp.astimezone(__import__("zoneinfo").ZoneInfo("Asia/Tehran"))
    return {"closingPriceInfo": {
        "insCode": "12345678901234567",
        "pDrCotVal": price,
        "pClosing": 699000,
        "finalLastDate": int(tehran.strftime("%Y%m%d")),
        "lastHEven": int(tehran.strftime("%H%M%S")),
        "instrumentState": {"cEtavalTitle": state},
    }}


def test_ayar_quote_requires_exact_unique_instrument_identity():
    assert _find_ayar_instrument(SEARCH)["insCode"] == "12345678901234567"
    assert _find_ayar_instrument({"instrumentSearch": SEARCH["instrumentSearch"] * 2}) is None
    assert _find_ayar_instrument({"instrumentSearch": [{
        **SEARCH["instrumentSearch"][0], "lVal18AFC": "عیار2"
    }]}) is None


def test_tsetmc_exchange_timestamp_is_parsed_as_tehran_time():
    stamp = _date_time_stamp(20261202, 113000)
    assert stamp is not None
    assert stamp.tzinfo == timezone.utc


def test_fresh_tradable_ayar_quote_is_converted_from_rial_to_toman():
    result = normalize_ayar_quote(SEARCH, _quote(), NOW)
    assert result["status"] == "LIVE"
    assert result["price"] == 70000
    assert result["close_price"] == 69900
    assert result["unit"] == "تومان/واحد"
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False


def test_stale_or_future_dated_ayar_quote_is_not_displayed_as_live():
    stale = normalize_ayar_quote(SEARCH, _quote(age_seconds=6), NOW)
    future = normalize_ayar_quote(SEARCH, _quote(age_seconds=-45), NOW)
    assert stale["status"] == "STALE" and stale["price"] is None
    assert future["status"] == "STALE" and future["price"] is None


def test_non_tradable_market_state_blocks_ayar_quote():
    result = normalize_ayar_quote(SEARCH, _quote(state="ممنوع-متوقف"), NOW)
    assert result["status"] == "MARKET_NOT_TRADABLE"
    assert result["price"] is None


def test_mismatched_instrument_code_fails_closed():
    payload = _quote()
    payload["closingPriceInfo"]["insCode"] = "999"
    result = normalize_ayar_quote(SEARCH, payload, NOW)
    assert result["status"] == "UNAVAILABLE"
    assert result["price"] is None


def test_invalid_price_and_missing_source_timestamp_fail_closed():
    bad_price = normalize_ayar_quote(SEARCH, _quote(price=float("nan")), NOW)
    missing_time_payload = _quote()
    del missing_time_payload["closingPriceInfo"]["lastHEven"]
    missing_time = normalize_ayar_quote(SEARCH, missing_time_payload, NOW)
    assert bad_price["status"] == "UNAVAILABLE"
    assert missing_time["status"] == "STALE"
    assert missing_time["price"] is None


def test_ayar_quote_at_five_seconds_is_fresh_but_six_seconds_is_stale():
    fresh = normalize_ayar_quote(SEARCH, _quote(age_seconds=5), NOW)
    stale = normalize_ayar_quote(SEARCH, _quote(age_seconds=6), NOW)
    assert fresh["status"] == "LIVE"
    assert stale["status"] == "STALE"
    assert stale["price"] is None
