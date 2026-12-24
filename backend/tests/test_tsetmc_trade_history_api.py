from datetime import datetime, timezone
from unittest.mock import patch

from app.tsetmc_trade_history_api import fetch_ayar_trade_history_diagnostics, _audit_ayar_candles
from app.council.data_integrity import AYAR_INSCODE


def test_history_diagnostics_returns_actual_trade_bars_but_never_live_eligible():
    search = {"instrumentSearch": [{
        "insCode": AYAR_INSCODE,
        "lVal18AFC": "عیار",
        "lVal30": "صندوق طلای عیار",
    }]}
    daily = {"closingPriceDaily": [{
        "dEven": "20261222", "qTotTran5J": 5, "zTotTran": 2,
    }]}
    trades = {"tradeHistory": [
        {"nTran": 1, "hEven": 120010, "pTran": 700000, "qTitTran": 2, "canceled": 0},
        {"nTran": 2, "hEven": 120020, "pTran": 701000, "qTitTran": 3, "canceled": 0},
    ]}
    def fake_get(path, timeout=8):
        if path.startswith("Instrument/GetInstrumentSearch/"):
            return search
        if path.startswith("ClosingPrice/GetClosingPriceDailyList/"):
            return daily
        if path.startswith("Trade/GetTradeHistory/"):
            return trades
        raise AssertionError(path)
    with patch("app.tsetmc_trade_history_api._get_json", side_effect=fake_get):
        result = fetch_ayar_trade_history_diagnostics(days=1)
    assert result["status"] == "RESEARCH_ONLY"
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False
    day = result["results"][0]
    assert day["daily_volume_reconciliation"]["status"] == "MATCH"
    assert day["intervals"]["1m"]["candles"][0]["open"] == 700000
    assert day["intervals"]["1m"]["candles"][0]["close"] == 701000
    assert day["intervals"]["1m"]["gaps_filled"] is False


def test_history_diagnostics_fails_closed_on_ambiguous_instrument():
    with patch("app.tsetmc_trade_history_api._get_json", return_value={"instrumentSearch": []}):
        result = fetch_ayar_trade_history_diagnostics()
    assert result["status"] == "UNAVAILABLE"
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False


def test_history_diagnostics_rejects_duplicate_trade_ids_for_reconciliation():
    search = {"instrumentSearch": [{
        "insCode": AYAR_INSCODE, "lVal18AFC": "عیار", "lVal30": "صندوق طلای عیار",
    }]}
    daily = {"closingPriceDaily": [{"dEven": "20261222", "qTotTran5J": 5, "zTotTran": 1}]}
    trades = {"tradeHistory": [
        {"nTran": 1, "hEven": 120010, "pTran": 700000, "qTitTran": 5, "canceled": 0},
        {"nTran": 1, "hEven": 120010, "pTran": 700000, "qTitTran": 5, "canceled": 0},
    ]}
    def fake_get(path, timeout=8):
        if path.startswith("Instrument/GetInstrumentSearch/"): return search
        if path.startswith("ClosingPrice/GetClosingPriceDailyList/"): return daily
        return trades
    with patch("app.tsetmc_trade_history_api._get_json", side_effect=fake_get):
        result = fetch_ayar_trade_history_diagnostics(days=1)
    assert result["results"][0]["intervals"]["1m"]["reconciliation_status"] == "DIAGNOSTIC_ONLY"
    assert result["execution_enabled"] is False



def test_history_diagnostics_fails_closed_when_daily_history_schema_is_missing():
    search = {"instrumentSearch": [{
        "insCode": AYAR_INSCODE, "lVal18AFC": "عیار", "lVal30": "صندوق طلای عیار",
    }]}
    def fake_get(path, timeout=8):
        if path.startswith("Instrument/GetInstrumentSearch/"): return search
        return {}
    with patch("app.tsetmc_trade_history_api._get_json", side_effect=fake_get):
        result = fetch_ayar_trade_history_diagnostics(days=1)
    assert result["status"] == "UNAVAILABLE"
    assert result["stage"] == "DAILY_HISTORY_SCHEMA"
    assert result["signal_eligible"] is False


def test_history_diagnostics_fails_closed_when_daily_dates_are_duplicated():
    search = {"instrumentSearch": [{
        "insCode": AYAR_INSCODE, "lVal18AFC": "عیار", "lVal30": "صندوق طلای عیار",
    }]}
    duplicate_day = {"dEven": "20261222", "qTotTran5J": 5, "zTotTran": 2}
    def fake_get(path, timeout=8):
        if path.startswith("Instrument/GetInstrumentSearch/"): return search
        return {"closingPriceDaily": [duplicate_day, duplicate_day]}
    with patch("app.tsetmc_trade_history_api._get_json", side_effect=fake_get):
        result = fetch_ayar_trade_history_diagnostics(days=1)
    assert result["status"] == "UNAVAILABLE"
    assert result["reason"] == "DUPLICATE_DAILY_DATE"


