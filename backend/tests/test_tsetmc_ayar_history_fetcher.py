from datetime import datetime, timezone
from unittest.mock import patch

from app import tsetmc_ayar_history_fetcher as fetcher


def test_fetcher_uses_resolved_instrument_and_stops_after_minimum_history():
    calls = []

    def fake_get_json(path, timeout=8):
        calls.append(path)
        if path.startswith("Instrument/"):
            return {"instrumentSearch": [{
                "lVal18AFC": "عیار",
                "lVal30": "صندوق طلای عیار مفید",
                "insCode": "12345678901234567",
            }]}
        if path.startswith("ClosingPrice/"):
            return {"closingPriceDaily": [
                {"dEven": "20261224", "zTotTran": 10, "qTotTran5J": 100},
                {"dEven": "20261223", "zTotTran": 10, "qTotTran5J": 100},
            ]}
        if path.startswith("Trade/"):
            return {"tradeHistory": [{"nTran": 1}]}
        raise AssertionError(path)

    diagnostic = {
        "candle_count": 200,
        "blockers": [
            "AUTHORITATIVE_AYAR_INSTRUMENT_IDENTITY_NOT_VERIFIED",
            "OFFICIAL_SESSION_AND_HOLIDAY_CALENDAR_NOT_CONNECTED",
        ],
        "decision": "WAIT",
        "signal_eligible": False,
        "execution_enabled": False,
    }
    with patch.object(fetcher, "_get_json", side_effect=fake_get_json), patch.object(
        fetcher, "build_ayar_trade_candle_history", return_value=diagnostic
    ):
        result = fetcher.fetch_ayar_executed_trade_history(
            now=datetime(2026, 12, 24, 15, 0, tzinfo=timezone.utc),
            min_candles=200,
            max_trading_days=20,
        )

    assert result["source_instrument_id"] == "12345678901234567"
    assert result["trading_days_fetched"] == 1
    assert calls == [
        "Instrument/GetInstrumentSearch/%D8%B9%DB%8C%D8%A7%D8%B1",
        "ClosingPrice/GetClosingPriceDailyList/12345678901234567/0",
        "Trade/GetTradeHistory/12345678901234567/20261224/false",
    ]
    assert result["decision"] == "WAIT"
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False
    assert "OFFICIAL_SESSION_AND_HOLIDAY_CALENDAR_NOT_CONNECTED" in result["blockers"]


def test_fetcher_blocks_ambiguous_instrument_search():
    with patch.object(
        fetcher,
        "_get_json",
        return_value={"instrumentSearch": [
            {"lVal18AFC": "عیار", "lVal30": "صندوق طلای عیار", "insCode": "123456789"},
            {"lVal18AFC": "عیار", "lVal30": "صندوق طلای عیار", "insCode": "987654321"},
        ]},
    ):
        result = fetcher.fetch_ayar_executed_trade_history()

    assert result["status"] == "FETCH_DIAGNOSTIC_BLOCKED"
    assert result["blockers"] == ["IDENTITY_UNAVAILABLE_OR_AMBIGUOUS"]
    assert result["decision"] == "WAIT"
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False


def test_fetcher_rejects_unbounded_or_naive_arguments():
    try:
        fetcher.fetch_ayar_executed_trade_history(max_trading_days=251)
    except ValueError as error:
        assert "max_trading_days" in str(error)
    else:
        raise AssertionError("expected max_trading_days validation")

    try:
        fetcher.fetch_ayar_executed_trade_history(
            now=datetime(2026, 12, 24, 12, 0)
        )
    except ValueError as error:
        assert "timezone-aware" in str(error)
    else:
        raise AssertionError("expected timezone validation")


def test_fetcher_blocks_missing_or_malformed_daily_history():
    with patch.object(fetcher, "_get_json", side_effect=[
        {"instrumentSearch": [{
            "lVal18AFC": "عیار",
            "lVal30": "صندوق طلای عیار مفید",
            "insCode": "12345678901234567",
        }]},
        {"unexpected": []},
    ]):
        result = fetcher.fetch_ayar_executed_trade_history()

    assert result["status"] == "FETCH_DIAGNOSTIC_BLOCKED"
    assert result["blockers"] == ["DAILY_TRADING_HISTORY_UNAVAILABLE"]
    assert result["history"] is None
    assert result["decision"] == "WAIT"
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False


def test_fetcher_blocks_invalid_trade_history_schema_without_using_partial_day():
    with patch.object(fetcher, "_get_json", side_effect=[
        {"instrumentSearch": [{
            "lVal18AFC": "عیار",
            "lVal30": "صندوق طلای عیار مفید",
            "insCode": "12345678901234567",
        }]},
        {"closingPriceDaily": [{"dEven": "20261224", "zTotTran": 10, "qTotTran5J": 100}]},
        {"unexpected": [{"nTran": 1}]},
    ]):
        result = fetcher.fetch_ayar_executed_trade_history(
            now=datetime(2026, 12, 24, 15, 0, tzinfo=timezone.utc),
            max_trading_days=1,
        )

    assert result["status"] == "FETCH_DIAGNOSTIC_BLOCKED"
    assert result["trading_days_fetched"] == 0
    assert result["day_errors"] == [{
        "date": "20261224",
        "reason": "TRADE_HISTORY_SCHEMA_INVALID",
    }]
    assert "ONE_OR_MORE_DAILY_TRADE_PAYLOADS_UNAVAILABLE" in result["blockers"]
    assert result["decision"] == "WAIT"
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False


