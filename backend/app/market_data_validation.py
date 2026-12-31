"""Fail-closed validation for provenance-bearing AYAR market-data snapshots.

This validates payload shape and freshness only. It does not certify a provider,
prove that a source is authoritative, reconcile NAV/trades, or connect to a feed.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import math
from typing import Any, Sequence

from .instrument_identity import InstrumentIdentity, validate_ayar_identity

SUPPORTED_SYMBOL = "AYAR"
SUPPORTED_TIMEFRAME = "5m"
MAX_RECEIVE_AGE = timedelta(minutes=2)
MAX_CANDLE_AGE = timedelta(minutes=10)
FUTURE_TOLERANCE = timedelta(seconds=30)


@dataclass(frozen=True)
class MarketDataSnapshot:
    source: str
    source_instrument_id: str
    symbol: str
    timeframe: str
    retrieved_at: datetime
    data_as_of: datetime
    identity: InstrumentIdentity
    candles: Sequence[Any]


def _aware(value: Any) -> bool:
    return isinstance(value, datetime) and value.tzinfo is not None and value.utcoffset() is not None


def _blocked(reason: str, count: int = 0) -> dict[str, Any]:
    return {
        "status": "BLOCKED",
        "decision": "WAIT",
        "reason": reason,
        "candles_validated": count,
        "signal_eligible": False,
        "execution_enabled": False,
    }


def validate_ayar_snapshot(
    snapshot: MarketDataSnapshot | None,
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Validate metadata, identity, freshness and OHLCV shape; never approves a signal."""
    now = now or datetime.now(timezone.utc)
    if not _aware(now):
        return _blocked("VALIDATION_TIME_MUST_BE_TIMEZONE_AWARE")
    if not isinstance(snapshot, MarketDataSnapshot):
        return _blocked("MARKET_DATA_SNAPSHOT_MISSING_OR_INVALID")

    if not isinstance(snapshot.source, str) or not snapshot.source.strip():
        return _blocked("SOURCE_PROVENANCE_MISSING")
    if not isinstance(snapshot.source_instrument_id, str) or not snapshot.source_instrument_id.strip():
        return _blocked("SOURCE_INSTRUMENT_ID_MISSING")
    if snapshot.symbol != SUPPORTED_SYMBOL:
        return _blocked("ONLY_AYAR_INSTRUMENT_IS_SUPPORTED")
    if snapshot.timeframe != SUPPORTED_TIMEFRAME:
        return _blocked("ONLY_5M_RESEARCH_INTERVAL_IS_SUPPORTED")

    identity_error = validate_ayar_identity(snapshot.identity)
    if identity_error:
        return _blocked(identity_error)

    if not _aware(snapshot.retrieved_at) or not _aware(snapshot.data_as_of):
        return _blocked("SOURCE_TIMESTAMPS_MUST_BE_TIMEZONE_AWARE")

    current = now.astimezone(timezone.utc)
    received = snapshot.retrieved_at.astimezone(timezone.utc)
    as_of = snapshot.data_as_of.astimezone(timezone.utc)
    if received > current + FUTURE_TOLERANCE:
        return _blocked("SOURCE_RETRIEVAL_TIME_IS_IN_FUTURE")
    if current - received > MAX_RECEIVE_AGE:
        return _blocked("SOURCE_PAYLOAD_IS_STALE")
    if as_of > current + FUTURE_TOLERANCE:
        return _blocked("SOURCE_DATA_AS_OF_IS_IN_FUTURE")

    try:
        rows = list(snapshot.candles)
    except (TypeError, ValueError):
        return _blocked("CANDLE_COLLECTION_INVALID")
    if not rows:
        return _blocked("CANDLE_HISTORY_EMPTY")

    timestamps: list[datetime] = []
    for row in rows:
        try:
            timestamp = row.timestamp
            if not _aware(timestamp):
                return _blocked("CANDLE_TIMESTAMP_MUST_BE_TIMEZONE_AWARE", len(rows))
            values = (row.open, row.high, row.low, row.close, row.volume)
            if any(value is None or isinstance(value, bool) or not math.isfinite(float(value)) for value in values):
                return _blocked("OHLC_AND_VOLUME_MUST_BE_FINITE_AND_PRESENT", len(rows))
            open_price, high, low, close, volume = map(float, values)
        except (AttributeError, TypeError, ValueError, OverflowError):
            return _blocked("MALFORMED_CANDLE_RECORD", len(rows))

        if min(open_price, high, low, close) <= 0 or volume < 0:
            return _blocked("INVALID_OHLC_OR_VOLUME", len(rows))
        if high < max(open_price, low, close) or low > min(open_price, high, close):
            return _blocked("INVALID_OHLC_OR_VOLUME", len(rows))
        timestamps.append(timestamp.astimezone(timezone.utc))

    if any(left >= right for left, right in zip(timestamps, timestamps[1:])):
        return _blocked("CANDLE_TIMESTAMPS_MUST_BE_STRICTLY_INCREASING", len(rows))
    if as_of != timestamps[-1]:
        return _blocked("SOURCE_AS_OF_DOES_NOT_MATCH_LATEST_CANDLE", len(rows))

    latest_close_time = timestamps[-1] + timedelta(minutes=5)
    if latest_close_time > current + FUTURE_TOLERANCE:
        return _blocked("LATEST_CANDLE_IS_NOT_COMPLETED", len(rows))
    if current - latest_close_time > MAX_CANDLE_AGE:
        return _blocked("LATEST_AYAR_CANDLE_IS_STALE", len(rows))

    return {
        "status": "VALIDATED_SHAPE_ONLY",
        "decision": "WAIT",
        "reason": "Payload shape and timestamps passed; source authority, session completeness, NAV/trade reconciliation, liquidity and execution gates remain unapproved.",
        "symbol": SUPPORTED_SYMBOL,
        "timeframe": SUPPORTED_TIMEFRAME,
        "source": snapshot.source.strip(),
        "source_instrument_id": snapshot.source_instrument_id.strip(),
        "retrieved_at": received.isoformat(),
        "data_as_of": as_of.isoformat(),
        "candles_validated": len(rows),
        "signal_eligible": False,
        "execution_enabled": False,
    }
