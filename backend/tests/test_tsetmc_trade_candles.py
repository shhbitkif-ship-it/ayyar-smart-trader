from io import BytesIO
from unittest.mock import patch
import urllib.error

from app.tsetmc_trade_candles import (
    TsetmcResponseError,
    _decode_json_response,
    _get_json,
    _summarize_trade_timing_and_duplicates,
    MAX_RESPONSE_BYTES,
    aggregate_trade_candles,
)


def test_builds_ohlc_from_actual_trades_only():
    rows = [
        {"hEven": 93010, "pTran": 100, "qTitTran": 2, "canceled": 0},
        {"hEven": 93020, "pTran": 105, "qTitTran": 3, "canceled": 0},
        {"hEven": 93059, "pTran": 98, "qTitTran": 4, "canceled": 0},
        {"hEven": 93101, "pTran": 103, "qTitTran": 1, "canceled": 0},
    ]
    candles, quality = aggregate_trade_candles(rows, "20261215", 1)
    assert len(candles) == 2
    assert candles[0]["open"] == 100
    assert candles[0]["high"] == 105
    assert candles[0]["low"] == 98
    assert candles[0]["close"] == 98
    assert candles[0]["volume"] == 9
    assert candles[0]["trade_count"] == 3
    assert quality == {"raw_rows": 4, "invalid_rows": 0, "cancelled_rows": 0, "unknown_cancellation_rows": 0, "accepted_trades": 4}


def test_five_and_fifteen_minute_bars_are_aggregated_from_trades():
    rows = [
        {"hEven": 93010, "pTran": 100, "qTitTran": 2, "canceled": 0},
        {"hEven": 93459, "pTran": 110, "qTitTran": 3, "canceled": 0},
        {"hEven": 93510, "pTran": 90, "qTitTran": 4, "canceled": 0},
    ]
    five, _ = aggregate_trade_candles(rows, "20261215", 5)
    fifteen, _ = aggregate_trade_candles(rows, "20261215", 15)
    assert len(five) == 2
    assert five[0]["open"] == 100 and five[0]["close"] == 110
    assert len(fifteen) == 1
    assert fifteen[0]["high"] == 110
    assert fifteen[0]["low"] == 90


def test_invalid_trade_rows_are_rejected_and_no_empty_bars_are_fabricated():
    rows = [
        {"hEven": 93010, "pTran": 100, "qTitTran": 2, "canceled": 0},
        {"hEven": 93020, "pTran": float("nan"), "qTitTran": 3, "canceled": 0},
        {"hEven": 93030, "pTran": 102, "qTitTran": 0, "canceled": 0},
        {"hEven": "bad", "pTran": 103, "qTitTran": 1, "canceled": 0},
    ]
    candles, quality = aggregate_trade_candles(rows, "20261215", 5)
    assert len(candles) == 1
    assert quality == {"raw_rows": 4, "invalid_rows": 3, "cancelled_rows": 0, "unknown_cancellation_rows": 0, "accepted_trades": 1}
    assert candles[0]["open"] == candles[0]["high"] == candles[0]["low"] == candles[0]["close"] == 100




def test_cancelled_trades_are_excluded_and_unknown_cancellation_is_rejected():
    rows = [
        {"hEven": 93010, "pTran": 100, "qTitTran": 2, "canceled": 0},
        {"hEven": 93020, "pTran": 999, "qTitTran": 100, "canceled": 1},
        {"hEven": 93030, "pTran": 101, "qTitTran": 3, "canceled": "0"},
        {"hEven": 93040, "pTran": 102, "qTitTran": 4},
        {"hEven": 93050, "pTran": 103, "qTitTran": 5, "canceled": False},
    ]
    candles, quality = aggregate_trade_candles(rows, "20261215", 1)
    assert len(candles) == 1
    assert candles[0]["open"] == candles[0]["close"] == 100
    assert candles[0]["volume"] == 2
    assert candles[0]["trade_count"] == 1
    assert quality == {
        "raw_rows": 5,
        "invalid_rows": 3,
        "cancelled_rows": 1,
        "unknown_cancellation_rows": 3,
        "accepted_trades": 1,
    }