def test_history_diagnostics_marks_missing_trade_history_field_invalid():
    search = {"instrumentSearch": [{
        "insCode": AYAR_INSCODE, "lVal18AFC": "عیار", "lVal30": "صندوق طلای عیار",
    }]}
    daily = {"closingPriceDaily": [{"dEven": "20261222", "qTotTran5J": 0, "zTotTran": 0}]}
    def fake_get(path, timeout=8):
        if path.startswith("Instrument/GetInstrumentSearch/"): return search
        if path.startswith("ClosingPrice/GetClosingPriceDailyList/"): return daily
        return {}
    with patch("app.tsetmc_trade_history_api._get_json", side_effect=fake_get):
        result = fetch_ayar_trade_history_diagnostics(days=1)
    assert result["results"][0]["status"] == "INVALID"
    assert result["results"][0]["reason"] == "TRADE_HISTORY_MISSING_OR_NOT_LIST"
    assert result["execution_enabled"] is False



def test_reconciled_history_bars_remain_research_only_and_completion_unverified():
    search = {"instrumentSearch": [{
        "insCode": AYAR_INSCODE, "lVal18AFC": "عیار", "lVal30": "صندوق طلای عیار",
    }]}
    daily = {"closingPriceDaily": [{"dEven": "20261222", "qTotTran5J": 5, "zTotTran": 2}]}
    trades = {"tradeHistory": [
        {"nTran": 1, "hEven": 120010, "pTran": 700000, "qTitTran": 2, "canceled": 0},
        {"nTran": 2, "hEven": 120020, "pTran": 701000, "qTitTran": 3, "canceled": 0},
    ]}
    def fake_get(path, timeout=8):
        if path.startswith("Instrument/GetInstrumentSearch/"): return search
        if path.startswith("ClosingPrice/GetClosingPriceDailyList/"): return daily
        return trades
    with patch("app.tsetmc_trade_history_api._get_json", side_effect=fake_get):
        result = fetch_ayar_trade_history_diagnostics(days=1)
    one_minute = result["results"][0]["intervals"]["1m"]
    assert one_minute["reconciliation_status"] == "DATA_RECONCILED_RESEARCH_ONLY"
    assert one_minute["bar_completion_status"] == "TIME_WINDOW_ELAPSED_FEED_UNVERIFIED"
    assert one_minute["last_bar_interval_elapsed"] is True
    assert one_minute["feed_completeness_verified"] is False
    assert one_minute["indicator_eligible"] is False
    assert result["candle_use_policy"] == "RESEARCH_ONLY_COMPLETION_NOT_VERIFIED"
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False



def test_reconciled_bar_reports_elapsed_interval_without_claiming_feed_completeness():
    search = {"instrumentSearch": [{
        "insCode": AYAR_INSCODE, "lVal18AFC": "عیار", "lVal30": "صندوق طلای عیار",
    }]}
    daily = {"closingPriceDaily": [{"dEven": "20261222", "qTotTran5J": 5, "zTotTran": 2}]}
    trades = {"tradeHistory": [
        {"nTran": 1, "hEven": 120010, "pTran": 700000, "qTitTran": 2, "canceled": 0},
        {"nTran": 2, "hEven": 120020, "pTran": 701000, "qTitTran": 3, "canceled": 0},
    ]}
    def fake_get(path, timeout=8):
        if path.startswith("Instrument/GetInstrumentSearch/"): return search
        if path.startswith("ClosingPrice/GetClosingPriceDailyList/"): return daily
        return trades
    with patch("app.tsetmc_trade_history_api._get_json", side_effect=fake_get):
        result = fetch_ayar_trade_history_diagnostics(days=1)
    one_minute = result["results"][0]["intervals"]["1m"]
    assert one_minute["last_bar_interval_elapsed"] is True
    assert one_minute["bar_completion_status"] == "TIME_WINDOW_ELAPSED_FEED_UNVERIFIED"
    assert one_minute["feed_completeness_verified"] is False
    assert one_minute["indicator_eligible"] is False
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False



