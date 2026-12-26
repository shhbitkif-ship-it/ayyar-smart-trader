from datetime import datetime, timezone
from unittest.mock import patch

from app import tsetmc_ayar_history_fetcher as fetcher


def test_fetcher_uses_resolved_instrument_and_stops_after_minimum_history():
    calls = []

    def fake_get_json(path, timeout=8):
        calls.append(path)
        if path.startswith("Instrument/GetInstrumentSearch/"):
            return {"instrumentSearch": [{
                "lVal18AFC": "عیار",
                "cIsin": "IRTKMOFD0001",
                "lVal30": "صندوق طلای عیار مفید",
                "insCode": "12345678901234567",
            }]}
        if path.startswith("Instrument/GetInstrumentIdentity/"):
            return {"instrumentIdentity": {
                "insCode": "12345678901234567",
                "cIsin": "IRTKMOFD0001",
            }}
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
    assert result["trade_feed_completeness"] == "UNVERIFIED_NO_PAGINATION_OR_COMPLETENESS_METADATA"
    assert result["pagination_supported"] is False
    assert result["completeness_proven"] is False
    assert "TRADE_FEED_COMPLETENESS_UNVERIFIED" in result["blockers"]
    assert result["trading_days_fetched"] == 1
    assert calls == [
        "Instrument/GetInstrumentSearch/%D8%B9%DB%8C%D8%A7%D8%B1",
        "Instrument/GetInstrumentIdentity/12345678901234567",
        "ClosingPrice/GetClosingPriceDailyList/12345678901234567/0",
        "Trade/GetTradeHistory/12345678901234567/20261224/false",
    ]
    assert result["decision"] == "WAIT"
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False
    assert "OFFICIAL_SESSION_AND_HOLIDAY_CALENDAR_NOT_CONNECTED" in result["blockers"]
    assert "AUTHORITATIVE_AYAR_INSTRUMENT_IDENTITY_NOT_VERIFIED" not in result["blockers"]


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



def test_fetcher_stops_when_total_wall_clock_deadline_expires():
    calls = []

    def fake_get_json(path, timeout=8):
        calls.append((path, timeout))
        if path.startswith("Instrument/GetInstrumentSearch/"):
            return {"instrumentSearch": [{
                "lVal18AFC": "عیار",
                "cIsin": "IRTKMOFD0001",
                "lVal30": "صندوق طلای عیار مفید",
                "insCode": "12345678901234567",
            }]}
        if path.startswith("Instrument/GetInstrumentIdentity/"):
            return {"instrumentIdentity": {
                "insCode": "12345678901234567",
                "cIsin": "IRTKMOFD0001",
            }}
        raise AssertionError("daily request must not start after deadline")

    with patch.object(fetcher, "_get_json", side_effect=fake_get_json), patch.object(
        fetcher.time, "monotonic", side_effect=[100.0, 100.0, 100.0, 102.0]
    ):
        result = fetcher.fetch_ayar_executed_trade_history(
            now=datetime(2026, 12, 24, 15, 0, tzinfo=timezone.utc),
            max_total_seconds=1,
        )

    assert len(calls) == 2
    assert calls[0][1] == 1.0
    assert result["status"] == "FETCH_DIAGNOSTIC_BLOCKED"
    assert result["blockers"] == ["TOTAL_FETCH_DEADLINE_EXCEEDED"]
    assert result["decision"] == "WAIT"
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False


def test_fetcher_validates_total_deadline_bound():
    try:
        fetcher.fetch_ayar_executed_trade_history(max_total_seconds=121)
    except ValueError as error:
        assert "max_total_seconds" in str(error)
    else:
        raise AssertionError("expected max_total_seconds validation")



def test_partial_trade_day_timeout_is_reported_and_blocks_history():
    from urllib.error import URLError

    calls = []

    def fake_get_json(path, timeout=8):
        calls.append(path)
        if path.startswith("Instrument/GetInstrumentSearch/"):
            return {"instrumentSearch": [{
                "lVal18AFC": "عیار",
                "cIsin": "IRTKMOFD0001",
                "lVal30": "صندوق طلای عیار مفید",
                "insCode": "12345678901234567",
            }]}
        if path.startswith("Instrument/GetInstrumentIdentity/"):
            return {"instrumentIdentity": {
                "insCode": "12345678901234567",
                "cIsin": "IRTKMOFD0001",
            }}
        if path.startswith("ClosingPrice/"):
            return {"closingPriceDaily": [
                {"dEven": "20261224", "zTotTran": 10, "qTotTran5J": 100},
                {"dEven": "20261223", "zTotTran": 10, "qTotTran5J": 100},
            ]}
        if path.endswith("/20261224/false"):
            raise URLError(TimeoutError("simulated timeout"))
        if path.endswith("/20261223/false"):
            return {"tradeHistory": [{"nTran": 1}]}
        raise AssertionError(path)

    diagnostic = {
        "candle_count": 1,
        "blockers": ["MINIMUM_CANDLE_HISTORY_NOT_MET"],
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
            max_trading_days=2,
        )

    assert result["trading_days_fetched"] == 1
    assert result["day_errors"][0]["date"] == "20261224"
    assert result["day_errors"][0]["reason"] == "SOURCE_UNAVAILABLE"
    assert result["day_errors"][0]["network_diagnostic"]["category"] == "TIMEOUT"
    assert "ONE_OR_MORE_DAILY_TRADE_PAYLOADS_UNAVAILABLE" in result["blockers"]
    assert result["decision"] == "WAIT"
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False


