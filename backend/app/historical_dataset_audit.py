from __future__ import annotations

from datetime import timedelta
from typing import Literal, Sequence

from pydantic import BaseModel, Field

from .historical_quality import inspect_candle_series
from .schemas import Candle


class HistoricalDatasetAuditRequest(BaseModel):
    instrument: str = Field(min_length=1, max_length=32)
    signal_timeframe: Literal["15m", "1h"]
    confirmation_timeframe: Literal["1h", "1d"]
    signal_candles: list[Candle] = Field(min_length=2, max_length=5000)
    confirmation_candles: list[Candle] = Field(min_length=2, max_length=5000)
    declared_source: str | None = Field(default=None, max_length=128)


def _utc_ordered(candles: Sequence[Candle], label: str) -> None:
    for candle in candles:
        if candle.timestamp.tzinfo is None or candle.timestamp.utcoffset() is None:
            raise ValueError(f"{label} timestamps must be timezone-aware.")
    if any(candles[i].timestamp >= candles[i + 1].timestamp for i in range(len(candles) - 1)):
        raise ValueError(f"{label} timestamps must be unique and strictly increasing.")


def audit_historical_dataset_pair(
    signal_candles: Sequence[Candle],
    confirmation_candles: Sequence[Candle],
    *,
    signal_timeframe: str,
    confirmation_timeframe: str,
    instrument: str,
    declared_source: str | None = None,
) -> dict:
    """Descriptive pair audit; never asserts provider identity or trading eligibility."""
    expected = {"15m": "1h", "1h": "1d"}
    if signal_timeframe not in expected or expected[signal_timeframe] != confirmation_timeframe:
        raise ValueError("Unsupported signal/confirmation timeframe pair.")
    signal_minutes = {"15m": 15, "1h": 60}[signal_timeframe]
    confirmation_minutes = {"1h": 60, "1d": 1440}[confirmation_timeframe]
    signal = list(signal_candles)
    confirmation = list(confirmation_candles)
    _utc_ordered(signal, "Signal")
    _utc_ordered(confirmation, "Confirmation")

    signal_quality = inspect_candle_series(signal, signal_timeframe)
    confirmation_quality = inspect_candle_series(confirmation, confirmation_timeframe)
    signal_interval = timedelta(minutes=signal_minutes)
    confirmation_interval = timedelta(minutes=confirmation_minutes)

    overlaps = sum(
        signal[i + 1].timestamp < signal[i].timestamp + signal_interval
        for i in range(len(signal) - 1)
    )
    confirmation_overlaps = sum(
        confirmation[i + 1].timestamp < confirmation[i].timestamp + confirmation_interval
        for i in range(len(confirmation) - 1)
    )

    confirmation_index = 0
    missing_confirmation = 0
    stale_confirmation = 0
    max_confirmation_age_seconds = 0.0
    last_signal_close = signal[-1].timestamp + signal_interval
    for candle in signal:
        signal_close = candle.timestamp + signal_interval
        while (
            confirmation_index < len(confirmation)
            and confirmation[confirmation_index].timestamp + confirmation_interval <= signal_close
        ):
            confirmation_index += 1
        if confirmation_index == 0:
            missing_confirmation += 1
            continue
        latest_confirmation_close = (
            confirmation[confirmation_index - 1].timestamp + confirmation_interval
        )
        confirmation_age = (signal_close - latest_confirmation_close).total_seconds()
        max_confirmation_age_seconds = max(max_confirmation_age_seconds, confirmation_age)
        if confirmation_age > confirmation_interval.total_seconds():
            stale_confirmation += 1
            missing_confirmation += 1

    source_status = "DECLARED_NOT_VERIFIED" if declared_source else "NOT_PROVIDED"
    series_clean = signal_quality["status"] == "CLEAN" and confirmation_quality["status"] == "CLEAN"
    pair_clean = overlaps == 0 and confirmation_overlaps == 0 and missing_confirmation == 0
    return {
        "audit_version": "1.0.0",
        "instrument": instrument.upper(),
        "signal_timeframe": signal_timeframe,
        "confirmation_timeframe": confirmation_timeframe,
        "signal_candle_count": len(signal),
        "confirmation_candle_count": len(confirmation),
        "signal_coverage_utc": {
            "first_open": signal[0].timestamp.isoformat(),
            "last_close": last_signal_close.isoformat(),
        },
        "confirmation_coverage_utc": {
            "first_open": confirmation[0].timestamp.isoformat(),
            "last_close": (confirmation[-1].timestamp + confirmation_interval).isoformat(),
        },
        "signal_series_quality": signal_quality,
        "confirmation_series_quality": confirmation_quality,
        "signal_overlap_count": overlaps,
        "confirmation_overlap_count": confirmation_overlaps,
        "signal_candles_without_completed_confirmation_or_fresh_confirmation": missing_confirmation,
        "signal_candles_with_stale_confirmation": stale_confirmation,
        "max_confirmation_age_seconds": max_confirmation_age_seconds,
        "declared_source": declared_source,
        "source_verification": source_status,
        "provider_lineage_verified": False,
        "timezone_semantics_verified": False,
        "interpolation_applied": False,
        "audit_status": "STRUCTURE_CLEAN" if series_clean and pair_clean else "ISSUES_FOUND",
        "trading_eligibility": "NOT_GRANTED_BY_THIS_AUDIT",
        "execution_enabled": False,
        "limitations": [
            "A declared source name is user-supplied metadata and is not authenticated.",
            "Provider lineage, upstream independence, timezone semantics and actual market provenance are not verified.",
            "A structurally clean series does not establish that prices are genuine, complete or suitable for live trading.",
            "Session/holiday correctness and broker-specific instrument specifications require separate verification.",
        ],
    }
