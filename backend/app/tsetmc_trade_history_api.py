"""Read-only recent AYAR trade-history diagnostics from TSETMC.

OHLC values are aggregated only from executed trade prints. This endpoint
never fills gaps, never uses another instrument as a proxy, and never enables
signals or execution. Even reconciled candles remain research-only pending
separate session, corporate-action, and multi-day quality validation.
"""
from __future__ import annotations

import math
import urllib.error
from datetime import datetime, timedelta, timezone

from .council.data_integrity import AYAR_INSCODE
from .tsetmc_trade_candles import (
    TsetmcResponseError,
    _get_json,
    _normalize,
    _network_error_diagnostic,
    _reconcile_daily_volume,
    _reconcile_unique_transaction_numbers,
    _summarize_trade_timing_and_duplicates,
    aggregate_trade_candles,
)

def _unavailable(stage: str, reason: str, diagnostic: dict | None = None) -> dict:
    return {
        "status": "UNAVAILABLE",
        "stage": stage,
        "reason": reason,
        "diagnostic": diagnostic,
        "signal_eligible": False,
        "execution_enabled": False,
        "live_eligible": False,
        "research_only": True,
    }

def _audit_ayar_candles(candles: list, interval_minutes: int) -> dict:
    """Audit candle ordering, timestamps, OHLC invariants and observed spacing."""
    invalid = []
    gaps = []
    previous = None
    for index, candle in enumerate(candles):
        if not isinstance(candle, dict):
            invalid.append({"index": index, "reason": "CANDLE_NOT_OBJECT"})
            continue
        try:
            stamp = datetime.fromisoformat(candle["timestamp"])
            if stamp.tzinfo is None or stamp.utcoffset() is None:
                raise ValueError("timezone missing")
        except (KeyError, TypeError, ValueError):
            invalid.append({"index": index, "reason": "INVALID_OR_NAIVE_TIMESTAMP"})
            continue

        # Timestamp diagnostics are independent of OHLC validity. A malformed
        # price bar must not hide an observed spacing gap or ordering defect.
        if previous is not None:
            previous_index, previous_stamp = previous
            elapsed = (stamp - previous_stamp).total_seconds() / 60
            if elapsed <= 0:
                invalid.append({"index": index, "reason": "NON_INCREASING_TIMESTAMP"})
            elif elapsed > interval_minutes:
                gaps.append({
                    "from_index": previous_index,
                    "to_index": index,
                    "elapsed_minutes": elapsed,
                    "status": "OBSERVED_SPACING_GAP_NOT_PROVEN_MISSING",
                })
        previous = (index, stamp)

        values = [candle.get(key) for key in ("open", "high", "low", "close")]
        if any(type(value) not in (int, float) or not math.isfinite(value) for value in values):
            invalid.append({"index": index, "reason": "NON_NUMERIC_OHLC"})
            continue
        opening, high, low, close = values
        if not (low > 0 and high > 0 and low <= min(opening, close) <= max(opening, close) <= high):
            invalid.append({"index": index, "reason": "OHLC_INVARIANT_VIOLATION"})
            continue
        if type(candle.get("volume")) not in (int, float) or not math.isfinite(candle["volume"]) or candle["volume"] <= 0:
            invalid.append({"index": index, "reason": "INVALID_VOLUME"})
            continue
        if type(candle.get("trade_count")) is not int or candle["trade_count"] <= 0:
            invalid.append({"index": index, "reason": "INVALID_TRADE_COUNT"})
            continue
    return {
        "candle_count": len(candles),
        "invalid_candles": invalid,
        "invalid_candle_count": len(invalid),
        "observed_spacing_gaps": gaps,
        "gap_count": len(gaps),
        "ordering_and_ohlc_valid": not invalid,
        "structural_audit_passed": not invalid,
        "audit_scope": "STRUCTURAL_ONLY_NOT_FEED_COMPLETENESS",
        "gap_interpretation": "DIAGNOSTIC_ONLY_NO_OFFICIAL_SESSION_ASSUMPTION",
        "gaps_filled": False,
    }