def test_invalid_trade_history_schema_is_reported_as_partial_failure():
    calls = []

    def fake_get_json(path, timeout=8):
        calls.append(path)
        if path.startswith("Instrument/GetInstrumentSearch/"):
            return {"instrumentSearch": [{
                "lVal18AFC": "عیار",
                "cIsin": "IRTKMOFD0001",
                "lVal30": "صندوق طلای عیار مفید",
                "insCode": "12345678901234567",
            }]}
        if path.startswith("Instrument/GetInstrumentIdentity/"):
            return {"instrumentIdentity": {
                "insCode": "12345678901234567",
                "cIsin": "IRTKMOFD0001",
            }}
        if path.startswith("ClosingPrice/"):
            return {"closingPriceDaily": [
                {"dEven": "20261224", "zTotTran": 10, "qTotTran5J": 100},
            ]}
        if path.startswith("Trade/"):
            return {"unexpected": []}
        raise AssertionError(path)

    with patch.object(fetcher, "_get_json", side_effect=fake_get_json):
        result = fetcher.fetch_ayar_executed_trade_history(
            now=datetime(2026, 12, 24, 15, 0, tzinfo=timezone.utc),
            max_trading_days=1,
        )

    assert result["trading_days_fetched"] == 0
    assert result["day_errors"] == [{
        "date": "20261224",
        "reason": "TRADE_HISTORY_SCHEMA_INVALID",
    }]
    assert "ONE_OR_MORE_DAILY_TRADE_PAYLOADS_UNAVAILABLE" in result["blockers"]
    assert result["decision"] == "WAIT"
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False


def test_fetcher_requires_exact_authoritative_isin_from_instrument_payload():
    def fake_get_json(path, timeout=8):
        if path.startswith("Instrument/GetInstrumentSearch/"):
            return {"instrumentSearch": [{
                "lVal18AFC": "عیار",
                "lVal30": "صندوق طلای عیار مفید",
                "insCode": "12345678901234567",
            }]}
        if path.startswith("Instrument/GetInstrumentIdentity/"):
            return {"instrumentIdentity": {
                "insCode": "12345678901234567",
                "cIsin": "IRWRMFD000000",
            }}
        raise AssertionError(path)

    with patch.object(fetcher, "_get_json", side_effect=fake_get_json):
        result = fetcher.fetch_ayar_executed_trade_history()

    assert result["status"] == "FETCH_DIAGNOSTIC_BLOCKED"
    assert result["blockers"] == ["INSTRUMENT_ISIN_MISMATCH"]
    assert result["diagnostics"]["expected_isin"] == "IRTKMOFD0001"
    assert result["diagnostics"]["observed_isin"] == "IRWRMFD000000"
    assert result["decision"] == "WAIT"
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False


def test_fetcher_blocks_when_identity_endpoint_omits_isin():
    def fake_get_json(path, timeout=8):
        if path.startswith("Instrument/GetInstrumentSearch/"):
            return {"instrumentSearch": [{
                "lVal18AFC": "عیار",
                "lVal30": "صندوق طلای عیار مفید",
                "insCode": "12345678901234567",
            }]}
        if path.startswith("Instrument/GetInstrumentIdentity/"):
            return {"instrumentIdentity": {
                "insCode": "12345678901234567",
            }}
        raise AssertionError(path)

    with patch.object(fetcher, "_get_json", side_effect=fake_get_json):
        result = fetcher.fetch_ayar_executed_trade_history()

    assert result["status"] == "FETCH_DIAGNOSTIC_BLOCKED"
    assert result["blockers"] == ["AYAR_INSTRUMENT_IDENTITY_INCOMPLETE"]
    assert result["decision"] == "WAIT"
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False


