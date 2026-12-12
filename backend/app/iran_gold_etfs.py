"""Read-only cross-fund context for Iranian gold ETFs.

The configured ticker basket is a discovery shortlist, not a claim that it is
the complete gold-fund universe. Each result must pass exact TSETMC identity,
quote timestamp, unit, and trading-state checks. No result is signal-eligible.
"""
from __future__ import annotations

import asyncio
import time
from datetime import datetime, timezone
from urllib.parse import quote

import httpx

from .tsetmc_ayar import API_BASE, USER_AGENT, _date_time_stamp, _positive_number

# Known candidate tickers; exact TSETMC identity is re-verified on every refresh.
# New symbols should be added only after confirming that the instrument is a gold ETF.
GOLD_ETF_CANDIDATES = ("عیار", "طلا", "گوهر", "زر", "مثقال", "آلتون", "کهربا")
GOLD_NAME_MARKERS = ("طلا", "شمش", "مثقال", "زر", "گوهر", "کهربا", "عیار")
MAX_AGE_SECONDS = 180
MAX_FUTURE_SKEW_SECONDS = 30
CACHE_SECONDS = 20
_cache: dict | None = None
_cache_at = 0.0


def _find_exact_gold_etf(search_payload: dict, ticker: str) -> dict | None:
    rows = search_payload.get("instrumentSearch") if isinstance(search_payload, dict) else None
    if not isinstance(rows, list):
        return None
    matches = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        name = row.get("lVal30")
        code = row.get("insCode")
        if (
            row.get("lVal18AFC") == ticker
            and isinstance(name, str)
            and "صندوق" in name
            and any(marker in name for marker in GOLD_NAME_MARKERS)
            and isinstance(code, (str, int))
            and str(code).isdigit()
        ):
            matches.append(row)
    return matches[0] if len(matches) == 1 else None


def normalize_gold_etf_quote(ticker: str, search_payload: dict,
                              quote_payload: dict,
                              now: datetime | None = None) -> dict:
    instrument = _find_exact_gold_etf(search_payload, ticker)
    base = {
        "symbol": ticker,
        "status": "UNAVAILABLE",
        "price": None,
        "close_price": None,
        "change_pct": None,
        "unit": "تومان/واحد",
        "source": "TSETMC",
        "timestamp": None,
        "signal_eligible": False,
        "execution_enabled": False,
    }
    if instrument is None:
        return {**base, "reason": "GOLD_ETF_IDENTITY_MISSING_OR_AMBIGUOUS"}

    body = quote_payload.get("closingPriceInfo") if isinstance(quote_payload, dict) else None
    if not isinstance(body, dict) or str(body.get("insCode", "")) != str(instrument["insCode"]):
        return {**base, "name": instrument.get("lVal30"),
                "reason": "QUOTE_INSTRUMENT_CODE_MISMATCH"}

    last_rial = _positive_number(body.get("pDrCotVal"))
    close_rial = _positive_number(body.get("pClosing"))
    previous_rial = _positive_number(body.get("priceYesterday") or body.get("py"))
    stamp = _date_time_stamp(
        body.get("finalLastDate") or body.get("dEven"),
        body.get("lastHEven") or body.get("hEven"),
    )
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
        last_rial is not None and stamp is not None and age is not None
        and -MAX_FUTURE_SKEW_SECONDS <= age <= MAX_AGE_SECONDS
    )
    status = (
        "LIVE" if fresh and state_allowed
        else "MARKET_NOT_TRADABLE" if fresh and state_known and not state_allowed
        else "STALE" if last_rial is not None
        else "UNAVAILABLE"
    )
    change_pct = (
        round((close_rial / previous_rial - 1) * 100, 3)
        if close_rial is not None and previous_rial is not None else None
    )
    return {
        **base,
        "name": instrument.get("lVal30"),
        "instrument_code": str(instrument["insCode"]),
        "status": status,
        "price": round(last_rial / 10, 2) if status == "LIVE" else None,
        "close_price": round(close_rial / 10, 2) if close_rial is not None else None,
        "change_pct": change_pct,
        "timestamp": stamp.isoformat() if stamp else None,
        "age_seconds": round(age, 1) if age is not None else None,
        "market_state": state_title if state_known else "UNKNOWN",
        "source_price_unit": "ریال",
        "reason": None if status == "LIVE" else "QUOTE_STALE_INVALID_OR_MARKET_NOT_TRADABLE",
    }


