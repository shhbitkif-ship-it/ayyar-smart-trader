from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from app.instrument_identity import InstrumentIdentity
from app.market_data_validation import MarketDataSnapshot, validate_ayar_snapshot


IDENTITY = InstrumentIdentity("عیار", "IRTKMOFD0001", "صندوق طلای عیار مفید")


def make_snapshot(now=None, **overrides):
    now = now or datetime.now(timezone.utc)
    candles = [
        SimpleNamespace(
            timestamp=now - timedelta(minutes=15 - 5 * index),
            open=100.0 + index,
            high=102.0 + index,
            low=99.0 + index,
            close=101.0 + index,
            volume=1000.0 + index,
        )
        for index in range(3)
    ]
    values = {
        "source": "tsetmc",
        "source_instrument_id": "sample-source-id",
        "symbol": "AYAR",
        "timeframe": "5m",
        "retrieved_at": now,
        "data_as_of": candles[-1].timestamp,
        "identity": IDENTITY,
        "candles": candles,
    }
    values.update(overrides)
    return MarketDataSnapshot(**values)


def test_snapshot_shape_validation_passes_without_approving_signal():
    now = datetime.now(timezone.utc)
    result = validate_ayar_snapshot(make_snapshot(now), now=now)
    assert result["status"] == "VALIDATED_SHAPE_ONLY"
    assert result["decision"] == "WAIT"
    assert result["candles_validated"] == 3
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False


def test_rejects_missing_snapshot():
    result = validate_ayar_snapshot(None)
    assert result["reason"] == "MARKET_DATA_SNAPSHOT_MISSING_OR_INVALID"


def test_rejects_missing_source_provenance():
    now = datetime.now(timezone.utc)
    result = validate_ayar_snapshot(make_snapshot(now, source=" "), now=now)
    assert result["reason"] == "SOURCE_PROVENANCE_MISSING"


def test_rejects_missing_provider_instrument_id():
    now = datetime.now(timezone.utc)
    result = validate_ayar_snapshot(make_snapshot(now, source_instrument_id=""), now=now)
    assert result["reason"] == "SOURCE_INSTRUMENT_ID_MISSING"


def test_rejects_wrong_symbol_or_timeframe():
    now = datetime.now(timezone.utc)
    wrong_symbol = validate_ayar_snapshot(make_snapshot(now, symbol="XAUUSD"), now=now)
    wrong_timeframe = validate_ayar_snapshot(make_snapshot(now, timeframe="1m"), now=now)
    assert wrong_symbol["reason"] == "ONLY_AYAR_INSTRUMENT_IS_SUPPORTED"
    assert wrong_timeframe["reason"] == "ONLY_5M_RESEARCH_INTERVAL_IS_SUPPORTED"


def test_rejects_wrong_instrument_identity():
    now = datetime.now(timezone.utc)
    wrong = InstrumentIdentity("عیار", "IRTKMOFD9999", "صندوق طلای عیار مفید")
    result = validate_ayar_snapshot(make_snapshot(now, identity=wrong), now=now)
    assert result["reason"] == "INSTRUMENT_ISIN_MISMATCH"


def test_rejects_stale_received_payload():
    now = datetime.now(timezone.utc)
    result = validate_ayar_snapshot(make_snapshot(now, retrieved_at=now - timedelta(minutes=3)), now=now)
    assert result["reason"] == "SOURCE_PAYLOAD_IS_STALE"


def test_rejects_future_received_payload():
    now = datetime.now(timezone.utc)
    result = validate_ayar_snapshot(make_snapshot(now, retrieved_at=now + timedelta(minutes=1)), now=now)
    assert result["reason"] == "SOURCE_RETRIEVAL_TIME_IS_IN_FUTURE"


def test_rejects_empty_candle_history():
    now = datetime.now(timezone.utc)
    result = validate_ayar_snapshot(make_snapshot(now, candles=[]), now=now)
    assert result["reason"] == "CANDLE_HISTORY_EMPTY"


def test_rejects_nonfinite_price_and_negative_volume():
    now = datetime.now(timezone.utc)
    rows = make_snapshot(now).candles
    rows[-1].close = float("nan")
    bad_price = validate_ayar_snapshot(make_snapshot(now, candles=rows), now=now)
    rows = make_snapshot(now).candles
    rows[-1].volume = -1
    bad_volume = validate_ayar_snapshot(make_snapshot(now, candles=rows), now=now)
    assert bad_price["reason"] == "OHLC_AND_VOLUME_MUST_BE_FINITE_AND_PRESENT"
    assert bad_volume["reason"] == "INVALID_OHLC_OR_VOLUME"


def test_rejects_duplicate_or_reversed_timestamps():
    now = datetime.now(timezone.utc)
    rows = make_snapshot(now).candles
    rows[-1].timestamp = rows[-2].timestamp
    result = validate_ayar_snapshot(make_snapshot(now, candles=rows, data_as_of=rows[-1].timestamp), now=now)
    assert result["reason"] == "CANDLE_TIMESTAMPS_MUST_BE_STRICTLY_INCREASING"


def test_rejects_as_of_mismatch():
    now = datetime.now(timezone.utc)
    result = validate_ayar_snapshot(make_snapshot(now, data_as_of=now - timedelta(hours=1)), now=now)
    assert result["reason"] == "SOURCE_AS_OF_DOES_NOT_MATCH_LATEST_CANDLE"


def test_rejects_stale_latest_candle():
    now = datetime.now(timezone.utc)
    old = now - timedelta(hours=1)
    result = validate_ayar_snapshot(make_snapshot(now, candles=[
        SimpleNamespace(timestamp=old + timedelta(minutes=5 * i), open=100, high=102, low=99, close=101, volume=10)
        for i in range(3)
    ], data_as_of=old + timedelta(minutes=10)), now=now)
    assert result["reason"] == "LATEST_AYAR_CANDLE_IS_STALE"
