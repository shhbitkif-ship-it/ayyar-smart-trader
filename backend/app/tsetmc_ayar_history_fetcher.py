"""Bounded, read-only retrieval of AYAR executed-trade history from TSETMC.

This adapter reuses the already-probed TSETMC routes. It fetches daily totals
first, then retrieves complete per-day trade payloads in descending date order.
It never treats a successful HTTP response as proof of identity, completeness,
or live eligibility.
"""
from __future__ import annotations

from datetime import datetime, timezone
import urllib.parse
import urllib.error
import json

from .tsetmc_trade_candles import (
    TsetmcResponseError,
    _get_json,
    _network_error_diagnostic,
    _normalize,
)
from .ayar_trade_candle_history import build_ayar_trade_candle_history
from .instrument_identity import AYAR_ISIN, InstrumentIdentity, validate_ayar_identity


def fetch_ayar_executed_trade_history(
    *,
    min_candles: int = 200,
    max_trading_days: int = 60,
    now: datetime | None = None,
    timeout: int = 8,
    api_base: str = "https://cdn.tsetmc.com/api/",
):
    """Fetch up to max_trading_days of AYAR trades, newest day first.

    Returns raw day payloads and a research-only history diagnostic. The
    max-day bound limits provider load; no pagination or missing data is
    inferred. The official ISIN, session calendar, and feed completeness
    remain external approval gates.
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
    allowed_bases = {
        "https://cdn.tsetmc.com/api/",
        "https://cdn10.tsetmc.com/api/",
    }
    if api_base not in allowed_bases:
        raise ValueError("unsupported TSETMC API host")

    def get_json(path, *, timeout):
        if api_base == "https://cdn.tsetmc.com/api/":
            return _get_json(path, timeout=timeout)
        return _get_json(path, timeout=timeout, base_url=api_base)

    try:
        search = get_json(
            "Instrument/GetInstrumentSearch/" + urllib.parse.quote("عیار"),
            timeout=timeout,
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

        # If TSETMC supplies an ISIN in its search payload, reject a conflict.
        # Missing ISIN is not treated as verified: the downstream history
        # builder retains the authoritative-identity blocker.
        source_isin = str(instrument.get("cIsin") or instrument.get("isin") or "").strip().upper()
        if source_isin and source_isin != AYAR_ISIN:
            return _blocked(
                "INSTRUMENT_ISIN_MISMATCH",
                evaluated_at,
                source_instrument_id=instrument_id,
                observed_isin=source_isin,
                expected_isin=AYAR_ISIN,
            )
        identity = InstrumentIdentity(
            symbol=str(instrument.get("lVal18AFC") or ""),
            isin=source_isin,
            instrument_name=str(instrument.get("lVal30") or ""),
        )
        identity_validation = validate_ayar_identity(identity) if source_isin else "AUTHORITATIVE_AYAR_IDENTITY_NOT_VERIFIED"
        if source_isin and identity_validation:
            return _blocked(
                identity_validation,
                evaluated_at,
                source_instrument_id=instrument_id,
                observed_isin=source_isin,
            )

        daily_payload = get_json(
            f"ClosingPrice/GetClosingPriceDailyList/{instrument_id}/0",
            timeout=timeout,
        )
        daily_rows = (
            daily_payload.get("closingPriceDaily", [])
            if isinstance(daily_payload, dict) else []
        )
        by_date = {}
        for row in daily_rows:
            if not isinstance(row, dict):
                continue
            date = str(row.get("dEven") or "")
            if len(date) == 8 and date.isdigit():
                by_date.setdefault(date, row)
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
                payload = get_json(
                    f"Trade/GetTradeHistory/{instrument_id}/{date}/false",
                    timeout=timeout,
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
                    trading_days, now=evaluated_at, min_candles=min_candles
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
            trading_days, now=evaluated_at, min_candles=min_candles
        )
        blockers = list(history.get("blockers", []))
        if day_errors:
            blockers.append("ONE_OR_MORE_DAILY_TRADE_PAYLOADS_UNAVAILABLE")
        if len(trading_days) == max_trading_days and history.get("candle_count", 0) < min_candles:
            blockers.append("MAX_TRADING_DAY_LOOKBACK_REACHED_BEFORE_MINIMUM_HISTORY")
        return {
            "status": "FETCH_DIAGNOSTIC_BLOCKED" if blockers else "FETCH_SHAPE_VALIDATED",
            "source": "TSETMC",
            "api_host": api_base,
            "source_instrument_id": instrument_id,
            "instrument_name": str(instrument.get("lVal30") or ""),
            "source_isin": source_isin or None,
            "identity_validation": identity_validation,
            "trading_days_requested": len(dates),
            "trading_days_fetched": len(trading_days),
            "day_errors": day_errors,
            "history": history,
            "blockers": list(dict.fromkeys(blockers)),
            "decision": "WAIT",
            "signal_eligible": False,
            "execution_enabled": False,
        }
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
        "history": None,
        "blockers": [reason],
        "diagnostics": details,
        "evaluated_at": evaluated_at.astimezone(timezone.utc).isoformat(),
        "decision": "WAIT",
        "signal_eligible": False,
        "execution_enabled": False,
    }
