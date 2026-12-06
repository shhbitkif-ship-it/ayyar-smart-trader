from app.historical_spread import compare_bid_ask


def csv(rows):
    return ("timestamp,open,high,low,close\\n" + "".join(
        f"{ts},{o},{h},{l},{c}\\n" for ts, o, h, l, c in rows
    )).encode()


def test_bid_ask_spread_uses_only_matching_candle_closes():
    bid = csv([
        (1704067200000, 10, 11, 9, 10),
        (1704068100000, 11, 12, 10, 11),
    ])
    ask = csv([
        (1704067200000, 10.2, 11.2, 9.2, 10.3),
        (1704069000000, 12, 13, 11, 12.4),
    ])
    result = compare_bid_ask(
        bid, ask, timeframe="m15", source_url="https://example.com/data"
    )
    assert result["matched_candles"] == 1
    assert result["bid_only_candles"] == 1
    assert result["ask_only_candles"] == 1
    assert abs(result["spread_close_median"] - 0.3) < 1e-9
    assert result["live_eligible"] is False
    assert result["backtest_eligible"] is False
    assert "tick-level" in result["spread_measure_limitation"]


def test_negative_spread_is_reported_not_hidden():
    bid = csv([(1704067200000, 10, 11, 9, 10.5)])
    ask = csv([(1704067200000, 10, 11, 9, 10.4)])
    result = compare_bid_ask(
        bid, ask, timeframe="m15", source_url="https://example.com/data"
    )
    assert result["negative_spread_count"] == 1
