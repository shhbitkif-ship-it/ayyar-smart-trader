from unittest.mock import patch

from app import main


def test_ayar_trade_history_research_endpoint_uses_bounded_read_only_fetcher():
    expected = {
        "status": "FETCH_DIAGNOSTIC_BLOCKED",
        "decision": "WAIT",
        "signal_eligible": False,
        "execution_enabled": False,
    }
    with patch.object(main, "fetch_ayar_executed_trade_history", return_value=expected) as fetch:
        result = main.ayar_trade_history_research(min_candles=200, max_trading_days=10)

    assert result == expected
    fetch.assert_called_once_with(
        min_candles=200,
        max_trading_days=10,
        timeout=5,
    )


def test_ayar_trade_history_endpoint_does_not_change_signal_or_execution_flags():
    expected = {
        "status": "FETCH_DIAGNOSTIC_BLOCKED",
        "decision": "WAIT",
        "signal_eligible": False,
        "execution_enabled": False,
    }
    with patch.object(main, "fetch_ayar_executed_trade_history", return_value=expected):
        result = main.ayar_trade_history_research(min_candles=100, max_trading_days=5)

    assert result["decision"] == "WAIT"
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False


def test_ayar_trade_history_endpoint_preserves_feed_completeness_blocker():
    expected = {
        "status": "FETCH_DIAGNOSTIC_BLOCKED",
        "trade_feed_completeness": "UNVERIFIED_NO_PAGINATION_OR_COMPLETENESS_METADATA",
        "pagination_supported": False,
        "completeness_proven": False,
        "blockers": ["TRADE_FEED_COMPLETENESS_UNVERIFIED"],
        "decision": "WAIT",
        "signal_eligible": False,
        "execution_enabled": False,
    }
    with patch.object(main, "fetch_ayar_executed_trade_history", return_value=expected):
        result = main.ayar_trade_history_research(min_candles=200, max_trading_days=10)

    assert result == expected
    assert "TRADE_FEED_COMPLETENESS_UNVERIFIED" in result["blockers"]
    assert result["decision"] == "WAIT"
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False
