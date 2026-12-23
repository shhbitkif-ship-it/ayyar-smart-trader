"""Read-only AYAR order-book/trade-tape diagnostics; never a signal source."""
from __future__ import annotations

from datetime import datetime, timezone
import math

from .data_integrity import AYAR_INSCODE, AYAR_SYMBOL


def analyze_ayar_microstructure(snapshot: dict, *, now: datetime | None = None,
                                max_age_seconds: int = 180) -> dict:
    base = {
        "agent_id": "microstructure_analyst",
        "agent_version": "0.1.0",
        "instrument": AYAR_SYMBOL,
        "candidate": "WAIT",
        "signal_eligible": False,
        "execution_enabled": False,
    }
    if isinstance(max_age_seconds, bool) or not isinstance(max_age_seconds, int) or not 1 <= max_age_seconds <= 180:
        return {**base, "status": "INVALID", "blockers": ["MAX_AGE_POLICY_INVALID"]}
    if not isinstance(snapshot, dict):
        return {**base, "status": "INVALID", "blockers": ["SNAPSHOT_NOT_OBJECT"]}
    if snapshot.get("symbol") != AYAR_SYMBOL or str(snapshot.get("instrument_code")) != AYAR_INSCODE:
        return {**base, "status": "BLOCKED", "blockers": ["AYAR_INSTRUMENT_IDENTITY_NOT_VERIFIED"]}
    if snapshot.get("status") != "LIVE":
        return {**base, "status": "NOT_LIVE", "blockers": ["MICROSTRUCTURE_SNAPSHOT_NOT_LIVE"]}
    price_unit = snapshot.get("price_unit")
    if price_unit not in {"IRR_PER_UNIT", "TOMAN_PER_UNIT"}:
        return {**base, "status": "BLOCKED", "blockers": ["PRICE_UNIT_NOT_EXPLICITLY_VERIFIED"]}
    book = snapshot.get("order_book")
    tape = snapshot.get("trade_tape")
    if not isinstance(book, dict) or not isinstance(tape, dict):
        return {**base, "status": "INVALID", "blockers": ["ORDER_BOOK_OR_TRADE_TAPE_MISSING"]}
    if book.get("status") != "LIVE" or tape.get("status") != "LIVE":
        return {**base, "status": "NOT_LIVE", "blockers": ["BOOK_AND_TAPE_MUST_BOTH_BE_LIVE"]}
    if book.get("timestamp_quality") != "EXCHANGE" or tape.get("timestamp_quality") != "EXCHANGE":
        return {**base, "status": "BLOCKED", "blockers": ["EXCHANGE_TIMESTAMPS_NOT_VERIFIED"]}
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None or now.utcoffset() is None:
        return {**base, "status": "INVALID", "blockers": ["AUDIT_CLOCK_NOT_TIMEZONE_AWARE"]}
    levels = book.get("levels")
    trades = tape.get("trades")
    if not isinstance(levels, list) or not levels or not isinstance(trades, list) or not trades:
        return {**base, "status": "INSUFFICIENT_DATA", "blockers": ["BOOK_DEPTH_OR_TRADE_TAPE_EMPTY"]}

    bids, asks = [], []
    for row in levels:
        if not isinstance(row, dict):
            return {**base, "status": "INVALID", "blockers": ["ORDER_BOOK_LEVEL_INVALID"]}
        bp, bv, ap, av = (row.get("bid_price"), row.get("bid_volume_units"),
                          row.get("ask_price"), row.get("ask_volume_units"))
        for value in (bp, bv, ap, av):
            if value is not None and (isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0):
                return {**base, "status": "INVALID", "blockers": ["ORDER_BOOK_NUMERIC_VALUE_INVALID"]}
        if bp and bv is not None and bv > 0: bids.append((float(bp), float(bv)))
        if ap and av is not None and av > 0: asks.append((float(ap), float(av)))
    if not bids or not asks:
        return {**base, "status": "INSUFFICIENT_DATA", "blockers": ["TWO_SIDED_ORDER_BOOK_REQUIRED"]}
    best_bid = max(price for price, _ in bids)
    best_ask = min(price for price, _ in asks)
    if best_ask <= best_bid:
        return {**base, "status": "INVALID", "blockers": ["CROSSED_OR_LOCKED_ORDER_BOOK"]}
    bid_depth = sum(volume for _, volume in bids)
    ask_depth = sum(volume for _, volume in asks)
    total_depth = bid_depth + ask_depth
    spread = best_ask - best_bid
    mid = (best_ask + best_bid) / 2

    latest_stamp = tape.get("exchange_timestamp")
    book_stamp = book.get("exchange_timestamp")
    try:
        trade_time = datetime.fromisoformat(latest_stamp.replace("Z", "+00:00"))
        book_time = datetime.fromisoformat(book_stamp.replace("Z", "+00:00"))
        if trade_time.tzinfo is None or book_time.tzinfo is None:
            raise ValueError("timestamps must be timezone aware")
        trade_age = (now.astimezone(timezone.utc) - trade_time.astimezone(timezone.utc)).total_seconds()
        book_age = (now.astimezone(timezone.utc) - book_time.astimezone(timezone.utc)).total_seconds()
    except (AttributeError, TypeError, ValueError):
        return {**base, "status": "INVALID", "blockers": ["EXCHANGE_TIMESTAMP_INVALID"]}
    if min(trade_age, book_age) < -30 or max(trade_age, book_age) > max_age_seconds:
        return {**base, "status": "STALE", "blockers": ["ORDER_BOOK_OR_TRADE_TAPE_STALE"]}

    previous_trade_time = None
    for trade in trades:
        if not isinstance(trade, dict):
            return {**base, "status": "INVALID", "blockers": ["TRADE_TAPE_ROW_INVALID"]}
        price, volume = trade.get("price_per_unit"), trade.get("volume_units")
        if any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or v <= 0 for v in (price, volume)):
            return {**base, "status": "INVALID", "blockers": ["TRADE_TAPE_NUMERIC_VALUE_INVALID"]}
        if trade.get("cancel_state") != "NOT_CANCELLED":
            return {**base, "status": "BLOCKED", "blockers": ["TRADE_CANCEL_STATE_UNVERIFIED"]}
        try:
            raw_stamp = trade.get("exchange_timestamp")
            trade_stamp = datetime.fromisoformat(raw_stamp.replace("Z", "+00:00"))
            if trade_stamp.tzinfo is None or trade_stamp.utcoffset() is None:
                raise ValueError("trade timestamp must be timezone aware")
            trade_stamp = trade_stamp.astimezone(timezone.utc)
        except (AttributeError, TypeError, ValueError):
            return {**base, "status": "INVALID", "blockers": ["TRADE_ROW_EXCHANGE_TIMESTAMP_INVALID"]}
        if previous_trade_time is not None and trade_stamp < previous_trade_time:
            return {**base, "status": "INVALID", "blockers": ["TRADE_TAPE_CHRONOLOGY_INVALID"]}
        previous_trade_time = trade_stamp
        row_age = (now.astimezone(timezone.utc) - trade_stamp).total_seconds()
        if row_age < -30 or row_age > max_age_seconds:
            return {**base, "status": "STALE", "blockers": ["TRADE_ROW_STALE_OR_FUTURE"]}

    imbalance = (bid_depth - ask_depth) / total_depth if total_depth else 0.0
    return {
        **base,
        "status": "OBSERVATION_ONLY",
        "blockers": ["MICROSTRUCTURE_FEATURES_NOT_VALIDATED_FOR_SIGNALING"],
        "features": {
            "price_unit": price_unit,
            "best_bid": best_bid,
            "best_ask": best_ask,
            "mid_price": mid,
            "spread": spread,
            "spread_bps": spread / mid * 10000,
            "bid_depth_units": bid_depth,
            "ask_depth_units": ask_depth,
            "depth_imbalance": imbalance,
            "trade_count_observed": len(trades),
            "book_age_seconds": book_age,
            "trade_tape_age_seconds": trade_age,
        },
        "explanation": "Order-book depth and tape are descriptive only; no aggressor, fill, or directional signal is inferred.",
    }
