from datetime import datetime, timezone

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




def test_impossible_calendar_date_is_blocked_without_raising():
    day = {
        "date": "20261340",
        "daily_row": {"zTotTran": 1, "qTotTran5J": 10},
        "trades": [{
            "nTran": 1, "hEven": 120000, "pTran": 1000,
            "qTitTran": 10, "canceled": 0,
        }],
    }
    result = build_ayar_trade_candle_history([day], now=NOW)
    assert result["candle_count"] == 0
    assert "INVALID_TRADING_DATE" in result["blockers"]
    assert result["decision"] == "WAIT"
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False


def test_duplicate_identical_transaction_rows_cannot_inflate_history():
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


def test_conflicting_duplicate_transaction_identity_blocks_entire_day():
    day = {
        "date": "20261225",
        "daily_row": {"zTotTran": 1, "qTotTran5J": 10},
        "trades": [
            {
                "nTran": 88, "hEven": 120000, "pTran": 1000,
                "qTitTran": 10, "canceled": 0,
            },
            {
                "nTran": 88, "hEven": 120000, "pTran": 1001,
                "qTitTran": 10, "canceled": 0,
            },
        ],
    }
    result = build_ayar_trade_candle_history([day], now=NOW)
    assert result["candle_count"] == 0
    assert "DAILY_TRADE_COUNT_VOLUME_NOT_RECONCILED" in result["blockers"]
    assert result["decision"] == "WAIT"
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False

def test_verified_identity_clears_only_identity_blocker():
    day = {
        "date": "20261225",
        "daily_row": {"zTotTran": 1, "qTotTran5J": 10},
        "trades": [{
            "nTran": 1, "hEven": 120000, "pTran": 1000,
            "qTitTran": 10, "canceled": 0,
        }],
    }
    result = build_ayar_trade_candle_history(
        [day], now=NOW, authoritative_identity_verified=True
    )
    assert "AUTHORITATIVE_AYAR_INSTRUMENT_IDENTITY_NOT_VERIFIED" not in result["blockers"]
    assert "OFFICIAL_SESSION_AND_HOLIDAY_CALENDAR_NOT_CONNECTED" in result["blockers"]
    assert "FULL_SESSION_TRADE_FEED_COMPLETENESS_NOT_PROVEN" in result["blockers"]
    assert result["decision"] == "WAIT"
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False


def test_mixed_integer_and_string_transaction_id_is_ambiguous_and_blocks_day():
    trade = {
        "nTran": 77, "hEven": 120000, "pTran": 1000,
        "qTitTran": 10, "canceled": 0,
    }
    string_typed_duplicate = {
        **trade,
        "nTran": "77",
    }
    day = {
        "date": "20261225",
        "daily_row": {"zTotTran": 2, "qTotTran5J": 20},
        "trades": [trade, string_typed_duplicate],
    }
    result = build_ayar_trade_candle_history([day], now=NOW)
    assert result["candle_count"] == 0
    assert "DAILY_TRADE_COUNT_VOLUME_NOT_RECONCILED" in result["blockers"]
    assert result["decision"] == "WAIT"
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False


def test_non_ascii_digit_transaction_id_is_rejected_without_raising():
    day = {
        "date": "20261225",
        "daily_row": {"zTotTran": 1, "qTotTran5J": 10},
        "trades": [{
            "nTran": "²", "hEven": 120000, "pTran": 1000,
            "qTitTran": 10, "canceled": 0,
        }],
    }
    result = build_ayar_trade_candle_history([day], now=NOW)
    assert result["candle_count"] == 0
    assert "DAILY_TRADE_COUNT_VOLUME_NOT_RECONCILED" in result["blockers"]
    assert result["decision"] == "WAIT"
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False


def test_oversized_ascii_transaction_id_is_rejected_without_raising():
    day = {
        "date": "20261225",
        "daily_row": {"zTotTran": 1, "qTotTran5J": 10},
        "trades": [{
            "nTran": "9" * 5000, "hEven": 120000, "pTran": 1000,
            "qTitTran": 10, "canceled": 0,
        }],
    }
    result = build_ayar_trade_candle_history([day], now=NOW)
    assert result["candle_count"] == 0
    assert "DAILY_TRADE_COUNT_VOLUME_NOT_RECONCILED" in result["blockers"]
    assert result["decision"] == "WAIT"
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False


def test_zero_padded_string_transaction_ids_are_ambiguous_and_block_day():
    trade = {
        "nTran": "77", "hEven": 120000, "pTran": 1000,
        "qTitTran": 10, "canceled": 0,
    }
    zero_padded_duplicate = {
        **trade,
        "nTran": "0077",
    }
    day = {
        "date": "20261225",
        "daily_row": {"zTotTran": 1, "qTotTran5J": 10},
        "trades": [trade, zero_padded_duplicate],
    }
    result = build_ayar_trade_candle_history([day], now=NOW)
    assert result["candle_count"] == 0
    assert "DAILY_TRADE_COUNT_VOLUME_NOT_RECONCILED" in result["blockers"]
    assert result["decision"] == "WAIT"
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False
