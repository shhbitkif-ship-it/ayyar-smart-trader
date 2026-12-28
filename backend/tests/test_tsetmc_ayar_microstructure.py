from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo

from app.tsetmc_ayar_microstructure import normalize_order_book, normalize_trade_tape, summarize_trade_tape_activity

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
        "number": 1, "pMeDem": 700000, "qTitMeDem": 1200,
        "pMeOf": 701000, "qTitMeOf": 900,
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
        "insCode": "123", "nTran": 1, "hEven": 110000, "pTran": 700000,
        "qTitTran": 100, "canceled": False,
    }]}, expected_ins_code="123", now=NOW)
    assert result["status"] == "UNVERIFIED"
    assert result["trades"] == []
    assert result["missing_timestamp_count"] == 1
    assert result["timestamp_quality"] == "MISSING_OR_STALE_OR_INCOMPLETE"


def test_trade_tape_stale_rows_are_not_live():
    d_even, h_even = exchange_parts(age_seconds=181)
    result = normalize_trade_tape({"trade": [{
        "insCode": "123", "nTran": 1, "dEven": d_even, "hEven": h_even,
        "pTran": 700000, "qTitTran": 100, "canceled": False,
    }]}, expected_ins_code="123", now=NOW)
    assert result["status"] == "UNVERIFIED"
    assert result["reason"] == "TRADE_TIMESTAMP_STALE_OR_FUTURE"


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


def _valid_trade_row(trade_no=1, *, age_seconds=10, **overrides):
    d_even, h_even = exchange_parts(age_seconds=age_seconds)
    row = {
        "insCode": "123", "nTran": trade_no, "dEven": d_even, "hEven": h_even,
        "pTran": 700000, "qTitTran": 100, "canceled": False,
    }
    row.update(overrides)
    return row


def test_trade_tape_missing_instrument_code_is_not_live():
    row = _valid_trade_row()
    row.pop("insCode")
    result = normalize_trade_tape({"trade": [row]}, expected_ins_code="123", now=NOW)
    assert result["status"] == "UNVERIFIED"
    assert result["missing_identity_count"] == 1
    assert result["reason"] == "TRADE_TAPE_INSTRUMENT_ID_MISSING"


def test_trade_tape_unknown_cancel_state_is_not_live():
    result = normalize_trade_tape(
        {"trade": [_valid_trade_row(canceled=None)]},
        expected_ins_code="123", now=NOW,
    )
    assert result["status"] == "UNVERIFIED"
    assert result["unknown_cancel_state_count"] == 1
    assert result["reason"] == "TRADE_CANCEL_STATE_UNVERIFIED"


def test_trade_tape_duplicate_trade_numbers_are_not_live():
    result = normalize_trade_tape(
        {"trade": [_valid_trade_row(7), _valid_trade_row(7)]},
        expected_ins_code="123", now=NOW,
    )
    assert result["status"] == "UNVERIFIED"
    assert result["duplicate_trade_number_count"] == 1
    assert result["reason"] == "DUPLICATE_TRADE_NUMBER"


def test_trade_tape_stale_row_is_not_hidden_by_a_fresh_latest_row():
    result = normalize_trade_tape(
        {"trade": [_valid_trade_row(1, age_seconds=181), _valid_trade_row(2, age_seconds=5)]},
        expected_ins_code="123", now=NOW,
    )
    assert result["status"] == "UNVERIFIED"
    assert result["stale_or_future_timestamp_count"] == 1
    assert result["reason"] == "TRADE_TIMESTAMP_STALE_OR_FUTURE"


def test_trade_tape_future_dated_row_is_not_live():
    d_even, h_even = exchange_parts(age_seconds=-45)
    row = _valid_trade_row(dEven=d_even, hEven=h_even)
    result = normalize_trade_tape(
        {"trade": [row]}, expected_ins_code="123", now=NOW,
    )
    assert result["status"] == "UNVERIFIED"
    assert result["stale_or_future_timestamp_count"] == 1


def test_trade_tape_requires_an_explicit_expected_instrument_code():
    result = normalize_trade_tape(
        {"trade": [_valid_trade_row()]}, expected_ins_code="", now=NOW,
    )
    assert result["status"] == "UNVERIFIED"
    assert result["reason"] == "EXPECTED_INSTRUMENT_ID_MISSING"


