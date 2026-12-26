"""Single fail-closed orchestration path for AYAR research analysis.

This module composes existing validators; it does not fetch market data, grant
provider authority, approve signals, or enable execution.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from .ayar_analysis import analyze_ayar_candles
from .ayar_reconciliation import (
    DailyTradeSummary, OrderBook, ReconciliationPolicy, TimedValue, Trade,
    reconcile_ayar_market,
)
from .instrument_identity import InstrumentIdentity
from .market_data_validation import MarketDataSnapshot, validate_ayar_snapshot
from .session_calendar import SessionCalendar
from .tsetmc_ayar_microstructure import (
    summarize_order_book_depth, summarize_trade_tape_activity,
)


def _blocked(stage: str, reason: str, *, validation: dict | None = None,
             reconciliation: dict | None = None) -> dict[str, Any]:
    return {
        "status": "BLOCKED",
        "decision": "WAIT",
        "stage": stage,
        "reason": reason,
        "validation": validation,
        "reconciliation": reconciliation,
        "analysis": None,
        "signal_eligible": False,
        "execution_enabled": False,
        "entry": None,
        "stop_loss": None,
        "take_profit": None,
    }


def evaluate_ayar_research_pipeline(
    *,
    snapshot: MarketDataSnapshot | None,
    identity: InstrumentIdentity | None,
    calendar: SessionCalendar | None,
    quote: TimedValue | None,
    nav: TimedValue | None,
    order_book: OrderBook | None,
    trades: list[Trade] | tuple[Trade, ...] | None,
    daily_summary: DailyTradeSummary | None,
    policy: ReconciliationPolicy | None,
    now: datetime,
    trade_tape_activity: dict | None = None,
    order_book_depth: dict | None = None,
    nav_history: list[tuple[TimedValue, TimedValue]] | tuple[tuple[TimedValue, TimedValue], ...] | None = None,
) -> dict[str, Any]:
    """Run snapshot -> reconciliation -> technical analysis, failing closed.

    All inputs are caller-supplied, read-only observations. A successful result
    means only that the supplied payloads passed these structural checks.
    """
    if identity is None or snapshot is None or snapshot.identity != identity:
        return _blocked("IDENTITY", "PIPELINE_IDENTITY_MISSING_OR_INCONSISTENT")

    validation = validate_ayar_snapshot(snapshot, now=now)
    if validation.get("status") != "VALIDATED_SHAPE_ONLY":
        return _blocked("MARKET_DATA_VALIDATION", validation.get("reason", "MARKET_DATA_VALIDATION_FAILED"),
                        validation=validation)

    reconciliation = reconcile_ayar_market(
        identity=identity, quote=quote, nav=nav, order_book=order_book,
        trades=trades, daily_summary=daily_summary, policy=policy, now=now,
        nav_history=nav_history,
    )
    if reconciliation.get("status") != "RECONCILED_SHAPE_ONLY":
        return _blocked("MARKET_RECONCILIATION",
                        reconciliation.get("reason", "MARKET_RECONCILIATION_FAILED"),
                        validation=validation, reconciliation=reconciliation)

    analysis = analyze_ayar_candles(
        snapshot.candles, symbol=snapshot.symbol, timeframe=snapshot.timeframe,
        now=now, calendar=calendar, identity=identity,
    )
    if analysis.get("status") != "RESEARCH_ONLY":
        return _blocked("TECHNICAL_ANALYSIS", analysis.get("reason", "TECHNICAL_ANALYSIS_BLOCKED"),
                        validation=validation, reconciliation=reconciliation)

    trade_activity = summarize_trade_tape_activity(trade_tape_activity) if trade_tape_activity is not None else None
    depth_activity = summarize_order_book_depth(order_book_depth) if order_book_depth is not None else None

    return {
        "status": "RESEARCH_ONLY",
        "decision": "WAIT",
        "stage": "COMPLETE",
        "reason": "All supplied payloads passed shape checks; source authority, official session provenance, fee/slippage validation and strategy approval remain outstanding.",
        "validation": validation,
        "reconciliation": reconciliation,
        "analysis": analysis,
        "trade_activity_diagnostics": trade_activity,
        "trade_activity_used_for_signal_score": False,
        "order_book_depth_diagnostics": depth_activity,
        "order_book_depth_used_for_signal_score": False,
        "signal_eligible": False,
        "execution_enabled": False,
        "entry": None,
        "stop_loss": None,
        "take_profit": None,
    }
