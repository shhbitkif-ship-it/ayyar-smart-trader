from io import BytesIO
from unittest.mock import patch
import urllib.error

from app.tsetmc_trade_candles import (
    TsetmcResponseError,
    _decode_json_response,
    _get_json,
    MAX_RESPONSE_BYTES,
    aggregate_trade_candles,
)


def test_builds_ohlc_from_actual_trades_only():
    rows = [
        {"hEven": 93010, "pTran": 100, "qTitTran": 2},
        {"hEven": 93020, "pTran": 105, "qTitTran": 3},
        {"hEven": 93059, "pTran": 98, "qTitTran": 4},
        {"hEven": 93101, "pTran": 103, "qTitTran": 1},
    ]
    candles, quality = aggregate_trade_candles(rows, "20261215", 1)
    assert len(candles) == 2
    assert candles[0]["open"] == 100
    assert candles[0]["high"] == 105
    assert candles[0]["low"] == 98
    assert candles[0]["close"] == 98
    assert candles[0]["volume"] == 9
    assert candles[0]["trade_count"] == 3
    assert quality == {"raw_rows": 4, "invalid_rows": 0, "accepted_trades": 4}


def test_five_and_fifteen_minute_bars_are_aggregated_from_trades():
    rows = [
        {"hEven": 93010, "pTran": 100, "qTitTran": 2},
        {"hEven": 93459, "pTran": 110, "qTitTran": 3},
        {"hEven": 93510, "pTran": 90, "qTitTran": 4},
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
        {"hEven": 93010, "pTran": 100, "qTitTran": 2},
        {"hEven": 93020, "pTran": float("nan"), "qTitTran": 3},
        {"hEven": 93030, "pTran": 102, "qTitTran": 0},
        {"hEven": "bad", "pTran": 103, "qTitTran": 1},
    ]
    candles, quality = aggregate_trade_candles(rows, "20261215", 5)
    assert len(candles) == 1
    assert quality == {"raw_rows": 4, "invalid_rows": 3, "accepted_trades": 1}
    assert candles[0]["open"] == candles[0]["high"] == candles[0]["low"] == candles[0]["close"] == 100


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
