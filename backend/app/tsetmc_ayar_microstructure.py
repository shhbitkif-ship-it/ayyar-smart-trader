"""Read-only Ayar ETF order-book and trade tape diagnostics.

The TSETMC endpoints are unofficial. This module exposes observed data only;
it does not infer order aggressor, queue position, executable fills, or signals.
"""
from __future__ import annotations

import asyncio
import math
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
            "signal_eligible": False, "execution_enabled": False,
        }
    now = now or datetime.now(timezone.utc)
    if not isinstance(now, datetime) or now.tzinfo is None or now.utcoffset() is None:
        return {
            "status": "UNVERIFIED", "levels": [], "exchange_timestamp": None,
            "timestamp_quality": "INVALID_EVALUATION_TIME",
            "reason": "EVALUATION_TIME_MUST_BE_TIMEZONE_AWARE",
            "signal_eligible": False, "execution_enabled": False,
        }
    levels = []
    stamps = []
    missing_timestamp_count = 0
    stale_or_future_timestamp_count = 0
    fresh_timestamp_count = 0
    invalid_level_number_count = 0
    for row in rows:
        level_no = row.get("number")
        if isinstance(level_no, bool) or not isinstance(level_no, int) or not 1 <= level_no <= 5:
            invalid_level_number_count += 1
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
        if stamp is None:
            missing_timestamp_count += 1
            continue
        age = (now.astimezone(timezone.utc) - stamp.astimezone(timezone.utc)).total_seconds()
        if age < -30 or age > MAX_TRADE_AGE_SECONDS:
            stale_or_future_timestamp_count += 1
        else:
            fresh_timestamp_count += 1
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
    age = (now.astimezone(timezone.utc) - exchange_stamp.astimezone(timezone.utc)).total_seconds() if exchange_stamp else None
    timestamp_valid = (
        bool(levels) and missing_timestamp_count == 0
        and stale_or_future_timestamp_count == 0
        and len(stamps) == len(levels)
    )
    live = (
        bool(levels) and not duplicate_levels and invalid_level_number_count == 0
        and uncrossed and timestamp_valid
    )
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
    structure_valid = not duplicate_levels and invalid_level_number_count == 0 and bool(uncrossed)
    if live:
        reason = None
    elif invalid_level_number_count:
        reason = "ORDER_BOOK_LEVEL_NUMBER_INVALID"
    elif not structure_valid:
        reason = "ORDER_BOOK_LEVEL_STRUCTURE_INVALID"
    elif missing_timestamp_count:
        reason = "ORDER_BOOK_LEVEL_TIMESTAMP_MISSING"
    else:
        reason = "ORDER_BOOK_TIMESTAMP_NOT_VERIFIED_FRESH"
    return {
        "status": "LIVE" if live else "UNVERIFIED" if (levels or invalid_level_number_count) and not structure_valid else "OBSERVED_UNTIMESTAMPED" if levels else "EMPTY",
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
        "missing_level_timestamp_count": missing_timestamp_count,
        "stale_or_future_level_timestamp_count": stale_or_future_timestamp_count,
        "invalid_level_number_count": invalid_level_number_count,
        "timestamp_quality": (
            "EXCHANGE" if timestamp_valid
            else "MISSING_OR_STALE_OR_INCOMPLETE" if fresh_timestamp_count > 0
            else "MISSING_OR_STALE"
        ),
        "source": "TSETMC BestLimits",
        "source_price_unit": "ریال",
        "display_price_unit": "تومان/واحد",
        "signal_eligible": False,
        "execution_enabled": False,
        "reason": reason,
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
    if not isinstance(expected_ins_code, str) or not expected_ins_code.strip():
        return {
            "status": "UNVERIFIED", "trades": [], "exchange_timestamp": None,
            "reason": "EXPECTED_INSTRUMENT_ID_MISSING", "signal_eligible": False,
            "execution_enabled": False,
        }
    now = now or datetime.now(timezone.utc)
    if not isinstance(now, datetime) or now.tzinfo is None or now.utcoffset() is None:
        return {
            "status": "UNVERIFIED", "trades": [], "exchange_timestamp": None,
            "reason": "EVALUATION_TIME_MUST_BE_TIMEZONE_AWARE",
            "signal_eligible": False, "execution_enabled": False,
        }
    normalized = []
    stamps = []
    skipped_identity = 0
    skipped_invalid = 0
    cancelled_count = 0
    unknown_cancel_state = 0
    missing_identity = 0
    missing_timestamp = 0
    stale_or_future_timestamp = 0
    duplicate_trade_numbers = 0
    seen_trade_numbers = set()
    for row in rows:
        row_code = row.get("insCode")
        if row_code is None or not str(row_code).strip():
            missing_identity += 1
            continue
        if str(row_code) != expected_ins_code:
            skipped_identity += 1
            continue
        if row.get("canceled") is True:
            cancelled_count += 1
            continue
        if row.get("canceled") is not False:
            unknown_cancel_state += 1
            continue
        price = _number(row, "pTran")
        volume = _number(row, "qTitTran")
        trade_no = row.get("nTran")
        if (price is None or volume is None or isinstance(trade_no, bool)
                or not isinstance(trade_no, int) or trade_no < 0):
            skipped_invalid += 1
            continue
        if trade_no in seen_trade_numbers:
            duplicate_trade_numbers += 1
            continue
        seen_trade_numbers.add(trade_no)
        stamp = _date_time_stamp(row.get("dEven"), row.get("hEven"))
        if stamp is None:
            missing_timestamp += 1
            continue
        age = (now.astimezone(timezone.utc) - stamp.astimezone(timezone.utc)).total_seconds()
        if age < -30 or age > MAX_TRADE_AGE_SECONDS:
            stale_or_future_timestamp += 1
            continue
        stamps.append(stamp)
        normalized.append({
            "trade_number": trade_no,
            "timestamp": stamp.isoformat(),
            "time_hhmmss": row.get("hEven") if isinstance(row.get("hEven"), int) else None,
            "price_toman_per_unit": round(price / 10, 2),
            "volume_units": volume,
            "cancel_state": "NOT_CANCELLED",
        })
    normalized.sort(key=lambda item: item["trade_number"])
    latest = max(stamps) if stamps else None
    age = (now.astimezone(timezone.utc) - latest.astimezone(timezone.utc)).total_seconds() if latest else None
    integrity_ok = not any((
        skipped_identity, skipped_invalid, unknown_cancel_state, missing_identity,
        missing_timestamp, stale_or_future_timestamp, duplicate_trade_numbers,
    ))
    live = bool(normalized) and integrity_ok
    if live:
        reason = None
    elif missing_identity:
        reason = "TRADE_TAPE_INSTRUMENT_ID_MISSING"
    elif skipped_identity:
        reason = "TRADE_TAPE_INSTRUMENT_ID_MISMATCH"
    elif unknown_cancel_state:
        reason = "TRADE_CANCEL_STATE_UNVERIFIED"
    elif duplicate_trade_numbers:
        reason = "DUPLICATE_TRADE_NUMBER"
    elif missing_timestamp:
        reason = "TRADE_TIMESTAMP_MISSING"
    elif stale_or_future_timestamp:
        reason = "TRADE_TIMESTAMP_STALE_OR_FUTURE"
    elif skipped_invalid:
        reason = "TRADE_ROW_INVALID"
    else:
        reason = "NO_VALID_NONCANCELLED_TRADES"
    return {
        "status": "LIVE" if live else "UNVERIFIED" if normalized or rows else "EMPTY",
        "trades": normalized[-30:],
        "exchange_timestamp": latest.isoformat() if latest else None,
        "age_seconds": round(age, 1) if age is not None else None,
        "timestamp_quality": "EXCHANGE" if live else "MISSING_OR_STALE_OR_INCOMPLETE",
        "returned_count": len(rows),
        "accepted_count": len(normalized),
        "cancelled_count": cancelled_count,
        "unknown_cancel_state_count": unknown_cancel_state,
        "missing_identity_count": missing_identity,
        "skipped_identity_mismatch_count": skipped_identity,
        "skipped_invalid_count": skipped_invalid,
        "missing_timestamp_count": missing_timestamp,
        "stale_or_future_timestamp_count": stale_or_future_timestamp,
        "duplicate_trade_number_count": duplicate_trade_numbers,
        "source": "TSETMC Trade",
        "source_price_unit": "ریال",
        "display_price_unit": "تومان/واحد",
        "signal_eligible": False,
        "execution_enabled": False,
        "reason": reason,
    }




def summarize_order_book_depth(book: dict) -> dict:
    """Expose visible displayed depth as diagnostics, not executed buy/sell flow."""
    blocked = {
        "status": "BLOCKED",
        "reason": "ORDER_BOOK_NOT_VERIFIED_LIVE",
        "sample_scope": "VISIBLE_TOP_5_LEVELS",
        "aggressor_side_available": False,
        "buy_sell_pressure": "UNAVAILABLE",
        "signal_eligible": False,
        "execution_enabled": False,
    }
    if not isinstance(book, dict) or book.get("status") != "LIVE":
        return blocked
    levels = book.get("levels")
    if not isinstance(levels, list) or not levels or len(levels) > 5:
        return {**blocked, "reason": "ORDER_BOOK_LEVELS_INVALID"}
    parsed = []
    seen = set()
    for item in levels:
        if not isinstance(item, dict):
            return {**blocked, "reason": "ORDER_BOOK_LEVEL_ROW_INVALID"}
        level = item.get("level")
        bid = item.get("bid_price_toman")
        ask = item.get("ask_price_toman")
        bid_qty = item.get("bid_volume_units")
        ask_qty = item.get("ask_volume_units")
        if (isinstance(level, bool) or not isinstance(level, int) or not 1 <= level <= 5
                or level in seen or not _finite_positive(bid)
                or not _finite_positive(ask) or not _finite_positive(bid_qty)
                or not _finite_positive(ask_qty) or bid >= ask):
            return {**blocked, "reason": "ORDER_BOOK_LEVEL_ROW_INVALID"}
        seen.add(level)
        parsed.append((level, float(bid), float(bid_qty), float(ask), float(ask_qty)))
    parsed.sort(key=lambda row: row[0])
    best = next((row for row in parsed if row[0] == 1), None)
    if best is None:
        return {**blocked, "reason": "ORDER_BOOK_BEST_LEVEL_MISSING"}
    bid_depth = sum(row[2] for row in parsed)
    ask_depth = sum(row[4] for row in parsed)
    combined = bid_depth + ask_depth
    imbalance = (bid_depth - ask_depth) / combined if combined else None
    top_bid_qty, top_ask_qty = best[2], best[4]
    top_total = top_bid_qty + top_ask_qty
    top_imbalance = (top_bid_qty - top_ask_qty) / top_total if top_total else None
    spread = (best[3] - best[1]) / ((best[3] + best[1]) / 2) * 100
    microprice = (best[3] * top_bid_qty + best[1] * top_ask_qty) / top_total
    return {
        "status": "OBSERVED_DEPTH",
        "sample_scope": "VISIBLE_TOP_5_LEVELS",
        "level_count": len(parsed),
        "bid_displayed_depth_units": round(bid_depth, 4),
        "ask_displayed_depth_units": round(ask_depth, 4),
        "depth_imbalance": round(imbalance, 6),
        "best_level_bid_ask_imbalance": round(top_imbalance, 6),
        "spread_pct": round(spread, 6),
        "microprice_toman": round(microprice, 4),
        "best_bid_toman": best[1],
        "best_ask_toman": best[3],
        "aggressor_side_available": False,
        "buy_sell_pressure": "UNAVAILABLE",
        "notice": "عمق سفارشات فقط سفارش‌های نمایش‌داده‌شده است؛ سفارش قابل‌لغو است و معادل معامله انجام‌شده یا فشار قطعی خریدوفروش نیست.",
        "signal_eligible": False,
        "execution_enabled": False,
    }

def _finite_positive(value) -> bool:
    return (
        isinstance(value, (int, float)) and not isinstance(value, bool)
        and math.isfinite(value) and value > 0
    )


def summarize_trade_tape_activity(tape: dict) -> dict:
    """Summarize only the returned recent tape sample; never infer aggressor side."""
    blocked = {
        "status": "BLOCKED",
        "reason": "TRADE_TAPE_NOT_VERIFIED_LIVE",
        "sample_scope": "LATEST_30_TRADES_ONLY",
        "full_session_completeness": False,
        "aggressor_side_available": False,
        "buy_sell_pressure": "UNAVAILABLE",
        "signal_eligible": False,
        "execution_enabled": False,
    }
    if not isinstance(tape, dict) or tape.get("status") != "LIVE":
        return blocked
    trades = tape.get("trades")
    if not isinstance(trades, list) or not trades or len(trades) > 30:
        return {**blocked, "reason": "TRADE_TAPE_SAMPLE_INVALID"}
    parsed = []
    seen = set()
    for item in trades:
        if not isinstance(item, dict):
            return {**blocked, "reason": "TRADE_TAPE_ROW_INVALID"}
        trade_no = item.get("trade_number")
        price = item.get("price_toman_per_unit")
        volume = item.get("volume_units")
        stamp_text = item.get("timestamp")
        if (isinstance(trade_no, bool) or not isinstance(trade_no, int)
                or trade_no < 0 or trade_no in seen
                or not _finite_positive(price) or not _finite_positive(volume)
                or not isinstance(stamp_text, str)):
            return {**blocked, "reason": "TRADE_TAPE_ROW_INVALID"}
        try:
            stamp = datetime.fromisoformat(stamp_text)
        except ValueError:
            return {**blocked, "reason": "TRADE_TAPE_TIMESTAMP_INVALID"}
        if stamp.tzinfo is None or stamp.utcoffset() is None:
            return {**blocked, "reason": "TRADE_TAPE_TIMESTAMP_INVALID"}
        seen.add(trade_no)
        parsed.append((trade_no, stamp.astimezone(timezone.utc), float(price), float(volume)))
    parsed.sort(key=lambda row: row[0])
    if any(parsed[i][1] > parsed[i + 1][1] for i in range(len(parsed) - 1)):
        return {**blocked, "reason": "TRADE_TAPE_TIME_ORDER_CONFLICT"}
    volumes = [row[3] for row in parsed]
    prices = [row[2] for row in parsed]
    total_volume = sum(volumes)
    turnover = sum(row[2] * row[3] for row in parsed)
    gaps = [(parsed[i + 1][1] - parsed[i][1]).total_seconds() for i in range(len(parsed) - 1)]
    ordered_gaps = sorted(gaps)
    median_gap = None
    if ordered_gaps:
        middle = len(ordered_gaps) // 2
        median_gap = ordered_gaps[middle] if len(ordered_gaps) % 2 else (ordered_gaps[middle - 1] + ordered_gaps[middle]) / 2
    ordered_sizes = sorted(volumes)
    middle = len(ordered_sizes) // 2
    median_size = ordered_sizes[middle] if len(ordered_sizes) % 2 else (ordered_sizes[middle - 1] + ordered_sizes[middle]) / 2
    price_return = ((prices[-1] / prices[0]) - 1) * 100
    return {
        "status": "OBSERVED_SAMPLE",
        "sample_scope": "LATEST_30_TRADES_ONLY",
        "sample_count": len(parsed),
        "first_trade_timestamp": parsed[0][1].isoformat(),
        "last_trade_timestamp": parsed[-1][1].isoformat(),
        "total_sample_volume_units": total_volume,
        "sample_turnover_toman": round(turnover, 2),
        "sample_vwap_toman": round(turnover / total_volume, 4),
        "mean_trade_size_units": round(total_volume / len(parsed), 4),
        "median_trade_size_units": median_size,
        "median_inter_trade_gap_seconds": median_gap,
        "sample_price_change_pct": round(price_return, 6),
        "sample_low_toman": min(prices),
        "sample_high_toman": max(prices),
        "largest_trade_volume_share_pct": round(max(volumes) / total_volume * 100, 4),
        "full_session_completeness": False,
        "aggressor_side_available": False,
        "buy_sell_pressure": "UNAVAILABLE",
        "notice": "این شاخص‌ها فقط خلاصه ۳۰ معامله اخیرِ دریافتی‌اند؛ حجم روزانه یا فشار خرید/فروش را اثبات نمی‌کنند.",
        "signal_eligible": False,
        "execution_enabled": False,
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
