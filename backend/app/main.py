from datetime import datetime, timezone
from fastapi import FastAPI, HTTPException
from .engine import evaluate
from .schemas import Candle, EvaluateRequest, SignalResponse
from .verified_market_data import fetch_server_verified_candles
from .market_data import market_snapshot
from .tsetmc_ayar import fetch_ayar_shadow_quote
from .config import DEFAULT_RISK_PER_TRADE, MAX_DAILY_LOSS, MAX_DRAWDOWN
from .risk import PositionSizeRequest, calculate_position_size, TradePlanRequest, validate_trade_plan, AtrTradePlanRequest, build_atr_trade_plan
from .backtest import BacktestRequest, WalkForwardRequest, backtest, run_walk_forward_backtest
from .historical_backtest import LivePolicyBacktestRequest, run_risk_managed_mtf_backtest
from .live_policy_walk_forward import LivePolicyWalkForwardRequest, run_live_policy_walk_forward
from .historical_quality import CandleQualityRequest, inspect_candle_series
from .historical_session_audit import audit_session_candles
from .historical_dataset_audit import HistoricalDatasetAuditRequest, audit_historical_dataset_pair
from .provider_lineage_audit import ProviderLineageAuditRequest, audit_provider_lineage
from .live_source_diagnostic import get_live_source_diagnostic

app = FastAPI(
    title="Ayyar Smart Trader API",
    version="0.4.0",
    description="Iran and global gold market data with source timestamps, stale-data protection and conservative signal evaluation.",
)


@app.get("/health")
def health():
    return {"status": "ok", "service": "ayyar-smart-trader-api", "version": "0.4.0"}


@app.get("/v1/market/status")
async def market_status():
    snapshot = await market_snapshot()
    return {
        "status": snapshot["status"],
        "as_of": snapshot["as_of"],
        "live_quotes": sum(1 for q in snapshot["quotes"] if q["status"] == "LIVE"),
        "total_quotes": len(snapshot["quotes"]),
        "attribution": snapshot["attribution"],
    }


@app.get("/v1/market/quotes")
async def market_quotes():
    return await market_snapshot()


@app.get("/v1/market/ayar")
async def ayar_market_quote():
    """Read-only TSETMC Ayar ETF quote; never used by the signal engine."""
    return await fetch_ayar_shadow_quote()


@app.get("/v1/risk/policy")
def risk_policy():
    return {
        "default_risk_per_trade": DEFAULT_RISK_PER_TRADE,
        "max_daily_loss": MAX_DAILY_LOSS,
        "max_drawdown": MAX_DRAWDOWN,
        "execution_enabled": False,
        "note": "Risk limits are policy defaults; broker-specific sizing and execution remain disabled until instrument specifications are verified.",
    }


@app.post("/v1/risk/position-size")
def position_size(payload: PositionSizeRequest):
    return calculate_position_size(payload)


@app.post("/v1/risk/validate-trade-plan")
def validate_plan(payload: TradePlanRequest):
    return validate_trade_plan(payload)


@app.post("/v1/risk/atr-trade-plan")
def atr_trade_plan(payload: AtrTradePlanRequest):
    return build_atr_trade_plan(payload)


SIGNAL_QUOTE_SYMBOLS = {
    "XAUUSD": "XAUUSD",
    "GOLD18": "GOLD18",
    "GOLD24": "GOLD24",
    "MESGHAL": "MESGHAL",
    "COIN_EMAMI": "COIN_EMAMI",
    "COIN_HALF": "COIN_HALF",
    "COIN_QUARTER": "COIN_QUARTER",
}


