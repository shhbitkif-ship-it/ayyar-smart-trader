from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo

from app.tsetmc_ayar_microstructure import normalize_order_book, normalize_trade_tape

NOW = datetime(2026, 12, 2, 8, 0, 0, tzinfo=timezone.utc)
TEHRAN = ZoneInfo("Asia/Tehran")


def exchange_parts(age_seconds=10):
    stamp = NOW - timedelta(seconds=age_seconds)
    local = stamp.astimezone(TEHRAN)
    return int(local.strftime("%Y%m%d")), int(local.strftime("%H%M%S"))


def test_order_book_normalizes_rial_to_toman_and_requires_exchange_timestamp():
    d_even, h_even = exchange_parts()
    payload = {"bestLimits": [{
        "number": 1, "pMeDem": 700000, "qTitMeDem": 1200, "zOrdMeDem": 4,
        "pMeOf": 701000, "qTitMeOf": 900, "zOrdMeOf": 3,
        "dEven": d_even, "hEven": h_even,
    }]}
    result = normalize_order_book(payload, now=NOW)
    assert result["status"] == "LIVE"
    assert result["levels"][0]["bid_price_toman"] == 70000
    assert result["levels"][0]["ask_price_toman"] == 70100
    assert result["timestamp_quality"] == "EXCHANGE"
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False


def test_order_book_without_exchange_timestamp_is_observation_only():
    result = normalize_order_book({"bestLimits": [{
        "number": 1, "pd": 700000, "qd": 100, "po": 701000, "qo": 200,
    }]}, now=NOW)
    assert result["status"] == "OBSERVED_UNTIMESTAMPED"
    assert result["levels"][0]["bid_price_toman"] == 70000
    assert result["timestamp_quality"] == "MISSING_OR_STALE"


def test_order_book_rejects_stale_exchange_timestamp():
    d_even, h_even = exchange_parts(age_seconds=181)
    result = normalize_order_book({"bestLimits": [{
        "number": 1, "pMeDem": 700000, "pMeOf": 701000,
        "dEven": d_even, "hEven": h_even,
    }]}, now=NOW)
    assert result["status"] == "OBSERVED_UNTIMESTAMPED"
    assert result["reason"] == "ORDER_BOOK_TIMESTAMP_NOT_VERIFIED_FRESH"


def test_trade_tape_filters_cancelled_and_checks_identity_and_freshness():
    d_even, h_even = exchange_parts()
    payload = {"trade": [
        {"insCode": "123", "nTran": 1, "dEven": d_even, "hEven": h_even,
         "pTran": 700000, "qTitTran": 100, "canceled": 0},
        {"insCode": "123", "nTran": 2, "dEven": d_even, "hEven": h_even,
         "pTran": 701000, "qTitTran": 50, "canceled": 1},
        {"insCode": "999", "nTran": 3, "dEven": d_even, "hEven": h_even,
         "pTran": 702000, "qTitTran": 20, "canceled": 0},
    ]}
    result = normalize_trade_tape(payload, expected_ins_code="123", now=NOW)
    # A contradictory instrument identity makes the tape unverified,
    # even though the mismatching row itself is excluded.
    assert result["status"] == "UNVERIFIED"
    assert result["accepted_count"] == 1
    assert result["cancelled_count"] == 1
    assert result["skipped_identity_mismatch_count"] == 1
    assert result["trades"][0]["price_toman_per_unit"] == 70000
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False


def test_trade_tape_without_date_is_unverified_not_live():
    result = normalize_trade_tape({"trade": [{
        "nTran": 1, "hEven": 110000, "pTran": 700000,
        "qTitTran": 100, "canceled": 0,
    }]}, expected_ins_code="123", now=NOW)
    assert result["status"] == "UNVERIFIED"
    assert result["trades"][0]["timestamp"] is None
    assert result["timestamp_quality"] == "MISSING_OR_STALE"


def test_trade_tape_stale_rows_are_not_live():
    d_even, h_even = exchange_parts(age_seconds=181)
    result = normalize_trade_tape({"trade": [{
        "insCode": "123", "nTran": 1, "dEven": d_even, "hEven": h_even,
        "pTran": 700000, "qTitTran": 100, "canceled": 0,
    }]}, expected_ins_code="123", now=NOW)
    assert result["status"] == "UNVERIFIED"
    assert result["reason"] == "TRADE_TAPE_TIMESTAMP_OR_IDENTITY_NOT_VERIFIED"


def test_invalid_trade_schema_fails_closed():
    result = normalize_trade_tape({"trade": {}}, expected_ins_code="123", now=NOW)
    assert result["status"] == "UNAVAILABLE"
    assert result["trades"] == []



def test_trade_tape_accepts_integer_cancellation_schema_and_rejects_booleans():
    d_even, h_even = exchange_parts()
    payload = {"trade": [
        {"nTran": 10, "dEven": d_even, "hEven": h_even,
         "pTran": 700000, "qTitTran": 100, "canceled": 0},
        {"nTran": 11, "dEven": d_even, "hEven": h_even,
         "pTran": 701000, "qTitTran": 50, "canceled": 1},
        {"nTran": 12, "dEven": d_even, "hEven": h_even,
         "pTran": 702000, "qTitTran": 20, "canceled": False},
        {"nTran": 13, "dEven": d_even, "hEven": h_even,
         "pTran": 703000, "qTitTran": 10, "canceled": True},
        {"nTran": 14, "dEven": d_even, "hEven": h_even,
         "pTran": 704000, "qTitTran": 10, "canceled": 2},
    ]}
    result = normalize_trade_tape(payload, expected_ins_code="123", now=NOW)
    assert result["accepted_count"] == 1
    assert result["cancelled_count"] == 1
    assert result["unknown_cancel_state_count"] == 3
    assert result["skipped_invalid_count"] == 3
    assert result["trades"][0]["trade_number"] == 10
    assert result["trades"][0]["cancel_state"] == "NOT_CANCELLED"
    assert result["status"] == "UNVERIFIED"


def test_trade_tape_empty_response_is_empty_not_live():
    result = normalize_trade_tape({"trade": []}, expected_ins_code="123", now=NOW)
    assert result["status"] == "EMPTY"
    assert result["accepted_count"] == 0
    assert result["trades"] == []
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False



def test_observed_tsetmc_best_limits_wire_payload_stays_untimestamped():
    # Captured from the user's phone on 2026-12-22. TSETMC returned the
    # actual pMeDem/qTitMeDem/pMeOf/qTitMeOf fields, but insCode and
    # exchange timestamps were null/absent. Never promote this to LIVE.
    payload = {"bestLimits": [
        {"number": 1, "qTitMeDem": 10, "zOrdMeDem": 1,
         "pMeDem": 651900.0, "pMeOf": 655000.0, "zOrdMeOf": 1,
         "qTitMeOf": 35, "title": None, "insCode": None},
        {"number": 2, "qTitMeDem": 120, "zOrdMeDem": 6,
         "pMeDem": 650500.0, "pMeOf": 658607.0, "zOrdMeOf": 1,
         "qTitMeOf": 100, "title": None, "insCode": None},
    ]}
    result = normalize_order_book(payload, now=NOW)
    assert result["status"] == "OBSERVED_UNTIMESTAMPED"
    assert result["timestamp_quality"] == "MISSING_OR_STALE"
    assert result["levels"][0]["bid_price_toman"] == 65190
    assert result["levels"][0]["ask_price_toman"] == 65500
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False
