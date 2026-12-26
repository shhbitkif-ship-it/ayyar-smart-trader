"""Read-only Ayar ETF order-book and trade tape diagnostics.

The TSETMC endpoints are unofficial. This module exposes observed data only;
it does not infer order aggressor, queue position, executable fills, or signals.
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import httpx

from .tsetmc_ayar import (
    API_BASE, SYMBOL, USER_AGENT, _date_time_stamp, _find_ayar_instrument,
    _positive_number,
)

TEHRAN = ZoneInfo("Asia/Tehran")
MAX_TRADE_AGE_SECONDS = 180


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
    level_numbers = [item["level"] for item in levels]
    duplicate_levels = len(level_numbers) != len(set(level_numbers))
    best = next((item for item in levels if item["level"] == 1), None)
    best_bid = best.get("bid_price_toman") if best else None
    best_ask = best.get("ask_price_toman") if best else None
    best_bid_qty = best.get("bid_volume_units") if best else None
    best_ask_qty = best.get("ask_volume_units") if best else None
    two_sided = (
        best_bid is not None and best_ask is not None
        and best_bid_qty is not None and best_ask_qty is not None
        and best_bid_qty > 0 and best_ask_qty > 0
    )
    uncrossed = two_sided and best_bid < best_ask
    exchange_stamp = max(stamps) if stamps else None
    age = (now.astimezone(timezone.utc) - exchange_stamp).total_seconds() if exchange_stamp else None
    timestamp_valid = age is not None and -30 <= age <= MAX_TRADE_AGE_SECONDS
    live = bool(levels) and not duplicate_levels and uncrossed and timestamp_valid
    total_bid_qty = sum(
        item["bid_volume_units"] for item in levels
        if isinstance(item["bid_volume_units"], (int, float))
        and not isinstance(item["bid_volume_units"], bool)
        and item["bid_volume_units"] > 0
    )
    total_ask_qty = sum(
        item["ask_volume_units"] for item in levels
        if isinstance(item["ask_volume_units"], (int, float))
        and not isinstance(item["ask_volume_units"], bool)
        and item["ask_volume_units"] > 0
    )
    depth_total = total_bid_qty + total_ask_qty
    depth_imbalance = (
        (total_bid_qty - total_ask_qty) / depth_total if depth_total > 0 else None
    )
    microprice = (
        (best_ask * best_bid_qty + best_bid * best_ask_qty)
        / (best_bid_qty + best_ask_qty)
        if uncrossed else None
    )
    spread_pct = (
        (best_ask - best_bid) / ((best_ask + best_bid) / 2) * 100
        if uncrossed else None
    )
    return {
        "status": "LIVE" if live else "UNVERIFIED" if levels and (duplicate_levels or not uncrossed) else "OBSERVED_UNTIMESTAMPED" if levels else "EMPTY",
        "best_bid_ask_valid": bool(uncrossed),
        "duplicate_level_numbers": duplicate_levels,
        "depth_bid_units": total_bid_qty,
        "depth_ask_units": total_ask_qty,
        "depth_imbalance": round(depth_imbalance, 6) if depth_imbalance is not None else None,
        "microprice_toman": round(microprice, 4) if microprice is not None else None,
        "spread_pct": round(spread_pct, 6) if spread_pct is not None else None,
        "levels": levels,
        "exchange_timestamp": exchange_stamp.isoformat() if exchange_stamp else None,
        "age_seconds": round(age, 1) if age is not None else None,
        "timestamp_quality": "EXCHANGE" if timestamp_valid else "MISSING_OR_STALE",
        "source": "TSETMC BestLimits",
        "source_price_unit": "ریال",
        "display_price_unit": "تومان/واحد",
        "signal_eligible": False,
        "execution_enabled": False,
        "reason": None if live else "ORDER_BOOK_LEVEL_STRUCTURE_INVALID" if duplicate_levels or not uncrossed else "ORDER_BOOK_TIMESTAMP_NOT_VERIFIED_FRESH",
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
        if row.get("canceled") is True:
            cancelled_count += 1
            continue
        if row.get("canceled") is not False:
            unknown_cancel_state += 1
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
            "cancel_state": "NOT_CANCELLED" if row.get("canceled") is False else "UNKNOWN",
        })
    normalized.sort(key=lambda item: item["trade_number"])
    latest = max(stamps) if stamps else None
    age = (now.astimezone(timezone.utc) - latest).total_seconds() if latest else None
    timestamp_valid = age is not None and -30 <= age <= MAX_TRADE_AGE_SECONDS
    status = "LIVE" if normalized and timestamp_valid and not skipped_identity else (
        "UNVERIFIED" if normalized else "EMPTY"
    )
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
    try:
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=False) as client:
            search_response = await client.get(
                f"{API_BASE}/Instrument/GetInstrumentSearch/{SYMBOL}", headers=headers
            )
            search_response.raise_for_status()
            search_payload = search_response.json()
            instrument = _find_ayar_instrument(search_payload)
            if instrument is None:
                return {
                    "status": "UNAVAILABLE", "symbol": "عیار",
                    "instrument_code": None, "order_book": None, "trade_tape": None,
                    "signal_eligible": False, "execution_enabled": False,
                    "reason": "AYAR_INSTRUMENT_IDENTITY_MISSING_OR_AMBIGUOUS",
                }
            ins_code = str(instrument["insCode"])
            book_task = client.get(f"{API_BASE}/BestLimits/{ins_code}", headers=headers)
            trades_task = client.get(f"{API_BASE}/Trade/GetTrade/{ins_code}", headers=headers)
            book_response, trades_response = await asyncio.gather(book_task, trades_task)
            book_response.raise_for_status()
            trades_response.raise_for_status()
            book = normalize_order_book(book_response.json())
            tape = normalize_trade_tape(trades_response.json(), expected_ins_code=ins_code)
            status = "LIVE" if book["status"] == "LIVE" and tape["status"] == "LIVE" else "PARTIAL"
            return {
                "status": status,
                "symbol": "عیار",
                "instrument_name": instrument.get("lVal30"),
                "instrument_code": ins_code,
                "captured_at": datetime.now(timezone.utc).isoformat(),
                "order_book": book,
                "trade_tape": tape,
                "signal_eligible": False,
                "execution_enabled": False,
                "notice": "زمان دریافت سرور، زمان ثبت صرافی/بورس نیست. داده بدون زمان معتبر فقط مشاهده‌ای است و برای سیگنال یا اجرای سفارش استفاده نمی‌شود.",
            }
    except (httpx.HTTPError, ValueError, TypeError):
        return {
            "status": "UNAVAILABLE", "symbol": "عیار",
            "instrument_code": None, "order_book": None, "trade_tape": None,
            "signal_eligible": False, "execution_enabled": False,
            "reason": "TSETMC_MICROSTRUCTURE_PROVIDER_UNREACHABLE_OR_INVALID_RESPONSE",
        }
