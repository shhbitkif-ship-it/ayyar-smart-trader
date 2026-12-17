from datetime import datetime, timedelta, timezone

import pytest

from app.historical_dataset_audit import audit_historical_dataset_pair
from app.schemas import Candle


def _candles(count, minutes, start):
    return [
        Candle(
            timestamp=start + timedelta(minutes=minutes * i),
            open=100.0, high=101.0, low=99.0, close=100.0, volume=10.0,
        )
        for i in range(count)
    ]


def test_pair_audit_reports_structural_clean_but_never_verifies_source():
    start = datetime(2025, 1, 1, tzinfo=timezone.utc)
    signal = _candles(8, 15, start + timedelta(hours=4))
    confirmation = _candles(8, 60, start)
    result = audit_historical_dataset_pair(
        signal, confirmation,
        signal_timeframe="15m", confirmation_timeframe="1h",
        instrument="XAUUSD", declared_source="ExampleFeed",
    )
    assert result["audit_status"] == "STRUCTURE_CLEAN"
    assert result["source_verification"] == "DECLARED_NOT_VERIFIED"
    assert result["provider_lineage_verified"] is False
    assert result["trading_eligibility"] == "NOT_GRANTED_BY_THIS_AUDIT"
    assert result["execution_enabled"] is False


def test_pair_audit_flags_missing_completed_confirmation_coverage():
    start = datetime(2025, 1, 1, tzinfo=timezone.utc)
    signal = _candles(8, 15, start + timedelta(hours=10))
    confirmation = _candles(4, 60, start)
    result = audit_historical_dataset_pair(
        signal, confirmation,
        signal_timeframe="15m", confirmation_timeframe="1h",
        instrument="XAUUSD",
    )
    assert result["signal_candles_without_completed_confirmation_or_fresh_confirmation"] == 8
    assert result["signal_candles_with_stale_confirmation"] == 8
    assert result["audit_status"] == "ISSUES_FOUND"


def test_pair_audit_rejects_bad_timeframe_pair_and_unsorted_data():
    start = datetime(2025, 1, 1, tzinfo=timezone.utc)
    signal = _candles(8, 15, start + timedelta(hours=4))
    confirmation = _candles(4, 60, start)
    with pytest.raises(ValueError, match="Unsupported"):
        audit_historical_dataset_pair(
            signal, confirmation,
            signal_timeframe="15m", confirmation_timeframe="1d",
            instrument="XAUUSD",
        )
    broken = list(signal)
    broken[2], broken[3] = broken[3], broken[2]
    with pytest.raises(ValueError, match="strictly increasing"):
        audit_historical_dataset_pair(
            broken, confirmation,
            signal_timeframe="15m", confirmation_timeframe="1h",
            instrument="XAUUSD",
        )


def test_dataset_audit_endpoint_is_registered():
    from app.main import app

    assert any(
        getattr(route, "path", None) == "/v1/research/dataset-audit"
        for route in app.routes
    )
