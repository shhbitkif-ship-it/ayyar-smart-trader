from __future__ import annotations

import csv
import hashlib
import io
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from pydantic import ValidationError

from .historical_quality import inspect_candle_series
from .historical_session_audit import audit_session_candles
from .schemas import Candle
from .xauusd_sessions import classify_gap_window, session_calendar_metadata

INTERVAL_MS = {"m15": 900_000, "h1": 3_600_000}


class HistoricalImportError(ValueError):
    pass


def import_dukascopy_csv(
    raw_csv: bytes, *, timeframe: Literal["m15", "h1"],
    price_side: Literal["bid", "ask"], source_url: str,
    retrieved_at: datetime | None = None,
) -> tuple[list[Candle], dict]:
    """Parse Dukascopy-node CSV without sorting, filling, or shifting timestamps."""
    if timeframe not in INTERVAL_MS:
        raise HistoricalImportError("Only m15 and h1 pilot intervals are supported.")
    if not source_url.startswith("https://") or not source_url.strip():
        raise HistoricalImportError("A provenance HTTPS source URL is required.")
    try:
        decoded = raw_csv.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise HistoricalImportError("CSV must be UTF-8.") from exc
    reader = csv.DictReader(io.StringIO(decoded, newline=""))
    required = {"timestamp", "open", "high", "low", "close"}
    if reader.fieldnames is None or not required.issubset(set(reader.fieldnames)):
        raise HistoricalImportError("CSV requires timestamp,open,high,low,close columns.")
    candles: list[Candle] = []
    row_errors: list[dict] = []
    interval_ms = INTERVAL_MS[timeframe]
    for row_number, row in enumerate(reader, start=2):
        try:
            stamp = int(row["timestamp"])
            if stamp <= 0 or stamp % interval_ms != 0:
                raise ValueError("timestamp is not aligned to the UTC interval-open boundary")
            candle_data = {
                "timestamp": datetime.fromtimestamp(stamp / 1000, tz=timezone.utc),
                "open": float(row["open"]), "high": float(row["high"]),
                "low": float(row["low"]), "close": float(row["close"]),
            }
            if row.get("volume") not in (None, ""):
                candle_data["volume"] = float(row["volume"])
            candles.append(Candle.model_validate(candle_data))
        except (ValueError, TypeError, OverflowError, ValidationError) as exc:
            row_errors.append({"row": row_number, "error": str(exc)[:240]})
    if not candles and not row_errors:
        raise HistoricalImportError("CSV contains no candle rows.")
    audit = inspect_candle_series(candles, "15m" if timeframe == "m15" else "1h") if candles else {"status": "INVALID"}
    status = "INVALID" if row_errors or audit["status"] == "INVALID" else audit["status"]

    # The descriptive session annotator requires strictly increasing unique
    # timestamps. Preserve invalid raw rows in the import manifest instead of
    # letting this secondary annotation mask the primary quality audit.
    if candles and status != "INVALID":
        session_audit = audit_session_candles(candles, timeframe)
    else:
        session_audit = {
            "status": "SKIPPED_INVALID_INPUT",
            "candle_count": len(candles),
            "candles_removed": 0,
            "interpolation_applied": False,
            "live_eligible": False,
            "backtest_eligible": False,
            "note": "Session annotation skipped because the primary import audit found invalid rows or timestamps.",
        }

    interval_minutes = 15 if timeframe == "m15" else 60
    annotated_gap_windows = []
    for gap in audit.get("gap_windows", []):
        annotated = dict(gap)
        if gap.get("from_utc") and gap.get("to_utc"):
            annotated["base_session_classification"] = classify_gap_window(
                datetime.fromisoformat(gap["from_utc"]),
                datetime.fromisoformat(gap["to_utc"]),
                interval_minutes,
            )
        else:
            annotated["base_session_classification"] = "unknown"
        annotated_gap_windows.append(annotated)
    retrieved = retrieved_at or datetime.now(timezone.utc)
    if retrieved.tzinfo is None or retrieved.utcoffset() is None:
        raise HistoricalImportError("retrieved_at must be timezone-aware.")
    manifest = {
        "dataset_class": "HISTORICAL_RESEARCH", "provider": "DUKASCOPY_VIA_DUKASCOPY_NODE",
        "instrument": "XAUUSD", "quote_currency": "USD", "price_side": price_side.upper(),
        "timeframe": timeframe, "timestamp_unit": "unix_epoch_milliseconds",
        "timestamp_timezone": "UTC", "timestamp_semantics": "candle_open",
        "source_url": source_url, "download_tool": "dukascopy-node", "download_tool_version": "1.52.0 (workflow pin)",
        "retrieved_at_utc": retrieved.astimezone(timezone.utc).isoformat(),
        "source_file_bytes": len(raw_csv), "sha256": hashlib.sha256(raw_csv).hexdigest(),
        "row_count": len(candles) + len(row_errors), "valid_candle_count": len(candles),
        "first_timestamp_utc": audit.get("first_timestamp_utc"),
        "last_timestamp_utc": audit.get("last_timestamp_utc"),
        "gap_count": audit.get("gap_count", 0), "missing_intervals": audit.get("missing_intervals", 0),
        "gap_windows": annotated_gap_windows,
        "session_calendar": session_calendar_metadata(),
        "session_audit": session_audit,
        "gap_windows_truncated": audit.get("gap_windows_truncated", False),
        "duplicate_count": audit.get("duplicate_count", 0),
        "out_of_order_count": audit.get("out_of_order_count", 0),
        "misaligned_count": audit.get("misaligned_count", 0) + len(row_errors),
        "row_errors": row_errors[:100], "row_errors_truncated": len(row_errors) > 100,
        "quality_status": status, "live_eligible": False,
        "backtest_eligible": False,
        "automatic_backtest_admission": False,
        "admission_note": "Manual session, holiday, stale-quote, and execution-cost review is required; structural CLEAN status alone is insufficient.",
        "interpolation_applied": False,
        "note": "Research-only broker/OTC spot history. Gaps are not treated as session closures and are never filled.",
    }
    return candles, manifest


def write_import_artifacts(raw_path: str, timeframe: str, price_side: str, source_url: str) -> dict:
    path = Path(raw_path)
    candles, manifest = import_dukascopy_csv(
        path.read_bytes(), timeframe=timeframe, price_side=price_side, source_url=source_url
    )
    output = path.with_suffix(path.suffix + ".manifest.json")
    output.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return {"manifest_path": str(output), "manifest": manifest, "candles": len(candles)}


def main() -> None:
    import argparse
    parser = argparse.ArgumentParser(description="Validate Dukascopy XAU/USD historical CSV (research only).")
    parser.add_argument("csv_path")
    parser.add_argument("--timeframe", choices=("m15", "h1"), required=True)
    parser.add_argument("--price-side", choices=("bid", "ask"), required=True)
    parser.add_argument("--source-url", required=True)
    args = parser.parse_args()
    result = write_import_artifacts(args.csv_path, args.timeframe, args.price_side, args.source_url)
    print(json.dumps({"manifest_path": result["manifest_path"], "manifest": result["manifest"]}, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
