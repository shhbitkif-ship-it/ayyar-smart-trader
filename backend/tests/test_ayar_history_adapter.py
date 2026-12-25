from datetime import datetime, timedelta, timezone

from app.ayar_history_adapter import build_ayar_snapshot_from_history
from app.instrument_identity import InstrumentIdentity
from app.session_calendar import SessionCalendar, SessionInterval


NOW = datetime(2026, 12, 25, 12, 0, tzinfo=timezone.utc)
IDENTITY = InstrumentIdentity("عیار", "IRTKMOFD0001", "صندوق طلای عیار مفید")


def valid_inputs():
    latest_open = NOW - timedelta(minutes=6)
    start = latest_open - timedelta(minutes=199 * 5)
    candles = []
    previous = 100.0
    for index in range(200):
        close = 100.0 + index * 0.01
        candles.append({
            "timestamp": (start + timedelta(minutes=index * 5)).isoformat(),
            "open": previous,
            "high": max(previous, close) + 0.1,
            "low": min(previous, close) - 0.1,
            "close": close,
            "volume": 100,
            "trade_count": 2,
            "interval_minutes": 5,
            "price_unit": "RIAL_PER_UNIT",
            "volume_unit": "TSETMC_QTITTRAN",
        })
        previous = close
    calendar = SessionCalendar(
        timezone_name="Asia/Tehran",
        source="official-fixture",
        version="fixture-v1",
        retrieved_at=NOW,
        sessions=[SessionInterval(start, latest_open + timedelta(minutes=5))],
    )
    history = {
        "symbol": "AYAR",
        "timeframe": "5m",
        "source": "TSETMC_TRADE_HISTORY",
        "candles": candles,
        "blockers": [],
    }
    return dict(
        history=history,
        identity=IDENTITY,
        source_instrument_id="verified-fixture-id",
        retrieved_at=NOW,
        calendar=calendar,
        now=NOW,
        authoritative_identity_verified=True,
        full_session_completeness_verified=True,
    )


def test_missing_external_attestation_fails_closed():
    values = valid_inputs()
    values["full_session_completeness_verified"] = False
    result = build_ayar_snapshot_from_history(**values)
    assert result["status"] == "BLOCKED"
    assert result["reason"] == "FULL_SESSION_TRADE_COMPLETENESS_ATTESTATION_MISSING"
    assert result["snapshot"] is None
    assert result["decision"] == "WAIT"


def test_unresolved_builder_blockers_cannot_be_bypassed():
    values = valid_inputs()
    values["history"]["blockers"] = [
        "OFFICIAL_SESSION_AND_HOLIDAY_CALENDAR_NOT_CONNECTED"
    ]
    result = build_ayar_snapshot_from_history(**values)
    assert result["status"] == "BLOCKED"
    assert result["reason"] == "TRADE_HISTORY_HAS_UNRESOLVED_BLOCKERS"
    assert result["snapshot"] is None


def test_valid_attested_history_converts_to_typed_snapshot_only():
    result = build_ayar_snapshot_from_history(**valid_inputs())
    assert result["status"] == "SNAPSHOT_SHAPE_VALIDATED"
    assert result["candles_converted"] == 200
    assert result["snapshot"].symbol == "AYAR"
    assert result["snapshot"].timeframe == "5m"
    assert result["validation"]["status"] == "VALIDATED_SHAPE_ONLY"
    assert result["decision"] == "WAIT"
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False


def test_session_grid_mismatch_blocks_conversion():
    values = valid_inputs()
    values["calendar"] = SessionCalendar(
        timezone_name="Asia/Tehran",
        source="official-fixture",
        version="fixture-v1",
        retrieved_at=NOW,
        sessions=[SessionInterval(
            values["calendar"].sessions[0].start - timedelta(minutes=4),
            values["calendar"].sessions[0].end,
        )],
    )
    result = build_ayar_snapshot_from_history(**values)
    assert result["status"] == "BLOCKED"
    assert result["reason"] == "CANDLE_NOT_ALIGNED_TO_SESSION_BAR_GRID"
    assert result["snapshot"] is None