def test_daily_volume_reconciliation_matches_executed_trade_quantity_sum():
    from app.tsetmc_trade_candles import _reconcile_daily_volume

    trades = [
        {"qTitTran": 120, "canceled": 0},
        {"qTitTran": 80, "canceled": 0},
        {"qTitTran": 500, "canceled": 1},
    ]
    result = _reconcile_daily_volume(
        {"qTotTran5J": 200, "zTotTran": 2},
        trades,
    )
    assert result["status"] == "MATCH"
    assert result["executed_trade_quantity_sum"] == 200
    assert result["volume_match"] is True
    assert result["trade_count_match"] is True


def test_daily_volume_reconciliation_reports_mismatch_and_fails_closed_on_unknown_rows():
    from app.tsetmc_trade_candles import _reconcile_daily_volume

    mismatch = _reconcile_daily_volume(
        {"qTotTran5J": 201, "zTotTran": 1},
        [{"qTitTran": 200, "canceled": 0}],
    )
    assert mismatch["status"] == "MISMATCH"
    assert mismatch["volume_match"] is False

    unknown = _reconcile_daily_volume(
        {"qTotTran5J": 200, "zTotTran": 1},
        [{"qTitTran": 200, "canceled": "0"}],
    )
    assert unknown["status"] == "UNAVAILABLE"
    assert unknown["executed_trade_quantity_sum"] is None
    assert unknown["unknown_cancellation_rows"] == 1


def test_clock_rejects_float_and_bool_but_accepts_integer_and_digit_string():
    from app.tsetmc_trade_candles import _clock

    assert _clock(93010) == "093010"
    assert _clock("093010") == "093010"
    assert _clock(93010.0) is None
    assert _clock(True) is None


def test_trade_schema_summary_reports_cancellation_categories_without_raw_values():
    from app.tsetmc_trade_candles import _summarize_trade_schema

    summary = _summarize_trade_schema([
        {"hEven": 93000, "pTran": 100, "qTitTran": 2, "canceled": 0},
        {"hEven": "093001", "pTran": 101, "qTitTran": 3, "canceled": 1},
        {"hEven": 93002, "pTran": 102, "qTitTran": 4, "canceled": "0"},
        {"hEven": 93003, "pTran": 103, "qTitTran": 5},
        {"hEven": 93004, "pTran": 104, "qTitTran": 6, "canceled": None},
    ])
    assert summary["canceled_value_categories"] == {
        "int:0": 1,
        "int:1": 1,
        "missing": 1,
        "null": 1,
        "string:0": 1,
    }
    assert summary["field_types"]["canceled"] == {
        "int": 2,
        "null": 1,
        "string": 1,
    }
    assert "canceled" in summary["keys"]


def test_invalid_interval_is_rejected():
    try:
        aggregate_trade_candles([], "20261215", 3)
    except ValueError:
        return
    raise AssertionError("unsupported interval must be rejected")


def test_json_response_decoder_accepts_utf8_bom():
    assert _decode_json_response(b'\xef\xbb\xbf{"ok":true}', "application/json") == {"ok": True}


def test_non_json_response_has_sanitized_diagnostics():
    try:
        _decode_json_response(b'<html><body>Access denied</body></html>', "text/html")
    except TsetmcResponseError as error:
        assert error.diagnostic["kind"] == "INVALID_JSON"
        assert error.diagnostic["looks_like_html"] is True
        assert error.diagnostic["content_type"] == "text/html"
        assert "body_prefix" not in error.diagnostic
        assert "Access denied" not in str(error.diagnostic)
        return
    raise AssertionError("non-JSON response must be classified")



