"""Read-only AYAR ETF NAV/redemption-subscription diagnostics.

TSETMC's ETF endpoint is unofficial. Values are exposed in their raw source
form until the source unit and relationship to the tradable quote are verified.
No premium/discount or signal is calculated here.
"""
from __future__ import annotations

from datetime import datetime, timezone
import math

import httpx

from .tsetmc_ayar import (
    API_BASE, SYMBOL, USER_AGENT, _date_time_stamp, _find_ayar_instrument,
    _positive_number,
)

MAX_NAV_AGE_SECONDS = 900
MAX_FUTURE_SKEW_SECONDS = 30
AYAR_INSTRUMENT_CODE = "34144395039913458"


def normalize_ayar_nav(search_payload: dict, nav_payload: dict,
                       now: datetime | None = None) -> dict:
    retrieved_at = now or datetime.now(timezone.utc)
    if retrieved_at.tzinfo is None or retrieved_at.utcoffset() is None:
        return {"symbol": "AYAR", "status": "UNAVAILABLE", "reason": "RETRIEVAL_TIMESTAMP_MUST_BE_TIMEZONE_AWARE", "signal_eligible": False, "execution_enabled": False}
    retrieved_at = retrieved_at.astimezone(timezone.utc)
    instrument = _find_ayar_instrument(search_payload)
    base = {
        "retrieved_at": retrieved_at.isoformat(),
        "source_endpoint": "/api/Fund/GetETFByInsCode/{insCode}",
        "timestamp_semantics": "provider_exchange_timestamp_not_retrieval_time",
        "symbol": "AYAR",
        "name": "صندوق طلای عیار",
        "source": "TSETMC Fund/GetETFByInsCode",
        "status": "UNAVAILABLE",
        "redemption_value_raw": None,
        "subscription_value_raw": None,
        "source_unit": "UNVERIFIED",
        "exchange_timestamp": None,
        "signal_eligible": False,
        "execution_enabled": False,
    }
    if instrument is None:
        return {**base, "reason": "AYAR_INSTRUMENT_IDENTITY_MISSING_OR_AMBIGUOUS"}

    body = nav_payload.get("etf") if isinstance(nav_payload, dict) else None
    if not isinstance(body, dict):
        return {**base, "reason": "ETF_NAV_SCHEMA_MISSING"}
    if str(body.get("insCode", "")) != str(instrument.get("insCode")):
        return {**base, "reason": "NAV_INSTRUMENT_CODE_MISMATCH"}

    redemption = _positive_number(body.get("pRedTran"))
    subscription = _positive_number(body.get("pSubTran"))
    stamp = _date_time_stamp(body.get("deven"), body.get("hEven"))
    age = (retrieved_at - stamp).total_seconds() if stamp else None

    values_valid = redemption is not None and subscription is not None
    timestamp_fresh = (
        stamp is not None and age is not None
        and -MAX_FUTURE_SKEW_SECONDS <= age <= MAX_NAV_AGE_SECONDS
    )
    status = (
        "FRESH_UNITS_UNVERIFIED" if values_valid and timestamp_fresh
        else "STALE" if values_valid and stamp is not None
        else "UNAVAILABLE"
    )
    close_flag = body.get("iClose")
    close_flag_valid = (
        close_flag if isinstance(close_flag, (bool, int)) and not isinstance(close_flag, float)
        else None
    )
    return {
        **base,
        "name": instrument.get("lVal30"),
        "instrument_code": str(instrument.get("insCode")),
        "status": status,
        "redemption_value_raw": redemption,
        "subscription_value_raw": subscription,
        "source_unit": "UNVERIFIED",
        "source_timestamp_date": body.get("deven") if isinstance(body.get("deven"), int) else None,
        "source_timestamp_time": body.get("hEven") if isinstance(body.get("hEven"), int) else None,
        "exchange_timestamp": stamp.isoformat() if stamp else None,
        "age_seconds": round(age, 1) if age is not None else None,
        "iClose_raw": close_flag_valid,
        "semantics": {
            "pRedTran": "TSETMC field documented by community schemas as redemption value; unit not independently verified",
            "pSubTran": "TSETMC field documented by community schemas as subscription value; unit not independently verified",
            "iClose": "raw provider field; meaning not interpreted",
        },
        "premium_discount_calculated": False,
        "reason": None if status == "FRESH_UNITS_UNVERIFIED" else (
            "NAV_VALUES_INVALID_OR_EXCHANGE_TIMESTAMP_MISSING_STALE"
        ),
        "notice": (
            "مقادیر NAV فقط به‌صورت خام دریافت شده‌اند. واحد، زمان‌بندی انتشار و "
            "رابطه آن‌ها با قیمت معامله هنوز مستقل اعتبارسنجی نشده؛ بنابراین "
            "درصد حباب/صرف یا سیگنال از آن محاسبه نمی‌شود."
        ),
        "signal_eligible": False,
        "execution_enabled": False,
    }