def test_fetcher_records_transport_failure_and_never_promotes_partial_history():
    from urllib.error import URLError

    with patch.object(fetcher, "_get_json", side_effect=[
        {"instrumentSearch": [{
            "lVal18AFC": "عیار",
            "lVal30": "صندوق طلای عیار مفید",
            "insCode": "12345678901234567",
        }]},
        {"closingPriceDaily": [{"dEven": "20261224", "zTotTran": 10, "qTotTran5J": 100}]},
        URLError("temporary upstream failure"),
    ]):
        result = fetcher.fetch_ayar_executed_trade_history(
            now=datetime(2026, 12, 24, 15, 0, tzinfo=timezone.utc),
            max_trading_days=1,
        )

    assert result["status"] == "FETCH_DIAGNOSTIC_BLOCKED"
    assert result["trading_days_fetched"] == 0
    assert result["day_errors"][0]["reason"] == "SOURCE_UNAVAILABLE"
    assert "ONE_OR_MORE_DAILY_TRADE_PAYLOADS_UNAVAILABLE" in result["blockers"]
    assert result["decision"] == "WAIT"
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False


def test_fetcher_rejects_non_instrument_search_payload():
    with patch.object(fetcher, "_get_json", return_value={"unexpected": []}):
        result = fetcher.fetch_ayar_executed_trade_history()

    assert result["status"] == "FETCH_DIAGNOSTIC_BLOCKED"
    assert result["blockers"] == ["IDENTITY_UNAVAILABLE_OR_AMBIGUOUS"]
    assert result["decision"] == "WAIT"
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False


def test_fetcher_rejects_conflicting_isin_from_tsetmc_identity_payload():
    with patch.object(
        fetcher,
        "_get_json",
        return_value={"instrumentSearch": [{
            "lVal18AFC": "عیار",
            "lVal30": "صندوق طلای عیار مفید",
            "insCode": "12345678901234567",
            "cIsin": "IRTKMOFD9999",
        }]},
    ):
        result = fetcher.fetch_ayar_executed_trade_history()

    assert result["status"] == "FETCH_DIAGNOSTIC_BLOCKED"
    assert result["blockers"] == ["INSTRUMENT_ISIN_MISMATCH"]
    assert result["diagnostics"]["observed_isin"] == "IRTKMOFD9999"
    assert result["diagnostics"]["expected_isin"] == "IRTKMOFD0001"
    assert result["decision"] == "WAIT"
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False


def test_fetcher_does_not_claim_identity_verified_when_isin_is_absent():
    calls = []

    def fake_get_json(path, timeout=8):
        calls.append(path)
        if path.startswith("Instrument/"):
            return {"instrumentSearch": [{
                "lVal18AFC": "عیار",
                "lVal30": "صندوق طلای عیار مفید",
                "insCode": "12345678901234567",
            }]}
        if path.startswith("ClosingPrice/"):
            return {"closingPriceDaily": [{"dEven": "20261224", "zTotTran": 0, "qTotTran5J": 0}]}
        if path.startswith("Trade/"):
            return {"tradeHistory": []}
        raise AssertionError(path)

    with patch.object(fetcher, "_get_json", side_effect=fake_get_json):
        result = fetcher.fetch_ayar_executed_trade_history(
            now=datetime(2026, 12, 24, 15, 0, tzinfo=timezone.utc),
            max_trading_days=1,
        )

    assert result["source_isin"] is None
    assert result["identity_validation"] == "AUTHORITATIVE_AYAR_IDENTITY_NOT_VERIFIED"
    assert "AUTHORITATIVE_AYAR_INSTRUMENT_IDENTITY_NOT_VERIFIED" in result["blockers"]
    assert result["decision"] == "WAIT"
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False


def test_fetcher_can_probe_allowlisted_tsetmc_mirror_without_changing_request_mode():
    calls = []

    def fake_get_json(path, timeout=8, base_url=None):
        calls.append((path, base_url))
        if path.startswith("Instrument/"):
            return {"instrumentSearch": [{
                "lVal18AFC": "عیار",
                "lVal30": "صندوق طلای عیار مفید",
                "insCode": "34144395039913458",
            }]}
        if path.startswith("ClosingPrice/"):
            return {"closingPriceDaily": [
                {"dEven": "20261224", "zTotTran": 0, "qTotTran5J": 0}
            ]}
        if path.startswith("Trade/"):
            return {"tradeHistory": []}
        raise AssertionError(path)

    with patch.object(fetcher, "_get_json", side_effect=fake_get_json):
        result = fetcher.fetch_ayar_executed_trade_history(
            now=datetime(2026, 12, 24, 15, 0, tzinfo=timezone.utc),
            max_trading_days=1,
            api_base="https://cdn10.tsetmc.com/api/",
        )

    assert result["api_host"] == "https://cdn10.tsetmc.com/api/"
    assert calls == [
        ("Instrument/GetInstrumentSearch/%D8%B9%DB%8C%D8%A7%D8%B1", "https://cdn10.tsetmc.com/api/"),
        ("ClosingPrice/GetClosingPriceDailyList/34144395039913458/0", "https://cdn10.tsetmc.com/api/"),
        ("Trade/GetTradeHistory/34144395039913458/20261224/false", "https://cdn10.tsetmc.com/api/"),
    ]
    assert result["decision"] == "WAIT"
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False


def test_fetcher_rejects_unapproved_tsetmc_host():
    try:
        fetcher.fetch_ayar_executed_trade_history(api_base="https://example.com/api/")
    except ValueError as error:
        assert "unsupported TSETMC API host" in str(error)
    else:
        raise AssertionError("expected unsupported host validation")