def test_http_error_diagnostics_never_include_response_body():
    secret_body = b"<html><body>private upstream response</body></html>"
    error = urllib.error.HTTPError(
        "https://cdn.tsetmc.com/api/test",
        403,
        "Forbidden",
        {"Content-Type": "text/html"},
        BytesIO(secret_body),
    )
    with patch("app.tsetmc_trade_candles.urllib.request.urlopen", side_effect=error):
        try:
            _get_json("test")
        except TsetmcResponseError as caught:
            assert caught.diagnostic["kind"] == "HTTP_ERROR"
            assert caught.diagnostic["http_status"] == 403
            assert caught.diagnostic["looks_like_html"] is True
            assert "body_prefix" not in caught.diagnostic
            assert "private upstream response" not in str(caught.diagnostic)
        else:
            raise AssertionError("HTTP errors must be classified")



class _FakeResponse:
    def __init__(self, body, headers=None):
        self.body = body
        self.headers = headers or {}

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self, size=-1):
        return self.body[:size]


def test_oversized_response_is_rejected_without_decoding_or_body_leak():
    body = b"x" * (MAX_RESPONSE_BYTES + 1)
    with patch("app.tsetmc_trade_candles.urllib.request.urlopen", return_value=_FakeResponse(body, {"Content-Type": "application/json"})):
        try:
            _get_json("test")
        except TsetmcResponseError as error:
            assert error.diagnostic["kind"] == "RESPONSE_TOO_LARGE"
            assert error.diagnostic["max_response_bytes"] == MAX_RESPONSE_BYTES
            assert error.diagnostic["observed_response_bytes_at_least"] == MAX_RESPONSE_BYTES + 1
            assert "body" not in str(error.diagnostic).lower()
        else:
            raise AssertionError("oversized response must be rejected")


def test_declared_oversized_response_is_rejected_before_reading():
    response = _FakeResponse(b'{"ok":true}', {
        "Content-Type": "application/json",
        "Content-Length": str(MAX_RESPONSE_BYTES + 1),
    })
    with patch("app.tsetmc_trade_candles.urllib.request.urlopen", return_value=response):
        try:
            _get_json("test")
        except TsetmcResponseError as error:
            assert error.diagnostic["kind"] == "RESPONSE_TOO_LARGE"
            assert error.diagnostic["declared_response_bytes"] == MAX_RESPONSE_BYTES + 1
        else:
            raise AssertionError("declared oversized response must be rejected")


def test_ayar_session_diagnostics_use_noon_to_six_and_report_conflict_fields():
    from app.tsetmc_trade_candles import _summarize_trade_timing_and_duplicates

    rows = [
        {"nTran": 10, "hEven": 120000, "pTran": 100, "qTitTran": 2, "canceled": 0},
        {"nTran": 10, "hEven": 120000, "pTran": 100, "qTitTran": 2, "canceled": 0},
        {"nTran": 20, "hEven": 130000, "pTran": 101, "qTitTran": 3, "canceled": 0},
        {"nTran": 20, "hEven": 130000, "pTran": 102, "qTitTran": 3, "canceled": 0},
        {"nTran": 30, "hEven": 180000, "pTran": 103, "qTitTran": 4, "canceled": 0},
        {"nTran": 40, "hEven": 115959, "pTran": 99, "qTitTran": 1, "canceled": 0},
        {"nTran": 50, "hEven": 180001, "pTran": 104, "qTitTran": 1, "canceled": 0},
        {"nTran": 60, "hEven": 140000, "pTran": 105, "qTitTran": 7, "canceled": 1},
        {"nTran": 60, "hEven": 140000, "pTran": 105, "qTitTran": 7, "canceled": 1},
    ]

    result = _summarize_trade_timing_and_duplicates(rows)
    # The diagnostic counts all valid clock rows, including cancelled prints.
    assert result["candidate_12_00_to_18_00_rows"] == 7
    assert result["before_candidate_session_rows"] == 1
    assert result["after_candidate_session_rows"] == 1
    assert result["candidate_session_is_diagnostic_only"] is True
    assert result["duplicate_nTran_groups"] == 3
    assert result["duplicate_nTran_rows"] == 3
    # Only non-cancelled duplicate quantities contribute to the executed sum.
    assert result["duplicate_extra_executed_quantity_sum"] == 5
    assert result["duplicate_extra_invalid_quantity_rows"] == 0
    assert result["duplicate_groups_with_identical_trade_fields"] == 2
    assert result["duplicate_groups_with_conflicting_trade_fields"] == 1
    assert result["conflicting_duplicate_groups_by_field"] == {
        "hEven": 0,
        "pTran": 1,
        "qTitTran": 0,
        "canceled": 0,
    }


