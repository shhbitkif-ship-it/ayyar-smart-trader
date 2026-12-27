from datetime import datetime, timedelta, timezone

from app.ayar_reconciliation import (
    BookLevel, DailyTradeSummary, OrderBook, ReconciliationPolicy,
    TimedValue, Trade, reconcile_ayar_market,
)
from app.instrument_identity import InstrumentIdentity

NOW = datetime(2026, 12, 25, 10, 0, tzinfo=timezone.utc)
IDENTITY = InstrumentIdentity("عیار", "IRTKMOFD0001", "صندوق طلای عیار مفید")
POLICY = ReconciliationPolicy(
    max_observation_age=timedelta(minutes=2),
    max_cross_source_skew=timedelta(seconds=30),
    max_quote_nav_premium_pct=2.1,
    max_spread_pct=1.0,
    max_trade_volume_difference=0.01,
    max_trade_value_difference=1.0,
)


def valid_inputs(**overrides):
    quote = TimedValue("exchange", "AYAR-ID", NOW, 102.0, "IRT")
    nav = TimedValue("exchange-nav", "AYAR-ID", NOW, 100.0, "IRT")
    book = OrderBook(
        "exchange-book", "AYAR-ID", NOW,
        bids=[BookLevel(101.5, 100)],
        asks=[BookLevel(102.5, 120)],
    )
    trades = [
        Trade("t1", "AYAR-ID", NOW - timedelta(seconds=10), 101.0, 10.0),
        Trade("t2", "AYAR-ID", NOW - timedelta(seconds=5), 102.0, 10.0),
    ]
    summary = DailyTradeSummary("exchange-daily", "AYAR-ID", "2026-12-25", 2, 20.0, 2030.0)
    values = dict(
        identity=IDENTITY, quote=quote, nav=nav, order_book=book,
        trades=trades, daily_summary=summary, policy=POLICY, now=NOW,
    )
    values.update(overrides)
    return values


def test_reconciles_consistent_inputs_but_never_approves_signal():
    result = reconcile_ayar_market(**valid_inputs())
    assert result["status"] == "RECONCILED_SHAPE_ONLY"
    assert result["decision"] == "WAIT"
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False
    assert result["entry"] is result["stop_loss"] is result["take_profit"] is None


def test_blocks_missing_observation():
    result = reconcile_ayar_market(**valid_inputs(nav=None))
    assert result["reason"] == "REQUIRED_MARKET_OBSERVATION_MISSING"


def test_blocks_instrument_mismatch():
    values = valid_inputs()
    values["nav"] = TimedValue("other", "OTHER-ID", NOW, 100.0, "IRT")
    result = reconcile_ayar_market(**values)
    assert result["reason"] == "SOURCE_INSTRUMENT_ID_MISMATCH"


def test_blocks_unsupported_quote_nav_unit():
    values = valid_inputs()
    values["nav"] = TimedValue("exchange-nav", "AYAR-ID", NOW, 100.0, "UNKNOWN")
    result = reconcile_ayar_market(**values)
    assert result["reason"] == "QUOTE_NAV_UNIT_UNSUPPORTED"


def test_blocks_stale_or_skewed_observations():
    values = valid_inputs()
    values["nav"] = TimedValue("exchange-nav", "AYAR-ID", NOW - timedelta(minutes=5), 100.0, "IRT")
    result = reconcile_ayar_market(**values)
    assert result["reason"] == "OBSERVATION_STALE_OR_FUTURE_DATED"


def test_blocks_excessive_quote_nav_premium():
    values = valid_inputs()
    values["quote"] = TimedValue("exchange", "AYAR-ID", NOW, 110.0, "IRT")
    result = reconcile_ayar_market(**values)
    assert result["reason"] == "QUOTE_NAV_PREMIUM_OUTSIDE_POLICY"


def test_blocks_crossed_order_book():
    values = valid_inputs()
    values["order_book"] = OrderBook(
        "exchange-book", "AYAR-ID", NOW,
        bids=[BookLevel(103, 10)], asks=[BookLevel(102, 10)],
    )
    result = reconcile_ayar_market(**values)
    assert result["reason"] == "ORDER_BOOK_CROSSED_OR_LOCKED"


def test_blocks_duplicate_trade_ids():
    values = valid_inputs()
    values["trades"] = [values["trades"][0], values["trades"][0]]
    result = reconcile_ayar_market(**values)
    assert result["reason"] == "DUPLICATE_TRADE_ID"


