"""Read-only diagnostics for building AYAR interval candles from executed trades.

Only actual TSETMC trade prints are aggregated. No interpolation or synthetic
OHLC values are created. Output is research/diagnostic data only.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
import json
import math
import socket
import ssl
import urllib.error
import urllib.parse
import urllib.request

BASE = "https://cdn.tsetmc.com/api/"
MAX_RESPONSE_BYTES = 64_000_000
TEHRAN = ZoneInfo("Asia/Tehran")
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131 Safari/537.36",
    "Accept": "application/json,text/plain,*/*",
    "Referer": "https://www.tsetmc.com/",
    "Origin": "https://www.tsetmc.com",
}


class TsetmcResponseError(RuntimeError):
    """Sanitized response diagnostics for non-JSON or HTTP error responses."""

    def __init__(self, diagnostic):
        super().__init__(diagnostic.get("kind", "TSETMC_RESPONSE_ERROR"))
        self.diagnostic = diagnostic


def _decode_json_response(raw, content_type=""):
    try:
        return json.loads(raw.decode("utf-8-sig"))
    except (json.JSONDecodeError, UnicodeDecodeError) as error:
        prefix = raw[:160].lstrip().lower()
        raise TsetmcResponseError({
            "kind": "INVALID_JSON",
            "content_type": str(content_type or "")[:100],
            "body_bytes": len(raw),
            "looks_like_html": prefix.startswith(b"<html") or prefix.startswith(b"<!doctype"),
        }) from error


def _number(value):
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) and number > 0 and number < 1e18 else None


def _clock(value):
    if type(value) is int:
        number = value
    elif isinstance(value, str) and value.isdigit():
        number = int(value)
    else:
        return None
    text = str(number).zfill(6)
    if len(text) != 6 or not text.isdigit():
        return None
    try:
        datetime.strptime(text, "%H%M%S")
    except ValueError:
        return None
    return text


def _summarize_trade_schema(rows):
    """Report only field names, JSON types, and cancellation-value categories."""
    from collections import Counter

    fields = ("hEven", "pTran", "qTitTran", "qTitNgJ", "nTran", "canceled")
    key_presence = Counter()
    field_types = {field: Counter() for field in fields}
    canceled_values = Counter()
    q_tit_ngj_categories = Counter()
    transaction_numbers = []
    invalid_transaction_numbers = 0

    def type_label(value):
        if value is None:
            return "null"
        if type(value) is bool:
            return "bool"
        if type(value) is int:
            return "int"
        if type(value) is float:
            return "float"
        if isinstance(value, str):
            return "string"
        return type(value).__name__

    def canceled_label(row):
        if "canceled" not in row:
            return "missing"
        value = row.get("canceled")
        if value is None:
            return "null"
        if type(value) is bool:
            return "bool"
        if type(value) is int:
            return f"int:{value}" if value in (0, 1) else "int:other"
        if isinstance(value, str):
            return f"string:{value}" if value in ("0", "1") else "string:other"
        if type(value) is float:
            return "float"
        return "other"

    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict):
            continue
        key_presence.update(row.keys())
        for field in fields:
            if field in row:
                field_types[field][type_label(row[field])] += 1
        canceled_values[canceled_label(row)] += 1
        alternate = row.get("qTitNgJ")
        if type(alternate) is int:
            q_tit_ngj_categories["int:zero" if alternate == 0 else "int:positive" if alternate > 0 else "int:negative"] += 1
        else:
            q_tit_ngj_categories[type_label(alternate)] += 1
        transaction_number = row.get("nTran")
        if type(transaction_number) is int:
            transaction_numbers.append(("int", transaction_number))
        elif isinstance(transaction_number, str) and transaction_number.isdigit():
            transaction_numbers.append(("string", transaction_number))
        else:
            invalid_transaction_numbers += 1

    return {
        "keys": sorted(key_presence),
        "key_presence_counts": dict(sorted(key_presence.items())),
        "field_types": {
            field: dict(sorted(counts.items()))
            for field, counts in field_types.items()
        },
        "canceled_value_categories": dict(sorted(canceled_values.items())),
        "qTitNgJ_value_categories": dict(sorted(q_tit_ngj_categories.items())),
        "nTran_distinct_count": len(set(transaction_numbers)),
        "nTran_duplicate_rows": len(transaction_numbers) - len(set(transaction_numbers)),
        "nTran_invalid_rows": invalid_transaction_numbers,
    }



def _summarize_trade_timing_and_duplicates(rows):
    """Summarize clock coverage and duplicate nTran signatures without exposing IDs."""
    from collections import Counter, defaultdict

    hour_counts = Counter()
    groups = defaultdict(list)
    invalid_clocks = 0
    valid_clocks = []
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict):
            invalid_clocks += 1
            continue
        clock = _clock(row.get("hEven"))
        if clock is None:
            invalid_clocks += 1
        else:
            valid_clocks.append(clock)
            hour_counts[clock[:2]] += 1

        number = row.get("nTran")
        if type(number) is int:
            key = ("int", number)
        elif isinstance(number, str) and number.isdigit():
            key = ("string", number)
        else:
            continue
        signature = (
            row.get("hEven"), row.get("pTran"), row.get("qTitTran"),
            row.get("canceled"),
        )
        groups[key].append((signature, row.get("canceled"), row.get("qTitTran")))

    duplicate_groups = [items for items in groups.values() if len(items) > 1]
    same_signature_groups = sum(1 for items in duplicate_groups if len({item[0] for item in items}) == 1)
    conflicting_signature_groups = len(duplicate_groups) - same_signature_groups
    duplicate_rows = sum(len(items) - 1 for items in duplicate_groups)
    duplicate_extra_executed_quantity = 0
    duplicate_extra_invalid_quantity_rows = 0
    for items in duplicate_groups:
        for _, cancellation, quantity in items[1:]:
            if type(cancellation) is int and cancellation == 0 and type(quantity) is int and quantity >= 0:
                duplicate_extra_executed_quantity += quantity
            elif type(cancellation) is int and cancellation == 0:
                duplicate_extra_invalid_quantity_rows += 1

    # AYAR is a gold ETF traded in the commodity-market session. This window
    # is diagnostic only and never filters candle construction.
    in_candidate_session = sum(1 for clock in valid_clocks if "120000" <= clock <= "180000")
    before_candidate_session = sum(1 for clock in valid_clocks if clock < "120000")
    after_candidate_session = sum(1 for clock in valid_clocks if clock > "180000")
    conflicting_groups_by_field = {
        field: sum(
            1 for items in duplicate_groups
            if len({item[0][index] for item in items}) > 1
        )
        for index, field in enumerate(("hEven", "pTran", "qTitTran", "canceled"))
    }
    return {
        "valid_clock_rows": len(valid_clocks),
        "invalid_clock_rows": invalid_clocks,
        "earliest_clock": min(valid_clocks) if valid_clocks else None,
        "latest_clock": max(valid_clocks) if valid_clocks else None,
        "hour_counts": dict(sorted(hour_counts.items())),
        "candidate_12_00_to_18_00_rows": in_candidate_session,
        "before_candidate_session_rows": before_candidate_session,
        "after_candidate_session_rows": after_candidate_session,
        "candidate_session_is_diagnostic_only": True,
        "duplicate_nTran_groups": len(duplicate_groups),
        "duplicate_nTran_rows": duplicate_rows,
        "duplicate_extra_executed_quantity_sum": duplicate_extra_executed_quantity,
        "duplicate_extra_invalid_quantity_rows": duplicate_extra_invalid_quantity_rows,
        "duplicate_groups_with_identical_trade_fields": same_signature_groups,
        "duplicate_groups_with_conflicting_trade_fields": conflicting_signature_groups,
        "conflicting_duplicate_groups_by_field": conflicting_groups_by_field,
    }



def _reconcile_unique_transaction_numbers(daily_row, trades):
    """Diagnostic-only nTran de-duplication candidate; never changes candle input."""
    if not isinstance(daily_row, dict) or not isinstance(trades, list):
        return {"status": "UNAVAILABLE", "reason": "MISSING_DAILY_OR_TRADE_DATA"}

    groups = defaultdict(list)
    invalid_id_rows = 0
    for row in trades:
        if not isinstance(row, dict):
            invalid_id_rows += 1
            continue
        number = row.get("nTran")
        if type(number) is int and number >= 0:
            key = int(number)
        elif isinstance(number, str) and number.isdigit():
            # TSETMC may serialize the same transaction number as an integer
            # in one row and a digit string in another. Canonicalize both so
            # representation changes cannot evade duplicate detection.
            key = int(number)
        else:
            invalid_id_rows += 1
            continue
        groups[key].append(row)

    duplicate_groups = [items for items in groups.values() if len(items) > 1]
    duplicate_rows = sum(len(items) - 1 for items in duplicate_groups)
    clock_conflicts = 0
    non_clock_conflicts = 0
    invalid_quantity_rows = 0
    unknown_cancellation_rows = 0
    executed_count = 0
    executed_volume = 0

    for items in groups.values():
        first = items[0]
        non_clock_signatures = {
            (row.get("pTran"), row.get("qTitTran"), row.get("canceled"))
            for row in items
        }
        if len(non_clock_signatures) > 1:
            non_clock_conflicts += 1
            continue
        if len({row.get("hEven") for row in items}) > 1:
            clock_conflicts += 1

        cancellation = first.get("canceled")
        if type(cancellation) is not int or cancellation not in (0, 1):
            unknown_cancellation_rows += 1
            continue
        if cancellation == 1:
            continue
        quantity = first.get("qTitTran")
        if type(quantity) is not int or quantity <= 0:
            invalid_quantity_rows += 1
            continue
        executed_count += 1
        executed_volume += quantity

    daily_volume = daily_row.get("qTotTran5J")
    if type(daily_volume) not in (int, float) or not math.isfinite(daily_volume) or daily_volume < 0:
        daily_volume = None
    daily_count = daily_row.get("zTotTran")
    if (
        type(daily_count) not in (int, float)
        or not math.isfinite(daily_count)
        or daily_count < 0
        or not float(daily_count).is_integer()
    ):
        daily_count = None
    elif type(daily_count) is float:
        daily_count = int(daily_count)

    unavailable = (
        invalid_id_rows > 0
        or non_clock_conflicts > 0
        or invalid_quantity_rows > 0
        or unknown_cancellation_rows > 0
        or daily_volume is None
        or daily_count is None
    )
    volume_match = executed_volume == daily_volume if not unavailable else None
    count_match = executed_count == daily_count if not unavailable else None
    status = (
        "UNAVAILABLE" if unavailable
        else "MATCH" if volume_match is True and count_match is True
        else "MISMATCH"
    )
    return {
        "status": status,
        "method": "ONE_ROW_PER_VALID_NTRAN_DIAGNOSTIC_ONLY",
        "unique_transaction_groups": len(groups),
        "duplicate_nTran_groups": len(duplicate_groups),
        "duplicate_nTran_rows": duplicate_rows,
        "invalid_nTran_rows": invalid_id_rows,
        "non_clock_conflicting_groups": non_clock_conflicts,
        "clock_conflicting_groups": clock_conflicts,
        "candidate_executed_trade_count": executed_count if not unavailable else None,
        "daily_trade_count": daily_count,
        "trade_count_match": count_match,
        "candidate_executed_quantity_sum": executed_volume if not unavailable else None,
        "daily_volume": daily_volume,
        "volume_match": volume_match,
        "ohlc_eligible": status == "MATCH" and clock_conflicts == 0,
        "notice": "Hypothetical reconciliation only; no rows are removed from candle construction.",
    }


def aggregate_trade_candles(rows, date_yyyymmdd, interval_minutes):
    """Build OHLCV only from actual executions; return candles and rejection counts."""
    if interval_minutes not in (1, 5, 15):
        raise ValueError("interval_minutes must be 1, 5, or 15")
    if not isinstance(date_yyyymmdd, str) or len(date_yyyymmdd) != 8 or not date_yyyymmdd.isdigit():
        raise ValueError("date must be YYYYMMDD")
    datetime.strptime(date_yyyymmdd, "%Y%m%d")
    if not isinstance(rows, list):
        return [], {"raw_rows": 0, "invalid_rows": 0, "accepted_trades": 0}

    accepted = []
    invalid = 0
    cancelled = 0
    unknown_cancellation = 0
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            invalid += 1
            unknown_cancellation += 1
            continue
        cancellation = row.get("canceled")
        if type(cancellation) is not int or cancellation not in (0, 1):
            invalid += 1
            unknown_cancellation += 1
            continue
        if cancellation == 1:
            cancelled += 1
            continue
        clock = _clock(row.get("hEven"))
        price = _number(row.get("pTran"))
        volume = _number(row.get("qTitTran"))
        if clock is None or price is None or volume is None:
            invalid += 1
            continue
        accepted.append((clock, index, price, volume))

    # Preserve exchange order for executions sharing the same second.
    accepted.sort(key=lambda item: (item[0], item[1]))
    buckets = defaultdict(list)
    for clock, index, price, volume in accepted:
        minute_of_day = int(clock[:2]) * 60 + int(clock[2:4])
        bucket_start = (minute_of_day // interval_minutes) * interval_minutes
        hour, minute = divmod(bucket_start, 60)
        bucket_clock = f"{hour:02d}{minute:02d}"
        buckets[bucket_clock].append((clock, index, price, volume))

    candles = []
    for bucket_clock in sorted(buckets):
        trades = buckets[bucket_clock]
        prices = [trade[2] for trade in trades]
        total_volume = sum(trade[3] for trade in trades)
        hour, minute = int(bucket_clock[:2]), int(bucket_clock[2:])
        local_stamp = datetime.strptime(
            f"{date_yyyymmdd}{hour:02d}{minute:02d}00", "%Y%m%d%H%M%S"
        ).replace(tzinfo=TEHRAN)
        candles.append({
            "timestamp": local_stamp.astimezone(timezone.utc).isoformat(),
            "open": prices[0],
            "high": max(prices),
            "low": min(prices),
            "close": prices[-1],
            "volume": total_volume,
            "trade_count": len(trades),
            "first_trade_time": trades[0][0],
            "last_trade_time": trades[-1][0],
            "interval_minutes": interval_minutes,
            "price_unit": "RIAL_PER_UNIT",
            "volume_unit": "TSETMC_QTITTRAN",
        })
    return candles, {
        "raw_rows": len(rows),
        "invalid_rows": invalid,
        "cancelled_rows": cancelled,
        "unknown_cancellation_rows": unknown_cancellation,
        "accepted_trades": len(accepted),
    }




def assess_candle_grid_completeness(candles, expected_bucket_timestamps):
    """Compare observed candle timestamps with an externally verified session grid.

    The caller must supply the authoritative expected grid; this function does
    not guess market hours, create empty candles, or make data signal-eligible.
    """
    if not isinstance(candles, list) or not isinstance(expected_bucket_timestamps, list):
        return {"status": "UNAVAILABLE", "reason": "INVALID_INPUT"}
    if not expected_bucket_timestamps:
        return {"status": "UNAVAILABLE", "reason": "EXPECTED_GRID_EMPTY"}

    def parse_aware(value):
        if not isinstance(value, str):
            return None
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
        return parsed if parsed.tzinfo is not None and parsed.utcoffset() is not None else None

    expected = []
    for value in expected_bucket_timestamps:
        parsed = parse_aware(value)
        if parsed is None:
            return {"status": "UNAVAILABLE", "reason": "EXPECTED_TIMESTAMP_INVALID_OR_NAIVE"}
        expected.append(parsed.astimezone(timezone.utc))

    observed = []
    for candle in candles:
        if not isinstance(candle, dict):
            return {"status": "UNAVAILABLE", "reason": "CANDLE_ROW_INVALID"}
        parsed = parse_aware(candle.get("timestamp"))
        if parsed is None:
            return {"status": "UNAVAILABLE", "reason": "CANDLE_TIMESTAMP_INVALID_OR_NAIVE"}
        observed.append(parsed.astimezone(timezone.utc))

    expected_counts = defaultdict(int)
    observed_counts = defaultdict(int)
    for stamp in expected:
        expected_counts[stamp] += 1
    for stamp in observed:
        observed_counts[stamp] += 1

    duplicate_expected = sum(count - 1 for count in expected_counts.values() if count > 1)
    duplicate_observed = sum(count - 1 for count in observed_counts.values() if count > 1)
    expected_set = set(expected_counts)
    observed_set = set(observed_counts)
    missing = sorted(expected_set - observed_set)
    unexpected = sorted(observed_set - expected_set)
    matched_unique = len(expected_set & observed_set)
    status = (
        "MATCH"
        if not duplicate_expected and not duplicate_observed and not missing and not unexpected
        else "MISMATCH"
    )
    return {
        "status": status,
        "expected_bucket_count": len(expected),
        "observed_candle_count": len(observed),
        "matched_unique_bucket_count": matched_unique,
        "missing_bucket_count": len(missing),
        "unexpected_bucket_count": len(unexpected),
        "duplicate_expected_bucket_count": duplicate_expected,
        "duplicate_observed_candle_count": duplicate_observed,
        "missing_bucket_timestamps": [stamp.isoformat() for stamp in missing],
        "unexpected_candle_timestamps": [stamp.isoformat() for stamp in unexpected],
        "authoritative_grid_required": True,
        "signal_eligible": False,
        "execution_enabled": False,
    }


def _network_error_diagnostic(error):
    """Return sanitized transport diagnostics without exposing URLs or response data."""
    reason = error.reason if isinstance(error, urllib.error.URLError) else error
    if isinstance(reason, (socket.timeout, TimeoutError)):
        category = "TIMEOUT"
    elif isinstance(reason, socket.gaierror):
        category = "DNS"
    elif isinstance(reason, ssl.SSLError):
        category = "TLS"
    elif isinstance(reason, ConnectionError):
        category = "CONNECTION"
    elif isinstance(reason, OSError):
        category = "OS_ERROR"
    else:
        category = "UNKNOWN"

    diagnostic = {
        "category": category,
        "reason_type": type(reason).__name__,
    }
    error_number = getattr(reason, "errno", None)
    if type(error_number) is int:
        diagnostic["errno"] = error_number
    return diagnostic


def _get_json(path, timeout=8, base_url=BASE):
    """Fetch JSON only from the verified primary TSETMC API host."""
    if base_url != BASE:
        raise ValueError("only the primary TSETMC API host is currently verified")
    if not isinstance(path, str) or path.startswith("/") or "://" in path or ".." in path:
        raise ValueError("invalid TSETMC API path")
    request = urllib.request.Request(base_url + path, headers=HEADERS)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            content_type = response.headers.get("Content-Type", "")
            content_length = response.headers.get("Content-Length")
            if content_length:
                try:
                    declared_length = int(content_length)
                except (TypeError, ValueError):
                    declared_length = None
                if declared_length is not None and declared_length > MAX_RESPONSE_BYTES:
                    raise TsetmcResponseError({
                        "kind": "RESPONSE_TOO_LARGE",
                        "max_response_bytes": MAX_RESPONSE_BYTES,
                        "declared_response_bytes": declared_length,
                        "content_type": str(content_type or "")[:100],
                    })
            raw = response.read(MAX_RESPONSE_BYTES + 1)
            if len(raw) > MAX_RESPONSE_BYTES:
                raise TsetmcResponseError({
                    "kind": "RESPONSE_TOO_LARGE",
                    "max_response_bytes": MAX_RESPONSE_BYTES,
                    "observed_response_bytes_at_least": len(raw),
                    "content_type": str(content_type or "")[:100],
                })
            return _decode_json_response(raw, content_type)
    except urllib.error.HTTPError as error:
        raw = error.read(512)
        prefix = raw[:160].lstrip().lower()
        raise TsetmcResponseError({
            "kind": "HTTP_ERROR",
            "http_status": error.code,
            "content_type": str(error.headers.get("Content-Type", ""))[:100],
            "body_bytes": len(raw),
            "looks_like_html": prefix.startswith(b"<html") or prefix.startswith(b"<!doctype"),
        }) from error


def _normalize(value):
    return "".join(str(value or "").replace("ي", "ی").replace("ى", "ی").replace("ك", "ک").split())


def _summarize_daily_schema(daily_row):
    """Report daily aggregate field names and JSON types without raw values."""
    if not isinstance(daily_row, dict):
        return {"available": False, "keys": []}
    return {
        "available": True,
        "keys": sorted(str(key) for key in daily_row.keys()),
        "field_types": {
            str(key): type(value).__name__
            for key, value in sorted(daily_row.items(), key=lambda item: str(item[0]))
        },
    }


def _reconcile_daily_volume(daily_row, trades):
    """Compare executed quantities and counts with TSETMC daily aggregates."""
    if not isinstance(daily_row, dict) or not isinstance(trades, list):
        return {"status": "UNAVAILABLE"}
    daily_volume = daily_row.get("qTotTran5J")
    daily_trade_count = daily_row.get("zTotTran")
    if type(daily_volume) not in (int, float) or not math.isfinite(daily_volume) or daily_volume < 0:
        daily_volume = None
    if (
        type(daily_trade_count) not in (int, float)
        or not math.isfinite(daily_trade_count)
        or daily_trade_count < 0
        or not float(daily_trade_count).is_integer()
    ):
        daily_trade_count = None
    elif type(daily_trade_count) is float:
        daily_trade_count = int(daily_trade_count)

    executed_quantities = []
    alternate_quantities = []
    accepted_trade_count = 0
    invalid_quantity_count = 0
    invalid_alternate_quantity_count = 0
    unknown_cancellation_count = 0
    for row in trades:
        if not isinstance(row, dict):
            unknown_cancellation_count += 1
            continue
        cancellation = row.get("canceled")
        if type(cancellation) is not int or cancellation not in (0, 1):
            unknown_cancellation_count += 1
            continue
        if cancellation == 1:
            continue
        quantity = row.get("qTitTran")
        if type(quantity) is not int or quantity <= 0:
            invalid_quantity_count += 1
        else:
            executed_quantities.append(quantity)
        alternate_quantity = row.get("qTitNgJ")
        if type(alternate_quantity) is int and alternate_quantity > 0:
            alternate_quantities.append(alternate_quantity)
        else:
            invalid_alternate_quantity_count += 1
        accepted_trade_count += 1

    trade_volume_sum = sum(executed_quantities) if not invalid_quantity_count and not unknown_cancellation_count else None
    alternate_volume_sum = (
        sum(alternate_quantities)
        if not invalid_alternate_quantity_count and not unknown_cancellation_count
        else None
    )
    volume_match = (
        trade_volume_sum == daily_volume
        if trade_volume_sum is not None and daily_volume is not None
        else None
    )
    trade_count_match = (
        accepted_trade_count == daily_trade_count
        if daily_trade_count is not None and not unknown_cancellation_count
        else None
    )
    # A reconciliation is complete only when both independent daily
    # aggregate dimensions agree. A matching volume must never mask a
    # transaction-count mismatch (or vice versa).
    if volume_match is False or trade_count_match is False:
        reconciliation_status = "MISMATCH"
    elif volume_match is True and trade_count_match is True:
        reconciliation_status = "MATCH"
    else:
        reconciliation_status = "UNAVAILABLE"

    return {
        "status": reconciliation_status,
        "daily_volume_field": "qTotTran5J",
        "daily_volume": daily_volume,
        "executed_trade_quantity_sum": trade_volume_sum,
        "alternate_qTitNgJ_quantity_sum": alternate_volume_sum,
        "alternate_qTitNgJ_matches_daily": (
            alternate_volume_sum == daily_volume
            if alternate_volume_sum is not None and daily_volume is not None
            else None
        ),
        "invalid_alternate_quantity_rows": invalid_alternate_quantity_count,
        "volume_match": volume_match,
        "daily_trade_count_field": "zTotTran",
        "daily_trade_count": daily_trade_count,
        "executed_trade_count": accepted_trade_count if not unknown_cancellation_count else None,
        "trade_count_match": trade_count_match,
        "invalid_quantity_rows": invalid_quantity_count,
        "unknown_cancellation_rows": unknown_cancellation_count,
    }


def run_probe():
    try:
        search = _get_json("Instrument/GetInstrumentSearch/" + urllib.parse.quote("عیار"))
    except TsetmcResponseError as error:
        print(json.dumps({
            "status": "SOURCE_UNAVAILABLE",
            "stage": "INSTRUMENT_SEARCH",
            "error_type": "TSETMC_RESPONSE_ERROR",
            "diagnostic": error.diagnostic,
            "signal_eligible": False,
            "execution_enabled": False,
        }, ensure_ascii=False))
        return
    except (urllib.error.URLError, TimeoutError, OSError, ValueError, json.JSONDecodeError) as error:
        print(json.dumps({
            "status": "SOURCE_UNAVAILABLE",
            "stage": "INSTRUMENT_SEARCH",
            "error_type": type(error).__name__,
            "network_diagnostic": _network_error_diagnostic(error),
            "signal_eligible": False,
            "execution_enabled": False,
        }, ensure_ascii=False))
        return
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
        print(json.dumps({
            "status": "IDENTITY_UNAVAILABLE_OR_AMBIGUOUS",
            "match_count": len(matches),
            "signal_eligible": False,
            "execution_enabled": False,
        }, ensure_ascii=False))
        return

    instrument = matches[0]
    ins_code = str(instrument["insCode"])
    try:
        daily = _get_json(f"ClosingPrice/GetClosingPriceDailyList/{ins_code}/0")
    except TsetmcResponseError as error:
        print(json.dumps({
            "status": "SOURCE_UNAVAILABLE",
            "stage": "DAILY_CLOSING_PRICES",
            "error_type": "TSETMC_RESPONSE_ERROR",
            "diagnostic": error.diagnostic,
            "signal_eligible": False,
            "execution_enabled": False,
        }, ensure_ascii=False))
        return
    except (urllib.error.URLError, TimeoutError, OSError, ValueError, json.JSONDecodeError) as error:
        print(json.dumps({
            "status": "SOURCE_UNAVAILABLE",
            "stage": "DAILY_CLOSING_PRICES",
            "error_type": type(error).__name__,
            "signal_eligible": False,
            "execution_enabled": False,
        }, ensure_ascii=False))
        return
    daily_rows = daily.get("closingPriceDaily", []) if isinstance(daily, dict) else []
    dates = sorted({
        str(row.get("dEven")) for row in daily_rows
        if isinstance(row, dict)
        and str(row.get("dEven") or "").isdigit()
        and len(str(row.get("dEven"))) == 8
    })[-5:]

    results = []
    daily_rows_by_date = {
        str(row.get("dEven")): row
        for row in daily_rows
        if isinstance(row, dict) and str(row.get("dEven") or "").isdigit()
    }
    for date in dates:
        try:
            payload = _get_json(f"Trade/GetTradeHistory/{ins_code}/{date}/false", timeout=8)
            trades = payload.get("tradeHistory", []) if isinstance(payload, dict) else []
            date_result = {"date": date, "source": "TSETMC_TRADE_HISTORY"}
            date_result["schema_diagnostics"] = _summarize_trade_schema(trades)
            date_result["timing_and_duplicate_diagnostics"] = _summarize_trade_timing_and_duplicates(trades)
            date_result["daily_schema_diagnostics"] = _summarize_daily_schema(
                daily_rows_by_date.get(date)
            )
            date_result["daily_volume_reconciliation"] = _reconcile_daily_volume(
                daily_rows_by_date.get(date), trades
            )
            date_result["unique_nTran_dedup_candidate"] = _reconcile_unique_transaction_numbers(
                daily_rows_by_date.get(date), trades
            )
            for interval in (1, 5, 15):
                candles, quality = aggregate_trade_candles(trades, date, interval)
                date_result[f"{interval}m"] = {
                    "candle_count": len(candles),
                    "quality": quality,
                    "latest_candles": candles[-3:],
                    "gaps_not_filled": True,
                    "ohlc_from_executed_trades_only": True,
                }
            results.append(date_result)
        except TsetmcResponseError as error:
            results.append({
                "date": date,
                "status": "UNAVAILABLE",
                "error_type": "TSETMC_RESPONSE_ERROR",
                "diagnostic": error.diagnostic,
            })
        except (urllib.error.URLError, TimeoutError, OSError, ValueError, json.JSONDecodeError) as error:
            results.append({"date": date, "status": "UNAVAILABLE", "error_type": type(error).__name__, "network_diagnostic": _network_error_diagnostic(error)})

    print(json.dumps({
        "status": "PROBE_COMPLETE",
        "symbol": "AYAR",
        "instrument_name": instrument.get("lVal30"),
        "source": "TSETMC",
        "dates_probed": len(dates),
        "results": results,
        "price_unit": "RIAL_PER_UNIT",
        "signal_eligible": False,
        "execution_enabled": False,
        "notice": "Diagnostic only. Candle availability and data quality must be reviewed before any strategy use.",
    }, ensure_ascii=False))


if __name__ == "__main__":
    run_probe()