def test_unique_ntran_candidate_reconciles_without_changing_candle_eligibility():
    from app.tsetmc_trade_candles import _reconcile_unique_transaction_numbers

    trades = [
        {"nTran": 10, "hEven": 120001, "pTran": 100, "qTitTran": 2, "canceled": 0},
        {"nTran": 10, "hEven": 120001, "pTran": 100, "qTitTran": 2, "canceled": 0},
        {"nTran": 20, "hEven": 120002, "pTran": 101, "qTitTran": 3, "canceled": 0},
        {"nTran": 20, "hEven": 120003, "pTran": 101, "qTitTran": 3, "canceled": 0},
        {"nTran": 30, "hEven": 120004, "pTran": 999, "qTitTran": 500, "canceled": 1},
    ]
    result = _reconcile_unique_transaction_numbers(
        {"qTotTran5J": 5, "zTotTran": 2}, trades
    )
    assert result["status"] == "MATCH"
    assert result["candidate_executed_trade_count"] == 2
    assert result["candidate_executed_quantity_sum"] == 5
    assert result["duplicate_nTran_groups"] == 2
    assert result["duplicate_nTran_rows"] == 2
    assert result["clock_conflicting_groups"] == 1
    assert result["non_clock_conflicting_groups"] == 0
    assert result["ohlc_eligible"] is False
    assert "Hypothetical reconciliation only" in result["notice"]


def test_unique_ntran_candidate_fails_closed_on_non_clock_conflicts_or_invalid_ids():
    from app.tsetmc_trade_candles import _reconcile_unique_transaction_numbers

    conflicting = _reconcile_unique_transaction_numbers(
        {"qTotTran5J": 5, "zTotTran": 1},
        [
            {"nTran": 10, "hEven": 120001, "pTran": 100, "qTitTran": 2, "canceled": 0},
            {"nTran": 10, "hEven": 120001, "pTran": 100, "qTitTran": 3, "canceled": 0},
        ],
    )
    assert conflicting["status"] == "UNAVAILABLE"
    assert conflicting["non_clock_conflicting_groups"] == 1
    assert conflicting["candidate_executed_quantity_sum"] is None

    invalid_id = _reconcile_unique_transaction_numbers(
        {"qTotTran5J": 2, "zTotTran": 1},
        [{"hEven": 120001, "pTran": 100, "qTitTran": 2, "canceled": 0}],
    )
    assert invalid_id["status"] == "UNAVAILABLE"
    assert invalid_id["invalid_nTran_rows"] == 1

    mismatch = _reconcile_unique_transaction_numbers(
        {"qTotTran5J": 6, "zTotTran": 1},
        [{"nTran": 11, "hEven": 120001, "pTran": 100, "qTitTran": 5, "canceled": 0}],
    )
    assert mismatch["status"] == "MISMATCH"
    assert mismatch["ohlc_eligible"] is False


def test_network_error_diagnostic_classifies_sanitized_transport_failures():
    import socket
    import ssl
    from app.tsetmc_trade_candles import _network_error_diagnostic

    dns = _network_error_diagnostic(
        urllib.error.URLError(socket.gaierror(-2, "name resolution failed"))
    )
    assert dns == {
        "category": "DNS",
        "reason_type": "gaierror",
        "errno": -2,
    }

    timeout = _network_error_diagnostic(
        urllib.error.URLError(TimeoutError("connection timed out"))
    )
    assert timeout["category"] == "TIMEOUT"
    assert timeout["reason_type"] == "TimeoutError"

    tls = _network_error_diagnostic(
        urllib.error.URLError(ssl.SSLError("TLS failure"))
    )
    assert tls["category"] == "TLS"
    assert tls["reason_type"] == "SSLError"

    connection = _network_error_diagnostic(
        urllib.error.URLError(ConnectionError("connection failed"))
    )
    assert connection["category"] == "CONNECTION"
    assert connection["reason_type"] == "ConnectionError"

    # bool is a subclass of int in Python, but the exchange field must be an integer.
    bool_flag = _summarize_trade_timing_and_duplicates([
        {"nTran": 70, "hEven": 140001, "pTran": 100, "qTitTran": 9, "canceled": False},
        {"nTran": 70, "hEven": 140001, "pTran": 100, "qTitTran": 9, "canceled": False},
    ])
    assert bool_flag["duplicate_extra_executed_quantity_sum"] == 0
    assert bool_flag["duplicate_extra_invalid_quantity_rows"] == 0

