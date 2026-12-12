from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo

from app.iran_gold_etfs import normalize_gold_etf_quote, _find_exact_gold_etf

NOW = datetime(2026, 12, 2, 8, 0, 0, tzinfo=timezone.utc)
SEARCH = {"instrumentSearch": [{
    "insCode": "12345678901234567",
    "lVal18AFC": "طلا",
    "lVal30": "صندوق سرمایه گذاری پشتوانه طلای لوتوس",
}]}


def quote_payload(*, age_seconds=20, state="مجاز", instrument_code="12345678901234567"):
    stamp = NOW - timedelta(seconds=age_seconds)
    tehran = stamp.astimezone(ZoneInfo("Asia/Tehran"))
    return {"closingPriceInfo": {
        "insCode": instrument_code,
        "pDrCotVal": 701000,
        "pClosing": 700000,
        "priceYesterday": 690000,
        "finalLastDate": int(tehran.strftime("%Y%m%d")),
        "lastHEven": int(tehran.strftime("%H%M%S")),
        "instrumentState": {"cEtavalTitle": state},
    }}


def test_exact_gold_etf_identity_is_required():
    assert _find_exact_gold_etf(SEARCH, "طلا")["insCode"] == "12345678901234567"
    assert _find_exact_gold_etf({"instrumentSearch": SEARCH["instrumentSearch"] * 2}, "طلا") is None
    not_a_fund = {"instrumentSearch": [{
        **SEARCH["instrumentSearch"][0], "lVal30": "شرکت طلای نمونه"
    }]}
    assert _find_exact_gold_etf(not_a_fund, "طلا") is None


def test_fresh_gold_etf_quote_converts_rial_to_toman_and_computes_close_change():
    result = normalize_gold_etf_quote("طلا", SEARCH, quote_payload(), NOW)
    assert result["status"] == "LIVE"
    assert result["price"] == 70100
    assert result["close_price"] == 70000
    assert result["change_pct"] == 1.449
    assert result["unit"] == "تومان/واحد"
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False


def test_stale_or_future_gold_etf_quote_is_not_live():
    stale = normalize_gold_etf_quote("طلا", SEARCH, quote_payload(age_seconds=181), NOW)
    future = normalize_gold_etf_quote("طلا", SEARCH, quote_payload(age_seconds=-45), NOW)
    assert stale["status"] == "STALE" and stale["price"] is None
    assert future["status"] == "STALE" and future["price"] is None


def test_non_tradable_gold_etf_is_blocked():
    result = normalize_gold_etf_quote("طلا", SEARCH, quote_payload(state="ممنوع-متوقف"), NOW)
    assert result["status"] == "MARKET_NOT_TRADABLE"
    assert result["price"] is None


def test_instrument_code_mismatch_fails_closed():
    result = normalize_gold_etf_quote(
        "طلا", SEARCH, quote_payload(instrument_code="999"), NOW
    )
    assert result["status"] == "UNAVAILABLE"
    assert result["price"] is None