@app.post("/v1/signals/evaluate", response_model=SignalResponse)
async def evaluate_signal(payload: EvaluateRequest):
    # Signal generation is fail-closed: the server, not the caller, verifies
    # that the corresponding live reference quote has multi-source consensus.
    snapshot = await market_snapshot()
    quote_symbol = SIGNAL_QUOTE_SYMBOLS.get(payload.symbol.upper())
    quote = next(
        (item for item in snapshot.get("quotes", [])
         if item.get("symbol") == quote_symbol),
        None,
    ) if quote_symbol else None
    meta = quote.get("meta") if isinstance(quote, dict) else {}
    meta = meta if isinstance(meta, dict) else {}
    source_quality = meta.get("source_quality", "UNKNOWN")
    sources = meta.get("sources")
    spread_pct = meta.get("spread_pct")
    quality_ok = (
        quote is not None
        and quote.get("status") == "LIVE"
        and source_quality == "CONVERGED"
        and isinstance(sources, int) and not isinstance(sources, bool) and sources >= 2
        and isinstance(spread_pct, (int, float)) and not isinstance(spread_pct, bool)
        and 0 <= spread_pct <= 0.5
    )
    if not quality_ok:
        return SignalResponse(
            symbol=payload.symbol.upper(),
            action="NO_TRADE",
            status="NO_SETUP",
            reason="Signal blocked: the live reference quote is unavailable or lacks verified multi-source consensus (at least two sources, spread no greater than 0.5%).",
            evaluated_at=datetime.now(timezone.utc),
            analysis={
                "market_data_quality": source_quality,
                "market_data_sources": sources,
                "market_data_spread_pct": spread_pct,
                "market_data_status": quote.get("status") if quote else "UNAVAILABLE",
                "signal_blocked_by_data_quality": True,
                "execution_enabled": False,
            },
        )
    # Ignore all client-provided candles. The only signal-eligible OHLC input
    # comes from the authenticated Worker endpoint after two-provider consensus.
    verified = await fetch_server_verified_candles(payload.symbol, payload.timeframe)
    if verified.get("status") != "LIVE":
        return SignalResponse(
            symbol=payload.symbol.upper(), action="NO_TRADE", status="NO_SETUP",
            reason="Signal blocked: server-side provider-consensus candles are unavailable or not verified.",
            evaluated_at=datetime.now(timezone.utc),
            analysis={
                "market_data_quality": source_quality,
                "market_data_sources": sources,
                "market_data_spread_pct": spread_pct,
                "market_data_status": quote.get("status"),
                "signal_blocked_by_data_quality": False,
                "candle_data_origin": "SERVER_PROVIDER_CONSENSUS_UNAVAILABLE",
                "signal_blocked_by_candle_provenance": True,
                "candle_data_reason": verified.get("reason"),
                "candle_data_metadata": verified.get("metadata", {}),
                "execution_enabled": False,
            },
        )

    # Confirmation candles must come from the same authenticated provider-consensus
    # pipeline. Never accept client-supplied higher-timeframe candles.
    confirmation_timeframes = {"15m": "1h", "1h": "1d"}
    confirmation_timeframe = confirmation_timeframes.get(payload.timeframe)
    if confirmation_timeframe is None:
        return SignalResponse(
            symbol=payload.symbol.upper(), action="NO_TRADE", status="NO_SETUP",
            reason="Signal blocked: no verified higher-timeframe confirmation pipeline exists for this timeframe.",
            evaluated_at=datetime.now(timezone.utc),
            analysis={
                "candle_data_origin": "SERVER_PROVIDER_CONSENSUS",
                "signal_blocked_by_confirmation_provenance": True,
                "confirmation_timeframe": None,
                "execution_enabled": False,
            },
        )
    verified_confirmation = await fetch_server_verified_candles(
        payload.symbol, confirmation_timeframe
    )
    if verified_confirmation.get("status") != "LIVE":
        return SignalResponse(
            symbol=payload.symbol.upper(), action="NO_TRADE", status="NO_SETUP",
            reason="Signal blocked: server-side higher-timeframe confirmation candles are unavailable or not verified.",
            evaluated_at=datetime.now(timezone.utc),
            analysis={
                "market_data_quality": source_quality,
                "market_data_sources": sources,
                "market_data_spread_pct": spread_pct,
                "candle_data_origin": "SERVER_PROVIDER_CONSENSUS",
                "signal_blocked_by_confirmation_provenance": True,
                "confirmation_timeframe": confirmation_timeframe,
                "confirmation_data_reason": verified_confirmation.get("reason"),
                "confirmation_data_metadata": verified_confirmation.get("metadata", {}),
                "execution_enabled": False,
            },
        )

    server_payload = payload.model_copy(update={
        "candles": [Candle.model_validate(row) for row in verified["candles"]],
        "confirmation_candles": [
            Candle.model_validate(row) for row in verified_confirmation["candles"]
        ],
    })
    result = evaluate(server_payload)
    result.analysis = {
        **result.analysis,
        "market_data_quality": source_quality,
        "market_data_sources": sources,
        "market_data_spread_pct": spread_pct,
        "market_data_status": quote.get("status"),
        "signal_blocked_by_data_quality": False,
        "candle_data_origin": "SERVER_PROVIDER_CONSENSUS",
        "signal_blocked_by_candle_provenance": False,
        "candle_data_metadata": verified.get("metadata", {}),
        "client_candles_ignored": True,
        "client_confirmation_candles_ignored": True,
        "execution_enabled": False,
    }
    return result


