from app.tsetmc_trade_candles import aggregate_trade_candles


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


def test_invalid_interval_is_rejected():
    try:
        aggregate_trade_candles([], "20261215", 3)
    except ValueError:
        return
    raise AssertionError("unsupported interval must be rejected")


def test_trade_clock_rejects_float_boolean_and_malformed_values():
    rows = [
        {"hEven": 93010.9, "pTran": 100, "qTitTran": 1, "canceled": 0},
        {"hEven": True, "pTran": 101, "qTitTran": 1, "canceled": 0},
        {"hEven": "93010.9", "pTran": 102, "qTitTran": 1, "canceled": 0},
        {"hEven": "1234567", "pTran": 103, "qTitTran": 1, "canceled": 0},
        {"hEven": "93011", "pTran": 104, "qTitTran": 1, "canceled": 0},
    ]
    candles, quality = aggregate_trade_candles(rows, "20261215", 1)
    assert quality == {"raw_rows": 5, "invalid_rows": 4, "cancelled_rows": 0, "unknown_cancellation_rows": 0, "accepted_trades": 1}
    assert len(candles) == 1
    assert candles[0]["open"] == candles[0]["close"] == 104


def test_trade_clock_accepts_zero_padded_exchange_time_string():
    rows = [{"hEven": "093012", "pTran": 100, "qTitTran": 1, "canceled": 0}]
    candles, quality = aggregate_trade_candles(rows, "20261215", 1)
    assert quality["accepted_trades"] == 1
    assert candles[0]["first_trade_time"] == "093012"


def test_cancelled_trades_are_excluded_from_ohlcv():
    rows = [
        {"hEven": 93010, "pTran": 100, "qTitTran": 2, "canceled": 0},
        {"hEven": 93020, "pTran": 999, "qTitTran": 50, "canceled": 1},
    ]
    candles, quality = aggregate_trade_candles(rows, "20261215", 1)
    assert len(candles) == 1
    assert candles[0]["open"] == candles[0]["close"] == 100
    assert candles[0]["volume"] == 2
    assert quality["cancelled_rows"] == 1
    assert quality["accepted_trades"] == 1


def test_unknown_cancellation_status_is_rejected():
    rows = [{"hEven": 93010, "pTran": 100, "qTitTran": 2}]
    candles, quality = aggregate_trade_candles(rows, "20261215", 1)
    assert candles == []
    assert quality["unknown_cancellation_rows"] == 1
    assert quality["accepted_trades"] == 0


def test_nullable_boolean_string_and_float_cancellation_flags_are_rejected():
    rows = [
        {"hEven": 93010, "pTran": 100, "qTitTran": 2, "canceled": None},
        {"hEven": 93020, "pTran": 101, "qTitTran": 2, "canceled": False},
        {"hEven": 93030, "pTran": 102, "qTitTran": 2, "canceled": True},
        {"hEven": 93040, "pTran": 103, "qTitTran": 2, "canceled": "0"},
        {"hEven": 93050, "pTran": 104, "qTitTran": 2, "canceled": "1"},
        {"hEven": 93060, "pTran": 105, "qTitTran": 2, "canceled": 0.0},
        {"hEven": 93070, "pTran": 106, "qTitTran": 2, "canceled": 1.0},
    ]
    candles, quality = aggregate_trade_candles(rows, "20261215", 1)
    assert candles == []
    assert quality["unknown_cancellation_rows"] == 7
    assert quality["invalid_rows"] == 7
    assert quality["accepted_trades"] == 0
