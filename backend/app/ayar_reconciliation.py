"""Read-only, fail-closed AYAR quote/NAV/order-book/trade reconciliation.

This module compares caller-supplied, provenance-bearing observations only. It
does not fetch data, certify a provider, infer missing trades, or authorize signals.
All tolerances are explicit policy inputs; no exchange-specific limits are guessed.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import math
from typing import Sequence

from .instrument_identity import InstrumentIdentity, validate_ayar_identity


@dataclass(frozen=True)
class TimedValue:
    source: str
    instrument_id: str
    observed_at: datetime
    value: float
    unit: str


@dataclass(frozen=True)
class BookLevel:
    price: float
    quantity: float


@dataclass(frozen=True)
class OrderBook:
    source: str
    instrument_id: str
    observed_at: datetime
    bids: Sequence[BookLevel]
    asks: Sequence[BookLevel]


@dataclass(frozen=True)
class Trade:
    trade_id: str
    instrument_id: str
    executed_at: datetime
    price: float
    quantity: float


@dataclass(frozen=True)
class DailyTradeSummary:
    source: str
    instrument_id: str
    trading_date: str
    trade_count: int
    volume: float
    value: float


@dataclass(frozen=True)
class ReconciliationPolicy:
    max_observation_age: timedelta
    max_cross_source_skew: timedelta
    max_quote_nav_premium_pct: float
    max_spread_pct: float
    max_trade_volume_difference: float
    max_trade_value_difference: float
    premium_neutral_band_pct: float = 0.3
    premium_trend_min_change_pct: float = 0.1


def _finite_positive(value: float) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value > 0


def _to_toman(value: float, unit: str) -> float | None:
    if not isinstance(unit, str):
        return None
    normalized = unit.strip().upper()
    if normalized in {"IRT", "TOMAN", "T", "تومان"}:
        return float(value)
    if normalized in {"IRR", "RIAL", "ریال"}:
        return float(value) / 10.0
    return None



def summarize_nav_premium_trend(
    history: Sequence[tuple[TimedValue, TimedValue]] | None,
    *,
    instrument_id: str,
    max_cross_source_skew: timedelta,
    now: datetime,
    max_observation_age: timedelta,
    min_change_pct: float = 0.1,
) -> dict:
    """Summarize aligned historical quote-vs-NAV premium observations."""
    blocked = {
        "status": "INSUFFICIENT_HISTORY",
        "trend": "UNAVAILABLE",
        "sample_count": 0,
        "premium_change_percentage_points": None,
        "signal_eligible": False,
        "execution_enabled": False,
    }
    if history is None:
        return blocked
    if (not _aware(now) or not isinstance(max_observation_age, timedelta)
            or max_observation_age < timedelta(0)
            or not isinstance(max_cross_source_skew, timedelta)
            or max_cross_source_skew < timedelta(0)):
        return {**blocked, "status": "BLOCKED", "reason": "NAV_HISTORY_POLICY_OR_NOW_INVALID"}
    if not isinstance(history, (list, tuple)):
        return {**blocked, "status": "BLOCKED", "reason": "NAV_HISTORY_SCHEMA_INVALID"}
    if len(history) < 3:
        return {**blocked, "sample_count": len(history), "reason": "NAV_HISTORY_REQUIRES_THREE_ALIGNED_SAMPLES"}
    if not isinstance(min_change_pct, (int, float)) or isinstance(min_change_pct, bool) or not math.isfinite(min_change_pct) or min_change_pct < 0:
        return {**blocked, "status": "BLOCKED", "reason": "NAV_TREND_THRESHOLD_INVALID"}
    samples = []
    for pair in history:
        if not isinstance(pair, (tuple, list)) or len(pair) != 2:
            return {**blocked, "status": "BLOCKED", "reason": "NAV_HISTORY_ROW_INVALID"}
        quote, nav = pair
        if not isinstance(quote, TimedValue) or not isinstance(nav, TimedValue):
            return {**blocked, "status": "BLOCKED", "reason": "NAV_HISTORY_ROW_INVALID"}
        if (quote.instrument_id != instrument_id or nav.instrument_id != instrument_id
                or not quote.source or not nav.source):
            return {**blocked, "status": "BLOCKED", "reason": "NAV_HISTORY_IDENTITY_OR_SOURCE_INVALID"}
        if not _aware(quote.observed_at) or not _aware(nav.observed_at):
            return {**blocked, "status": "BLOCKED", "reason": "NAV_HISTORY_TIMESTAMP_INVALID"}
        qtime = quote.observed_at.astimezone(timezone.utc)
        ntime = nav.observed_at.astimezone(timezone.utc)
        if abs((qtime - ntime).total_seconds()) > max_cross_source_skew.total_seconds():
            return {**blocked, "status": "BLOCKED", "reason": "NAV_HISTORY_TIME_SKEW_EXCEEDED"}
        sample_time = max(qtime, ntime)
        age = now.astimezone(timezone.utc) - sample_time
        if age < -timedelta(seconds=30) or age > max_observation_age:
            return {**blocked, "status": "BLOCKED", "reason": "NAV_HISTORY_STALE_OR_FUTURE_DATED"}
        qvalue = _to_toman(quote.value, quote.unit) if _finite_positive(quote.value) else None
        nvalue = _to_toman(nav.value, nav.unit) if _finite_positive(nav.value) else None
        if qvalue is None or nvalue is None or not _finite_positive(qvalue) or not _finite_positive(nvalue):
            return {**blocked, "status": "BLOCKED", "reason": "NAV_HISTORY_VALUE_OR_UNIT_INVALID"}
        samples.append((sample_time, qvalue, nvalue, (qvalue / nvalue - 1.0) * 100.0))
    times = [item[0] for item in samples]
    if len(set(times)) != len(times):
        return {**blocked, "status": "BLOCKED", "reason": "NAV_HISTORY_DUPLICATE_TIMESTAMP"}
    if any(times[index] >= times[index + 1] for index in range(len(times) - 1)):
        return {**blocked, "status": "BLOCKED", "reason": "NAV_HISTORY_NOT_CHRONOLOGICAL"}
    premiums = [item[3] for item in samples]
    change = premiums[-1] - premiums[0]
    quote_change = (samples[-1][1] / samples[0][1] - 1.0) * 100.0
    nav_change = (samples[-1][2] / samples[0][2] - 1.0) * 100.0
    span_hours = (times[-1] - times[0]).total_seconds() / 3600.0
    trend = "INCREASING" if change > min_change_pct else "DECREASING" if change < -min_change_pct else "STABLE"
    return {
        "status": "OBSERVED_TREND",
        "trend": trend,
        "sample_count": len(samples),
        "first_premium_pct": round(premiums[0], 6),
        "latest_premium_pct": round(premiums[-1], 6),
        "premium_change_percentage_points": round(change, 6),
        "quote_change_pct": round(quote_change, 6),
        "nav_change_pct": round(nav_change, 6),
        "premium_change_pp_per_hour": round(change / span_hours, 6) if span_hours > 0 else None,
        "threshold_percentage_points": min_change_pct,
        "time_span_seconds": round((times[-1] - times[0]).total_seconds(), 1),
        "notice": "روند بر اساس نمونه‌های تاریخی هم‌زمان قیمت بازار و NAV محاسبه شده؛ به‌تنهایی سیگنال خرید یا فروش نیست.",
        "signal_eligible": False,
        "execution_enabled": False,
    }

def _aware(value: datetime) -> bool:
    return isinstance(value, datetime) and value.tzinfo is not None and value.utcoffset() is not None


def _blocked(reason: str) -> dict:
    return {
        "status": "BLOCKED",
        "decision": "WAIT",
        "reason": reason,
        "signal_eligible": False,
        "execution_enabled": False,
        "entry": None,
        "stop_loss": None,
        "take_profit": None,
    }


def reconcile_ayar_market(
    *,
    identity: InstrumentIdentity | None,
    quote: TimedValue | None,
    nav: TimedValue | None,
    order_book: OrderBook | None,
    trades: Sequence[Trade] | None,
    daily_summary: DailyTradeSummary | None,
    policy: ReconciliationPolicy | None,
    now: datetime,
    nav_history: Sequence[tuple[TimedValue, TimedValue]] | None = None,
) -> dict:
    """Check identity, quote/NAV alignment, book sanity and trade-summary totals."""
    identity_error = validate_ayar_identity(identity)
    if identity_error:
        return _blocked(identity_error)
    if policy is None:
        return _blocked("RECONCILIATION_POLICY_MISSING")
    if not _aware(now):
        return _blocked("EVALUATION_TIME_MUST_BE_TIMEZONE_AWARE")
    limits = (
        policy.max_observation_age, policy.max_cross_source_skew,
    )
    if any(not isinstance(x, timedelta) or x < timedelta(0) for x in limits):
        return _blocked("INVALID_TIME_TOLERANCE_POLICY")
    numeric_limits = (
        policy.max_quote_nav_premium_pct, policy.max_spread_pct,
        policy.max_trade_volume_difference, policy.max_trade_value_difference,
        policy.premium_neutral_band_pct, policy.premium_trend_min_change_pct,
    )
    if any(not isinstance(x, (int, float)) or isinstance(x, bool) or not math.isfinite(x) or x < 0 for x in numeric_limits):
        return _blocked("INVALID_NUMERIC_RECONCILIATION_POLICY")

    required = (quote, nav, order_book, trades, daily_summary)
    if any(item is None for item in required):
        return _blocked("REQUIRED_MARKET_OBSERVATION_MISSING")

    observations = (quote, nav, order_book)
    for item in observations:
        if not isinstance(item.source, str) or not item.source.strip():
            return _blocked("OBSERVATION_SOURCE_MISSING")
        if not isinstance(item.instrument_id, str) or not item.instrument_id.strip():
            return _blocked("OBSERVATION_INSTRUMENT_ID_MISSING")
        if item.instrument_id != quote.instrument_id:
            return _blocked("SOURCE_INSTRUMENT_ID_MISMATCH")
        if not _aware(item.observed_at):
            return _blocked("OBSERVATION_TIMESTAMP_INVALID")
        age = now.astimezone(timezone.utc) - item.observed_at.astimezone(timezone.utc)
        if age < -timedelta(seconds=30) or age > policy.max_observation_age:
            return _blocked("OBSERVATION_STALE_OR_FUTURE_DATED")

    if not _finite_positive(quote.value) or not _finite_positive(nav.value):
        return _blocked("QUOTE_OR_NAV_VALUE_INVALID")
    quote_toman = _to_toman(quote.value, quote.unit)
    nav_toman = _to_toman(nav.value, nav.unit)
    if quote_toman is None or nav_toman is None:
        return _blocked("QUOTE_NAV_UNIT_UNSUPPORTED")
    if not _finite_positive(quote_toman) or not _finite_positive(nav_toman):
        return _blocked("QUOTE_OR_NAV_VALUE_INVALID")
    times = [item.observed_at.astimezone(timezone.utc) for item in observations]
    if max(times) - min(times) > policy.max_cross_source_skew:
        return _blocked("QUOTE_NAV_ORDERBOOK_TIME_SKEW_EXCEEDED")

    premium_pct = (quote_toman / nav_toman - 1.0) * 100.0
    if abs(premium_pct) > policy.max_quote_nav_premium_pct:
        return _blocked("QUOTE_NAV_PREMIUM_OUTSIDE_POLICY")

    if not order_book.bids or not order_book.asks:
        return _blocked("ORDER_BOOK_SIDE_EMPTY")
    for levels in (order_book.bids, order_book.asks):
        for level in levels:
            if not _finite_positive(level.price) or not _finite_positive(level.quantity):
                return _blocked("ORDER_BOOK_LEVEL_INVALID")
    if any(order_book.bids[i].price < order_book.bids[i + 1].price for i in range(len(order_book.bids) - 1)):
        return _blocked("BID_LEVELS_NOT_DESCENDING")
    if any(order_book.asks[i].price > order_book.asks[i + 1].price for i in range(len(order_book.asks) - 1)):
        return _blocked("ASK_LEVELS_NOT_ASCENDING")
    best_bid, best_ask = order_book.bids[0].price, order_book.asks[0].price
    if best_bid >= best_ask:
        return _blocked("ORDER_BOOK_CROSSED_OR_LOCKED")
    mid = (best_bid + best_ask) / 2.0
    spread_pct = (best_ask - best_bid) / mid * 100.0
    if spread_pct > policy.max_spread_pct:
        return _blocked("ORDER_BOOK_SPREAD_OUTSIDE_POLICY")

    if not isinstance(daily_summary.source, str) or not daily_summary.source.strip():
        return _blocked("DAILY_SUMMARY_SOURCE_MISSING")
    if daily_summary.instrument_id != quote.instrument_id:
        return _blocked("DAILY_SUMMARY_INSTRUMENT_ID_MISMATCH")
    if daily_summary.trade_count < 0 or isinstance(daily_summary.trade_count, bool):
        return _blocked("DAILY_SUMMARY_COUNT_INVALID")
    if not _finite_positive(daily_summary.volume) or not _finite_positive(daily_summary.value):
        return _blocked("DAILY_SUMMARY_TOTALS_INVALID")
    rows = list(trades)
    ids = [trade.trade_id for trade in rows]
    if any(not isinstance(x, str) or not x.strip() for x in ids):
        return _blocked("TRADE_ID_MISSING")
    if len(ids) != len(set(ids)):
        return _blocked("DUPLICATE_TRADE_ID")
    volume = 0.0
    value = 0.0
    for trade in rows:
        if trade.instrument_id != quote.instrument_id:
            return _blocked("TRADE_INSTRUMENT_ID_MISMATCH")
        if not _aware(trade.executed_at):
            return _blocked("TRADE_TIMESTAMP_INVALID")
        if not _finite_positive(trade.price) or not _finite_positive(trade.quantity):
            return _blocked("TRADE_VALUE_INVALID")
        volume += trade.quantity
        value += trade.price * trade.quantity
    if len(rows) != daily_summary.trade_count:
        return _blocked("DAILY_TRADE_COUNT_MISMATCH")
    if abs(volume - daily_summary.volume) > policy.max_trade_volume_difference:
        return _blocked("DAILY_TRADE_VOLUME_MISMATCH")
    if abs(value - daily_summary.value) > policy.max_trade_value_difference:
        return _blocked("DAILY_TRADE_VALUE_MISMATCH")

    premium_trend = summarize_nav_premium_trend(
        nav_history, instrument_id=quote.instrument_id,
        max_cross_source_skew=policy.max_cross_source_skew,
        min_change_pct=policy.premium_trend_min_change_pct,
        now=now,
        max_observation_age=policy.max_observation_age,
    )
    premium_band = policy.premium_neutral_band_pct
    premium_state = (
        "NEAR_NAV" if abs(premium_pct) <= premium_band
        else "PREMIUM" if premium_pct > 0 else "DISCOUNT"
    )
    return {
        "status": "RECONCILED_SHAPE_ONLY",
        "decision": "WAIT",
        "reason": "Observations reconcile within the supplied policy; provider authority, exchange completeness, session status, fees, slippage and strategy validation remain separate blockers.",
        "quote_nav_premium_pct": round(premium_pct, 6),
        "quote_nav_discount_pct": round(-premium_pct, 6),
        "quote_nav_state": premium_state,
        "premium_neutral_band_pct": premium_band,
        "quote_toman": round(quote_toman, 4),
        "nav_fair_value_toman": round(nav_toman, 4),
        "quote_minus_nav_toman": round(quote_toman - nav_toman, 4),
        "nav_premium_trend": premium_trend,
        "order_book_spread_pct": round(spread_pct, 6),
        "trades_reconciled": len(rows),
        "trade_volume": volume,
        "trade_value": value,
        "signal_eligible": False,
        "execution_enabled": False,
        "entry": None,
        "stop_loss": None,
        "take_profit": None,
    }