def test_ayar_candle_audit_detects_ohlc_violation_and_spacing_without_filling():
    candles = [
        {"timestamp": "2026-12-22T09:00:00+03:30", "open": 100, "high": 105,
         "low": 99, "close": 104, "volume": 10, "trade_count": 2},
        {"timestamp": "2026-12-22T09:05:00+03:30", "open": 110, "high": 108,
         "low": 107, "close": 109, "volume": 8, "trade_count": 1},
    ]
    audit = _audit_ayar_candles(candles, 1)
    assert audit["invalid_candle_count"] == 1
    assert audit["invalid_candles"][0]["reason"] == "OHLC_INVARIANT_VIOLATION"
    assert audit["gap_count"] == 1
    assert audit["observed_spacing_gaps"][0]["status"] == "OBSERVED_SPACING_GAP_NOT_PROVEN_MISSING"
    assert audit["gaps_filled"] is False
    assert audit["gap_interpretation"] == "DIAGNOSTIC_ONLY_NO_OFFICIAL_SESSION_ASSUMPTION"


def test_ayar_candle_audit_rejects_non_increasing_timestamps():
    candles = [
        {"timestamp": "2026-12-22T09:01:00+03:30", "open": 100, "high": 101,
         "low": 99, "close": 100, "volume": 10, "trade_count": 1},
        {"timestamp": "2026-12-22T09:00:00+03:30", "open": 100, "high": 101,
         "low": 99, "close": 100, "volume": 10, "trade_count": 1},
    ]
    audit = _audit_ayar_candles(candles, 1)
    assert audit["invalid_candles"][0]["reason"] == "NON_INCREASING_TIMESTAMP"
    assert audit["ordering_and_ohlc_valid"] is False



def test_ayar_candle_audit_accepts_exact_interval_spacing_without_gap():
    candles = [
        {"timestamp": "2026-12-22T09:00:00+03:30", "open": 100, "high": 101,
         "low": 99, "close": 100, "volume": 10, "trade_count": 1},
        {"timestamp": "2026-12-22T09:01:00+03:30", "open": 100, "high": 102,
         "low": 99, "close": 101, "volume": 11, "trade_count": 2},
    ]
    audit = _audit_ayar_candles(candles, 1)
    assert audit["gap_count"] == 0
    assert audit["invalid_candle_count"] == 0


def test_ayar_candle_audit_flags_duplicate_timestamps():
    candles = [
        {"timestamp": "2026-12-22T09:00:00+03:30", "open": 100, "high": 101,
         "low": 99, "close": 100, "volume": 10, "trade_count": 1},
        {"timestamp": "2026-12-22T09:00:00+03:30", "open": 100, "high": 101,
         "low": 99, "close": 100, "volume": 10, "trade_count": 1},
    ]
    audit = _audit_ayar_candles(candles, 1)
    assert audit["invalid_candles"][0]["reason"] == "NON_INCREASING_TIMESTAMP"
    assert audit["ordering_and_ohlc_valid"] is False


def test_ayar_candle_audit_rejects_non_finite_ohlc_and_volume():
    candles = [
        {"timestamp": "2026-12-22T09:00:00+03:30", "open": float("nan"), "high": 101,
         "low": 99, "close": 100, "volume": 10, "trade_count": 1},
        {"timestamp": "2026-12-22T09:01:00+03:30", "open": 100, "high": 101,
         "low": 99, "close": 100, "volume": float("inf"), "trade_count": 1},
    ]
    audit = _audit_ayar_candles(candles, 1)
    assert audit["invalid_candle_count"] == 2
    assert audit["invalid_candles"][0]["reason"] == "NON_NUMERIC_OHLC"
    assert audit["invalid_candles"][1]["reason"] == "INVALID_VOLUME"


def test_ayar_candle_audit_rejects_nonpositive_volume_and_invalid_trade_count():
    candles = [
        {"timestamp": "2026-12-22T09:00:00+03:30", "open": 100, "high": 101,
         "low": 99, "close": 100, "volume": 0, "trade_count": 1},
        {"timestamp": "2026-12-22T09:01:00+03:30", "open": 100, "high": 101,
         "low": 99, "close": 100, "volume": 10, "trade_count": True},
    ]
    audit = _audit_ayar_candles(candles, 1)
    assert audit["invalid_candle_count"] == 2
    assert audit["invalid_candles"][0]["reason"] == "INVALID_VOLUME"
    assert audit["invalid_candles"][1]["reason"] == "INVALID_TRADE_COUNT"


def test_ayar_candle_audit_rejects_naive_timestamp():
    candles = [
        {"timestamp": "2026-12-22T09:00:00", "open": 100, "high": 101,
         "low": 99, "close": 100, "volume": 10, "trade_count": 1},
    ]
    audit = _audit_ayar_candles(candles, 1)
    assert audit["invalid_candles"][0]["reason"] == "INVALID_OR_NAIVE_TIMESTAMP"
    assert audit["ordering_and_ohlc_valid"] is False



