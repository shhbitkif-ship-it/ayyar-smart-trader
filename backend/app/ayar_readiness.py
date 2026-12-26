"""Live read-only AYAR readiness diagnostics; never signal or execution approval."""
from __future__ import annotations

import math
from datetime import datetime
from typing import Any


def _valid_positive(value: Any) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
        and value > 0
    )


def build_ayar_readiness_report(
    quote: dict | None,
    nav: dict | None,
    microstructure: dict | None,
    *,
    evaluated_at: datetime,
) -> dict:
    """Summarize existing raw TSETMC adapters and list every remaining gate.

    A provider's own LIVE label is treated as an observation, not as proof of
    source authority, complete history, official identity, or signal eligibility.
    """
    quote = quote if isinstance(quote, dict) else {}
    nav = nav if isinstance(nav, dict) else {}
    microstructure = microstructure if isinstance(microstructure, dict) else {}
    blockers: list[str] = []

    quote_observed = (
        quote.get("source") == "TSETMC"
        and quote.get("status") == "LIVE"
        and _valid_positive(quote.get("price"))
        and isinstance(quote.get("timestamp"), str)
        and bool(quote.get("instrument_code"))
    )
    if not quote_observed:
        blockers.append("FRESH_TSETMC_AYAR_QUOTE_UNAVAILABLE")

    nav_observed = (
        nav.get("status") == "FRESH_UNITS_VERIFIED"
        and nav.get("source_unit") in {"RIAL_PER_UNIT", "TOMAN_PER_UNIT"}
        and _valid_positive(nav.get("redemption_value"))
        and _valid_positive(nav.get("subscription_value"))
        and isinstance(nav.get("exchange_timestamp"), str)
    )
    if not nav_observed:
        blockers.append("NAV_UNIT_AND_SEMANTICS_NOT_INDEPENDENTLY_VERIFIED")

    book = microstructure.get("order_book")
    tape = microstructure.get("trade_tape")
    book_observed = isinstance(book, dict) and book.get("status") == "LIVE"
    tape_observed = isinstance(tape, dict) and tape.get("status") == "LIVE"
    if not (book_observed and tape_observed):
        blockers.append("FRESH_ORDER_BOOK_AND_TRADE_TAPE_NOT_BOTH_AVAILABLE")

    # The current microstructure endpoint returns only a short tape sample.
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
        "evaluated_at": evaluated_at.isoformat(),
        "observations": {
            "quote_status": quote.get("status", "UNAVAILABLE"),
            "quote_observed": quote_observed,
            "nav_status": nav.get("status", "UNAVAILABLE"),
            "nav_observed_with_verified_units": nav_observed,
            "microstructure_status": microstructure.get("status", "UNAVAILABLE"),
            "order_book_observed": book_observed,
            "trade_tape_observed": tape_observed,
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
