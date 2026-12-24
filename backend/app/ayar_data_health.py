"""Fail-closed health assessment for the read-only AYAR quote adapter."""
from __future__ import annotations

from datetime import datetime, timezone
import math

from .council.data_integrity import AYAR_INSCODE

FRESHNESS_LIMIT_SECONDS = 180


def assess_ayar_quote_health(
    quote: dict,
    retrieved_at: datetime | None = None,
    freshness_limit_seconds: int = FRESHNESS_LIMIT_SECONDS,
) -> dict:
    """Assess one adapter observation without upgrading it to a trading signal."""
    now = retrieved_at or datetime.now(timezone.utc)
    if now.tzinfo is None or now.utcoffset() is None:
        now = now.replace(tzinfo=timezone.utc)
    retrieved = now.astimezone(timezone.utc)
    quote = quote if isinstance(quote, dict) else {}

    timestamp_value = quote.get("timestamp")
    source_timestamp = None
    if isinstance(timestamp_value, str) and timestamp_value:
        try:
            parsed = datetime.fromisoformat(timestamp_value.replace("Z", "+00:00"))
            if parsed.tzinfo is not None and parsed.utcoffset() is not None:
                source_timestamp = parsed.astimezone(timezone.utc)
        except (TypeError, ValueError, OverflowError):
            pass

    age = (retrieved - source_timestamp).total_seconds() if source_timestamp else None
    identity_ok = (
        quote.get("symbol") == "AYAR"
        and str(quote.get("instrument_code") or "") == AYAR_INSCODE
        and quote.get("source") == "TSETMC"
    )
    status = quote.get("status")
    if not identity_ok:
        health_status, reason = "INVALID", "AYAR_SOURCE_IDENTITY_NOT_CONFIRMED"
    elif source_timestamp is None:
        health_status, reason = "INVALID", "SOURCE_TIMESTAMP_MISSING_OR_INVALID"
    elif age is None or age < -30:
        health_status, reason = "INVALID", "SOURCE_TIMESTAMP_IN_FUTURE"
    elif status == "UNAVAILABLE":
        health_status, reason = "UNAVAILABLE", quote.get("reason") or "SOURCE_UNAVAILABLE"
    elif status == "MARKET_NOT_TRADABLE":
        health_status, reason = "MARKET_NOT_TRADABLE", "EXCHANGE_MARKET_NOT_TRADABLE"
    elif status != "LIVE":
        health_status, reason = "STALE", quote.get("reason") or "SOURCE_QUOTE_NOT_LIVE"
    elif isinstance(freshness_limit_seconds, bool) or not isinstance(freshness_limit_seconds, int) or freshness_limit_seconds < 1:
        health_status, reason = "INVALID", "FRESHNESS_LIMIT_INVALID"
    elif age > freshness_limit_seconds:
        health_status, reason = "STALE", "SOURCE_TIMESTAMP_EXCEEDS_FRESHNESS_LIMIT"
    else:
        health_status, reason = "OK", None

    raw_price = quote.get("price")
    price_valid = (
        isinstance(raw_price, (int, float))
        and not isinstance(raw_price, bool)
        and math.isfinite(raw_price)
        and raw_price > 0
    )
    if health_status == "OK" and not price_valid:
        health_status, reason = "INVALID", "LIVE_QUOTE_PRICE_INVALID"

    return {
        "symbol": "AYAR",
        "source": "TSETMC",
        "source_status": health_status,
        "reason": reason,
        "retrieved_at": retrieved.isoformat(),
        "source_timestamp": source_timestamp.isoformat() if source_timestamp else None,
        "age_seconds": round(age, 1) if age is not None else None,
        "freshness_limit_seconds": freshness_limit_seconds,
        "instrument_identity_verified": identity_ok,
        "quote_status": status if isinstance(status, str) else "UNKNOWN",
        "price": raw_price if health_status == "OK" else None,
        "unit": quote.get("unit") if health_status == "OK" else None,
        "signal_eligible": False,
        "live_eligible": False,
        "execution_enabled": False,
        "research_only": True,
    }
