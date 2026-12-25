from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from app.ayar_analysis import analyze_ayar_candles
from app.session_calendar import SessionCalendar, SessionInterval
from app.indicators import vwap
from app.instrument_identity import InstrumentIdentity


def analyze(rows, now, **kwargs):
    calendar = SessionCalendar(
        timezone_name="Asia/Tehran",
        source="unit-test-fixture",
        version="fixture-v1",
        retrieved_at=now,
        sessions=[SessionInterval(rows[0].timestamp, rows[-1].timestamp + timedelta(minutes=5))],
    )
    return analyze_ayar_candles(
        rows, now=now, calendar=calendar,
        identity=InstrumentIdentity("عیار", "IRTKMOFD0001", "صندوق طلای عیار مفید"),
        **kwargs
    )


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
    result = analyze(make_candles(now), now)
    assert result["symbol"] == "AYAR"
    assert result["decision"] == "WAIT"
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False
    assert result["entry"] is result["stop_loss"] is result["take_profit"] is None
    assert result["technical_confluence_score"] is not None
    assert result["score_is_probability"] is False


def test_ayar_analysis_rejects_non_ayar_instrument():
    now = datetime.now(timezone.utc)
    result = analyze(make_candles(now), now, symbol="XAUUSD")
    assert result["status"] == "BLOCKED"
    assert result["reason"] == "ONLY_AYAR_INSTRUMENT_IS_SUPPORTED"


def test_ayar_analysis_rejects_insufficient_history():
    now = datetime.now(timezone.utc)
    result = analyze(make_candles(now, count=50), now)
    assert result["reason"] == "INSUFFICIENT_AYAR_INTRADAY_HISTORY"


def test_ayar_analysis_rejects_stale_latest_candle():
    now = datetime.now(timezone.utc)
    rows = make_candles(now - timedelta(hours=1))
    result = analyze(rows, now)
    assert result["reason"] == "LATEST_AYAR_CANDLE_IS_STALE"


def test_ayar_analysis_rejects_intraday_gaps():
    now = datetime.now(timezone.utc)
    rows = make_candles(now)
    for index in range(110, len(rows)):
        rows[index].timestamp += timedelta(minutes=10)
    result = analyze(rows, now + timedelta(minutes=10))
    assert result["reason"] == "MISSING_CANDLE_INSIDE_CONTINUOUS_SESSION"


def test_ayar_analysis_rejects_duplicate_timestamps():
    now = datetime.now(timezone.utc)
    rows = make_candles(now)
    rows[-1].timestamp = rows[-2].timestamp
    result = analyze_ayar_candles(rows, now=now, identity=InstrumentIdentity('عیار', 'IRTKMOFD0001', 'صندوق طلای عیار مفید'))
    assert result["reason"] == "CANDLE_TIMESTAMPS_MUST_BE_STRICTLY_INCREASING"


def test_ayar_analysis_requires_volume():
    now = datetime.now(timezone.utc)
    rows = make_candles(now)
    rows[-1].volume = None
    result = analyze_ayar_candles(rows, now=now, identity=InstrumentIdentity('عیار', 'IRTKMOFD0001', 'صندوق طلای عیار مفید'))
    assert result["reason"] == "OHLC_AND_VOLUME_MUST_BE_FINITE_AND_PRESENT"


def test_ayar_analysis_requires_timezone_aware_timestamps():
    now = datetime.now(timezone.utc)
    rows = make_candles(now)
    rows[0].timestamp = rows[0].timestamp.replace(tzinfo=None)
    result = analyze_ayar_candles(rows, now=now, identity=InstrumentIdentity('عیار', 'IRTKMOFD0001', 'صندوق طلای عیار مفید'))
    assert result["reason"] == "CANDLE_TIMESTAMP_MUST_BE_TIMEZONE_AWARE"


def test_ayar_analysis_rejects_incomplete_timeframe():
    now = datetime.now(timezone.utc)
    result = analyze(make_candles(now), now, timeframe="1m")
    assert result["reason"] == "ONLY_5M_RESEARCH_INTERVAL_IS_SUPPORTED"


def test_ayar_analysis_rejects_future_unclosed_candle():
    now = datetime.now(timezone.utc)
    rows = make_candles(now)
    rows[-1].timestamp = now + timedelta(minutes=1)
    result = analyze_ayar_candles(rows, now=now, identity=InstrumentIdentity('عیار', 'IRTKMOFD0001', 'صندوق طلای عیار مفید'))
    assert result["reason"] == "LATEST_CANDLE_IS_NOT_COMPLETED"


def test_session_calendar_allows_only_declared_overnight_gap():
    now = datetime.now(timezone.utc)
    rows = make_candles(now, count=4)
    rows[2].timestamp += timedelta(hours=12)
    rows[3].timestamp += timedelta(hours=12)
    calendar = SessionCalendar(
        timezone_name="Asia/Tehran",
        source="unit-test-fixture",
        version="fixture-v1",
        retrieved_at=now,
        sessions=[
            SessionInterval(rows[0].timestamp, rows[1].timestamp + timedelta(minutes=5)),
            SessionInterval(rows[2].timestamp, rows[3].timestamp + timedelta(minutes=5)),
        ],
    )
    from app.session_calendar import validate_session_calendar
    reason, indices = validate_session_calendar(rows, calendar, now=now)
    assert reason is None
    assert indices == [0, 0, 1, 1]


