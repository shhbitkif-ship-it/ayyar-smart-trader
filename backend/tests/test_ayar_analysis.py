from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from app.ayar_analysis import analyze_ayar_candles


def make_candles(now, count=220, step=5, mode="up"):
    start = now - timedelta(minutes=count * step)
    rows = []
    previous = 100.0
    for index in range(count):
        if mode == "up":
            close = 100 + index * 0.08
        elif mode == "down":
            close = 120 - index * 0.08
        else:
            close = 110 + (0.2 if index % 2 else -0.2)
        open_price = previous
        rows.append(SimpleNamespace(
            timestamp=start + timedelta(minutes=index * step),
            open=open_price,
            high=max(open_price, close) + 0.1,
            low=min(open_price, close) - 0.1,
            close=close,
            volume=100 + (index % 7),
        ))
        previous = close
    return rows


def test_ayar_analysis_is_always_wait_and_never_eligible():
    now = datetime.now(timezone.utc)
    result = analyze_ayar_candles(make_candles(now), now=now)
    assert result["symbol"] == "AYAR"
    assert result["decision"] == "WAIT"
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False
    assert result["entry"] is result["stop_loss"] is result["take_profit"] is None
    assert result["technical_confluence_score"] is not None
    assert result["score_is_probability"] is False


def test_ayar_analysis_rejects_non_ayar_instrument():
    now = datetime.now(timezone.utc)
    result = analyze_ayar_candles(make_candles(now), symbol="XAUUSD", now=now)
    assert result["status"] == "BLOCKED"
    assert result["reason"] == "ONLY_AYAR_INSTRUMENT_IS_SUPPORTED"


def test_ayar_analysis_rejects_insufficient_history():
    now = datetime.now(timezone.utc)
    result = analyze_ayar_candles(make_candles(now, count=50), now=now)
    assert result["reason"] == "INSUFFICIENT_AYAR_INTRADAY_HISTORY"


def test_ayar_analysis_rejects_stale_latest_candle():
    now = datetime.now(timezone.utc)
    rows = make_candles(now - timedelta(hours=1))
    result = analyze_ayar_candles(rows, now=now)
    assert result["reason"] == "LATEST_AYAR_CANDLE_IS_STALE"


def test_ayar_analysis_rejects_intraday_gaps():
    now = datetime.now(timezone.utc)
    rows = make_candles(now)
    for index in range(110, len(rows)):
        rows[index].timestamp += timedelta(minutes=10)
    result = analyze_ayar_candles(rows, now=now + timedelta(minutes=10))
    assert result["reason"] == "INTRADAY_HISTORY_CONTAINS_GAPS"


def test_ayar_analysis_rejects_duplicate_timestamps():
    now = datetime.now(timezone.utc)
    rows = make_candles(now)
    rows[-1].timestamp = rows[-2].timestamp
    result = analyze_ayar_candles(rows, now=now)
    assert result["reason"] == "CANDLE_TIMESTAMPS_MUST_BE_STRICTLY_INCREASING"


def test_ayar_analysis_requires_volume():
    now = datetime.now(timezone.utc)
    rows = make_candles(now)
    rows[-1].volume = None
    result = analyze_ayar_candles(rows, now=now)
    assert result["reason"] == "OHLC_AND_VOLUME_MUST_BE_FINITE_AND_PRESENT"


def test_ayar_analysis_requires_timezone_aware_timestamps():
    now = datetime.now(timezone.utc)
    rows = make_candles(now)
    rows[0].timestamp = rows[0].timestamp.replace(tzinfo=None)
    result = analyze_ayar_candles(rows, now=now)
    assert result["reason"] == "CANDLE_TIMESTAMP_MUST_BE_TIMEZONE_AWARE"


def test_ayar_analysis_rejects_incomplete_timeframe():
    now = datetime.now(timezone.utc)
    result = analyze_ayar_candles(make_candles(now), timeframe="1m", now=now)
    assert result["reason"] == "ONLY_5M_RESEARCH_INTERVAL_IS_SUPPORTED"


def test_ayar_analysis_rejects_future_unclosed_candle():
    now = datetime.now(timezone.utc)
    rows = make_candles(now)
    rows[-1].timestamp = now + timedelta(minutes=1)
    result = analyze_ayar_candles(rows, now=now)
    assert result["reason"] == "LATEST_CANDLE_IS_NOT_COMPLETED"
