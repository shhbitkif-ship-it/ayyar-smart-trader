"""Fail-closed validation for read-only AYAR quote observations.

A valid quote is display evidence only. A quote snapshot is not OHLC history
and can never make an instrument eligible for a BUY/SELL signal.
"""
from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, Field, ValidationError, model_validator

AYAR_SYMBOL = "AYAR"
AYAR_INSCODE = "34144395039913458"
MAX_DISPLAY_AGE_SECONDS = 1200
FUTURE_CLOCK_SKEW_SECONDS = 30


class AyarQuoteSnapshot(BaseModel):
    symbol: str = Field(min_length=1, max_length=32)
    instrument_code: str = Field(min_length=1, max_length=64)
    source: str = Field(min_length=1, max_length=64)
    status: Literal["LIVE", "PARTIAL", "HISTORICAL", "DISPLAY_ONLY", "STALE", "UNAVAILABLE"]
    price: float = Field(gt=0)
    unit: str = Field(min_length=1, max_length=32)
    source_timestamp: datetime | None
    retrieved_at: datetime

    @model_validator(mode="after")
    def validate_finite_price_and_aware_timestamps(self):
        if not math.isfinite(self.price):
            raise ValueError("price must be finite")
        for field in ("source_timestamp", "retrieved_at"):
            value = getattr(self, field)
            if value is not None and (value.tzinfo is None or value.utcoffset() is None):
                raise ValueError(f"{field} must be timezone-aware")
        return self


def audit_ayar_quote(
    payload: dict,
    *,
    now: datetime | None = None,
    max_age_seconds: int = MAX_DISPLAY_AGE_SECONDS,
) -> dict:
    """Validate an AYAR quote for display, never for signal or execution.

    This function intentionally does not infer a quote timestamp, instrument
    code, currency unit, or missing market status. It never emits BUY or SELL.
    """
    blocked = {
        "analysis_ready": False,
        "signal_eligible": False,
        "execution_enabled": False,
        "candidate": "WAIT",
    }
    if not isinstance(payload, dict):
        return {**blocked, "status": "INVALID", "blockers": ["QUOTE_PAYLOAD_NOT_OBJECT"]}
    try:
        quote = AyarQuoteSnapshot.model_validate(payload)
    except (ValidationError, TypeError, ValueError):
        return {**blocked, "status": "INVALID", "blockers": ["QUOTE_SCHEMA_INVALID"]}

    if quote.symbol.strip().upper() != AYAR_SYMBOL:
        return {**blocked, "status": "INVALID", "blockers": ["INSTRUMENT_SYMBOL_MISMATCH"]}
    if quote.instrument_code != AYAR_INSCODE:
        return {**blocked, "status": "INVALID", "blockers": ["INSTRUMENT_CODE_MISMATCH"]}
    if quote.source.strip().upper() != "TSETMC":
        return {**blocked, "status": "INVALID", "blockers": ["UNAPPROVED_QUOTE_SOURCE"]}
    if quote.unit != "IRR_PER_UNIT":
        return {**blocked, "status": "INVALID", "blockers": ["PRICE_UNIT_NOT_VERIFIED"]}
    if quote.status != "LIVE":
        return {**blocked, "status": "NOT_LIVE", "blockers": ["SOURCE_STATUS_NOT_LIVE"]}
    if quote.source_timestamp is None:
        return {**blocked, "status": "INVALID", "blockers": ["SOURCE_TIMESTAMP_MISSING"]}

    current = now or datetime.now(timezone.utc)
    if current.tzinfo is None or current.utcoffset() is None:
        return {**blocked, "status": "INVALID", "blockers": ["AUDIT_CLOCK_NOT_TIMEZONE_AWARE"]}
    if not isinstance(max_age_seconds, int) or not 1 <= max_age_seconds <= MAX_DISPLAY_AGE_SECONDS:
        return {**blocked, "status": "INVALID", "blockers": ["MAX_AGE_POLICY_INVALID"]}

    current = current.astimezone(timezone.utc)
    source_age = (current - quote.source_timestamp.astimezone(timezone.utc)).total_seconds()
    retrieval_age = (current - quote.retrieved_at.astimezone(timezone.utc)).total_seconds()
    if source_age < -FUTURE_CLOCK_SKEW_SECONDS or retrieval_age < -FUTURE_CLOCK_SKEW_SECONDS:
        return {**blocked, "status": "INVALID", "blockers": ["TIMESTAMP_IN_FUTURE"]}
    if source_age > max_age_seconds or retrieval_age > max_age_seconds:
        return {**blocked, "status": "STALE", "blockers": ["QUOTE_TOO_OLD"]}

    return {
        **blocked,
        "status": "VALID_FOR_DISPLAY",
        "blockers": ["QUOTE_ONLY_NO_VALIDATED_AYAR_OHLC"],
        "instrument": AYAR_SYMBOL,
        "instrument_code": AYAR_INSCODE,
        "source": "TSETMC",
        "price": quote.price,
        "unit": quote.unit,
        "source_timestamp": quote.source_timestamp.astimezone(timezone.utc).isoformat(),
        "retrieved_at": quote.retrieved_at.astimezone(timezone.utc).isoformat(),
        "source_age_seconds": round(source_age, 3),
        "retrieval_age_seconds": round(retrieval_age, 3),
        "note": "Validated quote observation only. No validated AYAR OHLC series; no trading signal is permitted.",
    }
