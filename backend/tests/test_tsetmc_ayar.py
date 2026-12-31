from datetime import datetime, timezone, timedelta
from app.tsetmc_ayar import normalize_ayar_quote, _date_time_stamp, _find_ayar_instrument

NOW = datetime(2026, 12, 2, 8, 0, 0, tzinfo=timezone.utc)
SEARCH = {"instrumentSearch": [{
    "insCode": "12345678901234567",
    "lVal18AFC": "عیار",
    "lVal30": "صندوق طلای عیار مفید",
}]}


def _quote(*, age_seconds=20, state="مجاز", price=700000):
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
    stale = normalize_ayar_quote(SEARCH, _quote(age_seconds=181), NOW)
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


def test_quote_records_retrieval_and_exchange_timestamps_separately():
    result = normalize_ayar_quote(SEARCH, _quote(), NOW)
    assert result["retrieved_at"] == NOW.isoformat()
    assert result["timestamp_semantics"] == "provider_last_trade_time"
    assert result["source_endpoint"] == "/api/ClosingPrice/GetClosingPriceInfo/{insCode}"


def test_quote_rejects_naive_retrieval_timestamp():
    result = normalize_ayar_quote(SEARCH, _quote(), datetime(2026, 12, 2, 8, 0))
    assert result["status"] == "UNAVAILABLE"
    assert result["reason"] == "RETRIEVAL_TIMESTAMP_MUST_BE_TIMEZONE_AWARE"


def test_cdn_failover_uses_required_headers_and_validates_quote(monkeypatch):
    import asyncio
    import httpx
    from zoneinfo import ZoneInfo
    import app.tsetmc_ayar as adapter

    now = datetime.now(timezone.utc)
    tehran = now.astimezone(ZoneInfo("Asia/Tehran"))
    search_payload = {"instrumentSearch": [{
        "insCode": "34144395039913458",
        "lVal18AFC": "عیار",
        "lVal30": "صندوق طلای عیار مفید",
    }]}
    quote_payload = {"closingPriceInfo": {
        "insCode": "34144395039913458",
        "pDrCotVal": 700000,
        "pClosing": 699000,
        "finalLastDate": int(tehran.strftime("%Y%m%d")),
        "lastHEven": int(tehran.strftime("%H%M%S")),
        "instrumentState": {"cEtavalTitle": "مجاز"},
    }}

    class Response:
        def __init__(self, payload):
            self.payload = payload
        def raise_for_status(self):
            return None
        def json(self):
            return self.payload

    class FakeClient:
        def __init__(self, **kwargs):
            self.calls = []
        async def __aenter__(self):
            return self
        async def __aexit__(self, *args):
            return None
        async def get(self, url, headers):
            self.calls.append((url, headers))
            if "cdn.tsetmc.com" in url and "cdn4." not in url:
                raise httpx.ConnectError("primary CDN unreachable", request=httpx.Request("GET", url))
            if "GetInstrumentSearch" in url:
                return Response(search_payload)
            return Response(quote_payload)

    fake = FakeClient()
    monkeypatch.setattr(adapter.httpx, "AsyncClient", lambda **kwargs: fake)
    result = asyncio.run(adapter.fetch_ayar_shadow_quote())

    assert result["source_host"] == "cdn4.tsetmc.com"
    assert result["status"] == "LIVE"
    assert result["price"] == 70000
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False
    assert len(fake.calls) == 3
    for _, headers in fake.calls:
        assert headers["User-Agent"]
        assert headers["Referer"] == "https://www.tsetmc.com/"
        assert headers["Origin"] == "https://www.tsetmc.com"

def test_cdn_failover_continues_when_search_index_has_no_exact_ayar_match(monkeypatch):
    import asyncio
    import httpx
    from zoneinfo import ZoneInfo
    import app.tsetmc_ayar as adapter

    now = datetime.now(timezone.utc)
    tehran = now.astimezone(ZoneInfo("Asia/Tehran"))
    search_payload = {"instrumentSearch": [{
        "insCode": "34144395039913458",
        "lVal18AFC": "عیار",
        "lVal30": "صندوق طلای عیار مفید",
    }]}
    quote_payload = {"closingPriceInfo": {
        "insCode": "34144395039913458",
        "pDrCotVal": 700000,
        "pClosing": 699000,
        "finalLastDate": int(tehran.strftime("%Y%m%d")),
        "lastHEven": int(tehran.strftime("%H%M%S")),
        "instrumentState": {"cEtavalTitle": "مجاز"},
    }}

    class Response:
        def __init__(self, payload):
            self.payload = payload
        def raise_for_status(self):
            return None
        def json(self):
            return self.payload

    class FakeClient:
        def __init__(self, **kwargs):
            self.calls = []
        async def __aenter__(self):
            return self
        async def __aexit__(self, *args):
            return None
        async def get(self, url, headers):
            self.calls.append(url)
            if "cdn.tsetmc.com" in url and "cdn4." not in url:
                return Response({"instrumentSearch": []})
            if "GetInstrumentSearch" in url:
                return Response(search_payload)
            return Response(quote_payload)

    fake = FakeClient()
    monkeypatch.setattr(adapter.httpx, "AsyncClient", lambda **kwargs: fake)
    result = asyncio.run(adapter.fetch_ayar_shadow_quote())

    assert result["source_host"] == "cdn4.tsetmc.com"
    assert result["status"] == "LIVE"
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False
    assert len(fake.calls) == 3