async def fetch_ayar_nav_snapshot() -> dict:
    headers = {"Accept": "application/json", "User-Agent": USER_AGENT}
    timeout = httpx.Timeout(8.0, connect=4.0)
    try:
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=False) as client:
            search_response = await client.get(
                f"{API_BASE}/Instrument/GetInstrumentSearch/{SYMBOL}", headers=headers
            )
            search_response.raise_for_status()
            search_payload = search_response.json()
            instrument = _find_ayar_instrument(search_payload)
            if instrument is None:
                return normalize_ayar_nav(search_payload, {})
            nav_response = await client.get(
                f"{API_BASE}/Fund/GetETFByInsCode/{instrument['insCode']}",
                headers=headers,
            )
            nav_response.raise_for_status()
            retrieved_at = datetime.now(timezone.utc)
            return normalize_ayar_nav(search_payload, nav_response.json(), retrieved_at)
    except (httpx.HTTPError, ValueError, TypeError):
        return {
            "symbol": "AYAR",
            "name": "صندوق طلای عیار",
            "source": "TSETMC Fund/GetETFByInsCode",
            "retrieved_at": datetime.now(timezone.utc).isoformat(),
            "source_endpoint": "/api/Fund/GetETFByInsCode/{insCode}",
            "status": "UNAVAILABLE",
            "redemption_value_raw": None,
            "subscription_value_raw": None,
            "source_unit": "UNVERIFIED",
            "exchange_timestamp": None,
            "reason": "TSETMC_NAV_PROVIDER_UNREACHABLE_OR_INVALID_RESPONSE",
            "premium_discount_calculated": False,
            "signal_eligible": False,
            "execution_enabled": False,
        }


def validate_ayar_nav_unit(
    raw_value: float,
    *,
    declared_unit: str,
    reference_value: float,
    reference_unit: str,
    reference_source: str,
    tolerance_pct: float = 0.1,
) -> dict:
    """Compare a raw TSETMC NAV field with an independently sourced reference.

    This is a consistency check, not proof that either provider is authoritative.
    The reference source and unit must be independently documented by the caller.
    """
    allowed = {"RIAL_PER_UNIT", "TOMAN_PER_UNIT"}
    if declared_unit not in allowed or reference_unit not in allowed:
        return {"status": "BLOCKED", "reason": "NAV_UNIT_UNSUPPORTED"}
    if not isinstance(reference_source, str) or not reference_source.strip():
        return {"status": "BLOCKED", "reason": "INDEPENDENT_NAV_REFERENCE_SOURCE_MISSING"}
    values = (raw_value, reference_value, tolerance_pct)
    if any(
        isinstance(value, bool) or not isinstance(value, (int, float))
        or not math.isfinite(value) or value <= 0
        for value in values
    ):
        return {"status": "BLOCKED", "reason": "NAV_REFERENCE_VALUES_INVALID"}
    raw_toman = raw_value / 10 if declared_unit == "RIAL_PER_UNIT" else raw_value
    reference_toman = reference_value / 10 if reference_unit == "RIAL_PER_UNIT" else reference_value
    difference_pct = abs(raw_toman - reference_toman) / reference_toman * 100
    if difference_pct > tolerance_pct:
        return {
            "status": "BLOCKED",
            "reason": "NAV_UNIT_OR_VALUE_DOES_NOT_MATCH_INDEPENDENT_REFERENCE",
            "difference_pct": round(difference_pct, 6),
        }
    return {
        "status": "CONSISTENT_WITH_REFERENCE",
        "declared_unit": declared_unit,
        "reference_unit": reference_unit,
        "reference_source": reference_source.strip(),
        "difference_pct": round(difference_pct, 6),
        "unit_verified": False,
        "notice": "Consistency only; authoritative unit documentation and independent source approval remain required.",
    }


