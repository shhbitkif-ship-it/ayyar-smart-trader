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
         "pTran": 700000, "qTitTran": 100, "canceled": False},
        {"insCode": "123", "nTran": 2, "dEven": d_even, "hEven": h_even,
         "pTran": 701000, "qTitTran": 50, "canceled": True},
        {"insCode": "999", "nTran": 3, "dEven": d_even, "hEven": h_even,
         "pTran": 702000, "qTitTran": 20, "canceled": False},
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
        "qTitTran": 100, "canceled": False,
    }]}, expected_ins_code="123", now=NOW)
    assert result["status"] == "UNVERIFIED"
    assert result["trades"][0]["timestamp"] is None
    assert result["timestamp_quality"] == "MISSING_OR_STALE"


def test_trade_tape_stale_rows_are_not_live():
    d_even, h_even = exchange_parts(age_seconds=181)
    result = normalize_trade_tape({"trade": [{
        "insCode": "123", "nTran": 1, "dEven": d_even, "hEven": h_even,
        "pTran": 700000, "qTitTran": 100, "canceled": False,
    }]}, expected_ins_code="123", now=NOW)
    assert result["status"] == "UNVERIFIED"
    assert result["reason"] == "TRADE_TAPE_TIMESTAMP_OR_IDENTITY_NOT_VERIFIED"


def test_invalid_trade_schema_fails_closed():
    result = normalize_trade_tape({"trade": {}}, expected_ins_code="123", now=NOW)
    assert result["status"] == "UNAVAILABLE"
    assert result["trades"] == []


def test_order_book_requires_a_valid_two_sided_best_level_before_live_status():
    d_even, h_even = exchange_parts()
    result = normalize_order_book({"bestLimits": [{
        "number": 1, "pMeDem": 700000, "qTitMeDem": 1200,
        "dEven": d_even, "hEven": h_even,
    }]}, now=NOW)
    assert result["status"] == "UNVERIFIED"
    assert result["best_bid_ask_valid"] is False
    assert result["reason"] == "ORDER_BOOK_LEVEL_STRUCTURE_INVALID"


def test_order_book_rejects_crossed_best_level_even_with_fresh_timestamp():
    d_even, h_even = exchange_parts()
    result = normalize_order_book({"bestLimits": [{
        "number": 1, "pMeDem": 702000, "qTitMeDem": 1200,
        "pMeOf": 701000, "qTitMeOf": 900,
        "dEven": d_even, "hEven": h_even,
    }]}, now=NOW)
    assert result["status"] == "UNVERIFIED"
    assert result["best_bid_ask_valid"] is False
    assert result["microprice_toman"] is None


def test_order_book_exposes_depth_imbalance_microprice_and_spread_as_diagnostics():
    d_even, h_even = exchange_parts()
    result = normalize_order_book({"bestLimits": [
        {"number": 1, "pMeDem": 700000, "qTitMeDem": 300,
         "pMeOf": 701000, "qTitMeOf": 100, "dEven": d_even, "hEven": h_even},
        {"number": 2, "pMeDem": 699000, "qTitMeDem": 200,
         "pMeOf": 702000, "qTitMeOf": 100, "dEven": d_even, "hEven": h_even},
    ]}, now=NOW)
    assert result["status"] == "LIVE"
    assert result["depth_bid_units"] == 500
    assert result["depth_ask_units"] == 200
    assert result["depth_imbalance"] == round((500 - 200) / 700, 6)
    assert result["microprice_toman"] == round((70100 * 300 + 70000 * 100) / 400, 4)
    assert result["spread_pct"] > 0
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False


def test_order_book_duplicate_levels_are_not_live():
    d_even, h_even = exchange_parts()
    row = {"number": 1, "pMeDem": 700000, "qTitMeDem": 100,
           "pMeOf": 701000, "qTitMeOf": 100, "dEven": d_even, "hEven": h_even}
    result = normalize_order_book({"bestLimits": [row, dict(row)]}, now=NOW)
    assert result["status"] == "UNVERIFIED"
    assert result["duplicate_level_numbers"] is True