def test_fetcher_blocks_when_identity_endpoint_returns_another_instrument():
    def fake_get_json(path, timeout=8):
        if path.startswith("Instrument/GetInstrumentSearch/"):
            return {"instrumentSearch": [{
                "lVal18AFC": "عیار",
                "lVal30": "صندوق طلای عیار مفید",
                "insCode": "12345678901234567",
            }]}
        if path.startswith("Instrument/GetInstrumentIdentity/"):
            return {"instrumentIdentity": {
                "insCode": "99999999999999999",
                "cIsin": "IRTKMOFD0001",
            }}
        raise AssertionError(path)

    with patch.object(fetcher, "_get_json", side_effect=fake_get_json):
        result = fetcher.fetch_ayar_executed_trade_history()

    assert result["status"] == "FETCH_DIAGNOSTIC_BLOCKED"
    assert result["blockers"] == ["INSTRUMENT_IDENTITY_CODE_MISMATCH"]
    assert result["decision"] == "WAIT"
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False



def test_verified_tsetmc_identity_is_forwarded_to_history_builder():
    from unittest.mock import Mock

    def fake_get_json(path, timeout=8):
        if path.startswith("Instrument/GetInstrumentSearch/"):
            return {"instrumentSearch": [{
                "lVal18AFC": "عیار",
                "lVal30": "صندوق طلای عیار مفید",
                "insCode": "12345678901234567",
            }]}
        if path.startswith("Instrument/GetInstrumentIdentity/"):
            return {"instrumentIdentity": {
                "insCode": "12345678901234567",
                "cIsin": "IRTKMOFD0001",
            }}
        if path.startswith("ClosingPrice/"):
            return {"closingPriceDaily": [
                {"dEven": "20261224", "zTotTran": 0, "qTotTran5J": 0},
            ]}
        if path.startswith("Trade/"):
            return {"tradeHistory": []}
        raise AssertionError(path)

    diagnostic = {
        "candle_count": 0,
        "blockers": ["OFFICIAL_SESSION_AND_HOLIDAY_CALENDAR_NOT_CONNECTED"],
        "decision": "WAIT",
        "signal_eligible": False,
        "execution_enabled": False,
    }
    builder = Mock(return_value=diagnostic)
    with patch.object(fetcher, "_get_json", side_effect=fake_get_json), patch.object(
        fetcher, "build_ayar_trade_candle_history", builder
    ):
        result = fetcher.fetch_ayar_executed_trade_history(
            now=datetime(2026, 12, 24, 15, 0, tzinfo=timezone.utc),
            max_trading_days=1,
        )

    assert builder.call_count == 2
    assert all(
        call.kwargs.get("authoritative_identity_verified") is True
        for call in builder.call_args_list
    )
    assert "OFFICIAL_SESSION_AND_HOLIDAY_CALENDAR_NOT_CONNECTED" in result["blockers"]
    assert result["decision"] == "WAIT"
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False



def test_fetcher_blocks_duplicate_daily_summary_dates_before_trade_requests():
    calls = []

    def fake_get_json(path, timeout=8):
        calls.append(path)
        if path.startswith("Instrument/GetInstrumentSearch/"):
            return {"instrumentSearch": [{
                "lVal18AFC": "عیار",
                "lVal30": "صندوق طلای عیار مفید",
                "insCode": "12345678901234567",
            }]}
        if path.startswith("Instrument/GetInstrumentIdentity/"):
            return {"instrumentIdentity": {
                "insCode": "12345678901234567",
                "cIsin": "IRTKMOFD0001",
            }}
        if path.startswith("ClosingPrice/"):
            return {"closingPriceDaily": [
                {"dEven": "20261224", "zTotTran": 10, "qTotTran5J": 100},
                {"dEven": "20261224", "zTotTran": 11, "qTotTran5J": 110},
                {"dEven": "20261223", "zTotTran": 8, "qTotTran5J": 80},
            ]}
        raise AssertionError("trade history must not be fetched for ambiguous daily totals")

    with patch.object(fetcher, "_get_json", side_effect=fake_get_json):
        result = fetcher.fetch_ayar_executed_trade_history(
            now=datetime(2026, 12, 24, 15, 0, tzinfo=timezone.utc),
            max_trading_days=2,
        )

    assert result["status"] == "FETCH_DIAGNOSTIC_BLOCKED"
    assert result["blockers"] == ["DUPLICATE_DAILY_SUMMARY_DATE"]
    assert result["diagnostics"]["duplicate_dates"] == ["20261224"]
    assert not any(path.startswith("Trade/") for path in calls)
    assert result["decision"] == "WAIT"
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False


