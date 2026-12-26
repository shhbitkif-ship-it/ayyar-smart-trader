from datetime import datetime, timezone
from unittest.mock import patch

from app import tsetmc_ayar_history_fetcher as fetcher


def test_empty_trade_history_cannot_reconcile_positive_daily_totals():
    def fake_get_json(path, timeout=8):
        if path.startswith("Instrument/GetInstrumentSearch/"):
            return {"instrumentSearch": [{
                "lVal18AFC": "عیار",
                "lVal30": "صندوق طلای عیار مفید",
                "insCode": "12345678901234567",
            }]}
        if path.startswith("Instrument/GetInstrumentIdentity/"):
            return {"instrumentIdentity": {
                "insCode": "12345678901234567",
                "cIsin": "IRTKMOFD0001",
            }}
        if path.startswith("ClosingPrice/"):
            return {"closingPriceDaily": [{
                "dEven": "20261224",
                "zTotTran": 10,
                "qTotTran5J": 100,
            }]}
        if path.startswith("Trade/"):
            return {"tradeHistory": []}
        raise AssertionError(path)

    with patch.object(fetcher, "_get_json", side_effect=fake_get_json):
        result = fetcher.fetch_ayar_executed_trade_history(
            now=datetime(2026, 12, 24, 15, 0, tzinfo=timezone.utc),
            min_candles=1,
            max_trading_days=1,
        )

    assert result["trading_days_fetched"] == 1
    assert result["history"]["candle_count"] == 0
    assert "DAILY_TRADE_COUNT_VOLUME_NOT_RECONCILED" in result["history"]["blockers"]
    assert "TRADE_FEED_COMPLETENESS_UNVERIFIED" in result["blockers"]
    assert result["decision"] == "WAIT"
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False