def test_trade_activity_summary_reports_sample_metrics_without_claiming_buy_sell_pressure():
    tape = {
        "status": "LIVE",
        "trades": [
            {"trade_number": 10, "timestamp": "2026-12-02T08:00:00+00:00",
             "price_toman_per_unit": 70000, "volume_units": 100},
            {"trade_number": 11, "timestamp": "2026-12-02T08:00:05+00:00",
             "price_toman_per_unit": 70100, "volume_units": 300},
            {"trade_number": 12, "timestamp": "2026-12-02T08:00:15+00:00",
             "price_toman_per_unit": 70200, "volume_units": 100},
        ],
    }
    result = summarize_trade_tape_activity(tape)
    assert result["status"] == "OBSERVED_SAMPLE"
    assert result["sample_scope"] == "LATEST_30_TRADES_ONLY"
    assert result["sample_count"] == 3
    assert result["total_sample_volume_units"] == 500
    assert result["sample_turnover_toman"] == 35050000
    assert result["sample_vwap_toman"] == 70100
    assert result["median_inter_trade_gap_seconds"] == 7.5
    assert result["largest_trade_volume_share_pct"] == 60
    assert result["full_session_completeness"] is False
    assert result["aggressor_side_available"] is False
    assert result["buy_sell_pressure"] == "UNAVAILABLE"
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False


def test_trade_activity_summary_blocks_unverified_tape():
    result = summarize_trade_tape_activity({"status": "UNVERIFIED", "trades": []})
    assert result["status"] == "BLOCKED"
    assert result["reason"] == "TRADE_TAPE_NOT_VERIFIED_LIVE"
    assert result["buy_sell_pressure"] == "UNAVAILABLE"


def test_trade_activity_summary_rejects_non_monotonic_exchange_timestamps():
    tape = {
        "status": "LIVE",
        "trades": [
            {"trade_number": 10, "timestamp": "2026-12-02T08:00:10+00:00",
             "price_toman_per_unit": 70000, "volume_units": 100},
            {"trade_number": 11, "timestamp": "2026-12-02T08:00:05+00:00",
             "price_toman_per_unit": 70100, "volume_units": 100},
        ],
    }
    result = summarize_trade_tape_activity(tape)
    assert result["status"] == "BLOCKED"
    assert result["reason"] == "TRADE_TAPE_TIME_ORDER_CONFLICT"


def test_trade_activity_summary_rejects_naive_timestamps_and_bad_rows():
    tape = {
        "status": "LIVE",
        "trades": [
            {"trade_number": 10, "timestamp": "2026-12-02T08:00:10",
             "price_toman_per_unit": 70000, "volume_units": 100},
        ],
    }
    result = summarize_trade_tape_activity(tape)
    assert result["status"] == "BLOCKED"
    assert result["reason"] == "TRADE_TAPE_TIMESTAMP_INVALID"



def test_order_book_depth_summary_reports_visible_depth_without_buy_sell_claim():
    from app.tsetmc_ayar_microstructure import summarize_order_book_depth

    book = {
        "status": "LIVE",
        "levels": [
            {"level": 1, "bid_price_toman": 70000, "bid_volume_units": 300,
             "ask_price_toman": 70100, "ask_volume_units": 100},
            {"level": 2, "bid_price_toman": 69900, "bid_volume_units": 100,
             "ask_price_toman": 70200, "ask_volume_units": 100},
        ],
    }
    result = summarize_order_book_depth(book)
    assert result["status"] == "OBSERVED_DEPTH"
    assert result["sample_scope"] == "VISIBLE_TOP_5_LEVELS"
    assert result["bid_displayed_depth_units"] == 400
    assert result["ask_displayed_depth_units"] == 200
    assert result["depth_imbalance"] == round((400 - 200) / 600, 6)
    assert result["best_level_bid_ask_imbalance"] == 0.5
    assert result["microprice_toman"] == 70075
    assert result["aggressor_side_available"] is False
    assert result["buy_sell_pressure"] == "UNAVAILABLE"
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False