def test_fetcher_blocks_malformed_daily_summary_rows():
    def fake_get_json(path, timeout=8):
        if path.startswith("Instrument/GetInstrumentSearch/"):
            return {"instrumentSearch": [{
                "lVal18AFC": "عیار",
                "lVal30": "صندوق طلای عیار مفید",
                "insCode": "12345678901234567",
            }]}
        if path.startswith("Instrument/GetInstrumentIdentity/"):
            return {"instrumentIdentity": {
                "insCode": "12345678901234567",
                "cIsin": "IRTKMOFD0001",
            }}
        if path.startswith("ClosingPrice/"):
            return {"closingPriceDaily": [
                {"dEven": "bad-date", "zTotTran": 10, "qTotTran5J": 100},
            ]}
        raise AssertionError("trade history must not be fetched for malformed daily rows")

    with patch.object(fetcher, "_get_json", side_effect=fake_get_json):
        result = fetcher.fetch_ayar_executed_trade_history(
            now=datetime(2026, 12, 24, 15, 0, tzinfo=timezone.utc),
            max_trading_days=2,
        )

    assert result["status"] == "FETCH_DIAGNOSTIC_BLOCKED"
    assert result["blockers"] == ["DAILY_TRADING_HISTORY_ROWS_INVALID"]
    assert result["diagnostics"]["invalid_daily_rows"] == 1
    assert result["decision"] == "WAIT"
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False



def test_fetcher_rejects_invalid_daily_totals_before_trade_requests():
    invalid_rows = [
        {"dEven": "20261224", "zTotTran": None, "qTotTran5J": 100},
        {"dEven": "20261224", "zTotTran": 1.5, "qTotTran5J": 100},
        {"dEven": "20261224", "zTotTran": 10, "qTotTran5J": -1},
    ]
    for invalid_row in invalid_rows:
        calls = []

        def fake_get_json(path, timeout=8):
            calls.append(path)
            if path.startswith("Instrument/GetInstrumentSearch/"):
                return {"instrumentSearch": [{
                    "lVal18AFC": "عیار",
                    "lVal30": "صندوق طلای عیار مفید",
                    "insCode": "12345678901234567",
                }]}
            if path.startswith("Instrument/GetInstrumentIdentity/"):
                return {"instrumentIdentity": {
                    "insCode": "12345678901234567",
                    "cIsin": "IRTKMOFD0001",
                }}
            if path.startswith("ClosingPrice/"):
                return {"closingPriceDaily": [invalid_row]}
            raise AssertionError("trade history must not be fetched with invalid daily totals")

        with patch.object(fetcher, "_get_json", side_effect=fake_get_json):
            result = fetcher.fetch_ayar_executed_trade_history(
                now=datetime(2026, 12, 24, 15, 0, tzinfo=timezone.utc),
                max_trading_days=1,
            )

        assert result["status"] == "FETCH_DIAGNOSTIC_BLOCKED"
        assert result["blockers"] == ["DAILY_TRADING_HISTORY_ROWS_INVALID"]
        assert result["diagnostics"]["invalid_daily_rows"] == 1
        assert not any(path.startswith("Trade/") for path in calls)
        assert result["decision"] == "WAIT"
        assert result["signal_eligible"] is False
        assert result["execution_enabled"] is False


def test_fetcher_rejects_impossible_calendar_date_before_trade_requests():
    calls = []

    def fake_get_json(path, timeout=8):
        calls.append(path)
        if path.startswith("Instrument/GetInstrumentSearch/"):
            return {"instrumentSearch": [{
                "lVal18AFC": "عیار",
                "lVal30": "صندوق طلای عیار مفید",
                "insCode": "12345678901234567",
            }]}
        if path.startswith("Instrument/GetInstrumentIdentity/"):
            return {"instrumentIdentity": {
                "insCode": "12345678901234567",
                "cIsin": "IRTKMOFD0001",
            }}
        if path.startswith("ClosingPrice/"):
            return {"closingPriceDaily": [
                {"dEven": "20261340", "zTotTran": 10, "qTotTran5J": 100},
            ]}
        raise AssertionError("trade history must not be fetched for impossible dates")

    with patch.object(fetcher, "_get_json", side_effect=fake_get_json):
        result = fetcher.fetch_ayar_executed_trade_history(
            now=datetime(2026, 12, 24, 15, 0, tzinfo=timezone.utc),
            max_trading_days=1,
        )

    assert result["status"] == "FETCH_DIAGNOSTIC_BLOCKED"
    assert result["blockers"] == ["DAILY_TRADING_HISTORY_ROWS_INVALID"]
    assert result["diagnostics"]["invalid_daily_rows"] == 1
    assert not any(path.startswith("Trade/") for path in calls)
    assert result["decision"] == "WAIT"
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False
