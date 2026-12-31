"""Fail-closed assembly of AYAR 5-minute history from executed TSETMC trades.

This module consumes already-fetched daily payloads. It never fetches data,
fills missing bars, or declares the resulting history live/signal-eligible.
"""
from __future__ import annotations

from datetime import datetime, timezone

from .session_calendar import SessionCalendar, validate_session_calendar
from .tsetmc_trade_candles import (
    _reconcile_unique_transaction_numbers,
    aggregate_trade_candles,
)


def build_ayar_trade_candle_history(trading_days, *, now=None, min_candles=200, session_calendar=None):
    """Assemble complete 5m bars only for days reconciling to TSETMC daily totals.

    Each item must contain date (YYYYMMDD), daily_row, and trades (raw
    TradeHistory rows). Daily count/volume reconciliation is necessary but is
    not proof of feed completeness; all output remains research-only.
    """
    evaluated_at = now or datetime.now(timezone.utc)
    if evaluated_at.tzinfo is None or evaluated_at.utcoffset() is None:
        raise ValueError("now must be timezone-aware")
    if type(min_candles) is not int or min_candles < 1:
        raise ValueError("min_candles must be a positive integer")
    if not isinstance(trading_days, list) or not trading_days:
        return _blocked("TRADE_HISTORY_MISSING")

    seen_dates = set()
    assembled = []
    day_diagnostics = []
    blockers = []
    for item in trading_days:
        if not isinstance(item, dict):
            blockers.append("INVALID_TRADING_DAY_RECORD")
            continue
        date = item.get("date")
        daily_row = item.get("daily_row")
        trades = item.get("trades")
        if not isinstance(date, str) or len(date) != 8 or not date.isdigit():
            blockers.append("INVALID_TRADING_DATE")
            continue
        if date in seen_dates:
            blockers.append("DUPLICATE_TRADING_DATE")
            continue
        seen_dates.add(date)
        reconciliation = _reconcile_unique_transaction_numbers(daily_row, trades)
        day_diagnostics.append({
            "date": date,
            "reconciliation_status": reconciliation.get("status"),
            "ohlc_eligible": reconciliation.get("ohlc_eligible") is True,
        })
        if reconciliation.get("status") != "MATCH" or reconciliation.get("ohlc_eligible") is not True:
            blockers.append("DAILY_TRADE_COUNT_VOLUME_NOT_RECONCILED")
            continue
        candles, quality = aggregate_trade_candles(trades, date, 5)
        if quality.get("unknown_cancellation_rows", 0) or quality.get("invalid_rows", 0):
            blockers.append("TRADE_ROWS_INVALID_OR_CANCELLATION_UNKNOWN")
            continue

        # Independently reconcile the generated OHLCV against the same daily
        # totals. This catches any loss or duplication during aggregation.
        aggregated_volume = sum(candle.get("volume", 0) for candle in candles)
        aggregated_trade_count = sum(candle.get("trade_count", 0) for candle in candles)
        expected_volume = reconciliation.get("candidate_executed_quantity_sum")
        expected_count = reconciliation.get("candidate_executed_trade_count")
        if aggregated_volume != expected_volume or aggregated_trade_count != expected_count:
            blockers.append("AGGREGATED_CANDLES_DO_NOT_RECONCILE_TO_DAILY_TOTALS")
            continue
        malformed_candle = any(
            candle.get("interval_minutes") != 5
            or candle.get("price_unit") != "RIAL_PER_UNIT"
            or candle.get("volume_unit") != "TSETMC_QTITTRAN"
            or not isinstance(candle.get("timestamp"), str)
            for candle in candles
        )
        if malformed_candle:
            blockers.append("AGGREGATED_CANDLE_SCHEMA_OR_UNITS_INVALID")
            continue
        day_diagnostics[-1].update({
            "aggregated_volume": aggregated_volume,
            "aggregated_trade_count": aggregated_trade_count,
            "aggregation_reconciled": True,
        })
        assembled.extend(candles)

    assembled.sort(key=lambda candle: candle["timestamp"])
    if len(assembled) < min_candles:
        blockers.append("INSUFFICIENT_5M_EXECUTED_TRADE_HISTORY")
    timestamps = [candle["timestamp"] for candle in assembled]
    if len(timestamps) != len(set(timestamps)):
        blockers.append("DUPLICATE_5M_CANDLE_TIMESTAMP")
    if not assembled:
        blockers.append("NO_RECONCILED_5M_CANDLES")
    else:
        latest = datetime.fromisoformat(assembled[-1]["timestamp"])
        age_seconds = (evaluated_at.astimezone(timezone.utc) - latest).total_seconds()
        if age_seconds < -30 or age_seconds > 600:
            blockers.append("LATEST_5M_CANDLE_STALE_OR_FUTURE_DATED")

    # Validate actual 5m bars against the supplied, provenance-bearing calendar.
    # Missing calendar data remains a hard blocker; no session hours are inferred.
    session_reason, session_indices = validate_session_calendar(
        assembled, session_calendar, now=evaluated_at
    )
    if session_reason:
        blockers.append(session_reason)

    # These external gates are deliberately not inferred from daily totals.
    blockers.extend([
        "AUTHORITATIVE_AYAR_INSTRUMENT_IDENTITY_NOT_VERIFIED",
        "FULL_SESSION_TRADE_FEED_COMPLETENESS_NOT_PROVEN",
    ])
    unique_blockers = list(dict.fromkeys(blockers))
    return {
        "status": "HISTORY_DIAGNOSTIC_BLOCKED" if unique_blockers else "HISTORY_SHAPE_VALIDATED",
        "symbol": "AYAR",
        "timeframe": "5m",
        "source": "TSETMC_TRADE_HISTORY",
        "candles": assembled,
        "candle_count": len(assembled),
        "day_diagnostics": day_diagnostics,
        "session_validation": {
            "status": "VALID" if session_reason is None else "BLOCKED",
            "reason": session_reason,
            "candle_session_indices": session_indices,
        },
        "gaps_filled": False,
        "ohlc_from_executed_trades_only": True,
        "blockers": unique_blockers,
        "decision": "WAIT",
        "signal_eligible": False,
        "execution_enabled": False,
        "entry": None,
        "stop_loss": None,
        "take_profit": None,
        "evaluated_at": evaluated_at.astimezone(timezone.utc).isoformat(),
    }


def _blocked(reason):
    return {
        "status": "HISTORY_DIAGNOSTIC_BLOCKED",
        "symbol": "AYAR",
        "timeframe": "5m",
        "source": "TSETMC_TRADE_HISTORY",
        "candles": [],
        "candle_count": 0,
        "day_diagnostics": [],
        "gaps_filled": False,
        "ohlc_from_executed_trades_only": True,
        "blockers": [reason],
        "decision": "WAIT",
        "signal_eligible": False,
        "execution_enabled": False,
        "entry": None,
        "stop_loss": None,
        "take_profit": None,
    }
