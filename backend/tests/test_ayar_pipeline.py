from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from app.ayar_pipeline import evaluate_ayar_research_pipeline
from app.ayar_reconciliation import (
    BookLevel, DailyTradeSummary, OrderBook, ReconciliationPolicy,
    TimedValue, Trade,
)
from app.instrument_identity import InstrumentIdentity
from app.market_data_validation import MarketDataSnapshot
from app.session_calendar import SessionCalendar, SessionInterval

IDENTITY = InstrumentIdentity("عیار", "IRTKMOFD0001", "صندوق طلای عیار مفید")


def valid_pipeline_inputs(now=None):
    now = now or datetime(2026, 12, 25, 10, 0, tzinfo=timezone.utc)
    latest_open = now - timedelta(minutes=6)
    candles = []
    previous = 100.0
    start = latest_open - timedelta(minutes=219 * 5)
    for index in range(220):
        close = 100 + index * 0.02
        candles.append(SimpleNamespace(
            timestamp=start + timedelta(minutes=index * 5),
            open=previous,
            high=max(previous, close) + 0.1,
            low=min(previous, close) - 0.1,
            close=close,
            volume=100 + index % 5,
        ))
        previous = close

    snapshot = MarketDataSnapshot(
        source="test-fixture",
        source_instrument_id="AYAR-ID",
        symbol="AYAR",
        timeframe="5m",
        retrieved_at=now,
        data_as_of=candles[-1].timestamp,
        identity=IDENTITY,
        candles=candles,
    )
    calendar = SessionCalendar(
        timezone_name="Asia/Tehran",
        source="test-fixture",
        version="fixture-v1",
        retrieved_at=now,
        sessions=[SessionInterval(candles[0].timestamp, candles[-1].timestamp + timedelta(minutes=5))],
    )
    policy = ReconciliationPolicy(
        max_observation_age=timedelta(minutes=2),
        max_cross_source_skew=timedelta(seconds=30),
        max_quote_nav_premium_pct=2.1,
        max_spread_pct=1.0,
        max_trade_volume_difference=0.01,
        max_trade_value_difference=1.0,
    )
    return dict(
        snapshot=snapshot,
        identity=IDENTITY,
        calendar=calendar,
        quote=TimedValue("quote-source", "AYAR-ID", now, 102.0, "IRT"),
        nav=TimedValue("nav-source", "AYAR-ID", now, 100.0, "IRT"),
        order_book=OrderBook(
            "book-source", "AYAR-ID", now,
            bids=[BookLevel(101.5, 100)],
            asks=[BookLevel(102.5, 100)],
        ),
        trades=[
            Trade("trade-1", "AYAR-ID", now - timedelta(seconds=10), 101.0, 10.0),
            Trade("trade-2", "AYAR-ID", now - timedelta(seconds=5), 102.0, 10.0),
        ],
        daily_summary=DailyTradeSummary("daily-source", "AYAR-ID", now.date().isoformat(), 2, 20.0, 2030.0),
        policy=policy,
        now=now,
    )


def test_pipeline_completes_research_path_but_never_approves_signal():
    result = evaluate_ayar_research_pipeline(**valid_pipeline_inputs())
    assert result["status"] == "RESEARCH_ONLY"
    assert result["stage"] == "COMPLETE"
    assert result["validation"]["status"] == "VALIDATED_SHAPE_ONLY"
    assert result["reconciliation"]["status"] == "RECONCILED_SHAPE_ONLY"
    assert result["analysis"]["status"] == "RESEARCH_ONLY"
    assert result["decision"] == "WAIT"
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False
    assert result["entry"] is result["stop_loss"] is result["take_profit"] is None


def test_pipeline_stops_before_reconciliation_when_snapshot_is_missing():
    values = valid_pipeline_inputs()
    values["snapshot"] = None
    result = evaluate_ayar_research_pipeline(**values)
    assert result["stage"] == "IDENTITY"
    assert result["reason"] == "PIPELINE_IDENTITY_MISSING_OR_INCONSISTENT"
    assert result["reconciliation"] is None
    assert result["decision"] == "WAIT"


def test_pipeline_stops_when_market_observations_do_not_reconcile():
    values = valid_pipeline_inputs()
    values["nav"] = None
    result = evaluate_ayar_research_pipeline(**values)
    assert result["stage"] == "MARKET_RECONCILIATION"
    assert result["reason"] == "REQUIRED_MARKET_OBSERVATION_MISSING"
    assert result["analysis"] is None
    assert result["signal_eligible"] is False


def test_pipeline_stops_when_official_session_calendar_is_missing():
    values = valid_pipeline_inputs()
    values["calendar"] = None
    result = evaluate_ayar_research_pipeline(**values)
    assert result["stage"] == "TECHNICAL_ANALYSIS"
    assert result["reason"] == "SESSION_CALENDAR_MISSING"
    assert result["decision"] == "WAIT"
    assert result["execution_enabled"] is False


