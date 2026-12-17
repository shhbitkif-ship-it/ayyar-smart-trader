"""Read-only Ayar ETF order-book and trade tape diagnostics.

The TSETMC endpoints are unofficial. This module exposes observed data only;
it does not infer order aggressor, queue position, executable fills, or signals.
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import httpx

from .tsetmc_request_telemetry import begin_request, finish_request, add_source_age, failed_request

from .tsetmc_ayar import (
    API_BASE, SYMBOL, USER_AGENT, _date_time_stamp, _find_ayar_instrument,
    _positive_number,
)

TEHRAN = ZoneInfo("Asia/Tehran")
MAX_TRADE_AGE_SECONDS = 5


def _records(payload: dict, key: str) -> list[dict] | None:
    rows = payload.get(key) if isinstance(payload, dict) else None
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        return None
    return rows


def _number(row: dict, *keys: str) -> float | None:
    for key in keys:
        value = _positive_number(row.get(key))
        if value is not None:
            return value
    return None


def normalize_order_book(payload: dict, *, now: datetime | None = None) -> dict:
    rows = _records(payload, "bestLimits")
    if rows is None:
        return {
            "status": "UNAVAILABLE", "levels": [], "exchange_timestamp": None,
            "timestamp_quality": "MISSING", "reason": "BEST_LIMITS_SCHEMA_INVALID",
        }
    now = now or datetime.now(timezone.utc)
    levels = []
    stamps = []
    for row in rows:
        level_no = row.get("number")
        if isinstance(level_no, bool) or not isinstance(level_no, int) or not 1 <= level_no <= 5:
            continue
        bid_price = _number(row, "pMeDem", "pd")
        ask_price = _number(row, "pMeOf", "po")
        bid_volume = _number(row, "qTitMeDem", "qd")
        ask_volume = _number(row, "qTitMeOf", "qo")
        bid_orders = row.get("zOrdMeDem", row.get("zd"))
        ask_orders = row.get("zOrdMeOf", row.get("zo"))
        if bid_price is None and ask_price is None:
            continue
        levels.append({
            "level": level_no,
            "bid_price_toman": round(bid_price / 10, 2) if bid_price else None,
            "bid_volume_units": bid_volume,
            "bid_order_count": bid_orders if isinstance(bid_orders, int) and not isinstance(bid_orders, bool) and bid_orders >= 0 else None,
            "ask_price_toman": round(ask_price / 10, 2) if ask_price else None,
            "ask_volume_units": ask_volume,
            "ask_order_count": ask_orders if isinstance(ask_orders, int) and not isinstance(ask_orders, bool) and ask_orders >= 0 else None,
        })
        stamp = _date_time_stamp(row.get("dEven"), row.get("hEven"))
        if stamp is not None:
            stamps.append(stamp)
    levels.sort(key=lambda item: item["level"])
    exchange_stamp = max(stamps) if stamps else None
    age = (now.astimezone(timezone.utc) - exchange_stamp).total_seconds() if exchange_stamp else None
    timestamp_valid = age is not None and -30 <= age <= MAX_TRADE_AGE_SECONDS
    return {
        "status": "LIVE" if levels and timestamp_valid else "OBSERVED_UNTIMESTAMPED" if levels else "EMPTY",
        "levels": levels,
        "exchange_timestamp": exchange_stamp.isoformat() if exchange_stamp else None,
        "age_seconds": round(age, 1) if age is not None else None,
        "timestamp_quality": "EXCHANGE" if timestamp_valid else "MISSING_OR_STALE",
        "source": "TSETMC BestLimits",
        "source_price_unit": "ریال",
        "display_price_unit": "تومان/واحد",
        "signal_eligible": False,
        "execution_enabled": False,
        "reason": None if timestamp_valid else "ORDER_BOOK_TIMESTAMP_NOT_VERIFIED_FRESH",
    }


def normalize_trade_tape(payload: dict, *, expected_ins_code: str,
                         now: datetime | None = None) -> dict:
    rows = _records(payload, "trade")
    if rows is None:
        return {
            "status": "UNAVAILABLE", "trades": [], "exchange_timestamp": None,
            "reason": "TRADE_TAPE_SCHEMA_INVALID", "signal_eligible": False,
            "execution_enabled": False,
        }
    now = now or datetime.now(timezone.utc)
    normalized = []
    stamps = []
    skipped_identity = 0
    skipped_invalid = 0
    cancelled_count = 0
    unknown_cancel_state = 0
    for row in rows:
        row_code = row.get("insCode")
        if row_code is not None and str(row_code) != str(expected_ins_code):
            skipped_identity += 1
            continue
        # TSETMC Trade/GetTradeHistory reports canceled as integer 0/1.
        # Accept only exact integers: bool is a subclass of int in Python,
        # but must not be treated as an exchange cancellation flag.
        cancellation = row.get("canceled")
        if type(cancellation) is int and cancellation == 1:
            cancelled_count += 1
            continue
        if type(cancellation) is not int or cancellation != 0:
            unknown_cancel_state += 1
            skipped_invalid += 1
            continue
        price = _number(row, "pTran")
        volume = _number(row, "qTitTran")
        trade_no = row.get("nTran")
        if price is None or volume is None or isinstance(trade_no, bool) or not isinstance(trade_no, int):
            skipped_invalid += 1
            continue
        stamp = _date_time_stamp(row.get("dEven"), row.get("hEven"))
        if stamp is not None:
            stamps.append(stamp)
        normalized.append({
            "trade_number": trade_no,
            "timestamp": stamp.isoformat() if stamp else None,
            "time_hhmmss": row.get("hEven") if isinstance(row.get("hEven"), int) else None,
            "price_toman_per_unit": round(price / 10, 2),
            "volume_units": volume,
            "cancel_state": "NOT_CANCELLED",
        })
    normalized.sort(key=lambda item: item["trade_number"])
    latest = max(stamps) if stamps else None
    age = (now.astimezone(timezone.utc) - latest).total_seconds() if latest else None
    timestamp_valid = age is not None and -30 <= age <= MAX_TRADE_AGE_SECONDS
    status = "LIVE" if (
        normalized and timestamp_valid and not skipped_identity
        and not unknown_cancel_state and not skipped_invalid
    ) else ("UNVERIFIED" if normalized or unknown_cancel_state or skipped_invalid else "EMPTY")
    return {
        "status": status,
        "trades": normalized[-30:],
        "exchange_timestamp": latest.isoformat() if latest else None,
        "age_seconds": round(age, 1) if age is not None else None,
        "timestamp_quality": "EXCHANGE" if timestamp_valid else "MISSING_OR_STALE",
        "returned_count": len(rows),
        "accepted_count": len(normalized),
        "cancelled_count": cancelled_count,
        "unknown_cancel_state_count": unknown_cancel_state,
        "skipped_identity_mismatch_count": skipped_identity,
        "skipped_invalid_count": skipped_invalid,
        "source": "TSETMC Trade",
        "source_price_unit": "ریال",
        "display_price_unit": "تومان/واحد",
        "signal_eligible": False,
        "execution_enabled": False,
        "reason": None if status == "LIVE" else "TRADE_TAPE_TIMESTAMP_OR_IDENTITY_NOT_VERIFIED",
    }


async def fetch_ayar_microstructure() -> dict:
    headers = {
        "Accept": "application/json, text/plain, */*",
        "User-Agent": USER_AGENT,
        "Origin": "https://www.tsetmc.com",
        "Referer": "https://www.tsetmc.com/",
    }
    timeout = httpx.Timeout(8.0, connect=4.0)
    telemetry = []
    try:
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=False) as client:
            search_span = begin_request("AYAR_INSTRUMENT_SEARCH")
            try:
                search_response = await client.get(
                    f"{API_BASE}/Instrument/GetInstrumentSearch/{SYMBOL}", headers=headers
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
                return {
                    "status": "UNAVAILABLE", "symbol": "عیار",
                    "instrument_code": None, "order_book": None, "trade_tape": None,
                    "telemetry": telemetry,
                    "signal_eligible": False, "execution_enabled": False,
                    "reason": "AYAR_INSTRUMENT_IDENTITY_MISSING_OR_AMBIGUOUS",
                }

            ins_code = str(instrument["insCode"])
            book_span = begin_request("AYAR_ORDER_BOOK")
            tape_span = begin_request("AYAR_TRADE_TAPE")
            book_task = client.get(f"{API_BASE}/BestLimits/{ins_code}", headers=headers)
            trades_task = client.get(f"{API_BASE}/Trade/GetTrade/{ins_code}", headers=headers)
            book_result, tape_result = await asyncio.gather(
                book_task, trades_task, return_exceptions=True
            )

            request_errors = []
            if isinstance(book_result, BaseException):
                telemetry.append(failed_request(book_span, book_result))
                request_errors.append(book_result)
            else:
                book_response = book_result
                book_event = finish_request(book_span, http_status=book_response.status_code)
                if book_response.status_code >= 400:
                    book_event["outcome"] = "HTTP_ERROR"
                telemetry.append(book_event)

            if isinstance(tape_result, BaseException):
                telemetry.append(failed_request(tape_span, tape_result))
                request_errors.append(tape_result)
            else:
                trades_response = tape_result
                tape_event = finish_request(tape_span, http_status=trades_response.status_code)
                if trades_response.status_code >= 400:
                    tape_event["outcome"] = "HTTP_ERROR"
                telemetry.append(tape_event)

            if request_errors:
                raise request_errors[0]
            book_response.raise_for_status()
            trades_response.raise_for_status()

            try:
                book_payload = book_response.json()
            except ValueError:
                next(item for item in telemetry if item["endpoint"] == "AYAR_ORDER_BOOK")["outcome"] = "JSON_DECODE_ERROR"
                raise
            try:
                tape_payload = trades_response.json()
            except ValueError:
                next(item for item in telemetry if item["endpoint"] == "AYAR_TRADE_TAPE")["outcome"] = "JSON_DECODE_ERROR"
                raise

            book = normalize_order_book(book_payload)
            tape = normalize_trade_tape(tape_payload, expected_ins_code=ins_code)
            by_endpoint = {item["endpoint"]: item for item in telemetry}
            book_received = datetime.fromisoformat(by_endpoint["AYAR_ORDER_BOOK"]["response_received_at"])
            tape_received = datetime.fromisoformat(by_endpoint["AYAR_TRADE_TAPE"]["response_received_at"])
            book_stamp = datetime.fromisoformat(book["exchange_timestamp"]) if book.get("exchange_timestamp") else None
            tape_stamp = datetime.fromisoformat(tape["exchange_timestamp"]) if tape.get("exchange_timestamp") else None
            for endpoint, stamp, received in (
                ("AYAR_ORDER_BOOK", book_stamp, book_received),
                ("AYAR_TRADE_TAPE", tape_stamp, tape_received),
            ):
                item = by_endpoint[endpoint]
                enriched = add_source_age(item, stamp, response_received_at=received)
                item.clear()
                item.update(enriched)

            status = "LIVE" if book["status"] == "LIVE" and tape["status"] == "LIVE" else "PARTIAL"
            return {
                "status": status,
                "symbol": "عیار",
                "instrument_name": instrument.get("lVal30"),
                "instrument_code": ins_code,
                "captured_at": datetime.now(timezone.utc).isoformat(),
                "order_book": book,
                "trade_tape": tape,
                "telemetry": telemetry,
                "signal_eligible": False,
                "execution_enabled": False,
                "notice": "زمان دریافت سرور، زمان ثبت بورس نیست. سن داده و زمان رفت‌وبرگشت درخواست جداگانه ثبت می‌شوند؛ داده بدون زمان معتبر فقط مشاهده‌ای است.",
            }
    except (httpx.HTTPError, ValueError, TypeError):
        return {
            "status": "UNAVAILABLE", "symbol": "عیار",
            "instrument_code": None, "order_book": None, "trade_tape": None,
            "telemetry": telemetry,
            "signal_eligible": False, "execution_enabled": False,
            "reason": "TSETMC_MICROSTRUCTURE_PROVIDER_UNREACHABLE_OR_INVALID_RESPONSE",
        }