def test_structural_audit_can_pass_with_observed_gap_without_claiming_completeness():
    candles = [
        {"timestamp": "2026-12-22T09:00:00+03:30", "open": 100, "high": 101,
         "low": 99, "close": 100, "volume": 10, "trade_count": 1},
        {"timestamp": "2026-12-22T09:05:00+03:30", "open": 100, "high": 102,
         "low": 99, "close": 101, "volume": 11, "trade_count": 2},
    ]
    audit = _audit_ayar_candles(candles, 1)
    assert audit["structural_audit_passed"] is True
    assert audit["gap_count"] == 1
    assert audit["audit_scope"] == "STRUCTURAL_ONLY_NOT_FEED_COMPLETENESS"
    assert audit["gaps_filled"] is False



def test_empty_trade_history_with_nonzero_daily_totals_is_unavailable_not_no_trades():
    search = {"instrumentSearch": [{
        "insCode": AYAR_INSCODE, "lVal18AFC": "عیار", "lVal30": "صندوق طلای عیار",
    }]}
    daily = {"closingPriceDaily": [{"dEven": "20261222", "qTotTran5J": 250, "zTotTran": 12}]}
    def fake_get(path, timeout=8):
        if path.startswith("Instrument/GetInstrumentSearch/"): return search
        if path.startswith("ClosingPrice/GetClosingPriceDailyList/"): return daily
        return {"tradeHistory": []}
    with patch("app.tsetmc_trade_history_api._get_json", side_effect=fake_get):
        result = fetch_ayar_trade_history_diagnostics(days=1)
    day = result["results"][0]
    assert day["status"] == "UNAVAILABLE"
    assert day["reason"] == "EMPTY_TRADE_HISTORY_WITH_NONZERO_DAILY_TOTALS"
    assert day["feed_completeness_verified"] is False
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False


def test_empty_trade_history_with_zero_daily_totals_is_reported_as_no_trades():
    search = {"instrumentSearch": [{
        "insCode": AYAR_INSCODE, "lVal18AFC": "عیار", "lVal30": "صندوق طلای عیار",
    }]}
    daily = {"closingPriceDaily": [{"dEven": "20261222", "qTotTran5J": 0, "zTotTran": 0}]}
    def fake_get(path, timeout=8):
        if path.startswith("Instrument/GetInstrumentSearch/"): return search
        if path.startswith("ClosingPrice/GetClosingPriceDailyList/"): return daily
        return {"tradeHistory": []}
    with patch("app.tsetmc_trade_history_api._get_json", side_effect=fake_get):
        result = fetch_ayar_trade_history_diagnostics(days=1)
    assert result["results"][0]["status"] == "NO_TRADES"
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False


def test_empty_daily_history_is_unavailable_not_no_history():
    search = {"instrumentSearch": [{
        "insCode": AYAR_INSCODE, "lVal18AFC": "عیار", "lVal30": "صندوق طلای عیار",
    }]}
    def fake_get(path, timeout=8):
        if path.startswith("Instrument/GetInstrumentSearch/"): return search
        return {"closingPriceDaily": []}
    with patch("app.tsetmc_trade_history_api._get_json", side_effect=fake_get):
        result = fetch_ayar_trade_history_diagnostics(days=1)
    assert result["status"] == "UNAVAILABLE"
    assert result["reason"] == "NO_DAILY_TRADING_DATES_RETURNED"
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False


def test_empty_trade_history_with_missing_daily_totals_is_unavailable():
    search = {"instrumentSearch": [{
        "insCode": AYAR_INSCODE, "lVal18AFC": "عیار", "lVal30": "صندوق طلای عیار",
    }]}
    daily = {"closingPriceDaily": [{"dEven": "20261222"}]}
    def fake_get(path, timeout=8):
        if path.startswith("Instrument/GetInstrumentSearch/"): return search
        if path.startswith("ClosingPrice/GetClosingPriceDailyList/"): return daily
        return {"tradeHistory": []}
    with patch("app.tsetmc_trade_history_api._get_json", side_effect=fake_get):
        result = fetch_ayar_trade_history_diagnostics(days=1)
    day = result["results"][0]
    assert day["status"] == "UNAVAILABLE"
    assert day["reason"] == "EMPTY_TRADE_HISTORY_WITH_MISSING_OR_INVALID_DAILY_TOTALS"
    assert day["feed_completeness_verified"] is False
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False
