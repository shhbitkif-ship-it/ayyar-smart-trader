from datetime import datetime, timezone
import hashlib
import pytest
from app.historical_import import HistoricalImportError, import_dukascopy_csv

SOURCE = "https://www.dukascopy-node.app/quick-start"


def csv_bytes(rows):
    return ("timestamp,open,high,low,close,volume\n" + "\n".join(rows) + "\n").encode()


def test_imports_utc_epoch_millisecond_candles_and_builds_provenance_manifest():
    raw = csv_bytes([
        "1735689600000,2600,2602,2598,2601,10",
        "1735690500000,2601,2603,2599,2602,11",
    ])
    candles, manifest = import_dukascopy_csv(raw, timeframe="m15", price_side="bid", source_url=SOURCE, retrieved_at=datetime(2026, 12, 5, tzinfo=timezone.utc))
    assert candles[0].timestamp.isoformat() == "2025-01-01T00:00:00+00:00"
    assert manifest["sha256"] == hashlib.sha256(raw).hexdigest()
    assert manifest["timestamp_timezone"] == "UTC"
    assert manifest["timestamp_semantics"] == "candle_open"
    assert manifest["quality_status"] == "CLEAN"
    assert manifest["live_eligible"] is False
    assert manifest["backtest_eligible"] is False


def test_import_reports_gap_and_never_fills_it():
    raw = csv_bytes(["1735689600000,2600,2602,2598,2601,10", "1735691400000,2601,2603,2599,2602,11"])
    candles, manifest = import_dukascopy_csv(raw, timeframe="m15", price_side="bid", source_url=SOURCE)
    assert len(candles) == 2
    assert manifest["quality_status"] == "GAPPED"
    assert manifest["missing_intervals"] == 1
    assert len(manifest["gap_windows"]) == 1
    assert manifest["gap_windows"][0]["from_utc"] is not None
    assert manifest["gap_windows"][0]["to_utc"] is not None
    assert manifest["gap_windows"][0]["base_session_classification"] == "overlaps_regular_session"
    assert manifest["session_calendar"]["dataset_admission_enabled"] is False
    assert manifest["interpolation_applied"] is False
    assert manifest["backtest_eligible"] is False


def test_import_rejects_wrong_interval_alignment_without_timestamp_phase_guessing():
    raw = csv_bytes(["1735689660000,2600,2602,2598,2601,10"])
    candles, manifest = import_dukascopy_csv(raw, timeframe="m15", price_side="bid", source_url=SOURCE)
    assert candles == []
    assert manifest["quality_status"] == "INVALID"
    assert manifest["misaligned_count"] == 1


def test_import_rejects_invalid_ohlc_rows():
    raw = csv_bytes(["1735689600000,2600,2590,2598,2601,10"])
    candles, manifest = import_dukascopy_csv(raw, timeframe="m15", price_side="bid", source_url=SOURCE)
    assert candles == []
    assert manifest["quality_status"] == "INVALID"
    assert manifest["row_errors"]


def test_import_rejects_duplicate_valid_timestamps_without_session_audit_crash():
    raw = csv_bytes([
        "1735689600000,2600,2602,2598,2601,10",
        "1735689600000,2601,2603,2599,2602,11",
    ])
    candles, manifest = import_dukascopy_csv(raw, timeframe="m15", price_side="bid", source_url=SOURCE)
    assert len(candles) == 2
    assert manifest["quality_status"] == "INVALID"
    assert manifest["duplicate_count"] == 1
    assert manifest["session_audit"]["status"] == "SKIPPED_INVALID_INPUT"
    assert manifest["session_audit"]["candle_count"] == 2
    assert manifest["backtest_eligible"] is False


def test_import_rejects_out_of_order_timestamps_without_reordering_rows():
    raw = csv_bytes([
        "1735690500000,2601,2603,2599,2602,10",
        "1735689600000,2600,2602,2598,2601,11",
    ])
    candles, manifest = import_dukascopy_csv(raw, timeframe="m15", price_side="bid", source_url=SOURCE)
    assert len(candles) == 2
    assert candles[0].timestamp > candles[1].timestamp
    assert manifest["quality_status"] == "INVALID"
    assert manifest["out_of_order_count"] == 1
    assert manifest["session_audit"]["status"] == "SKIPPED_INVALID_INPUT"


def test_import_requires_provenance_and_timezone_aware_retrieval_time():
    raw = csv_bytes(["1735689600000,2600,2602,2598,2601,10"])
    with pytest.raises(HistoricalImportError):
        import_dukascopy_csv(raw, timeframe="m15", price_side="bid", source_url="http://example.com")
    with pytest.raises(HistoricalImportError):
        import_dukascopy_csv(raw, timeframe="m15", price_side="bid", source_url=SOURCE, retrieved_at=datetime(2026, 12, 5))


def test_import_rejects_unsupported_timeframe():
    with pytest.raises(HistoricalImportError):
        import_dukascopy_csv(b"timestamp,open,high,low,close\n", timeframe="m5", price_side="bid", source_url=SOURCE)


def test_structurally_clean_dataset_still_requires_manual_session_admission():
    start = 1735689600000
    rows = []
    for index in range(60):
        stamp = start + index * 900_000
        price = 2600 + index
        rows.append(f"{stamp},{price},{price + 2},{price - 2},{price + 1},10")
    raw = csv_bytes(rows)
    candles, manifest = import_dukascopy_csv(
        raw, timeframe="m15", price_side="bid", source_url=SOURCE,
        retrieved_at=datetime(2026, 12, 5, tzinfo=timezone.utc),
    )
    assert len(candles) == 60
    assert manifest["quality_status"] == "CLEAN"
    assert manifest["session_audit"]["candle_count"] == 60
    assert manifest["session_audit"]["flat_candle_count"] == 0
    assert manifest["automatic_backtest_admission"] is False
    assert manifest["backtest_eligible"] is False
    assert manifest["live_eligible"] is False