@app.post("/v1/research/data-quality")
def historical_data_quality(payload: CandleQualityRequest):
    return inspect_candle_series(payload.candles, payload.timeframe)


@app.get("/v1/research/live-source-diagnostic")
async def live_source_diagnostic():
    return await get_live_source_diagnostic()


@app.post("/v1/research/provider-lineage-audit")
def provider_lineage_audit(payload: ProviderLineageAuditRequest):
    return audit_provider_lineage(payload.first, payload.second)


@app.post("/v1/research/dataset-audit")
def historical_dataset_audit(payload: HistoricalDatasetAuditRequest):
    try:
        return audit_historical_dataset_pair(
            payload.signal_candles,
            payload.confirmation_candles,
            signal_timeframe=payload.signal_timeframe,
            confirmation_timeframe=payload.confirmation_timeframe,
            instrument=payload.instrument,
            declared_source=payload.declared_source,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail={"message": str(exc)}) from exc


def _historical_backtest_admission(candles, timeframe):
    quality = inspect_candle_series(candles, timeframe)
    session_timeframe = {"15m": "m15", "1h": "h1"}.get(timeframe)
    session_audit = audit_session_candles(candles, session_timeframe) if session_timeframe else None
    if quality["status"] != "CLEAN":
        return quality, session_audit, "Historical candle series is not continuous and valid for the selected timeframe."
    if session_audit is not None and session_audit["outside_base_session_count"] > 0:
        return quality, session_audit, "Historical candles include timestamps outside the approved base trading session."
    if session_audit is not None and session_audit["flat_candle_count"] > 0:
        return quality, session_audit, "Historical candles include zero-range candles; inspect source quality before backtesting."
    return quality, session_audit, None


@app.post("/v1/backtest/ema-crossover")
def ema_crossover_backtest(payload: BacktestRequest):
    quality, session_audit, admission_error = _historical_backtest_admission(payload.candles, payload.timeframe)
    if admission_error:
        raise HTTPException(
            status_code=422,
            detail={
                "message": "Backtest blocked: " + admission_error,
                "data_quality": quality,
                "session_audit": session_audit,
                "interpolation_applied": False,
            },
        )
    result = backtest(payload)
    result["session_audit"] = session_audit
    result["data_quality"] = {
        "status": quality["status"],
        "timeframe": quality["timeframe"],
        "candle_count": quality["candle_count"],
        "gap_count": quality["gap_count"],
        "missing_intervals": quality["missing_intervals"],
        "interpolation_applied": False,
    }
    return result

@app.post("/v1/backtest/walk-forward")
def walk_forward_backtest(payload: WalkForwardRequest):
    quality, session_audit, admission_error = _historical_backtest_admission(payload.candles, payload.timeframe)
    if admission_error:
        raise HTTPException(
            status_code=422,
            detail={
                "message": "Walk-forward backtest blocked: " + admission_error,
                "data_quality": quality,
                "session_audit": session_audit,
                "interpolation_applied": False,
            },
        )
    result = run_walk_forward_backtest(
        payload.candles,
        initial_train_size=payload.initial_train_size,
        test_size=payload.test_size,
        starting_capital=payload.starting_capital,
        fee_bps=payload.fee_bps,
        slippage_bps=payload.slippage_bps,
        spread_bps=payload.spread_bps,
    )
    result["session_audit"] = session_audit
    result["data_quality"] = {
        "status": quality["status"],
        "timeframe": quality["timeframe"],
        "candle_count": quality["candle_count"],
        "gap_count": quality["gap_count"],
        "missing_intervals": quality["missing_intervals"],
        "interpolation_applied": False,
    }
    return result