def fetch_ayar_trade_history_diagnostics(days: int = 5) -> dict:
    """Fetch up to five recent AYAR trading dates and derive diagnostic bars."""
    if isinstance(days, bool) or not isinstance(days, int) or not 1 <= days <= 10:
        return _unavailable("INPUT", "DAYS_OUT_OF_RANGE")
    try:
        search = _get_json("Instrument/GetInstrumentSearch/%D8%B9%DB%8C%D8%A7%D8%B1")
        rows = search if isinstance(search, list) else (
            search.get("instrumentSearch") or search.get("instrumentsearch") or []
        ) if isinstance(search, dict) else []
        matches = [
            row for row in rows
            if isinstance(row, dict)
            and _normalize(row.get("lVal18AFC")) == "عیار"
            and "صندوق" in str(row.get("lVal30") or "")
            and str(row.get("insCode") or "") == AYAR_INSCODE
        ]
        if len(matches) != 1:
            return _unavailable("INSTRUMENT_SEARCH", "EXACT_AYAR_IDENTITY_NOT_UNIQUELY_CONFIRMED")
        daily = _get_json(f"ClosingPrice/GetClosingPriceDailyList/{AYAR_INSCODE}/0")
        if not isinstance(daily, dict) or not isinstance(daily.get("closingPriceDaily"), list):
            return _unavailable("DAILY_HISTORY_SCHEMA", "CLOSING_PRICE_DAILY_LIST_MISSING_OR_INVALID")
        daily_rows = daily["closingPriceDaily"]
        by_date = {}
        for row in daily_rows:
            if not isinstance(row, dict):
                return _unavailable("DAILY_HISTORY_SCHEMA", "NON_OBJECT_DAILY_ROW")
            raw_date = str(row.get("dEven") or "")
            if len(raw_date) != 8 or not raw_date.isdigit():
                return _unavailable("DAILY_HISTORY_SCHEMA", "INVALID_DAILY_DATE")
            try:
                datetime.strptime(raw_date, "%Y%m%d")
            except ValueError:
                return _unavailable("DAILY_HISTORY_SCHEMA", "INVALID_DAILY_DATE")
            if raw_date in by_date:
                return _unavailable("DAILY_HISTORY_SCHEMA", "DUPLICATE_DAILY_DATE")
            by_date[raw_date] = row
        dates = sorted(by_date)[-days:]
        if not dates:
            return _unavailable("DAILY_HISTORY", "NO_DAILY_TRADING_DATES_RETURNED")
    except TsetmcResponseError as error:
        return _unavailable("TSETMC_RESPONSE", "UPSTREAM_RESPONSE_REJECTED", error.diagnostic)
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        return _unavailable("TSETMC_NETWORK", "UPSTREAM_NETWORK_FAILURE", _network_error_diagnostic(error))
    except (TypeError, ValueError, KeyError) as error:
        return _unavailable("TSETMC_SCHEMA", "UPSTREAM_SCHEMA_INVALID", {"error_type": type(error).__name__})

    results = []
    for date in dates:
        try:
            payload = _get_json(f"Trade/GetTradeHistory/{AYAR_INSCODE}/{date}/false")
            if not isinstance(payload, dict) or not isinstance(payload.get("tradeHistory"), list):
                results.append({"date": date, "status": "INVALID", "reason": "TRADE_HISTORY_MISSING_OR_NOT_LIST"})
                continue
            trades = payload["tradeHistory"]
            daily_row = by_date[date]
            if not trades:
                daily_volume = daily_row.get("qTotTran5J")
                daily_count = daily_row.get("zTotTran")
                totals_valid = all(
                    type(value) in (int, float) and math.isfinite(value) and value >= 0
                    for value in (daily_volume, daily_count)
                )
                if not totals_valid:
                    results.append({
                        "date": date,
                        "status": "UNAVAILABLE",
                        "reason": "EMPTY_TRADE_HISTORY_WITH_MISSING_OR_INVALID_DAILY_TOTALS",
                        "daily_volume": daily_volume,
                        "daily_trade_count": daily_count,
                        "trade_row_count": 0,
                        "feed_completeness_verified": False,
                    })
                    continue
                if daily_volume > 0 or daily_count > 0:
                    results.append({
                        "date": date,
                        "status": "UNAVAILABLE",
                        "reason": "EMPTY_TRADE_HISTORY_WITH_NONZERO_DAILY_TOTALS",
                        "daily_volume": daily_volume,
                        "daily_trade_count": daily_count,
                        "trade_row_count": 0,
                        "feed_completeness_verified": False,
                    })
                    continue
            volume_audit = _reconcile_daily_volume(daily_row, trades)
            unique_audit = _reconcile_unique_transaction_numbers(daily_row, trades)
            duplicate_audit = _summarize_trade_timing_and_duplicates(trades)
            interval_data = {}
            for interval in (1, 5, 15):
                candles, candle_quality = aggregate_trade_candles(trades, date, interval)
                # No bars are admitted as verified unless both independent
                # volume/count checks reconcile, all trade rows are understood,
                # and no duplicate transaction IDs remain.
                admitted = (
                    volume_audit.get("status") == "MATCH"
                    and unique_audit.get("status") == "MATCH"
                    and unique_audit.get("clock_conflicting_groups") == 0
                    and unique_audit.get("duplicate_nTran_rows") == 0
                    and candle_quality.get("invalid_rows") == 0
                    and candle_quality.get("unknown_cancellation_rows") == 0
                )
                last_bar_interval_elapsed = False
                if candles:
                    last_bar_start = datetime.fromisoformat(candles[-1]["timestamp"])
                    last_bar_interval_elapsed = (
                        datetime.now(timezone.utc) >= last_bar_start + timedelta(minutes=interval)
                    )
                candle_audit = _audit_ayar_candles(candles, interval)
                interval_data[f"{interval}m"] = {
                    "candles": candles,
                    "candle_count": len(candles),
                    "candle_audit": candle_audit,
                    "quality": candle_quality,
                    "reconciliation_status": "DATA_RECONCILED_RESEARCH_ONLY" if admitted else "DIAGNOSTIC_ONLY",
                    "bar_completion_status": "TIME_WINDOW_ELAPSED_FEED_UNVERIFIED" if last_bar_interval_elapsed else "INTERVAL_NOT_ELAPSED",
                    "last_bar_interval_elapsed": last_bar_interval_elapsed,
                    "feed_completeness_verified": False,
                    "indicator_eligible": False,
                    "gaps_filled": False,
                    "ohlc_from_executed_trades_only": True,
                    "source_endpoint": f"Trade/GetTradeHistory/{AYAR_INSCODE}/{date}/false",
                    "price_unit": "RIAL_PER_UNIT",
                }
            results.append({
                "date": date,
                "status": "AVAILABLE" if trades else "NO_TRADES",
                "trade_row_count": len(trades),
                "daily_volume_reconciliation": volume_audit,
                "unique_transaction_reconciliation": unique_audit,
                "duplicate_diagnostics": duplicate_audit,
                "intervals": interval_data,
            })
        except TsetmcResponseError as error:
            results.append({"date": date, "status": "UNAVAILABLE", "diagnostic": error.diagnostic})
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            results.append({
                "date": date, "status": "UNAVAILABLE",
                "network_diagnostic": _network_error_diagnostic(error),
            })
        except (TypeError, ValueError, KeyError) as error:
            results.append({"date": date, "status": "INVALID", "error_type": type(error).__name__})

    return {
        "status": "RESEARCH_ONLY" if results else "NO_HISTORY",
        "symbol": "AYAR",
        "instrument_code": AYAR_INSCODE,
        "source": "TSETMC_TRADE_HISTORY",
        "source_instrument_identity_verified": True,
        "timestamp_timezone": "UTC",
        "exchange_timezone": "Asia/Tehran",
        "candle_use_policy": "RESEARCH_ONLY_COMPLETION_NOT_VERIFIED",
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
        "dates_requested": days,
        "dates_returned": len(results),
        "results": results,
        "signal_eligible": False,
        "execution_enabled": False,
        "live_eligible": False,
        "research_only": True,
        "notice": "Trade-derived history is diagnostic only. No BUY/SELL signal, automated execution, gap filling, or proxy instrument is permitted.",
    }
