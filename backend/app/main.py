import asyncio
import math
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
from .council.pipeline import evaluate_ayar_council
from .tsetmc_trade_history_api import fetch_ayar_trade_history_diagnostics
from .ayar_data_health import assess_ayar_quote_health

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


@app.get("/v1/market/ayar/health")
async def ayar_market_data_health():
    """Read-only AYAR source freshness and identity diagnostics; never signal-eligible."""
    quote = await fetch_ayar_shadow_quote()
    return assess_ayar_quote_health(quote)


@app.get("/v1/market/ayar-microstructure")
async def ayar_market_microstructure():
    """Read-only Ayar order-book and trade-tape snapshot; never signal-eligible."""
    return await fetch_ayar_microstructure()


@app.get("/v1/market/ayar-nav")
async def ayar_nav_snapshot():
    """Read-only AYAR redemption/subscription NAV diagnostics; no premium signal."""
    return await fetch_ayar_nav_snapshot()



@app.get("/v1/research/ayar-trade-history")
async def ayar_trade_history_diagnostics():
    """Read-only recent AYAR trade-derived candles; never signal or execution eligible."""
    return await asyncio.to_thread(fetch_ayar_trade_history_diagnostics)


@app.get("/v1/council/ayar")
async def ayar_council_review():
    """Run the zero-cost AYAR reviewer council on current read-only observations.

    This endpoint does not fetch or infer AYAR OHLC candles, does not call an
    external LLM, and can never produce a directional signal or authorize trades.
    """
    quote_observation, microstructure_observation = await asyncio.gather(
        fetch_ayar_shadow_quote(), fetch_ayar_microstructure()
    )
    now = datetime.now(timezone.utc)

    raw_price = quote_observation.get("price") if isinstance(quote_observation, dict) else None
    price_rial = (
        float(raw_price) * 10
        if isinstance(raw_price, (int, float)) and not isinstance(raw_price, bool)
        and math.isfinite(float(raw_price)) and float(raw_price) > 0
        else None
    )
    quote_payload = {
        "symbol": "AYAR",
        "instrument_code": str(quote_observation.get("instrument_code", "")) if isinstance(quote_observation, dict) else "",
        "source": "TSETMC",
        "status": quote_observation.get("status", "UNAVAILABLE") if isinstance(quote_observation, dict) else "UNAVAILABLE",
        "price": price_rial,
        "unit": "IRR_PER_UNIT",
        "source_timestamp": quote_observation.get("timestamp") if isinstance(quote_observation, dict) else None,
        "retrieved_at": now,
    }

    observed = microstructure_observation if isinstance(microstructure_observation, dict) else {}
    raw_book = observed.get("order_book") if isinstance(observed.get("order_book"), dict) else {}
    raw_tape = observed.get("trade_tape") if isinstance(observed.get("trade_tape"), dict) else {}
    raw_levels = raw_book.get("levels") if isinstance(raw_book.get("levels"), list) else []
    raw_trades = raw_tape.get("trades") if isinstance(raw_tape.get("trades"), list) else []
    microstructure_snapshot = {
        "symbol": "AYAR" if observed.get("symbol") in {"AYAR", "عیار"} else observed.get("symbol"),
        "instrument_code": observed.get("instrument_code"),
        "status": observed.get("status", "UNAVAILABLE"),
        "price_unit": "TOMAN_PER_UNIT",
        "order_book": {
            "status": raw_book.get("status", "UNAVAILABLE"),
            "exchange_timestamp": raw_book.get("exchange_timestamp"),
            "timestamp_quality": raw_book.get("timestamp_quality", "MISSING"),
            "levels": [
                {
                    "bid_price": row.get("bid_price_toman"),
                    "bid_volume_units": row.get("bid_volume_units"),
                    "ask_price": row.get("ask_price_toman"),
                    "ask_volume_units": row.get("ask_volume_units"),
                }
                for row in raw_levels if isinstance(row, dict)
            ],
        },
        "trade_tape": {
            "status": raw_tape.get("status", "UNAVAILABLE"),
            "exchange_timestamp": raw_tape.get("exchange_timestamp"),
            "timestamp_quality": raw_tape.get("timestamp_quality", "MISSING"),
            "trades": [
                {
                    "price_per_unit": row.get("price_toman_per_unit"),
                    "volume_units": row.get("volume_units"),
                    "cancel_state": row.get("cancel_state"),
                    "exchange_timestamp": row.get("exchange_timestamp", row.get("timestamp")),
                }
                for row in raw_trades if isinstance(row, dict)
            ],
        },
    }

    result = evaluate_ayar_council(
        quote_payload=quote_payload,
        microstructure_snapshot=microstructure_snapshot,
        now=now,
    )
    result["generated_at"] = now.isoformat()
    result["source_observations"] = {
        "quote_status": quote_observation.get("status") if isinstance(quote_observation, dict) else "UNAVAILABLE",
        "quote_reason": quote_observation.get("reason") if isinstance(quote_observation, dict) else "QUOTE_RESPONSE_INVALID",
        "microstructure_status": observed.get("status", "UNAVAILABLE"),
        "microstructure_reason": observed.get("reason"),
    }
    return result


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
    symbol = payload.symbol.upper()
    # Only global XAU/USD currently has an approved server-side OHLC pipeline.
    # Iranian retail quotes (NerkhAra) and the Ayar ETF are different instruments
    # and must never be used as a live-price gate or proxy for XAU/USD scalping.
    if symbol != "XAUUSD":
        return SignalResponse(
            symbol=symbol,
            action="NO_TRADE",
            status="NO_SETUP",
            reason="Signal blocked: this instrument has no independently validated server-side OHLC pipeline yet.",
            evaluated_at=datetime.now(timezone.utc),
            analysis={
                "market_data_status": "UNSUPPORTED_INSTRUMENT",
                "signal_blocked_by_data_quality": True,
                "execution_enabled": False,
            },
        )

    # Do not qualify XAU/USD signals using NerkhAra's roughly ten-minute
    # reference snapshot. Signal eligibility depends only on the authenticated,
    # completed XAUS+BIQUOTE candles and their verified source provenance.
    verified = await fetch_server_verified_candles(symbol, payload.timeframe)
    verified_meta = verified.get("metadata") if isinstance(verified.get("metadata"), dict) else {}
    verified_quality_ok = (
        verified.get("status") == "LIVE"
        and verified_meta.get("provenance_verified") is True
        and verified_meta.get("source_independence_verified") is True
        and verified_meta.get("source_independence_status") == "VERIFIED"
        and verified_meta.get("source_quality") == "CONVERGED"
        and isinstance(verified_meta.get("data_quality"), dict)
        and verified_meta["data_quality"].get("status") == "CLEAN"
    )
    if not verified_quality_ok:
        return SignalResponse(
            symbol=symbol, action="NO_TRADE", status="NO_SETUP",
            reason="Signal blocked: server-side OHLC provenance, independent-source verification, or candle quality is unavailable.",
            evaluated_at=datetime.now(timezone.utc),
            analysis={
                "market_data_status": "UNAVAILABLE_OR_UNVERIFIED",
                "signal_blocked_by_data_quality": True,
                "candle_data_origin": "SERVER_PROVIDER_CONSENSUS_UNAVAILABLE",
                "signal_blocked_by_candle_provenance": True,
                "candle_data_reason": verified.get("reason"),
                "candle_data_metadata": verified_meta,
                "execution_enabled": False,
            },
        )

    # Confirmation candles must pass the same strict provenance and quality gates.
    confirmation_timeframes = {"15m": "1h", "1h": "1d"}
    confirmation_timeframe = confirmation_timeframes.get(payload.timeframe)
    if confirmation_timeframe is None:
        return SignalResponse(
            symbol=symbol, action="NO_TRADE", status="NO_SETUP",
            reason="Signal blocked: no verified higher-timeframe confirmation pipeline exists for this timeframe.",
            evaluated_at=datetime.now(timezone.utc),
            analysis={
                "candle_data_origin": "SERVER_PROVIDER_CONSENSUS",
                "signal_blocked_by_confirmation_provenance": True,
                "confirmation_timeframe": None,
                "execution_enabled": False,
            },
        )
    verified_confirmation = await fetch_server_verified_candles(symbol, confirmation_timeframe)
    confirmation_meta = (
        verified_confirmation.get("metadata")
        if isinstance(verified_confirmation.get("metadata"), dict) else {}
    )
    confirmation_quality_ok = (
        verified_confirmation.get("status") == "LIVE"
        and confirmation_meta.get("provenance_verified") is True
        and confirmation_meta.get("source_independence_verified") is True
        and confirmation_meta.get("source_independence_status") == "VERIFIED"
        and confirmation_meta.get("source_quality") == "CONVERGED"
        and isinstance(confirmation_meta.get("data_quality"), dict)
        and confirmation_meta["data_quality"].get("status") == "CLEAN"
    )
    if not confirmation_quality_ok:
        return SignalResponse(
            symbol=symbol, action="NO_TRADE", status="NO_SETUP",
            reason="Signal blocked: higher-timeframe OHLC provenance, independent-source verification, or candle quality is unavailable.",
            evaluated_at=datetime.now(timezone.utc),
            analysis={
                "candle_data_origin": "SERVER_PROVIDER_CONSENSUS",
                "signal_blocked_by_confirmation_provenance": True,
                "confirmation_timeframe": confirmation_timeframe,
                "confirmation_data_reason": verified_confirmation.get("reason"),
                "confirmation_data_metadata": confirmation_meta,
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
        "market_data_status": "VERIFIED_OHLC",
        "market_data_source": "XAUS+BIQUOTE_PROVIDER_CONSENSUS",
        "market_data_quality": verified_meta.get("source_quality"),
        "candle_data_origin": "SERVER_PROVIDER_CONSENSUS",
        "signal_blocked_by_data_quality": False,
        "signal_blocked_by_candle_provenance": False,
        "candle_data_metadata": verified_meta,
        "confirmation_data_metadata": confirmation_meta,
        "client_candles_ignored": True,
        "client_confirmation_candles_ignored": True,
        "execution_enabled": False,
    }
    return result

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

