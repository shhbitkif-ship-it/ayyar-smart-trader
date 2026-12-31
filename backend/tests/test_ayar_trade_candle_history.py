from datetime import datetime, timedelta, timezone

from app.ayar_trade_candle_history import build_ayar_trade_candle_history


NOW = datetime(2026, 12, 25, 12, 0, tzinfo=timezone.utc)


def test_missing_history_fails_closed():
    result = build_ayar_trade_candle_history([], now=NOW)
    assert result["status"] == "HISTORY_DIAGNOSTIC_BLOCKED"
    assert result["blockers"] == ["TRADE_HISTORY_MISSING"]
    assert result["decision"] == "WAIT"
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False


def test_reconciled_short_history_is_not_promoted_to_signal():
    # One executed trade reconciles to the daily count and volume, but cannot
    # satisfy the 200-candle minimum or the external authority/session gates.
    day = {
        "date": "20261225",
        "daily_row": {"zTotTran": 1, "qTotTran5J": 10},
        "trades": [{
            "nTran": 1, "hEven": 120000, "pTran": 1000,
            "qTitTran": 10, "canceled": 0,
        }],
    }
    result = build_ayar_trade_candle_history([day], now=NOW)
    assert result["candle_count"] == 1
    assert result["day_diagnostics"][0]["aggregation_reconciled"] is True
    assert result["day_diagnostics"][0]["aggregated_volume"] == 10
    assert result["day_diagnostics"][0]["aggregated_trade_count"] == 1
    assert "INSUFFICIENT_5M_EXECUTED_TRADE_HISTORY" in result["blockers"]
    assert "AUTHORITATIVE_AYAR_INSTRUMENT_IDENTITY_NOT_VERIFIED" in result["blockers"]
    assert result["gaps_filled"] is False
    assert result["decision"] == "WAIT"
    assert result["entry"] is None
    assert result["stop_loss"] is None
    assert result["take_profit"] is None


def test_daily_mismatch_rejects_that_day_candles():
    day = {
        "date": "20261225",
        "daily_row": {"zTotTran": 2, "qTotTran5J": 20},
        "trades": [{
            "nTran": 1, "hEven": 120000, "pTran": 1000,
            "qTitTran": 10, "canceled": 0,
        }],
    }
    result = build_ayar_trade_candle_history([day], now=NOW)
    assert result["candle_count"] == 0
    assert "DAILY_TRADE_COUNT_VOLUME_NOT_RECONCILED" in result["blockers"]


def test_duplicate_trading_date_is_blocked():
    day = {
        "date": "20261225",
        "daily_row": {"zTotTran": 1, "qTotTran5J": 10},
        "trades": [{
            "nTran": 1, "hEven": 120000, "pTran": 1000,
            "qTitTran": 10, "canceled": 0,
        }],
    }
    result = build_ayar_trade_candle_history([day, day], now=NOW)
    assert "DUPLICATE_TRADING_DATE" in result["blockers"]


def test_duplicate_transaction_rows_cannot_inflate_aggregated_candles():
    trade = {
        "nTran": 77, "hEven": 120000, "pTran": 1000,
        "qTitTran": 10, "canceled": 0,
    }
    day = {
        "date": "20261225",
        "daily_row": {"zTotTran": 1, "qTotTran5J": 10},
        "trades": [trade, dict(trade)],
    }
    result = build_ayar_trade_candle_history([day], now=NOW)
    assert result["candle_count"] == 0
    assert "AGGREGATED_CANDLES_DO_NOT_RECONCILE_TO_DAILY_TOTALS" in result["blockers"]
    assert result["decision"] == "WAIT"
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False


def test_conflicting_duplicate_transaction_clock_rejects_day():
    day = {
        "date": "20261225",
        "daily_row": {"zTotTran": 1, "qTotTran5J": 10},
        "trades": [
            {"nTran": 88, "hEven": 120000, "pTran": 1000, "qTitTran": 10, "canceled": 0},
            {"nTran": 88, "hEven": 120100, "pTran": 1000, "qTitTran": 10, "canceled": 0},
        ],
    }
    result = build_ayar_trade_candle_history([day], now=NOW)
    assert result["candle_count"] == 0
    assert "DAILY_TRADE_COUNT_VOLUME_NOT_RECONCILED" in result["blockers"]
    assert result["decision"] == "WAIT"
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False