def test_session_calendar_rejects_missing_bar_inside_open_session():
    now = datetime.now(timezone.utc)
    rows = make_candles(now, count=4)
    for index in range(2, len(rows)):
        rows[index].timestamp += timedelta(minutes=5)
    calendar = SessionCalendar(
        timezone_name="Asia/Tehran",
        source="unit-test-fixture",
        version="fixture-v1",
        retrieved_at=now,
        sessions=[SessionInterval(rows[0].timestamp, rows[-1].timestamp + timedelta(minutes=5))],
    )
    from app.session_calendar import validate_session_calendar
    reason, _ = validate_session_calendar(rows, calendar, now=now)
    assert reason == "MISSING_CANDLE_INSIDE_CONTINUOUS_SESSION"


def test_session_vwap_resets_at_new_session():
    now = datetime.now(timezone.utc)
    rows = make_candles(now, count=220)
    boundary = 210
    rows[boundary].timestamp += timedelta(hours=12)
    for index in range(boundary + 1, len(rows)):
        rows[index].timestamp += timedelta(hours=12)
    calendar = SessionCalendar(
        timezone_name="Asia/Tehran",
        source="unit-test-fixture",
        version="fixture-v1",
        retrieved_at=now,
        sessions=[
            SessionInterval(rows[0].timestamp, rows[boundary - 1].timestamp + timedelta(minutes=5)),
            SessionInterval(rows[boundary].timestamp, rows[-1].timestamp + timedelta(minutes=5)),
        ],
    )
    result = analyze_ayar_candles(rows, now=now + timedelta(hours=12), calendar=calendar, identity=InstrumentIdentity('عیار', 'IRTKMOFD0001', 'صندوق طلای عیار مفید'))
    expected = vwap(
        [row.high for row in rows[boundary:]],
        [row.low for row in rows[boundary:]],
        [row.close for row in rows[boundary:]],
        [row.volume for row in rows[boundary:]],
    )
    assert result["status"] == "RESEARCH_ONLY"
    assert result["indicators"]["vwap"] == round(expected, 6)


def test_analysis_fails_closed_without_session_calendar():
    now = datetime.now(timezone.utc)
    result = analyze_ayar_candles(make_candles(now), now=now, identity=InstrumentIdentity('عیار', 'IRTKMOFD0001', 'صندوق طلای عیار مفید'))
    assert result["status"] == "BLOCKED"
    assert result["reason"] == "SESSION_CALENDAR_MISSING"
    assert result["decision"] == "WAIT"
    assert result["signal_eligible"] is False



def test_session_calendar_rejects_stale_provenance():
    now = datetime.now(timezone.utc)
    rows = make_candles(now, count=4)
    calendar = SessionCalendar(
        timezone_name="Asia/Tehran",
        source="unit-test-fixture",
        version="fixture-v1",
        retrieved_at=now - timedelta(days=8),
        sessions=[SessionInterval(rows[0].timestamp, rows[-1].timestamp + timedelta(minutes=5))],
    )
    from app.session_calendar import validate_session_calendar
    reason, _ = validate_session_calendar(rows, calendar, now=now)
    assert reason == "SESSION_CALENDAR_STALE_OR_FUTURE_DATED"



def test_analysis_rejects_wrong_ayar_isin():
    now = datetime.now(timezone.utc)
    result = analyze_ayar_candles(
        make_candles(now), now=now,
        identity=InstrumentIdentity("عیار", "IRTKMOFD9999", "صندوق طلای عیار مفید"),
    )
    assert result["status"] == "BLOCKED"
    assert result["reason"] == "INSTRUMENT_ISIN_MISMATCH"
    assert result["decision"] == "WAIT"


def test_analysis_rejects_symbol_only_identity():
    now = datetime.now(timezone.utc)
    result = analyze_ayar_candles(
        make_candles(now), now=now,
        identity=InstrumentIdentity("عیار", "", "صندوق طلای عیار مفید"),
    )
    assert result["reason"] == "AYAR_INSTRUMENT_IDENTITY_INCOMPLETE"


def test_session_calendar_rejects_naive_candle_timestamp():
    from app.session_calendar import validate_session_calendar

    now = datetime.now(timezone.utc)
    rows = make_candles(now, count=4)
    rows[1].timestamp = rows[1].timestamp.replace(tzinfo=None)
    calendar = SessionCalendar(
        timezone_name="Asia/Tehran",
        source="unit-test-fixture",
        version="fixture-v1",
        retrieved_at=now,
        sessions=[SessionInterval(
            rows[0].timestamp,
            rows[-1].timestamp + timedelta(minutes=5),
        )],
    )
    reason, indices = validate_session_calendar(rows, calendar, now=now)
    assert reason == "CANDLE_TIMESTAMP_TIMEZONE_INVALID"
    assert indices == []


def test_session_calendar_rejects_missing_candle_timestamp():
    from app.session_calendar import validate_session_calendar

    now = datetime.now(timezone.utc)
    rows = make_candles(now, count=4)
    rows[1].timestamp = None
    calendar = SessionCalendar(
        timezone_name="Asia/Tehran",
        source="unit-test-fixture",
        version="fixture-v1",
        retrieved_at=now,
        sessions=[SessionInterval(
            rows[0].timestamp,
            rows[-1].timestamp + timedelta(minutes=5),
        )],
    )
    reason, indices = validate_session_calendar(rows, calendar, now=now)
    assert reason == "CANDLE_TIMESTAMP_INVALID"
    assert indices == []
