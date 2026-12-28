"""Live read-only AYAR readiness diagnostics; never signal or execution approval."""
from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone
from typing import Any

MAX_QUOTE_AGE = timedelta(minutes=2)
MAX_NAV_AGE = timedelta(minutes=15)
MAX_MICROSTRUCTURE_AGE = timedelta(seconds=180)
AYAR_INSTRUMENT_CODE = "34144395039913458"
FUTURE_TOLERANCE = timedelta(seconds=30)


def _valid_positive(value: Any) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
        and value > 0
    )


def _parse_aware_timestamp(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return None
    return parsed.astimezone(timezone.utc)


def _fresh(timestamp: datetime | None, now: datetime, max_age: timedelta) -> bool:
    if timestamp is None:
        return False
    age = now - timestamp
    return -FUTURE_TOLERANCE <= age <= max_age


def build_ayar_readiness_report(
    quote: dict | None,
    nav: dict | None,
    microstructure: dict | None,
    *,
    evaluated_at: datetime,
) -> dict:
    """Summarize raw TSETMC adapters with strict freshness gates.

    A provider's LIVE label is only an observation. Quote/NAV timestamps must
    independently parse, be timezone-aware, and fall within explicit age limits.
    """
    quote = quote if isinstance(quote, dict) else {}
    nav = nav if isinstance(nav, dict) else {}
    microstructure = microstructure if isinstance(microstructure, dict) else {}
    blockers: list[str] = []

    if not isinstance(evaluated_at, datetime) or evaluated_at.tzinfo is None or evaluated_at.utcoffset() is None:
        now = None
        blockers.append("EVALUATION_TIME_MUST_BE_TIMEZONE_AWARE")
    else:
        now = evaluated_at.astimezone(timezone.utc)

    quote_timestamp = _parse_aware_timestamp(quote.get("timestamp"))
    quote_fresh = now is not None and _fresh(quote_timestamp, now, MAX_QUOTE_AGE)
    quote_observed = (
        quote.get("source") == "TSETMC"
        and quote.get("status") == "LIVE"
        and _valid_positive(quote.get("price"))
        and quote_fresh
        and quote.get("instrument_code") == "34144395039913458"
    )
    if not quote_observed:
        blockers.append("FRESH_VERIFIED_TSETMC_AYAR_QUOTE_UNAVAILABLE")

    nav_timestamp = _parse_aware_timestamp(nav.get("exchange_timestamp"))
    nav_fresh = now is not None and _fresh(nav_timestamp, now, MAX_NAV_AGE)
    nav_identity_ok = (
        nav.get("instrument_code") == AYAR_INSTRUMENT_CODE
        and isinstance(nav.get("source"), str)
        and bool(nav.get("source").strip())
    )
    nav_observed = (
        nav_identity_ok
        and nav.get("status") == "FRESH_UNITS_VERIFIED"
        and nav.get("source_unit") in {"RIAL_PER_UNIT", "TOMAN_PER_UNIT"}
        and _valid_positive(nav.get("redemption_value"))
        and _valid_positive(nav.get("subscription_value"))
        and nav_fresh
    )
    if not nav_observed:
        blockers.append("NAV_UNIT_SEMANTICS_OR_FRESHNESS_NOT_INDEPENDENTLY_VERIFIED")

    book = microstructure.get("order_book")
    tape = microstructure.get("trade_tape")
    microstructure_identity_ok = microstructure.get("instrument_code") == AYAR_INSTRUMENT_CODE
    book_timestamp = _parse_aware_timestamp(book.get("exchange_timestamp")) if isinstance(book, dict) else None
    tape_timestamp = _parse_aware_timestamp(tape.get("exchange_timestamp")) if isinstance(tape, dict) else None
    book_fresh = now is not None and _fresh(book_timestamp, now, MAX_MICROSTRUCTURE_AGE)
    tape_fresh = now is not None and _fresh(tape_timestamp, now, MAX_MICROSTRUCTURE_AGE)
    book_observed = (
        microstructure_identity_ok
        and isinstance(book, dict)
        and book.get("status") == "LIVE"
        and book.get("source") == "TSETMC BestLimits"
        and book_fresh
    )
    tape_observed = (
        microstructure_identity_ok
        and isinstance(tape, dict)
        and tape.get("status") == "LIVE"
        and tape.get("source") == "TSETMC Trade"
        and tape_fresh
    )
    if not (book_observed and tape_observed):
        blockers.append("FRESH_ORDER_BOOK_AND_TRADE_TAPE_NOT_BOTH_AVAILABLE")

    blockers.extend([
        "INSTRUMENT_ISIN_NOT_VERIFIED_FROM_AUTHORITATIVE_REFERENCE_PAYLOAD",
        "OFFICIAL_5M_EXECUTED_TRADE_CANDLE_HISTORY_NOT_CONNECTED",
        "OFFICIAL_EXCHANGE_SESSION_AND_HOLIDAY_CALENDAR_NOT_CONNECTED",
        "FULL_SESSION_TRADE_COMPLETENESS_AND_DAILY_RECONCILIATION_NOT_PROVEN",
        "FEE_SPREAD_AND_SLIPPAGE_POLICY_NOT_APPROVED",
        "INDEPENDENT_SOURCE_AUTHORITY_AND_LATENCY_NOT_APPROVED",
        "STRATEGY_WALK_FORWARD_VALIDATION_NOT_APPROVED",
    ])

    return {
        "status": "READINESS_BLOCKED",
        "evaluated_at": evaluated_at.isoformat() if isinstance(evaluated_at, datetime) else None,
        "observations": {
            "quote_status": quote.get("status", "UNAVAILABLE"),
            "quote_observed": quote_observed,
            "quote_timestamp_fresh": quote_fresh,
            "nav_status": nav.get("status", "UNAVAILABLE"),
            "nav_instrument_identity_and_source_present": nav_identity_ok,
            "nav_observed_with_verified_units": nav_observed,
            "nav_timestamp_fresh": nav_fresh,
            "microstructure_status": microstructure.get("status", "UNAVAILABLE"),
            "microstructure_instrument_identity_verified": microstructure_identity_ok,
            "order_book_observed": book_observed,
            "order_book_timestamp_fresh": book_fresh,
            "trade_tape_observed": tape_observed,
            "trade_tape_timestamp_fresh": tape_fresh,
        },
        "blockers": blockers,
        "decision": "WAIT",
        "signal_eligible": False,
        "execution_enabled": False,
        "entry": None,
        "stop_loss": None,
        "take_profit": None,
        "notice": (
            "TSETMC adapter responses are read-only observations. Even when an "
            "individual endpoint labels data LIVE, this report does not certify "
            "source authority, complete candles, NAV units, or trade readiness."
        ),
    }