@app.post("/v1/backtest/live-policy")
def live_policy_backtest(payload: LivePolicyBacktestRequest):
    signal_quality, signal_session, signal_error = _historical_backtest_admission(
        payload.signal_candles, payload.signal_timeframe
    )
    confirmation_quality, confirmation_session, confirmation_error = _historical_backtest_admission(
        payload.confirmation_candles, payload.confirmation_timeframe
    )
    if signal_error or confirmation_error:
        raise HTTPException(
            status_code=422,
            detail={
                "message": "Live-policy backtest blocked: " + (signal_error or confirmation_error),
                "signal_data_quality": signal_quality,
                "confirmation_data_quality": confirmation_quality,
                "signal_session_audit": signal_session,
                "confirmation_session_audit": confirmation_session,
                "interpolation_applied": False,
            },
        )
    timeframe_minutes = {"15m": 15, "1h": 60, "1d": 1440}
    try:
        result = run_risk_managed_mtf_backtest(
            payload.signal_candles,
            payload.confirmation_candles,
            signal_timeframe_minutes=timeframe_minutes[payload.signal_timeframe],
            confirmation_timeframe_minutes=timeframe_minutes[payload.confirmation_timeframe],
            starting_capital=payload.starting_capital,
            risk_pct=payload.risk_pct,
            stop_atr_multiple=payload.stop_atr_multiple,
            reward_risk_ratio=payload.reward_risk_ratio,
            fee_bps=payload.fee_bps,
            slippage_bps=payload.slippage_bps,
            spread_bps=payload.spread_bps,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail={"message": str(exc)}) from exc
    result["data_quality"] = {
        "signal": signal_quality,
        "confirmation": confirmation_quality,
        "interpolation_applied": False,
    }
    result["session_audit"] = {
        "signal": signal_session,
        "confirmation": confirmation_session,
    }
    return result


@app.post("/v1/backtest/live-policy-walk-forward")
def live_policy_walk_forward(payload: LivePolicyWalkForwardRequest):
    signal_quality, signal_session, signal_error = _historical_backtest_admission(
        payload.signal_candles, payload.signal_timeframe
    )
    confirmation_quality, confirmation_session, confirmation_error = _historical_backtest_admission(
        payload.confirmation_candles, payload.confirmation_timeframe
    )
    if signal_error or confirmation_error:
        raise HTTPException(
            status_code=422,
            detail={
                "message": "Live-policy walk-forward blocked: " + (signal_error or confirmation_error),
                "signal_data_quality": signal_quality,
                "confirmation_data_quality": confirmation_quality,
                "signal_session_audit": signal_session,
                "confirmation_session_audit": confirmation_session,
                "interpolation_applied": False,
            },
        )
    timeframe_minutes = {"15m": 15, "1h": 60, "1d": 1440}
    try:
        result = run_live_policy_walk_forward(
            payload.signal_candles,
            payload.confirmation_candles,
            signal_timeframe_minutes=timeframe_minutes[payload.signal_timeframe],
            confirmation_timeframe_minutes=timeframe_minutes[payload.confirmation_timeframe],
            initial_train_size=payload.initial_train_size,
            test_size=payload.test_size,
            starting_capital=payload.starting_capital,
            risk_pct=payload.risk_pct,
            stop_atr_multiple=payload.stop_atr_multiple,
            reward_risk_ratio=payload.reward_risk_ratio,
            fee_bps=payload.fee_bps,
            slippage_bps=payload.slippage_bps,
            spread_bps=payload.spread_bps,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail={"message": str(exc)}) from exc
    result["data_quality"] = {
        "signal": signal_quality,
        "confirmation": confirmation_quality,
        "interpolation_applied": False,
    }
    result["session_audit"] = {
        "signal": signal_session,
        "confirmation": confirmation_session,
    }
    return result