async def _fetch_one(client: httpx.AsyncClient, ticker: str) -> dict:
    headers = {"Accept": "application/json", "User-Agent": USER_AGENT}
    try:
        search_response = await client.get(
            f"{API_BASE}/Instrument/GetInstrumentSearch/{quote(ticker, safe='')}",
            headers=headers,
        )
        search_response.raise_for_status()
        search_payload = search_response.json()
        instrument = _find_exact_gold_etf(search_payload, ticker)
        if instrument is None:
            return normalize_gold_etf_quote(ticker, search_payload, {}, None)
        quote_response = await client.get(
            f"{API_BASE}/ClosingPrice/GetClosingPriceInfo/{instrument['insCode']}",
            headers=headers,
        )
        quote_response.raise_for_status()
        return normalize_gold_etf_quote(ticker, search_payload, quote_response.json())
    except (httpx.HTTPError, ValueError, TypeError):
        return {
            "symbol": ticker, "status": "UNAVAILABLE", "price": None,
            "close_price": None, "change_pct": None, "unit": "تومان/واحد",
            "source": "TSETMC", "timestamp": None,
            "signal_eligible": False, "execution_enabled": False,
            "reason": "TSETMC_PROVIDER_UNREACHABLE_OR_INVALID_RESPONSE",
        }


async def fetch_iran_gold_etfs() -> dict:
    """Fetch a small, rate-limited basket of candidate Iranian gold ETFs."""
    global _cache, _cache_at
    now_mono = time.monotonic()
    if _cache is not None and now_mono - _cache_at < CACHE_SECONDS:
        refreshed = dict(_cache)
        refreshed_quotes = []
        now = datetime.now(timezone.utc)
        for original in _cache.get("quotes", []):
            item = dict(original)
            stamp_text = item.get("timestamp")
            try:
                stamp = datetime.fromisoformat(stamp_text) if isinstance(stamp_text, str) else None
            except ValueError:
                stamp = None
            age = (now - stamp.astimezone(timezone.utc)).total_seconds() if stamp else None
            if age is None or age < -MAX_FUTURE_SKEW_SECONDS or age > MAX_AGE_SECONDS:
                item["status"] = "STALE"
                item["price"] = None
                item["reason"] = "CACHED_QUOTE_BECAME_STALE"
                item["age_seconds"] = round(age, 1) if age is not None else None
            refreshed_quotes.append(item)
        refreshed["quotes"] = refreshed_quotes
        live_count = sum(q.get("status") == "LIVE" for q in refreshed_quotes)
        refreshed["live_count"] = live_count
        refreshed["status"] = "LIVE" if live_count == len(refreshed_quotes) and live_count else "PARTIAL" if live_count else "UNAVAILABLE"
        return refreshed
    timeout = httpx.Timeout(8.0, connect=4.0)
    semaphore = asyncio.Semaphore(2)

    async def limited(client, ticker):
        async with semaphore:
            return await _fetch_one(client, ticker)

    try:
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=False) as client:
            quotes = await asyncio.gather(
                *(limited(client, ticker) for ticker in GOLD_ETF_CANDIDATES)
            )
        live_count = sum(q["status"] == "LIVE" for q in quotes)
        status = "LIVE" if live_count == len(quotes) else "PARTIAL" if live_count else "UNAVAILABLE"
        result = {
            "status": status,
            "as_of": datetime.now(timezone.utc).isoformat(),
            "source": "TSETMC",
            "configured_candidate_count": len(GOLD_ETF_CANDIDATES),
            "live_count": live_count,
            "quotes": quotes,
            "universe_complete": False,
            "signal_eligible": False,
            "execution_enabled": False,
            "notice": (
                "این فهرست، سبد اولیه نمادهای نامزد است و فهرست کامل صندوق‌های طلا نیست. "
                "هر نماد فقط پس از تطبیق دقیق هویت و تازگی مظنه نمایش داده می‌شود. "
                "این داده‌ها به‌تنهایی مجوز صدور سیگنال نیستند."
            ),
        }
    except Exception:
        result = {
            "status": "UNAVAILABLE",
            "as_of": datetime.now(timezone.utc).isoformat(),
            "source": "TSETMC",
            "configured_candidate_count": len(GOLD_ETF_CANDIDATES),
            "live_count": 0,
            "quotes": [],
            "universe_complete": False,
            "signal_eligible": False,
            "execution_enabled": False,
            "notice": "TSETMC در دسترس نیست؛ هیچ قیمت ساختگی تولید نشده است.",
        }
    _cache, _cache_at = result, now_mono
    return result
