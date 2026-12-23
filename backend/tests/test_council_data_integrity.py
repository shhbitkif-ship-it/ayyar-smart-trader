from datetime import datetime, timedelta, timezone

import pytest

from app.council.data_integrity import AYAR_INSCODE, audit_ayar_quote

NOW = datetime(2026, 12, 22, 10, 0, tzinfo=timezone.utc)


def quote(**overrides):
    value = {
        "symbol": "AYAR",
        "instrument_code": AYAR_INSCODE,
        "source": "TSETMC",
        "status": "LIVE",
        "price": 653050.0,
        "unit": "IRR_PER_UNIT",
        "source_timestamp": NOW - timedelta(seconds=10),
        "retrieved_at": NOW - timedelta(seconds=2),
    }
    value.update(overrides)
    return value


def test_fresh_verified_identity_is_display_only_and_never_a_signal():
    result = audit_ayar_quote(quote(), now=NOW)
    assert result["status"] == "VALID_FOR_DISPLAY"
    assert result["instrument_code"] == AYAR_INSCODE
    assert result["analysis_ready"] is False
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False
    assert result["candidate"] == "WAIT"


@pytest.mark.parametrize(("field", "value", "blocker"), [
    ("symbol", "XAUUSD", "INSTRUMENT_SYMBOL_MISMATCH"),
    ("instrument_code", "0", "INSTRUMENT_CODE_MISMATCH"),
    ("source", "UNKNOWN", "UNAPPROVED_QUOTE_SOURCE"),
    ("unit", "TOMAN_PER_UNIT", "PRICE_UNIT_NOT_VERIFIED"),
])
def test_identity_source_and_unit_mismatches_are_rejected(field, value, blocker):
    result = audit_ayar_quote(quote(**{field: value}), now=NOW)
    assert result["status"] == "INVALID"
    assert blocker in result["blockers"]
    assert result["candidate"] == "WAIT"


def test_non_live_status_is_never_promoted_to_live():
    result = audit_ayar_quote(quote(status="HISTORICAL"), now=NOW)
    assert result["status"] == "NOT_LIVE"
    assert result["signal_eligible"] is False


def test_stale_source_or_retrieval_timestamp_is_rejected():
    result = audit_ayar_quote(
        quote(source_timestamp=NOW - timedelta(minutes=21)), now=NOW
    )
    assert result["status"] == "STALE"
    assert "QUOTE_TOO_OLD" in result["blockers"]


def test_missing_source_timestamp_is_rejected():
    result = audit_ayar_quote(quote(source_timestamp=None), now=NOW)
    assert result["status"] == "INVALID"
    assert "SOURCE_TIMESTAMP_MISSING" in result["blockers"]


def test_future_timestamp_beyond_clock_skew_is_rejected():
    result = audit_ayar_quote(
        quote(source_timestamp=NOW + timedelta(minutes=1)), now=NOW
    )
    assert result["status"] == "INVALID"
    assert "TIMESTAMP_IN_FUTURE" in result["blockers"]


def test_invalid_price_and_naive_timestamp_are_rejected():
    zero = audit_ayar_quote(quote(price=0), now=NOW)
    naive = audit_ayar_quote(quote(source_timestamp=NOW.replace(tzinfo=None)), now=NOW)
    assert zero["status"] == "INVALID"
    assert naive["status"] == "INVALID"


def test_non_object_payload_is_rejected():
    result = audit_ayar_quote([], now=NOW)
    assert result["status"] == "INVALID"
    assert result["candidate"] == "WAIT"


def test_policy_cannot_be_weakened_beyond_twenty_minutes():
    result = audit_ayar_quote(quote(), now=NOW, max_age_seconds=1201)
    assert result["status"] == "INVALID"
    assert "MAX_AGE_POLICY_INVALID" in result["blockers"]