def test_daily_reconciliation_requires_both_volume_and_trade_count_to_match():
    from app.tsetmc_trade_candles import _reconcile_daily_volume

    count_mismatch = _reconcile_daily_volume(
        {"qTotTran5J": 200, "zTotTran": 3},
        [
            {"qTitTran": 120, "canceled": 0},
            {"qTitTran": 80, "canceled": 0},
        ],
    )
    assert count_mismatch["volume_match"] is True
    assert count_mismatch["trade_count_match"] is False
    assert count_mismatch["status"] == "MISMATCH"

    volume_mismatch = _reconcile_daily_volume(
        {"qTotTran5J": 201, "zTotTran": 2},
        [
            {"qTitTran": 120, "canceled": 0},
            {"qTitTran": 80, "canceled": 0},
        ],
    )
    assert volume_mismatch["volume_match"] is False
    assert volume_mismatch["trade_count_match"] is True
    assert volume_mismatch["status"] == "MISMATCH"

    unavailable = _reconcile_daily_volume(
        {"qTotTran5J": 200, "zTotTran": 2},
        [
            {"qTitTran": 120, "canceled": 0},
            {"qTitTran": 80, "canceled": "0"},
        ],
    )
    assert unavailable["status"] == "UNAVAILABLE"

def test_candle_grid_completeness_detects_missing_unexpected_and_duplicate_bars():
    from app.tsetmc_trade_candles import assess_candle_grid_completeness

    expected = [
        "2026-12-15T09:30:00+03:30",
        "2026-12-15T09:35:00+03:30",
        "2026-12-15T09:40:00+03:30",
    ]
    complete = [
        {"timestamp": "2026-12-15T06:00:00+00:00"},
        {"timestamp": "2026-12-15T06:05:00+00:00"},
        {"timestamp": "2026-12-15T06:10:00+00:00"},
    ]
    result = assess_candle_grid_completeness(complete, expected)
    assert result["status"] == "MATCH"
    assert result["missing_bucket_count"] == 0

    incomplete = [
        {"timestamp": "2026-12-15T06:00:00+00:00"},
        {"timestamp": "2026-12-15T06:10:00+00:00"},
        {"timestamp": "2026-12-15T06:15:00+00:00"},
        {"timestamp": "2026-12-15T06:15:00+00:00"},
    ]
    result = assess_candle_grid_completeness(incomplete, expected)
    assert result["status"] == "MISMATCH"
    assert result["missing_bucket_count"] == 1
    assert result["unexpected_bucket_count"] == 1
    assert result["duplicate_observed_candle_count"] == 1
    assert result["signal_eligible"] is False


def test_candle_grid_completeness_fails_closed_on_naive_or_empty_expected_grid():
    from app.tsetmc_trade_candles import assess_candle_grid_completeness

    naive_expected = assess_candle_grid_completeness(
        [{"timestamp": "2026-12-15T06:00:00+00:00"}],
        ["2026-12-15T09:30:00"],
    )
    assert naive_expected["status"] == "UNAVAILABLE"

    naive_candle = assess_candle_grid_completeness(
        [{"timestamp": "2026-12-15T09:30:00"}],
        ["2026-12-15T09:30:00+03:30"],
    )
    assert naive_candle["status"] == "UNAVAILABLE"

    empty = assess_candle_grid_completeness([], [])
    assert empty["status"] == "UNAVAILABLE"