def test_blocks_daily_trade_count_or_value_mismatch():
    values = valid_inputs()
    values["daily_summary"] = DailyTradeSummary("exchange-daily", "AYAR-ID", "2026-12-25", 3, 20.0, 2030.0)
    result = reconcile_ayar_market(**values)
    assert result["reason"] == "DAILY_TRADE_COUNT_MISMATCH"

    values = valid_inputs()
    values["daily_summary"] = DailyTradeSummary("exchange-daily", "AYAR-ID", "2026-12-25", 2, 20.0, 2200.0)
    result = reconcile_ayar_market(**values)
    assert result["reason"] == "DAILY_TRADE_VALUE_MISMATCH"


def test_blocks_missing_policy_and_bad_evaluation_time():
    values = valid_inputs(policy=None)
    assert reconcile_ayar_market(**values)["reason"] == "RECONCILIATION_POLICY_MISSING"
    values = valid_inputs(now=datetime(2026, 12, 25, 10, 0))
    assert reconcile_ayar_market(**values)["reason"] == "EVALUATION_TIME_MUST_BE_TIMEZONE_AWARE"



def test_normalizes_rial_quote_and_toman_nav_before_premium_calculation():
    values = valid_inputs()
    values["quote"] = TimedValue("exchange", "AYAR-ID", NOW, 1_020_000, "IRR")
    values["nav"] = TimedValue("exchange-nav", "AYAR-ID", NOW, 100_000, "IRT")
    result = reconcile_ayar_market(**values)
    assert result["status"] == "RECONCILED_SHAPE_ONLY"
    assert result["quote_toman"] == 102000
    assert result["nav_fair_value_toman"] == 100000
    assert result["quote_minus_nav_toman"] == 2000
    assert result["quote_nav_premium_pct"] == 2.0
    assert result["quote_nav_discount_pct"] == -2.0
    assert result["quote_nav_state"] == "PREMIUM"


def test_reports_discount_and_near_nav_states_without_approving_signal():
    values = valid_inputs()
    values["quote"] = TimedValue("exchange", "AYAR-ID", NOW, 98.0, "IRT")
    result = reconcile_ayar_market(**values)
    assert result["quote_nav_state"] == "DISCOUNT"
    assert result["quote_nav_premium_pct"] == -2.0
    assert result["quote_nav_discount_pct"] == 2.0
    assert result["decision"] == "WAIT"
    assert result["signal_eligible"] is False

    values = valid_inputs()
    values["quote"] = TimedValue("exchange", "AYAR-ID", NOW, 100.1, "IRT")
    result = reconcile_ayar_market(**values)
    assert result["quote_nav_state"] == "NEAR_NAV"



def _nav_history(premiums):
    rows = []
    for index, premium in enumerate(premiums):
        stamp = NOW - timedelta(minutes=(len(premiums) - index) * 5)
        quote = TimedValue("quote-history", "AYAR-ID", stamp, 100.0 * (1 + premium / 100), "IRT")
        nav = TimedValue("nav-history", "AYAR-ID", stamp, 100.0, "IRT")
        rows.append((quote, nav))
    return rows


def test_nav_premium_trend_detects_increasing_and_decreasing_premium():
    history_policy = ReconciliationPolicy(
        max_observation_age=timedelta(minutes=20),
        max_cross_source_skew=POLICY.max_cross_source_skew,
        max_quote_nav_premium_pct=POLICY.max_quote_nav_premium_pct,
        max_spread_pct=POLICY.max_spread_pct,
        max_trade_volume_difference=POLICY.max_trade_volume_difference,
        max_trade_value_difference=POLICY.max_trade_value_difference,
    )
    values = valid_inputs(nav_history=_nav_history([0.2, 0.6, 1.0]), policy=history_policy)
    result = reconcile_ayar_market(**values)
    assert result["nav_premium_trend"]["status"] == "OBSERVED_TREND"
    assert result["nav_premium_trend"]["trend"] == "INCREASING"
    assert result["nav_premium_trend"]["premium_change_percentage_points"] == 0.8
    assert result["decision"] == "WAIT"
    assert result["signal_eligible"] is False

    values = valid_inputs(nav_history=_nav_history([1.2, 0.8, 0.4]), policy=history_policy)
    result = reconcile_ayar_market(**values)
    assert result["nav_premium_trend"]["trend"] == "DECREASING"


