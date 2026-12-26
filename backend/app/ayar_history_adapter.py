"""Explicit, fail-closed adapter from executed-trade history to typed AYAR snapshots.

This adapter never fetches data or treats a diagnostic history result as trusted.
It requires every external gate to be explicitly supplied and validates the
official session grid before constructing a MarketDataSnapshot.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import math
from typing import Any

from .instrument_identity import InstrumentIdentity, validate_ayar_identity
from .market_data_validation import MarketDataSnapshot, validate_ayar_snapshot
from .session_calendar import SessionCalendar, validate_session_calendar


@dataclass(frozen=True)
class AyarCandle:
    timestamp: datetime
    open: float
    high: float
    low: float
    close: float
    volume: float


def _blocked(reason: str, *, candle_count: int = 0) -> dict[str, Any]:
    return {
        "status": "BLOCKED",
        "reason": reason,
        "candles_converted": 0,
        "decision": "WAIT",
        "signal_eligible": False,
        "execution_enabled": False,
        "snapshot": None,
    }


def build_ayar_snapshot_from_history(
    history: dict | None,
    *,
    identity: InstrumentIdentity | None,
    source_instrument_id: str | None,
    retrieved_at: datetime,
    calendar: SessionCalendar | None,
    now: datetime,
    authoritative_identity_verified: bool = False,
    full_session_completeness_verified: bool = False,
) -> dict[str, Any]:
    """Convert already-built 5m trade candles only after all external gates pass.

    The booleans are explicit caller attestations, not facts inferred here.
    Current build_ayar_trade_candle_history output deliberately contains
    unresolved external blockers, so it will be rejected until those gates
    are independently evidenced and the history is rebuilt/attested.
    """
    if not isinstance(now, datetime) or now.tzinfo is None or now.utcoffset() is None:
        return _blocked("EVALUATION_TIME_MUST_BE_TIMEZONE_AWARE")
    if not isinstance(retrieved_at, datetime) or retrieved_at.tzinfo is None or retrieved_at.utcoffset() is None:
        return _blocked("RETRIEVAL_TIME_MUST_BE_TIMEZONE_AWARE")
    identity_error = validate_ayar_identity(identity)
    if identity_error:
        return _blocked(identity_error)
    if authoritative_identity_verified is not True:
        return _blocked("AUTHORITATIVE_AYAR_IDENTITY_ATTESTATION_MISSING")
    if full_session_completeness_verified is not True:
        return _blocked("FULL_SESSION_TRADE_COMPLETENESS_ATTESTATION_MISSING")
    if not isinstance(source_instrument_id, str) or not source_instrument_id.strip():
        return _blocked("SOURCE_INSTRUMENT_ID_MISSING")
    if not isinstance(history, dict):
        return _blocked("TRADE_HISTORY_RESULT_MISSING")
    if history.get("symbol") != "AYAR" or history.get("timeframe") != "5m":
        return _blocked("TRADE_HISTORY_SYMBOL_OR_TIMEFRAME_MISMATCH")
    if history.get("source") != "TSETMC_TRADE_HISTORY":
        return _blocked("TRADE_HISTORY_SOURCE_MISMATCH")
    blockers = history.get("blockers")
    if not isinstance(blockers, list) or blockers:
        return _blocked("TRADE_HISTORY_HAS_UNRESOLVED_BLOCKERS")
    candles_raw = history.get("candles")
    if not isinstance(candles_raw, list) or len(candles_raw) < 200:
        return _blocked("INSUFFICIENT_5M_EXECUTED_TRADE_HISTORY")

    candles: list[AyarCandle] = []
    try:
        for row in candles_raw:
            if not isinstance(row, dict):
                return _blocked("MALFORMED_AGGREGATED_CANDLE")
            if (
                row.get("interval_minutes") != 5
                or row.get("price_unit") != "RIAL_PER_UNIT"
                or row.get("volume_unit") != "TSETMC_QTITTRAN"
            ):
                return _blocked("AGGREGATED_CANDLE_INTERVAL_OR_UNITS_INVALID")
            timestamp = datetime.fromisoformat(row["timestamp"])
            values = [row[key] for key in ("open", "high", "low", "close", "volume")]
            if timestamp.tzinfo is None or timestamp.utcoffset() is None:
                return _blocked("CANDLE_TIMESTAMP_MUST_BE_TIMEZONE_AWARE")
            if any(isinstance(value, bool) or not math.isfinite(float(value)) for value in values):
                return _blocked("CANDLE_OHLCV_MUST_BE_FINITE")
            open_price, high, low, close, volume = map(float, values)
            if min(open_price, high, low, close) <= 0 or volume < 0:
                return _blocked("CANDLE_OHLCV_OUT_OF_RANGE")
            if high < max(open_price, low, close) or low > min(open_price, high, close):
                return _blocked("CANDLE_OHLC_RELATIONSHIP_INVALID")
            candles.append(AyarCandle(timestamp, open_price, high, low, close, volume))
    except (KeyError, TypeError, ValueError, OverflowError):
        return _blocked("MALFORMED_AGGREGATED_CANDLE")

    if any(left.timestamp >= right.timestamp for left, right in zip(candles, candles[1:])):
        return _blocked("CANDLE_TIMESTAMPS_MUST_BE_STRICTLY_INCREASING")

    calendar_error, _ = validate_session_calendar(candles, calendar, now=now)
    if calendar_error:
        return _blocked(calendar_error)

    snapshot = MarketDataSnapshot(
        source="TSETMC_TRADE_HISTORY",
        source_instrument_id=source_instrument_id.strip(),
        symbol="AYAR",
        timeframe="5m",
        retrieved_at=retrieved_at,
        data_as_of=candles[-1].timestamp,
        identity=identity,
        candles=candles,
    )
    validation = validate_ayar_snapshot(snapshot, now=now)
    if validation.get("status") != "VALIDATED_SHAPE_ONLY":
        return _blocked(validation.get("reason", "MARKET_DATA_SNAPSHOT_VALIDATION_FAILED"))

    return {
        "status": "SNAPSHOT_SHAPE_VALIDATED",
        "reason": "Typed snapshot created; downstream NAV/order-book reconciliation and strategy gates remain mandatory.",
        "candles_converted": len(candles),
        "validation": validation,
        "snapshot": snapshot,
        "decision": "WAIT",
        "signal_eligible": False,
        "execution_enabled": False,
    }