def test_order_book_depth_summary_blocks_unverified_or_malformed_book():
    from app.tsetmc_ayar_microstructure import summarize_order_book_depth

    assert summarize_order_book_depth({"status": "UNVERIFIED"})["status"] == "BLOCKED"
    malformed = {
        "status": "LIVE",
        "levels": [
            {"level": 1, "bid_price_toman": 70000, "bid_volume_units": 0,
             "ask_price_toman": 70100, "ask_volume_units": 100},
        ],
    }
    result = summarize_order_book_depth(malformed)
    assert result["status"] == "BLOCKED"
    assert result["reason"] == "ORDER_BOOK_LEVEL_ROW_INVALID"


def test_order_book_rejects_stale_secondary_level_even_when_best_level_is_fresh():
    fresh_date, fresh_time = exchange_parts(age_seconds=5)
    stale_date, stale_time = exchange_parts(age_seconds=181)
    result = normalize_order_book({"bestLimits": [
        {"number": 1, "pMeDem": 700000, "qTitMeDem": 1200,
         "pMeOf": 701000, "qTitMeOf": 900, "dEven": fresh_date, "hEven": fresh_time},
        {"number": 2, "pMeDem": 699000, "qTitMeDem": 800,
         "pMeOf": 702000, "qTitMeOf": 700, "dEven": stale_date, "hEven": stale_time},
    ]}, now=NOW)
    assert result["status"] == "OBSERVED_UNTIMESTAMPED"
    assert result["stale_or_future_level_timestamp_count"] == 1
    assert result["reason"] == "ORDER_BOOK_LEVEL_TIMESTAMP_NOT_VERIFIED_FRESH"
    assert result["signal_eligible"] is False


def test_order_book_rejects_secondary_level_missing_timestamp_even_when_best_is_fresh():
    d_even, h_even = exchange_parts(age_seconds=5)
    result = normalize_order_book({"bestLimits": [
        {"number": 1, "pMeDem": 700000, "qTitMeDem": 1200,
         "pMeOf": 701000, "qTitMeOf": 900, "dEven": d_even, "hEven": h_even},
        {"number": 2, "pMeDem": 699000, "qTitMeDem": 800,
         "pMeOf": 702000, "qTitMeOf": 700},
    ]}, now=NOW)
    assert result["status"] == "OBSERVED_UNTIMESTAMPED"
    assert result["missing_level_timestamp_count"] == 1
    assert result["reason"] == "ORDER_BOOK_LEVEL_TIMESTAMP_MISSING"


def test_order_book_rejects_naive_evaluation_time():
    result = normalize_order_book({"bestLimits": []}, now=datetime(2026, 12, 2, 8, 0))
    assert result["status"] == "UNVERIFIED"
    assert result["reason"] == "EVALUATION_TIME_MUST_BE_TIMEZONE_AWARE"


def test_order_book_rejects_invalid_level_number_instead_of_silently_ignoring_row():
    d_even, h_even = exchange_parts(age_seconds=5)
    result = normalize_order_book({"bestLimits": [
        {"number": 1, "pMeDem": 700000, "qTitMeDem": 1200,
         "pMeOf": 701000, "qTitMeOf": 900, "dEven": d_even, "hEven": h_even},
        {"number": 6, "pMeDem": 699000, "qTitMeDem": 800,
         "pMeOf": 702000, "qTitMeOf": 700, "dEven": d_even, "hEven": h_even},
    ]}, now=NOW)
    assert result["status"] == "UNVERIFIED"
    assert result["invalid_level_number_count"] == 1
    assert result["reason"] == "ORDER_BOOK_LEVEL_NUMBER_INVALID"
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False


def test_order_book_rejects_boolean_level_number():
    d_even, h_even = exchange_parts(age_seconds=5)
    result = normalize_order_book({"bestLimits": [
        {"number": True, "pMeDem": 700000, "qTitMeDem": 1200,
         "pMeOf": 701000, "qTitMeOf": 900, "dEven": d_even, "hEven": h_even},
    ]}, now=NOW)
    assert result["status"] == "UNVERIFIED"
    assert result["invalid_level_number_count"] == 1
    assert result["reason"] == "ORDER_BOOK_LEVEL_NUMBER_INVALID"
