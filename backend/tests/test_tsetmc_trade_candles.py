from app.tsetmc_trade_candles import aggregate_trade_candles


def test_builds_ohlc_from_actual_trades_only():
    rows = [
        {"hEven": 930010, "pTran": 100, "qTitTran": 2},
        {"hEven": 930020, "pTran": 105, "qTitTran": 3},
        {"hEven": 930059, "pTran": 98, "qTitTran": 4},
        {"hEven": 930101, "pTran": 103, "qTitTran": 1},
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
        {"hEven": 930010, "pTran": 100, "qTitTran": 2},
        {"hEven": 934590, "pTran": 110, "qTitTran": 3},
        {"hEven": 935010, "pTran": 90, "qTitTran": 4},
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
        {"hEven": 930010, "pTran": 100, "qTitTran": 2},
        {"hEven": 930020, "pTran": float("nan"), "qTitTran": 3},
        {"hEven": 930030, "pTran": 102, "qTitTran": 0},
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