def calculate_ayar_premium_discount(
    quote: dict,
    nav: dict,
    *,
    unit_verification: dict,
    max_timestamp_skew_seconds: int = 180,
) -> dict:
    """Calculate quote-vs-redemption NAV only after explicit unit verification.

    Timestamps must be timezone-aware and closely aligned. This helper is not
    called by the live adapter; current TSETMC NAV units remain unverified.
    """
    def parse_timestamp(value):
        if not isinstance(value, str) or not value.strip():
            return None
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except (TypeError, ValueError):
            return None
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            return None
        return parsed.astimezone(timezone.utc)


    blocked = {"status": "BLOCKED", "premium_discount_pct": None,
               "signal_eligible": False, "execution_enabled": False}
    if not isinstance(quote, dict) or not isinstance(nav, dict):
        return {**blocked, "reason": "QUOTE_OR_NAV_MISSING"}
    if quote.get("status") != "LIVE" or nav.get("status") != "FRESH_UNITS_VERIFIED":
        return {**blocked, "reason": "QUOTE_OR_NAV_NOT_FRESH_AND_VERIFIED"}
    code = quote.get("instrument_code")
    if (
        code != AYAR_INSTRUMENT_CODE
        or nav.get("instrument_code") != AYAR_INSTRUMENT_CODE
    ):
        return {**blocked, "reason": "QUOTE_NAV_INSTRUMENT_MISMATCH"}
    if not isinstance(unit_verification, dict) or unit_verification.get("status") != "AUTHORITATIVELY_VERIFIED":
        return {**blocked, "reason": "AUTHORITATIVE_NAV_UNIT_VERIFICATION_REQUIRED"}
    if not isinstance(unit_verification.get("evidence_id"), str) or not unit_verification["evidence_id"].strip():
        return {**blocked, "reason": "NAV_UNIT_VERIFICATION_EVIDENCE_MISSING"}
    quote_unit = quote.get("unit")
    nav_unit = nav.get("source_unit")
    if quote_unit != "TOMAN_PER_UNIT" or nav_unit not in {"RIAL_PER_UNIT", "TOMAN_PER_UNIT"}:
        return {**blocked, "reason": "QUOTE_OR_NAV_UNIT_UNSUPPORTED"}
    if unit_verification.get("verified_unit") != nav_unit:
        return {**blocked, "reason": "NAV_UNIT_VERIFICATION_DOES_NOT_MATCH_PAYLOAD"}
    try:
        skew_limit = int(max_timestamp_skew_seconds)
    except (TypeError, ValueError, OverflowError):
        return {**blocked, "reason": "TIMESTAMP_SKEW_LIMIT_INVALID"}
    if isinstance(max_timestamp_skew_seconds, bool) or skew_limit < 0:
        return {**blocked, "reason": "TIMESTAMP_SKEW_LIMIT_INVALID"}

    quote_stamp = parse_timestamp(quote.get("timestamp"))
    nav_stamp = parse_timestamp(nav.get("exchange_timestamp"))
    if quote_stamp is None or nav_stamp is None:
        return {**blocked, "reason": "QUOTE_OR_NAV_TIMESTAMP_INVALID"}
    skew = abs((quote_stamp - nav_stamp).total_seconds())
    if skew > skew_limit:
        return {**blocked, "reason": "QUOTE_NAV_TIMESTAMPS_NOT_ALIGNED",
                "timestamp_skew_seconds": round(skew, 3)}

    price = quote.get("price")
    redemption = nav.get("redemption_value")
    if any(isinstance(v, bool) or not isinstance(v, (int, float))
           or not math.isfinite(v) or v <= 0 for v in (price, redemption)):
        return {**blocked, "reason": "QUOTE_OR_NAV_VALUE_INVALID"}
    nav_toman = redemption / 10 if nav_unit == "RIAL_PER_UNIT" else redemption
    premium_pct = (price - nav_toman) / nav_toman * 100
    return {
        "status": "CALCULATED_DIAGNOSTIC_ONLY",
        "premium_discount_pct": round(premium_pct, 6),
        "quote_price_toman_per_unit": float(price),
        "redemption_nav_toman_per_unit": float(nav_toman),
        "timestamp_skew_seconds": round(skew, 3),
        "unit_verification_evidence_id": unit_verification["evidence_id"].strip(),
        "signal_eligible": False,
        "execution_enabled": False,
        "notice": "Diagnostic only; this calculation does not approve a trading signal or execution.",
    }
