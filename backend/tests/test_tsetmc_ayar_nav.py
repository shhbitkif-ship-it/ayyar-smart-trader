from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo

from app.tsetmc_ayar_nav import normalize_ayar_nav

NOW = datetime(2026, 12, 2, 8, 0, 0, tzinfo=timezone.utc)
TEHRAN = ZoneInfo("Asia/Tehran")
SEARCH = {"instrumentSearch": [{
    "insCode": "12345678901234567",
    "lVal18AFC": "عیار",
    "lVal30": "صندوق طلای عیار مفید",
}]}


def _nav(*, age_seconds=60, redemption=700000, subscription=701000):
    stamp = NOW - timedelta(seconds=age_seconds)
    local = stamp.astimezone(TEHRAN)
    return {"etf": {
        "insCode": "12345678901234567",
        "deven": int(local.strftime("%Y%m%d")),
        "hEven": int(local.strftime("%H%M%S")),
        "pRedTran": redemption,
        "pSubTran": subscription,
        "iClose": 1,
    }}


def test_fresh_nav_is_exposed_as_raw_values_without_assuming_unit():
    result = normalize_ayar_nav(SEARCH, _nav(), NOW)
    assert result["status"] == "FRESH_UNITS_UNVERIFIED"
    assert result["redemption_value_raw"] == 700000
    assert result["subscription_value_raw"] == 701000
    assert result["source_unit"] == "UNVERIFIED"
    assert result["premium_discount_calculated"] is False
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False


def test_nav_stale_timestamp_is_not_reported_fresh():
    result = normalize_ayar_nav(SEARCH, _nav(age_seconds=901), NOW)
    assert result["status"] == "STALE"
    assert result["premium_discount_calculated"] is False


def test_nav_missing_timestamp_fails_closed():
    payload = _nav()
    del payload["etf"]["hEven"]
    result = normalize_ayar_nav(SEARCH, payload, NOW)
    assert result["status"] == "UNAVAILABLE"
    assert result["exchange_timestamp"] is None


def test_nav_instrument_mismatch_fails_closed():
    payload = _nav()
    payload["etf"]["insCode"] = "999"
    result = normalize_ayar_nav(SEARCH, payload, NOW)
    assert result["status"] == "UNAVAILABLE"
    assert result["redemption_value_raw"] is None
    assert result["reason"] == "NAV_INSTRUMENT_CODE_MISMATCH"


def test_invalid_nav_values_are_not_used():
    result = normalize_ayar_nav(SEARCH, _nav(redemption=float("nan")), NOW)
    assert result["status"] == "UNAVAILABLE"
    assert result["redemption_value_raw"] is None


def test_ambiguous_instrument_identity_fails_closed():
    result = normalize_ayar_nav(
        {"instrumentSearch": SEARCH["instrumentSearch"] * 2}, _nav(), NOW
    )
    assert result["status"] == "UNAVAILABLE"
    assert result["reason"] == "AYAR_INSTRUMENT_IDENTITY_MISSING_OR_AMBIGUOUS"


def test_nav_unit_consistency_compares_rial_and_toman_without_claiming_authority():
    from app.tsetmc_ayar_nav import validate_ayar_nav_unit

    result = validate_ayar_nav_unit(
        700000,
        declared_unit="RIAL_PER_UNIT",
        reference_value=70000,
        reference_unit="TOMAN_PER_UNIT",
        reference_source="independent-reference-fixture",
    )
    assert result["status"] == "CONSISTENT_WITH_REFERENCE"
    assert result["difference_pct"] == 0
    assert result["unit_verified"] is False
    assert result["notice"].startswith("Consistency only")


def test_nav_unit_consistency_rejects_mismatched_scale():
    from app.tsetmc_ayar_nav import validate_ayar_nav_unit

    result = validate_ayar_nav_unit(
        700000,
        declared_unit="TOMAN_PER_UNIT",
        reference_value=70000,
        reference_unit="TOMAN_PER_UNIT",
        reference_source="independent-reference-fixture",
    )
    assert result["status"] == "BLOCKED"
    assert result["reason"] == "NAV_UNIT_OR_VALUE_DOES_NOT_MATCH_INDEPENDENT_REFERENCE"


def test_nav_unit_consistency_requires_reference_provenance():
    from app.tsetmc_ayar_nav import validate_ayar_nav_unit

    result = validate_ayar_nav_unit(
        700000,
        declared_unit="RIAL_PER_UNIT",
        reference_value=70000,
        reference_unit="TOMAN_PER_UNIT",
        reference_source="",
    )
    assert result["status"] == "BLOCKED"
    assert result["reason"] == "INDEPENDENT_NAV_REFERENCE_SOURCE_MISSING"


def test_nav_unit_consistency_rejects_unsupported_or_nonfinite_values():
    from app.tsetmc_ayar_nav import validate_ayar_nav_unit

    for raw, unit in ((float("nan"), "RIAL_PER_UNIT"), (700000, "UNVERIFIED")):
        result = validate_ayar_nav_unit(
            raw,
            declared_unit=unit,
            reference_value=70000,
            reference_unit="TOMAN_PER_UNIT",
            reference_source="independent-reference-fixture",
        )
        assert result["status"] == "BLOCKED"


def test_nav_snapshot_records_retrieval_time_separately_from_exchange_time():
    result = normalize_ayar_nav(SEARCH, _nav(), NOW)
    assert result["retrieved_at"] == NOW.isoformat()
    assert result["source_endpoint"] == "/api/Fund/GetETFByInsCode/{insCode}"
    assert result["timestamp_semantics"] == "provider_exchange_timestamp_not_retrieval_time"


