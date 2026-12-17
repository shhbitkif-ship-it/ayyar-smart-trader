"""Read-only, shadow-mode quote adapter for the Iranian Ayar gold ETF.

TSETMC's public JSON endpoints are unofficial/undocumented and may be delayed
or geographically blocked. This adapter never feeds the existing signal engine.
"""
from __future__ import annotations

from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo
import math
from urllib.parse import quote

import httpx

from .tsetmc_request_telemetry import begin_request, finish_request, add_source_age, failed_request

API_BASE = "https://cdn.tsetmc.com/api"
SYMBOL = "عیار"
EXPECTED_NAME_PART = "عیار"
MAX_AGE_SECONDS = 5
MAX_FUTURE_SKEW_SECONDS = 30
TEHRAN = ZoneInfo("Asia/Tehran")
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


def _positive_number(value) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if not math.isfinite(value) or value <= 0:
        return None
    return float(value)


def _date_time_stamp(date_value, time_value) -> datetime | None:
    """Parse TSETMC YYYYMMDD + HHMMSS fields as Asia/Tehran exchange time."""
    if isinstance(date_value, bool) or not isinstance(date_value, int):
        return None
    if isinstance(time_value, bool) or not isinstance(time_value, int):
        return None
    try:
        date_text = f"{date_value:08d}"
        time_text = f"{time_value:06d}"
        parsed = datetime.strptime(date_text + time_text, "%Y%m%d%H%M%S")
        return parsed.replace(tzinfo=TEHRAN).astimezone(timezone.utc)
    except (ValueError, OverflowError):
        return None


def _find_ayar_instrument(search_payload: dict) -> dict | None:
    rows = search_payload.get("instrumentSearch") if isinstance(search_payload, dict) else None
    if not isinstance(rows, list):
        return None
    matches = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        ticker = row.get("lVal18AFC")
        name = row.get("lVal30")
        ins_code = row.get("insCode")
        if (
            ticker == SYMBOL
            and isinstance(name, str)
            and EXPECTED_NAME_PART in name
            and "صندوق" in name
            and isinstance(ins_code, (str, int))
            and str(ins_code).isdigit()
        ):
            matches.append(row)
    # Ambiguous symbol resolution is a hard failure; never guess among matches.
    return matches[0] if len(matches) == 1 else None


def normalize_ayar_quote(search_payload: dict, quote_payload: dict,
                          now: datetime | None = None) -> dict:
    instrument = _find_ayar_instrument(search_payload)
    if instrument is None:
        return {
            "symbol": "AYAR", "name": "صندوق طلای عیار مفید",
            "status": "UNAVAILABLE", "price": None, "unit": "تومان/واحد",
            "source": "TSETMC", "timestamp": None,
            "reason": "AYAR_INSTRUMENT_IDENTITY_MISSING_OR_AMBIGUOUS",
            "signal_eligible": False, "execution_enabled": False,
        }

    body = quote_payload.get("closingPriceInfo") if isinstance(quote_payload, dict) else None
    if not isinstance(body, dict):
        body = {}
    if str(body.get("insCode", "")) != str(instrument.get("insCode")):
        return {
            "symbol": "AYAR", "name": instrument.get("lVal30"),
            "status": "UNAVAILABLE", "price": None, "unit": "تومان/واحد",
            "source": "TSETMC", "timestamp": None,
            "reason": "QUOTE_INSTRUMENT_CODE_MISMATCH",
            "signal_eligible": False, "execution_enabled": False,
        }

    # TSETMC prices are in rial. Convert to toman only after validating the unit.
    last_rial = _positive_number(body.get("pDrCotVal"))
    close_rial = _positive_number(body.get("pClosing"))
    trade_date = body.get("finalLastDate") or body.get("dEven")
    trade_time = body.get("lastHEven") or body.get("hEven")
    stamp = _date_time_stamp(trade_date, trade_time)
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    age = (now.astimezone(timezone.utc) - stamp).total_seconds() if stamp else None

    state = body.get("instrumentState")
    state_title = state.get("cEtavalTitle") if isinstance(state, dict) else None
    state_known = isinstance(state_title, str) and bool(state_title.strip())
    state_allowed = state_known and "مجاز" in state_title and not any(
        word in state_title for word in ("ممنوع", "متوقف", "تعلیق")
    )
    fresh = (
        last_rial is not None
        and stamp is not None
        and age is not None
        and -MAX_FUTURE_SKEW_SECONDS <= age <= MAX_AGE_SECONDS
    )
    status = "LIVE" if fresh and state_allowed else (
        "MARKET_NOT_TRADABLE" if fresh and state_known and not state_allowed
        else "STALE" if last_rial is not None
        else "UNAVAILABLE"
    )
    return {
        "symbol": "AYAR",
        "name": instrument.get("lVal30"),
        "exchange_symbol": SYMBOL,
        "instrument_code": str(instrument.get("insCode")),
        "status": status,
        "price": round(last_rial / 10, 2) if status == "LIVE" else None,
        "close_price": round(close_rial / 10, 2) if close_rial is not None else None,
        "unit": "تومان/واحد",
        "source": "TSETMC",
        "timestamp": stamp.isoformat() if stamp else None,
        "age_seconds": round(age, 1) if age is not None else None,
        "market_state": state_title if state_known else "UNKNOWN",
        "source_price_unit": "ریال",
        "source_timestamp_type": "last_trade",
        "signal_eligible": False,
        "execution_enabled": False,
        "notice": (
            "داده فقط‌خواندنی و آزمایشی TSETMC است؛ قیمت واحد صندوق عیار است، "
            "نه قیمت هر گرم طلا و نه قیمت اجرایی کارگزاری. این داده به موتور سیگنال متصل نیست."
        ),
        "reason": None if status == "LIVE" else (
            "AYAR_MARKET_STATE_NOT_TRADABLE" if status == "MARKET_NOT_TRADABLE"
            else "AYAR_LAST_TRADE_TIMESTAMP_MISSING_STALE_OR_INVALID"
        ),
    }