def test_pipeline_rejects_identity_disagreement_between_stages():
    values = valid_pipeline_inputs()
    values["identity"] = InstrumentIdentity("عیار", "IRTKMOFD9999", "صندوق طلای عیار مفید")
    result = evaluate_ayar_research_pipeline(**values)
    assert result["stage"] == "IDENTITY"
    assert result["reason"] == "PIPELINE_IDENTITY_MISSING_OR_INCONSISTENT"



def test_pipeline_surfaces_recent_trade_activity_without_using_it_as_signal_score():
    values = valid_pipeline_inputs()
    values["trade_tape_activity"] = {
        "status": "LIVE",
        "trades": [
            {"trade_number": 1, "timestamp": "2026-12-25T09:59:40+00:00",
             "price_toman_per_unit": 100000, "volume_units": 10},
            {"trade_number": 2, "timestamp": "2026-12-25T09:59:45+00:00",
             "price_toman_per_unit": 100100, "volume_units": 20},
        ],
    }
    result = evaluate_ayar_research_pipeline(**values)
    diagnostics = result["trade_activity_diagnostics"]
    assert result["status"] == "RESEARCH_ONLY"
    assert diagnostics["status"] == "OBSERVED_SAMPLE"
    assert diagnostics["sample_count"] == 2
    assert diagnostics["buy_sell_pressure"] == "UNAVAILABLE"
    assert result["trade_activity_used_for_signal_score"] is False
    assert result["decision"] == "WAIT"
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False


def test_pipeline_marks_unverified_trade_activity_as_blocked_diagnostic_only():
    values = valid_pipeline_inputs()
    values["trade_tape_activity"] = {"status": "UNVERIFIED", "trades": []}
    result = evaluate_ayar_research_pipeline(**values)
    assert result["status"] == "RESEARCH_ONLY"
    assert result["trade_activity_diagnostics"]["status"] == "BLOCKED"
    assert result["trade_activity_used_for_signal_score"] is False
    assert result["decision"] == "WAIT"


def test_pipeline_omits_trade_activity_diagnostics_when_no_tape_is_supplied():
    result = evaluate_ayar_research_pipeline(**valid_pipeline_inputs())
    assert result["trade_activity_diagnostics"] is None
    assert result["trade_activity_used_for_signal_score"] is False



def test_pipeline_surfaces_visible_order_book_depth_without_using_it_for_signal_score():
    values = valid_pipeline_inputs()
    values["order_book_depth"] = {
        "status": "LIVE",
        "levels": [
            {"level": 1, "bid_price_toman": 70000, "bid_volume_units": 300,
             "ask_price_toman": 70100, "ask_volume_units": 100},
            {"level": 2, "bid_price_toman": 69900, "bid_volume_units": 100,
             "ask_price_toman": 70200, "ask_volume_units": 100},
        ],
    }
    result = evaluate_ayar_research_pipeline(**values)
    diagnostics = result["order_book_depth_diagnostics"]
    assert result["status"] == "RESEARCH_ONLY"
    assert diagnostics["status"] == "OBSERVED_DEPTH"
    assert diagnostics["depth_imbalance"] == round((400 - 200) / 600, 6)
    assert diagnostics["buy_sell_pressure"] == "UNAVAILABLE"
    assert result["order_book_depth_used_for_signal_score"] is False
    assert result["decision"] == "WAIT"
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False


def test_pipeline_blocks_unverified_order_book_depth_as_diagnostic():
    values = valid_pipeline_inputs()
    values["order_book_depth"] = {"status": "UNVERIFIED", "levels": []}
    result = evaluate_ayar_research_pipeline(**values)
    assert result["order_book_depth_diagnostics"]["status"] == "BLOCKED"
    assert result["order_book_depth_used_for_signal_score"] is False
    assert result["decision"] == "WAIT"



def test_pipeline_exposes_historical_nav_premium_trend_as_research_only():
    values = valid_pipeline_inputs()
    now = values["now"]
    values["policy"] = ReconciliationPolicy(
        max_observation_age=timedelta(minutes=15),
        max_cross_source_skew=timedelta(seconds=30),
        max_quote_nav_premium_pct=2.1,
        max_spread_pct=1.0,
        max_trade_volume_difference=0.01,
        max_trade_value_difference=1.0,
    )
    values["nav_history"] = [
        (
            TimedValue("quote-history", "AYAR-ID", now - timedelta(minutes=10), 100.2, "IRT"),
            TimedValue("nav-history", "AYAR-ID", now - timedelta(minutes=10), 100.0, "IRT"),
        ),
        (
            TimedValue("quote-history", "AYAR-ID", now - timedelta(minutes=5), 100.6, "IRT"),
            TimedValue("nav-history", "AYAR-ID", now - timedelta(minutes=5), 100.0, "IRT"),
        ),
        (
            TimedValue("quote-history", "AYAR-ID", now, 101.0, "IRT"),
            TimedValue("nav-history", "AYAR-ID", now, 100.0, "IRT"),
        ),
    ]
    result = evaluate_ayar_research_pipeline(**values)
    trend = result["reconciliation"]["nav_premium_trend"]
    assert result["status"] == "RESEARCH_ONLY"
    assert trend["status"] == "OBSERVED_TREND"
    assert trend["trend"] == "INCREASING"
    assert result["decision"] == "WAIT"
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False
