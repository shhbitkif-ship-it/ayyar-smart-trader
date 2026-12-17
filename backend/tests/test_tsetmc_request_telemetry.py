from datetime import datetime, timedelta, timezone

from app.tsetmc_request_telemetry import (
    add_source_age, begin_request, failed_request, finish_request,
)


def test_request_telemetry_separates_round_trip_from_exchange_age():
    span = begin_request("AYAR_QUOTE")
    result = finish_request(span, http_status=200)
    assert result["endpoint"] == "AYAR_QUOTE"
    assert result["http_status"] == 200
    assert result["outcome"] == "HTTP_RESPONSE"
    assert result["request_round_trip_ms"] >= 0
    assert "response_received_at" in result
    assert "_started_monotonic" not in result


def test_source_age_is_calculated_independently_from_request_duration():
    received = datetime(2026, 12, 17, 8, 0, 0, tzinfo=timezone.utc)
    source = received - timedelta(seconds=3)
    result = add_source_age({"request_round_trip_ms": 120}, source,
                            response_received_at=received)
    assert result["request_round_trip_ms"] == 120
    assert result["source_data_age_ms"] == 3000
    assert result["source_timestamp_quality"] == "EXCHANGE"


def test_missing_naive_and_future_source_timestamps_are_not_misreported():
    base = {"request_round_trip_ms": 25}
    missing = add_source_age(base, None)
    naive = add_source_age(base, datetime(2026, 12, 17, 8, 0, 0))
    future = add_source_age(
        base, datetime(2026, 12, 17, 8, 0, 1, tzinfo=timezone.utc),
        response_received_at=datetime(2026, 12, 17, 8, 0, 0, tzinfo=timezone.utc),
    )
    assert missing["source_data_age_ms"] is None
    assert missing["source_timestamp_quality"] == "MISSING"
    assert naive["source_data_age_ms"] is None
    assert naive["source_timestamp_quality"] == "INVALID_TIMEZONE"
    assert future["source_data_age_ms"] == -1000
    assert future["source_timestamp_quality"] == "FUTURE"


def test_failed_request_records_only_sanitized_error_class():
    span = begin_request("AYAR_TRADE_TAPE")
    result = failed_request(span, TimeoutError("sensitive response text"))
    assert result["outcome"] == "ERROR_TIMEOUTERROR"
    assert result["http_status"] is None
    assert "sensitive" not in str(result)