async def fetch_ayar_shadow_quote() -> dict:
    """Resolve Ayar by exact ticker/name and fetch one read-only TSETMC snapshot."""
    headers = {"Accept": "application/json", "User-Agent": USER_AGENT}
    timeout = httpx.Timeout(8.0, connect=4.0)
    telemetry = []
    try:
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=False) as client:
            search_span = begin_request("AYAR_INSTRUMENT_SEARCH")
            try:
                search_response = await client.get(
                    f"{API_BASE}/Instrument/GetInstrumentSearch/{quote(SYMBOL, safe='')}",
                    headers=headers,
                )
            except httpx.HTTPError as exc:
                telemetry.append(failed_request(search_span, exc))
                raise
            search_event = finish_request(search_span, http_status=search_response.status_code)
            if search_response.status_code >= 400:
                search_event["outcome"] = "HTTP_ERROR"
            telemetry.append(search_event)
            search_response.raise_for_status()
            try:
                search_payload = search_response.json()
            except ValueError:
                telemetry[-1]["outcome"] = "JSON_DECODE_ERROR"
                raise

            instrument = _find_ayar_instrument(search_payload)
            if instrument is None:
                result = normalize_ayar_quote(search_payload, {})
                result["telemetry"] = telemetry
                return result

            quote_span = begin_request("AYAR_CLOSING_PRICE")
            try:
                quote_response = await client.get(
                    f"{API_BASE}/ClosingPrice/GetClosingPriceInfo/{instrument['insCode']}",
                    headers=headers,
                )
            except httpx.HTTPError as exc:
                telemetry.append(failed_request(quote_span, exc))
                raise
            quote_event = finish_request(quote_span, http_status=quote_response.status_code)
            if quote_response.status_code >= 400:
                quote_event["outcome"] = "HTTP_ERROR"
            telemetry.append(quote_event)
            quote_response.raise_for_status()
            try:
                quote_payload = quote_response.json()
            except ValueError:
                telemetry[-1]["outcome"] = "JSON_DECODE_ERROR"
                raise

            result = normalize_ayar_quote(search_payload, quote_payload)
            quote_body = quote_payload.get("closingPriceInfo") or {}
            source_stamp = _date_time_stamp(
                quote_body.get("finalLastDate") or quote_body.get("dEven"),
                quote_body.get("lastHEven") or quote_body.get("hEven"),
            )
            response_received = datetime.fromisoformat(telemetry[-1]["response_received_at"])
            telemetry[-1] = add_source_age(
                telemetry[-1], source_stamp, response_received_at=response_received
            )
            result["telemetry"] = telemetry
            return result
    except (httpx.HTTPError, ValueError, TypeError):
        return {
            "symbol": "AYAR", "name": "صندوق طلای عیار مفید",
            "status": "UNAVAILABLE", "price": None, "unit": "تومان/واحد",
            "source": "TSETMC", "timestamp": None,
            "reason": "TSETMC_PROVIDER_UNREACHABLE_OR_INVALID_RESPONSE",
            "telemetry": telemetry,
            "signal_eligible": False, "execution_enabled": False,
        }
