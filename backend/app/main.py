import asyncio
from datetime import datetime, timezone
from fastapi import FastAPI, HTTPException
from .engine import evaluate
from .schemas import Candle, EvaluateRequest, SignalResponse
from .verified_market_data import fetch_server_verified_candles
from .market_data import market_snapshot
from .tsetmc_ayar import fetch_ayar_shadow_quote
from .iran_gold_etfs import fetch_iran_gold_etfs
from .tsetmc_ayar_microstructure import fetch_ayar_microstructure
from .tsetmc_ayar_nav import fetch_ayar_nav_snapshot
from .config import DEFAULT_RISK_PER_TRADE, MAX_DAILY_LOSS, MAX_DRAWDOWN
from .risk import PositionSizeRequest, calculate_position_size, TradePlanRequest, validate_trade_plan, AtrTradePlanRequest, build_atr_trade_plan, PortfolioRiskRequest, evaluate_portfolio_risk
from .backtest import BacktestRequest, WalkForwardRequest, backtest, run_walk_forward_backtest
from .historical_quality import CandleQualityRequest, inspect_candle_series
from .historical_session_audit import audit_session_candles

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


@app.get("/v1/market/ayar-microstructure")
async def ayar_market_microstructure():
    """Read-only Ayar order-book and trade-tape snapshot; never signal-eligible."""
    return await fetch_ayar_microstructure()


@app.get("/v1/market/ayar-nav")
async def ayar_nav_snapshot():
    """Read-only AYAR redemption/subscription NAV diagnostics; no premium signal."""
    return await fetch_ayar_nav_snapshot()


@app.get("/v1/market/iran-gold-context")
async def iran_gold_market_context():
    """Read-only multi-market context; no component is signal-eligible."""
    references, gold_etfs, ayar = await asyncio.gather(
        market_snapshot(), fetch_iran_gold_etfs(), fetch_ayar_shadow_quote()
    )
    return {
        "status": "PARTIAL" if references.get("status") != "LIVE" or gold_etfs.get("status") != "LIVE" or ayar.get("status") != "LIVE" else "LIVE",
        "as_of": datetime.now(timezone.utc),
        "primary_execution_instrument": "عیار",
        "primary_instrument_quote": ayar,
        "iranian_gold_etf_comparison": gold_etfs,
        "domestic_and_global_reference_quotes": references,
        "signal_eligible": False,
        "execution_enabled": False,
        "notice": "این خروجی فقط زمینه تحلیلی چندبازاری است؛ تا اعتبارسنجی کندل‌های اختصاصی عیار، NAV، نقدشوندگی و هزینه معامله، سیگنال خرید/فروش تولید نمی‌شود."
    }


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


@app.post("/v1/risk/portfolio-check")
def portfolio_check(payload: PortfolioRiskRequest):
    return evaluate_portfolio_risk(payload)


@app.post("/v1/risk/validate-trade-plan")
def validate_plan(payload: TradePlanRequest):
    return validate_trade_plan(payload)


@app.post("/v1/risk/atr-trade-plan")
def atr_trade_plan(payload: AtrTradePlanRequest):
    return build_atr_trade_plan(payload)


@app.post("/v1/signals/evaluate", response_model=SignalResponse)
async def evaluate_signal(payload: EvaluateRequest):
    """Fail-closed signal endpoint while the Iran-only instrument pipeline is built.

    XAUUSD/global feeds are intentionally out of scope. The Ayar ETF endpoint
    remains read-only until its quote, NAV, order-book, trade-tape and session
    data have passed the dedicated Iranian-market admission checks.
    """
    symbol = payload.symbol.strip().upper() or "UNKNOWN"
    is_iran_target = symbol in {"AYAR", "عیار"}
    return SignalResponse(
        symbol="AYAR" if is_iran_target else symbol,
        action="NO_TRADE",
        status="NO_SETUP",
        reason=(
            "سیگنال عیار هنوز فعال نیست؛ داده زنده و مستقلِ قیمت، NAV، سفارش‌ها، "
            "معاملات و نقدشوندگی عیار باید اعتبارسنجی شود."
            if is_iran_target else
            "این نماد خارج از محدوده پروژه است؛ سامانه فقط بازار طلای ایران را پشتیبانی خواهد کرد."
        ),
        evaluated_at=datetime.now(timezone.utc),
        analysis={
            "market_scope": "IRAN_GOLD_ONLY",
            "instrument": "AYAR_ETF" if is_iran_target else "OUT_OF_SCOPE",
            "market_data_status": "NOT_SIGNAL_READY",
            "signal_blocked_by_data_quality": True,
            "signal_blocked_by_instrument_scope": not is_iran_target,
            "execution_enabled": False,
            "legacy_global_signal_engine_disabled": True,
        },
    )

@app.post("/v1/research/data-quality")
def historical_data_quality(payload: CandleQualityRequest):
    return inspect_candle_series(payload.candles, payload.timeframe)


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

