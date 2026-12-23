from datetime import datetime, timedelta, timezone

from app.council.data_integrity import AYAR_INSCODE
from app.council.microstructure_analyst import analyze_ayar_microstructure
from app.council.technical_analyst import analyze_ayar_candles
from app.schemas import Candle

NOW = datetime(2026, 12, 22, 10, 0, tzinfo=timezone.utc)
PROVENANCE = {
    "symbol": "AYAR", "instrument_code": AYAR_INSCODE,
    "source": "TSETMC", "provenance_verified": True,
    "data_status": "LIVE", "ohlc_type": "COMPLETED_CANDLES",
}


def candles(count=220):
    start = NOW - timedelta(minutes=count)
    rows = []
    for i in range(count):
        close = 650000 + i * 10
        rows.append(Candle(
            timestamp=start + timedelta(minutes=i),
            open=close - 3, high=close + 5, low=close - 5, close=close,
            volume=1000,
        ))
    return rows


def live_microstructure():
    stamp = NOW - timedelta(seconds=5)
    iso = stamp.isoformat()
    return {
        "status": "LIVE", "symbol": "AYAR", "instrument_code": AYAR_INSCODE, "price_unit": "IRR_PER_UNIT",
        "order_book": {
            "status": "LIVE", "timestamp_quality": "EXCHANGE", "exchange_timestamp": iso,
            "levels": [
                {"bid_price": 650000, "bid_volume_units": 100, "ask_price": 650100, "ask_volume_units": 80},
                {"bid_price": 649900, "bid_volume_units": 50, "ask_price": 650200, "ask_volume_units": 70},
            ],
        },
        "trade_tape": {
            "status": "LIVE", "timestamp_quality": "EXCHANGE", "exchange_timestamp": iso,
            "trades": [{"price_per_unit": 650050, "volume_units": 10, "cancel_state": "NOT_CANCELLED", "exchange_timestamp": iso}],
        },
    }


def test_technical_analyst_blocks_quote_only_or_missing_provenance():
    result = analyze_ayar_candles(candles(), {}, timeframe="1m", now=NOW)
    assert result["status"] == "BLOCKED"
    assert result["candidate"] == "WAIT"
    assert result["signal_eligible"] is False


def test_technical_analyst_rejects_unverified_ohlc():
    bad = {**PROVENANCE, "provenance_verified": False}
    result = analyze_ayar_candles(candles(), bad, timeframe="1m", now=NOW)
    assert result["status"] == "BLOCKED"
    assert result["candidate"] == "WAIT"


def test_technical_analyst_computes_features_only_with_verified_ayar_ohlc():
    result = analyze_ayar_candles(candles(), PROVENANCE, timeframe="1m", now=NOW)
    assert result["status"] == "FEATURES_ONLY"
    assert result["features"]["ema20"] > 0
    assert 0 <= result["features"]["rsi14"] <= 100
    assert result["candidate"] == "WAIT"
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False


def test_technical_analyst_rejects_stale_candles():
    old = NOW - timedelta(hours=2)
    result = analyze_ayar_candles(candles(), PROVENANCE, timeframe="1m", now=old)
    assert result["status"] == "STALE"


def test_microstructure_reports_spread_depth_and_imbalance_only():
    result = analyze_ayar_microstructure(live_microstructure(), now=NOW)
    assert result["status"] == "OBSERVATION_ONLY"
    assert result["features"]["best_bid"] == 650000
    assert result["features"]["best_ask"] == 650100
    assert result["features"]["spread"] == 100
    assert result["candidate"] == "WAIT"
    assert result["signal_eligible"] is False


def test_microstructure_rejects_untimestamped_book():
    snapshot = live_microstructure()
    snapshot["order_book"]["timestamp_quality"] = "MISSING_OR_STALE"
    result = analyze_ayar_microstructure(snapshot, now=NOW)
    assert result["status"] == "BLOCKED"


def test_microstructure_rejects_crossed_book():
    snapshot = live_microstructure()
    snapshot["order_book"]["levels"][0]["ask_price"] = 649900
    result = analyze_ayar_microstructure(snapshot, now=NOW)
    assert result["status"] == "INVALID"


def test_microstructure_rejects_unverified_trade_cancel_state():
    snapshot = live_microstructure()
    snapshot["trade_tape"]["trades"][0]["cancel_state"] = "UNKNOWN"
    result = analyze_ayar_microstructure(snapshot, now=NOW)
    assert result["status"] == "BLOCKED"


def test_microstructure_rejects_missing_price_unit():
    snapshot = live_microstructure()
    snapshot.pop("price_unit")
    result = analyze_ayar_microstructure(snapshot, now=NOW)
    assert result["status"] == "BLOCKED"
    assert "PRICE_UNIT_NOT_EXPLICITLY_VERIFIED" in result["blockers"]


def test_microstructure_rejects_unbounded_freshness_policy():
    snapshot = live_microstructure()
    result = analyze_ayar_microstructure(snapshot, now=NOW, max_age_seconds=999999)
    assert result["status"] == "INVALID"
    assert "MAX_AGE_POLICY_INVALID" in result["blockers"]



def test_microstructure_rejects_missing_individual_trade_timestamp():
    snapshot = live_microstructure()
    snapshot["trade_tape"]["trades"][0].pop("exchange_timestamp")
    result = analyze_ayar_microstructure(snapshot, now=NOW)
    assert result["status"] == "INVALID"
    assert "TRADE_ROW_EXCHANGE_TIMESTAMP_INVALID" in result["blockers"]


def test_microstructure_rejects_out_of_order_trade_timestamps():
    snapshot = live_microstructure()
    first = snapshot["trade_tape"]["trades"][0]
    first["exchange_timestamp"] = (NOW - timedelta(seconds=10)).isoformat()
    snapshot["trade_tape"]["trades"].append({
        "price_per_unit": 650060, "volume_units": 5,
        "cancel_state": "NOT_CANCELLED",
        "exchange_timestamp": (NOW - timedelta(seconds=20)).isoformat(),
    })
    result = analyze_ayar_microstructure(snapshot, now=NOW)
    assert result["status"] == "INVALID"
    assert "TRADE_TAPE_CHRONOLOGY_INVALID" in result["blockers"]


def test_microstructure_rejects_stale_individual_trade_even_when_tape_header_is_fresh():
    snapshot = live_microstructure()
    snapshot["trade_tape"]["trades"][0]["exchange_timestamp"] = (NOW - timedelta(minutes=5)).isoformat()
    result = analyze_ayar_microstructure(snapshot, now=NOW)
    assert result["status"] == "STALE"
    assert "TRADE_ROW_STALE_OR_FUTURE" in result["blockers"]
