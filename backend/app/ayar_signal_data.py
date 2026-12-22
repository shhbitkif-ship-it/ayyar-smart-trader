"""Fail-closed, read-only AYAR signal data pipeline built from TSETMC executed trades."""
from __future__ import annotations
from datetime import datetime, timezone
from urllib.parse import quote
from zoneinfo import ZoneInfo
import httpx
from .tsetmc_ayar import _find_ayar_instrument, normalize_ayar_quote, USER_AGENT, API_BASE
from .tsetmc_trade_candles import _clock, _reconcile_unique_transaction_numbers, aggregate_trade_candles

TEHRAN = ZoneInfo("Asia/Tehran")

async def fetch_verified_ayar_signal_candles(timeframe: str) -> dict:
    """Return completed AYAR candles only after strict daily trade reconciliation."""
    if timeframe != "1m":
        return _blocked("AYAR_SIGNAL_TIMEFRAME_NOT_APPROVED")
    headers = {"Accept":"application/json","User-Agent":USER_AGENT,
               "Referer":"https://www.tsetmc.com/","Origin":"https://www.tsetmc.com"}
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(8.0, connect=4.0),
                                     follow_redirects=False) as client:
            response = await client.get(
                f"{API_BASE}/Instrument/GetInstrumentSearch/{quote('عیار', safe='')}",
                headers=headers)
            response.raise_for_status()
            search = response.json()
            if isinstance(search, list):
                search = {"instrumentSearch": search}
            instrument = _find_ayar_instrument(search)
            if instrument is None:
                return _blocked("AYAR_INSTRUMENT_IDENTITY_MISSING_OR_AMBIGUOUS")
            code = str(instrument["insCode"])
            daily_response = await client.get(
                f"{API_BASE}/ClosingPrice/GetClosingPriceDailyList/{code}/0", headers=headers)
            daily_response.raise_for_status()
            quote_response = await client.get(
                f"{API_BASE}/ClosingPrice/GetClosingPriceInfo/{code}", headers=headers)
            quote_response.raise_for_status()
            quote = normalize_ayar_quote(search, quote_response.json())
            if quote.get("status") != "LIVE":
                return _blocked("AYAR_LIVE_TRADABLE_QUOTE_UNAVAILABLE",
                                quote_status=quote.get("status"), quote_reason=quote.get("reason"))
            today = datetime.now(TEHRAN).strftime("%Y%m%d")
            daily = daily_response.json()
            daily_rows = daily.get("closingPriceDaily", []) if isinstance(daily, dict) else []
            daily_row = next((r for r in daily_rows if isinstance(r, dict)
                              and str(r.get("dEven")) == today), None)
            if daily_row is None:
                return _blocked("AYAR_TODAY_DAILY_RECONCILIATION_ROW_MISSING")
            trade_response = await client.get(
                f"{API_BASE}/Trade/GetTradeHistory/{code}/{today}/false", headers=headers)
            trade_response.raise_for_status()
            payload = trade_response.json()
            trades = payload.get("tradeHistory") if isinstance(payload, dict) else None
            if not isinstance(trades, list) or not trades:
                return _blocked("AYAR_TRADE_HISTORY_EMPTY_OR_INVALID")

            reconciliation = _reconcile_unique_transaction_numbers(daily_row, trades)
            duplicate_info = _duplicate_summary(trades)
            if (reconciliation.get("status") != "MATCH"
                or reconciliation.get("ohlc_eligible") is not True
                or reconciliation.get("duplicate_nTran_groups", 0) != 0
                or duplicate_info["invalid_clock_rows"] != 0):
                return _blocked("AYAR_DAILY_TRADE_RECONCILIATION_FAILED",
                                reconciliation=reconciliation, timing=duplicate_info)

            candles_1m, quality_1m = aggregate_trade_candles(trades, today, 1)
            candles_5m, quality_5m = aggregate_trade_candles(trades, today, 5)
            if any(q.get(k) != 0 for q in (quality_1m, quality_5m)
                   for k in ("invalid_rows", "unknown_cancellation_rows")):
                return _blocked("AYAR_TRADE_ROWS_CONTAIN_INVALID_EXECUTIONS",
                                quality_1m=quality_1m, quality_5m=quality_5m)

            now = datetime.now(timezone.utc)
            def completed(rows, minutes):
                result = []
                for row in rows:
                    stamp = datetime.fromisoformat(row["timestamp"].replace("Z","+00:00"))
                    if stamp.timestamp() + minutes*60 <= now.timestamp():
                        result.append({k: row[k] for k in
                                       ("timestamp","open","high","low","close","volume")})
                        result[-1]["timestamp"] = stamp
                return result
            entry = completed(candles_1m, 1)
            confirm = completed(candles_5m, 5)
            metadata = {
                "symbol":"AYAR","source":"TSETMC_EXECUTED_TRADES","instrument_code":code,
                "price_unit":"RIAL_PER_UNIT","volume_unit":"TSETMC_QTITTRAN",
                "daily_reconciliation":reconciliation,"trade_quality_1m":quality_1m,
                "trade_quality_5m":quality_5m,"completed_1m_candles":len(entry),
                "completed_5m_candles":len(confirm),"duplicate_rows_accepted":False,
                "synthetic_candles_created":False,"independent_source_verified":False,
                "independent_source_status":"NOT_AVAILABLE","signal_eligible":False,
                "execution_enabled":False}
            if len(entry) < 200 or len(confirm) < 50:
                return _blocked("AYAR_COMPLETED_CANDLE_HISTORY_INSUFFICIENT",
                                metadata=metadata, required={"1m":200,"5m":50})
            return {"status":"LIVE","reason":None,"candles":entry,
                    "confirmation_candles":confirm,"metadata":metadata}
    except (httpx.HTTPError, ValueError, TypeError, KeyError):
        return _blocked("AYAR_TSETMC_SOURCE_UNREACHABLE_OR_INVALID_RESPONSE")

def _duplicate_summary(rows):
    from collections import defaultdict
    groups = defaultdict(list)
    invalid_clock_rows = 0
    for row in rows:
        if not isinstance(row, dict):
            invalid_clock_rows += 1
            continue
        if _clock(row.get("hEven")) is None:
            invalid_clock_rows += 1
        number = row.get("nTran")
        if type(number) is int and number >= 0:
            key = ("int", number)
        elif isinstance(number, str) and number.isdigit():
            key = ("string", number)
        else:
            continue
        groups[key].append(row)
    return {"duplicate_nTran_groups":sum(len(v)>1 for v in groups.values()),
            "invalid_clock_rows":invalid_clock_rows}

def _blocked(reason, **details):
    return {"status":"UNAVAILABLE","reason":reason,"candles":[],
            "confirmation_candles":[],"metadata":{
                "symbol":"AYAR","signal_eligible":False,"execution_enabled":False,**details}}
