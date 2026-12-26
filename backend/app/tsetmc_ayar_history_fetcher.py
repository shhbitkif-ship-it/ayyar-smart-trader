"""Bounded, read-only retrieval of AYAR executed-trade history from TSETMC.

This adapter reuses the already-probed TSETMC routes. It fetches daily totals
first, then retrieves complete per-day trade payloads in descending date order.
It never treats a successful HTTP response as proof of identity, completeness,
or live eligibility.
"""
from __future__ import annotations

from datetime import datetime, timezone
import math
import urllib.parse
import urllib.error
import json
import time

from .tsetmc_trade_candles import (
    TsetmcResponseError,
    _get_json,
    _network_error_diagnostic,
    _normalize,
)
from .ayar_trade_candle_history import build_ayar_trade_candle_history
from .instrument_identity import (
    AYAR_ISIN,
    InstrumentIdentity,
    validate_ayar_identity,
)


class HistoryFetchDeadlineExceeded(Exception):
    """Raised when the complete history retrieval exceeds its wall-clock budget."""


def _bounded_request_timeout(*, deadline: float, request_timeout: int) -> float:
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise HistoryFetchDeadlineExceeded
    return min(float(request_timeout), remaining)


def fetch_ayar_executed_trade_history(
    *,
    min_candles: int = 200,
    max_trading_days: int = 60,
    now: datetime | None = None,
    timeout: int = 8,
    max_total_seconds: int = 20,
):
    """Fetch up to max_trading_days of AYAR trades, newest day first.

    Returns raw day payloads and a research-only history diagnostic. The
    max-day bound limits provider load; no pagination or missing data is
    inferred. The official ISIN, session calendar, and feed completeness
    remain external approval gates. max_total_seconds bounds the entire
    multi-request operation, not merely each individual HTTP request.
    """
    evaluated_at = now or datetime.now(timezone.utc)
    if evaluated_at.tzinfo is None or evaluated_at.utcoffset() is None:
        raise ValueError("now must be timezone-aware")
    if type(min_candles) is not int or min_candles < 1:
        raise ValueError("min_candles must be a positive integer")
    if type(max_trading_days) is not int or not 1 <= max_trading_days <= 250:
        raise ValueError("max_trading_days must be between 1 and 250")
    if type(timeout) is not int or not 1 <= timeout <= 30:
        raise ValueError("timeout must be between 1 and 30 seconds")
    if type(max_total_seconds) is not int or not 1 <= max_total_seconds <= 120:
        raise ValueError("max_total_seconds must be between 1 and 120 seconds")

    deadline = time.monotonic() + max_total_seconds
    try:
        search = _get_json(
            "Instrument/GetInstrumentSearch/" + urllib.parse.quote("عیار"),
            timeout=_bounded_request_timeout(deadline=deadline, request_timeout=timeout),
        )
        rows = search if isinstance(search, list) else (
            search.get("instrumentSearch") or search.get("instrumentsearch") or []
        ) if isinstance(search, dict) else []
        matches = [
            row for row in rows
            if isinstance(row, dict)
            and _normalize(row.get("lVal18AFC")) == "عیار"
            and "صندوق" in str(row.get("lVal30") or "")
            and str(row.get("insCode") or "").isdigit()
            and 8 <= len(str(row.get("insCode") or "")) <= 20
        ]
        if len(matches) != 1:
            return _blocked(
                "IDENTITY_UNAVAILABLE_OR_AMBIGUOUS",
                evaluated_at,
                match_count=len(matches),
            )
        instrument = matches[0]
        instrument_id = str(instrument["insCode"])
        # TSETMC search results may omit cIsin; obtain the identity from the
        # dedicated identity endpoint instead of treating a missing search
        # field as an authoritative mismatch.
        identity_payload = _get_json(
            f"Instrument/GetInstrumentIdentity/{instrument_id}",
            timeout=_bounded_request_timeout(deadline=deadline, request_timeout=timeout),
        )
        identity_rows = (
            identity_payload.get("instrumentIdentity")
            if isinstance(identity_payload, dict) else None
        )
        if not isinstance(identity_rows, dict):
            return _blocked(
                "AUTHORITATIVE_INSTRUMENT_IDENTITY_PAYLOAD_UNAVAILABLE",
                evaluated_at,
                source_instrument_id=instrument_id,
            )
        if str(identity_rows.get("insCode") or "") != instrument_id:
            return _blocked(
                "INSTRUMENT_IDENTITY_CODE_MISMATCH",
                evaluated_at,
                source_instrument_id=instrument_id,
                identity_instrument_id=str(identity_rows.get("insCode") or ""),
            )
        identity = InstrumentIdentity(
            symbol=str(instrument.get("lVal18AFC") or ""),
            isin=str(identity_rows.get("cIsin") or ""),
            instrument_name=str(instrument.get("lVal30") or ""),
        )
        identity_blocker = validate_ayar_identity(identity)
        if identity_blocker:
            return _blocked(
                identity_blocker,
                evaluated_at,
                expected_isin=AYAR_ISIN,
                observed_isin=str(identity_rows.get("cIsin") or ""),
            )

        daily_payload = _get_json(
            f"ClosingPrice/GetClosingPriceDailyList/{instrument_id}/0",
            timeout=_bounded_request_timeout(deadline=deadline, request_timeout=timeout),
        )
        daily_rows = (
            daily_payload.get("closingPriceDaily", [])
            if isinstance(daily_payload, dict) else []
        )
        if not isinstance(daily_rows, list):
            return _blocked(
                "DAILY_TRADING_HISTORY_SCHEMA_INVALID",
                evaluated_at,
                source_instrument_id=instrument_id,
                daily_response_type=type(daily_payload).__name__,
            )
        by_date = {}
        duplicate_daily_dates = set()
        invalid_daily_rows = 0
        for row in daily_rows:
            if not isinstance(row, dict):
                invalid_daily_rows += 1
                continue
            date = str(row.get("dEven") or "")
            if len(date) != 8 or not date.isdigit():
                invalid_daily_rows += 1
                continue
            try:
                datetime.strptime(date, "%Y%m%d")
            except ValueError:
                invalid_daily_rows += 1
                continue
            daily_count = row.get("zTotTran")
            daily_volume = row.get("qTotTran5J")
            valid_count = (
                type(daily_count) in (int, float)
                and math.isfinite(daily_count)
                and daily_count >= 0
                and float(daily_count).is_integer()
            )
            valid_volume = (
                type(daily_volume) in (int, float)
                and math.isfinite(daily_volume)
                and daily_volume >= 0
            )
            if not valid_count or not valid_volume:
                invalid_daily_rows += 1
                continue
            if date in by_date:
                duplicate_daily_dates.add(date)
                continue
            by_date[date] = row
        if duplicate_daily_dates:
            return _blocked(
                "DUPLICATE_DAILY_SUMMARY_DATE",
                evaluated_at,
                source_instrument_id=instrument_id,
                duplicate_dates=sorted(duplicate_daily_dates, reverse=True),
                invalid_daily_rows=invalid_daily_rows,
            )
        if invalid_daily_rows:
            return _blocked(
                "DAILY_TRADING_HISTORY_ROWS_INVALID",
                evaluated_at,
                source_instrument_id=instrument_id,
                invalid_daily_rows=invalid_daily_rows,
            )
        dates = sorted(by_date, reverse=True)[:max_trading_days]
        if not dates:
            return _blocked(
                "DAILY_TRADING_HISTORY_UNAVAILABLE",
                evaluated_at,
                source_instrument_id=instrument_id,
            )

        trading_days = []
        day_errors = []
        for date in dates:
            try:
                payload = _get_json(
                    f"Trade/GetTradeHistory/{instrument_id}/{date}/false",
                    timeout=_bounded_request_timeout(deadline=deadline, request_timeout=timeout),
                )
                trades = payload.get("tradeHistory") if isinstance(payload, dict) else None
                if not isinstance(trades, list):
                    day_errors.append({"date": date, "reason": "TRADE_HISTORY_SCHEMA_INVALID"})
                    continue
                trading_days.append({
                    "date": date,
                    "daily_row": by_date[date],
                    "trades": trades,
                })
                # Stop only after a fully fetched day's trades have produced
                # enough reconciled candles. The final builder still applies
                # all fail-closed checks and external blockers.
                diagnostic = build_ayar_trade_candle_history(
                    trading_days, now=evaluated_at, min_candles=min_candles,
                    authoritative_identity_verified=True,
                )
                reconciled_count = diagnostic.get("candle_count", 0)
                if reconciled_count >= min_candles:
                    break
            except TsetmcResponseError as error:
                day_errors.append({
                    "date": date,
                    "reason": "TSETMC_RESPONSE_ERROR",
                    "diagnostic": error.diagnostic,
                })
            except (urllib.error.URLError, TimeoutError, OSError, ValueError, json.JSONDecodeError) as error:
                day_errors.append({
                    "date": date,
                    "reason": "SOURCE_UNAVAILABLE",
                    "error_type": type(error).__name__,
                    "network_diagnostic": _network_error_diagnostic(error),
                })

        history = build_ayar_trade_candle_history(
            trading_days, now=evaluated_at, min_candles=min_candles,
            authoritative_identity_verified=True,
        )
        blockers = list(history.get("blockers", []))
        # The current TSETMC TradeHistory route is fetched once per day and
        # exposes no verified pagination/continuation or completeness marker.
        # Daily count/volume reconciliation cannot prove that the endpoint
        # returned every trade, so this remains an explicit hard blocker.
        blockers.append("TRADE_FEED_COMPLETENESS_UNVERIFIED")
        if day_errors:
            blockers.append("ONE_OR_MORE_DAILY_TRADE_PAYLOADS_UNAVAILABLE")
        if len(trading_days) == max_trading_days and history.get("candle_count", 0) < min_candles:
            blockers.append("MAX_TRADING_DAY_LOOKBACK_REACHED_BEFORE_MINIMUM_HISTORY")
        return {
            "status": "FETCH_DIAGNOSTIC_BLOCKED" if blockers else "FETCH_SHAPE_VALIDATED",
            "source": "TSETMC",
            "source_instrument_id": instrument_id,
            "instrument_name": str(instrument.get("lVal30") or ""),
            "trading_days_requested": len(dates),
            "trading_days_fetched": len(trading_days),
            "day_errors": day_errors,
            "trade_feed_completeness": "UNVERIFIED_NO_PAGINATION_OR_COMPLETENESS_METADATA",
            "pagination_supported": False,
            "completeness_proven": False,
            "history": history,
            "blockers": list(dict.fromkeys(blockers)),
            "decision": "WAIT",
            "signal_eligible": False,
            "execution_enabled": False,
        }
    except HistoryFetchDeadlineExceeded:
        return _blocked("TOTAL_FETCH_DEADLINE_EXCEEDED", evaluated_at)
    except TsetmcResponseError as error:
        return _blocked(
            "TSETMC_RESPONSE_ERROR",
            evaluated_at,
            diagnostic=error.diagnostic,
        )
    except (urllib.error.URLError, TimeoutError, OSError, ValueError, json.JSONDecodeError) as error:
        return _blocked(
            "SOURCE_UNAVAILABLE",
            evaluated_at,
            error_type=type(error).__name__,
            network_diagnostic=_network_error_diagnostic(error),
        )


def _blocked(reason, evaluated_at, **details):
    return {
        "status": "FETCH_DIAGNOSTIC_BLOCKED",
        "source": "TSETMC",
        "trading_days_requested": 0,
        "trading_days_fetched": 0,
        "day_errors": [],
        "trade_feed_completeness": "UNVERIFIED_NO_PAGINATION_OR_COMPLETENESS_METADATA",
        "pagination_supported": False,
        "completeness_proven": False,
        "history": None,
        "blockers": [reason],
        "diagnostics": details,
        "evaluated_at": evaluated_at.astimezone(timezone.utc).isoformat(),
        "decision": "WAIT",
        "signal_eligible": False,
        "execution_enabled": False,
    }