def test_invalid_or_unknown_cancellation_rows_reject_day():
    day = {
        "date": "20261225",
        "daily_row": {"zTotTran": 1, "qTotTran5J": 10},
        "trades": [
            {"nTran": 99, "hEven": 120000, "pTran": 1000, "qTitTran": 10},
        ],
    }
    result = build_ayar_trade_candle_history([day], now=NOW)
    assert result["candle_count"] == 0
    assert "DAILY_TRADE_COUNT_VOLUME_NOT_RECONCILED" in result["blockers"]
    assert result["decision"] == "WAIT"


def test_history_reports_session_calendar_blocker_and_never_promotes_signal():
    result = build_ayar_trade_candle_history([], now=NOW)
    assert result["status"] == "HISTORY_DIAGNOSTIC_BLOCKED"
    assert result["decision"] == "WAIT"
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False


def test_history_applies_declared_session_calendar_to_actual_candles():
    from zoneinfo import ZoneInfo
    from app.session_calendar import SessionCalendar, SessionInterval

    tehran = ZoneInfo("Asia/Tehran")
    session_start = datetime(2026, 12, 25, 12, 0, tzinfo=tehran)
    session_end = datetime(2026, 12, 25, 13, 0, tzinfo=tehran)
    calendar = SessionCalendar(
        timezone_name="Asia/Tehran",
        source="OFFICIAL_EXCHANGE_CALENDAR",
        version="test-v1",
        retrieved_at=NOW - timedelta(hours=1),
        sessions=[SessionInterval(session_start, session_end)],
    )
    day = {
        "date": "20261225",
        "daily_row": {"zTotTran": 1, "qTotTran5J": 10},
        "trades": [{
            "nTran": 1, "hEven": 120000, "pTran": 1000,
            "qTitTran": 10, "canceled": 0,
        }],
    }
    result = build_ayar_trade_candle_history([day], now=NOW, session_calendar=calendar)
    assert result["session_validation"]["status"] == "VALID"
    assert result["session_validation"]["candle_session_indices"] == [0]
    assert "OFFICIAL_SESSION_AND_HOLIDAY_CALENDAR_NOT_CONNECTED" not in result["blockers"]
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False


def test_history_rejects_candle_outside_supplied_session_calendar():
    from zoneinfo import ZoneInfo
    from app.session_calendar import SessionCalendar, SessionInterval

    tehran = ZoneInfo("Asia/Tehran")
    calendar = SessionCalendar(
        timezone_name="Asia/Tehran",
        source="OFFICIAL_EXCHANGE_CALENDAR",
        version="test-v1",
        retrieved_at=NOW - timedelta(hours=1),
        sessions=[SessionInterval(
            datetime(2026, 12, 25, 12, 5, tzinfo=tehran),
            datetime(2026, 12, 25, 13, 0, tzinfo=tehran),
        )],
    )
    day = {
        "date": "20261225",
        "daily_row": {"zTotTran": 1, "qTotTran5J": 10},
        "trades": [{
            "nTran": 1, "hEven": 120000, "pTran": 1000,
            "qTitTran": 10, "canceled": 0,
        }],
    }
    result = build_ayar_trade_candle_history([day], now=NOW, session_calendar=calendar)
    assert result["session_validation"]["status"] == "BLOCKED"
    assert result["session_validation"]["reason"] == "CANDLE_OUTSIDE_DECLARED_SESSION"
    assert result["decision"] == "WAIT"
    assert result["signal_eligible"] is False



def test_mixed_integer_and_string_transaction_ids_are_same_trade():
    trade_int = {
        "nTran": 123, "hEven": 120000, "pTran": 1000,
        "qTitTran": 10, "canceled": 0,
    }
    trade_string = {
        "nTran": "123", "hEven": 120000, "pTran": 1000,
        "qTitTran": 10, "canceled": 0,
    }
    day = {
        "date": "20261225",
        "daily_row": {"zTotTran": 1, "qTotTran5J": 10},
        "trades": [trade_int, trade_string],
    }
    result = build_ayar_trade_candle_history([day], now=NOW)
    assert result["candle_count"] == 0
    assert "AGGREGATED_CANDLES_DO_NOT_RECONCILE_TO_DAILY_TOTALS" in result["blockers"]
    assert result["decision"] == "WAIT"
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False