def test_nav_rejects_naive_retrieval_timestamp():
    result = normalize_ayar_nav(SEARCH, _nav(), datetime(2026, 12, 2, 8, 0))
    assert result["status"] == "UNAVAILABLE"
    assert result["reason"] == "RETRIEVAL_TIMESTAMP_MUST_BE_TIMEZONE_AWARE"



def test_premium_discount_requires_authoritative_nav_unit_evidence():
    from app.tsetmc_ayar_nav import calculate_ayar_premium_discount

    quote = {"status": "LIVE", "instrument_code": "34144395039913458",
             "unit": "TOMAN_PER_UNIT", "price": 70000,
             "timestamp": NOW.isoformat()}
    nav = {"status": "FRESH_UNITS_VERIFIED", "instrument_code": "34144395039913458",
           "source_unit": "RIAL_PER_UNIT", "redemption_value": 700000,
           "exchange_timestamp": NOW.isoformat()}
    result = calculate_ayar_premium_discount(quote, nav, unit_verification={})
    assert result["status"] == "BLOCKED"
    assert result["reason"] == "AUTHORITATIVE_NAV_UNIT_VERIFICATION_REQUIRED"


def test_premium_discount_converts_rial_nav_and_checks_aligned_timestamps():
    from app.tsetmc_ayar_nav import calculate_ayar_premium_discount

    quote = {"status": "LIVE", "instrument_code": "34144395039913458",
             "unit": "TOMAN_PER_UNIT", "price": 70700,
             "timestamp": NOW.isoformat()}
    nav = {"status": "FRESH_UNITS_VERIFIED", "instrument_code": "34144395039913458",
           "source_unit": "RIAL_PER_UNIT", "redemption_value": 700000,
           "exchange_timestamp": (NOW - timedelta(seconds=60)).isoformat()}
    proof = {"status": "AUTHORITATIVELY_VERIFIED", "verified_unit": "RIAL_PER_UNIT",
             "evidence_id": "approved-spec-fixture"}
    result = calculate_ayar_premium_discount(quote, nav, unit_verification=proof)
    assert result["status"] == "CALCULATED_DIAGNOSTIC_ONLY"
    assert result["premium_discount_pct"] == 1.0
    assert result["redemption_nav_toman_per_unit"] == 70000
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False


def test_premium_discount_blocks_unaligned_timestamps_and_unit_mismatch():
    from app.tsetmc_ayar_nav import calculate_ayar_premium_discount

    quote = {"status": "LIVE", "instrument_code": "34144395039913458",
             "unit": "TOMAN_PER_UNIT", "price": 70700,
             "timestamp": NOW.isoformat()}
    nav = {"status": "FRESH_UNITS_VERIFIED", "instrument_code": "34144395039913458",
           "source_unit": "RIAL_PER_UNIT", "redemption_value": 700000,
           "exchange_timestamp": (NOW - timedelta(minutes=5)).isoformat()}
    proof = {"status": "AUTHORITATIVELY_VERIFIED", "verified_unit": "RIAL_PER_UNIT",
             "evidence_id": "approved-spec-fixture"}
    result = calculate_ayar_premium_discount(quote, nav, unit_verification=proof)
    assert result["status"] == "BLOCKED"
    assert result["reason"] == "QUOTE_NAV_TIMESTAMPS_NOT_ALIGNED"

    nav["exchange_timestamp"] = NOW.isoformat()
    proof["verified_unit"] = "TOMAN_PER_UNIT"
    result = calculate_ayar_premium_discount(quote, nav, unit_verification=proof)
    assert result["status"] == "BLOCKED"
    assert result["reason"] == "NAV_UNIT_VERIFICATION_DOES_NOT_MATCH_PAYLOAD"



def test_premium_discount_rejects_matching_but_non_ayar_instrument_codes():
    from app.tsetmc_ayar_nav import calculate_ayar_premium_discount

    quote = {"status": "LIVE", "instrument_code": "11111111111111111",
             "unit": "TOMAN_PER_UNIT", "price": 70700,
             "timestamp": NOW.isoformat()}
    nav = {"status": "FRESH_UNITS_VERIFIED", "instrument_code": "11111111111111111",
           "source_unit": "RIAL_PER_UNIT", "redemption_value": 700000,
           "exchange_timestamp": NOW.isoformat()}
    proof = {"status": "AUTHORITATIVELY_VERIFIED", "verified_unit": "RIAL_PER_UNIT",
             "evidence_id": "approved-spec-fixture"}
    result = calculate_ayar_premium_discount(quote, nav, unit_verification=proof)
    assert result["status"] == "BLOCKED"
    assert result["reason"] == "QUOTE_NAV_INSTRUMENT_MISMATCH"
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False


def test_premium_discount_rejects_non_integer_timestamp_skew_limits():
    from app.tsetmc_ayar_nav import calculate_ayar_premium_discount

    quote = {"status": "LIVE", "instrument_code": "34144395039913458",
             "unit": "TOMAN_PER_UNIT", "price": 70700,
             "timestamp": NOW.isoformat()}
    nav = {"status": "FRESH_UNITS_VERIFIED", "instrument_code": "34144395039913458",
           "source_unit": "RIAL_PER_UNIT", "redemption_value": 700000,
           "exchange_timestamp": NOW.isoformat()}
    proof = {"status": "AUTHORITATIVELY_VERIFIED", "verified_unit": "RIAL_PER_UNIT",
             "evidence_id": "approved-spec-fixture"}

    for invalid_limit in (True, -1, 1.5, "180", None):
        result = calculate_ayar_premium_discount(
            quote, nav, unit_verification=proof,
            max_timestamp_skew_seconds=invalid_limit,
        )
        assert result["status"] == "BLOCKED"
        assert result["reason"] == "TIMESTAMP_SKEW_LIMIT_INVALID"
        assert result["signal_eligible"] is False
        assert result["execution_enabled"] is False