def test_nav_premium_trend_reports_stable_and_insufficient_history():
    history_policy = ReconciliationPolicy(
        max_observation_age=timedelta(minutes=20),
        max_cross_source_skew=POLICY.max_cross_source_skew,
        max_quote_nav_premium_pct=POLICY.max_quote_nav_premium_pct,
        max_spread_pct=POLICY.max_spread_pct,
        max_trade_volume_difference=POLICY.max_trade_volume_difference,
        max_trade_value_difference=POLICY.max_trade_value_difference,
    )
    values = valid_inputs(nav_history=_nav_history([0.5, 0.55, 0.52]), policy=history_policy)
    result = reconcile_ayar_market(**values)
    assert result["nav_premium_trend"]["trend"] == "STABLE"

    values = valid_inputs(nav_history=_nav_history([0.5, 0.7]), policy=history_policy)
    result = reconcile_ayar_market(**values)
    assert result["nav_premium_trend"]["status"] == "INSUFFICIENT_HISTORY"
    assert result["nav_premium_trend"]["trend"] == "UNAVAILABLE"


def test_nav_premium_trend_blocks_misaligned_historical_quotes_and_navs():
    history = _nav_history([0.2, 0.6, 1.0])
    quote, nav = history[1]
    history[1] = (
        quote,
        TimedValue("nav-history", "AYAR-ID", nav.observed_at - timedelta(minutes=2), 100.0, "IRT"),
    )
    history_policy = ReconciliationPolicy(
        max_observation_age=timedelta(minutes=20),
        max_cross_source_skew=POLICY.max_cross_source_skew,
        max_quote_nav_premium_pct=POLICY.max_quote_nav_premium_pct,
        max_spread_pct=POLICY.max_spread_pct,
        max_trade_volume_difference=POLICY.max_trade_volume_difference,
        max_trade_value_difference=POLICY.max_trade_value_difference,
    )
    result = reconcile_ayar_market(**valid_inputs(nav_history=history, policy=history_policy))
    assert result["nav_premium_trend"]["status"] == "BLOCKED"
    assert result["nav_premium_trend"]["reason"] == "NAV_HISTORY_TIME_SKEW_EXCEEDED"


def test_nav_premium_trend_blocks_stale_or_future_history():
    history = _nav_history([0.2, 0.6, 1.0])
    old_quote, old_nav = history[0]
    history[0] = (
        TimedValue(old_quote.source, old_quote.instrument_id, NOW - timedelta(hours=1), old_quote.value, old_quote.unit),
        TimedValue(old_nav.source, old_nav.instrument_id, NOW - timedelta(hours=1), old_nav.value, old_nav.unit),
    )
    history_policy = ReconciliationPolicy(
        max_observation_age=timedelta(minutes=20),
        max_cross_source_skew=POLICY.max_cross_source_skew,
        max_quote_nav_premium_pct=POLICY.max_quote_nav_premium_pct,
        max_spread_pct=POLICY.max_spread_pct,
        max_trade_volume_difference=POLICY.max_trade_volume_difference,
        max_trade_value_difference=POLICY.max_trade_value_difference,
    )
    result = reconcile_ayar_market(**valid_inputs(nav_history=history, policy=history_policy))
    assert result["nav_premium_trend"]["reason"] == "NAV_HISTORY_STALE_OR_FUTURE_DATED"

    history = _nav_history([0.2, 0.6, 1.0])
    future = NOW + timedelta(minutes=1)
    q, n = history[-1]
    history[-1] = (
        TimedValue(q.source, q.instrument_id, future, q.value, q.unit),
        TimedValue(n.source, n.instrument_id, future, n.value, n.unit),
    )
    result = reconcile_ayar_market(**valid_inputs(nav_history=history, policy=history_policy))
    assert result["nav_premium_trend"]["reason"] == "NAV_HISTORY_STALE_OR_FUTURE_DATED"


def test_nav_premium_trend_requires_chronological_samples_and_reports_components():
    history = _nav_history([0.2, 0.6, 1.0])
    history_policy = ReconciliationPolicy(
        max_observation_age=timedelta(minutes=20),
        max_cross_source_skew=POLICY.max_cross_source_skew,
        max_quote_nav_premium_pct=POLICY.max_quote_nav_premium_pct,
        max_spread_pct=POLICY.max_spread_pct,
        max_trade_volume_difference=POLICY.max_trade_volume_difference,
        max_trade_value_difference=POLICY.max_trade_value_difference,
    )
    result = reconcile_ayar_market(**valid_inputs(nav_history=history, policy=history_policy))
    trend = result["nav_premium_trend"]
    assert trend["quote_change_pct"] == 0.798403
    assert trend["nav_change_pct"] == 0.0
    assert trend["premium_change_pp_per_hour"] is not None

    history = _nav_history([0.2, 0.6, 1.0])
    history[0], history[1] = history[1], history[0]
    result = reconcile_ayar_market(**valid_inputs(nav_history=history, policy=history_policy))
    assert result["nav_premium_trend"]["reason"] == "NAV_HISTORY_NOT_CHRONOLOGICAL"
