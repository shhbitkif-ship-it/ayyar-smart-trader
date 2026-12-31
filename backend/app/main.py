import asyncio
import json
import os
from datetime import datetime, timezone
from fastapi import FastAPI, HTTPException, Query, Request
from .engine import evaluate
from .schemas import Candle, EvaluateRequest, SignalResponse
from .verified_market_data import fetch_server_verified_candles
from .market_data import market_snapshot
from .tsetmc_ayar import fetch_ayar_shadow_quote
from .ayar_market_state import evaluate_ayar_trading_state
from .iran_gold_etfs import fetch_iran_gold_etfs
from .tsetmc_ayar_microstructure import fetch_ayar_microstructure
from .tsetmc_ayar_nav import fetch_ayar_nav_snapshot
from .ayar_history_store import AyarSnapshotStore, HistoryStoreUnavailable
from .ayar_d1_history_store import AyarD1SnapshotStore, get_ayar_history_store
from .tsetmc_ayar_history_fetcher import fetch_ayar_executed_trade_history
from .config import DEFAULT_RISK_PER_TRADE, MAX_DAILY_LOSS, MAX_DRAWDOWN
from .risk import PositionSizeRequest, calculate_position_size, TradePlanRequest, validate_trade_plan, AtrTradePlanRequest, build_atr_trade_plan, PortfolioRiskRequest, evaluate_portfolio_risk
from .backtest import BacktestRequest, WalkForwardRequest, backtest, run_walk_forward_backtest
from .historical_quality import CandleQualityRequest, inspect_candle_series
from .historical_session_audit import audit_session_candles
from .ayar_relay_ingest import (
    MAX_ENVELOPE_BYTES, SQLiteReplayStore, accept_signed_envelope,
    accept_device_signed_envelope,
)
from .ayar_device_registry import (
    DevicePairingRejected, DeviceRegistryUnavailable, SQLiteDeviceRegistry,
)

app = FastAPI(
    title="Ayyar Smart Trader API",
    version="0.4.0",
    description="Iran and global gold market data with source timestamps, stale-data protection and conservative signal evaluation.",
)


@app.post("/v1/relay/devices/register")
async def register_ayar_relay_device(request: Request):
    """Consume one operator-provisioned pairing token and store a device public key."""
    pairing_token = os.environ.get("AYAR_DEVICE_PAIRING_TOKEN", "")
    pairing_expires_raw = os.environ.get("AYAR_DEVICE_PAIRING_EXPIRES_AT", "")
    database_path = os.environ.get("AYAR_RELAY_DB_PATH", "")
    if len(pairing_token.encode("utf-8")) < 32 or not database_path or database_path == ":memory:" or not pairing_expires_raw:
        raise HTTPException(status_code=503, detail="Device pairing is not configured.")
    try:
        pairing_expires_at = datetime.fromisoformat(pairing_expires_raw.replace("Z", "+00:00"))
    except ValueError:
        raise HTTPException(status_code=503, detail="Device pairing expiry is invalid.")
    if pairing_expires_at.tzinfo is None or pairing_expires_at.utcoffset() is None:
        raise HTTPException(status_code=503, detail="Device pairing expiry must include a timezone.")
    if datetime.now(timezone.utc) >= pairing_expires_at.astimezone(timezone.utc):
        raise HTTPException(status_code=410, detail="Device pairing token has expired.")
    content_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if content_type != "application/json":
        raise HTTPException(status_code=415, detail="Content-Type must be application/json.")
    content_length = request.headers.get("content-length")
    if content_length:
        try:
            if int(content_length) > 8192:
                raise HTTPException(status_code=413, detail="Pairing request is too large.")
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid Content-Length.")
    body = await request.body()
    if len(body) > 8192:
        raise HTTPException(status_code=413, detail="Pairing request is too large.")
    try:
        payload = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise HTTPException(status_code=400, detail="Pairing request must be valid JSON.")
    if not isinstance(payload, dict) or set(payload) != {"pairing_token", "public_key"}:
        raise HTTPException(status_code=400, detail="Pairing request fields are invalid.")
    try:
        result = SQLiteDeviceRegistry(database_path).register_once(
            pairing_token=payload["pairing_token"],
            expected_token=pairing_token,
            public_key_b64=payload["public_key"],
        )
    except DevicePairingRejected as error:
        raise HTTPException(status_code=401, detail=str(error)) from error
    except DeviceRegistryUnavailable as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
    return {
        **result,
        "notice": "Device public key registered. Observation ingestion is not enabled by registration.",
        "signal_eligible": False,
        "execution_enabled": False,
    }


@app.post("/v1/relay/devices/{device_id}/revoke")
async def revoke_ayar_relay_device(device_id: str, request: Request):
    """Revoke a registered relay device using a separately provisioned operator token."""
    admin_token = os.environ.get("AYAR_DEVICE_ADMIN_TOKEN", "")
    supplied_token = request.headers.get("x-ayar-admin-token", "")
    if len(admin_token.encode("utf-8")) < 32:
        raise HTTPException(status_code=503, detail="Device administration is not configured.")
    import hmac
    if not hmac.compare_digest(supplied_token, admin_token):
        raise HTTPException(status_code=401, detail="Device administration authorization failed.")
    database_path = os.environ.get("AYAR_RELAY_DB_PATH", "")
    if not database_path or database_path == ":memory:":
        raise HTTPException(status_code=503, detail="Persistent device registry is unavailable.")
    try:
        revoked = SQLiteDeviceRegistry(database_path).revoke(device_id)
    except DeviceRegistryUnavailable as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
    if not revoked:
        raise HTTPException(status_code=404, detail="Active device was not found.")
    return {
        "device_id": device_id,
        "status": "REVOKED",
        "signal_eligible": False,
        "execution_enabled": False,
    }


@app.post("/v1/relay/devices/{device_id}/observations")
async def ingest_ayar_device_observation(device_id: str, request: Request):
    """Accept read-only observations signed by an enrolled Ed25519 device."""
    database_path = os.environ.get("AYAR_RELAY_DB_PATH", "")
    if not database_path or database_path == ":memory:":
        raise HTTPException(status_code=503, detail="Persistent device registry is unavailable.")
    if not device_id or len(device_id) > 64:
        raise HTTPException(status_code=400, detail="Device ID is invalid.")
    content_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if content_type != "application/json":
        raise HTTPException(status_code=415, detail="Content-Type must be application/json.")
    content_length = request.headers.get("content-length")
    if content_length:
        try:
            if int(content_length) > MAX_ENVELOPE_BYTES:
                raise HTTPException(status_code=413, detail="Relay envelope is too large.")
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid Content-Length.")
    chunks = []
    total = 0
    async for chunk in request.stream():
        total += len(chunk)
        if total > MAX_ENVELOPE_BYTES:
            raise HTTPException(status_code=413, detail="Relay envelope is too large.")
        chunks.append(chunk)
    try:
        envelope = json.loads(b"".join(chunks).decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise HTTPException(status_code=400, detail="Relay envelope must be valid UTF-8 JSON.")
    if not isinstance(envelope, dict) or envelope.get("device_id") != device_id:
        raise HTTPException(status_code=400, detail="Path and signed device ID must match.")
    try:
        result = accept_device_signed_envelope(
            envelope,
            registry=SQLiteDeviceRegistry(database_path),
            replay_store=SQLiteReplayStore(database_path),
            now=datetime.now(timezone.utc),
        )
    except DeviceRegistryUnavailable as error:
        raise HTTPException(status_code=503, detail="Device registry is unavailable.") from error
    reason = result.get("reason")
    if reason == "DUPLICATE_OBSERVATION":
        status_code = 409
    elif result.get("accepted") is True:
        status_code = 202
    elif reason in {"REPLAY_STORE_UNAVAILABLE", "DEVICE_REGISTRY_UNAVAILABLE"}:
        status_code = 503
    elif reason in {"DEVICE_UNKNOWN_OR_REVOKED", "DEVICE_SIGNATURE_INVALID"}:
        status_code = 401
    else:
        status_code = 400
    from fastapi.responses import JSONResponse
    return JSONResponse(status_code=status_code, content={
        **result,
        "signal_eligible": False,
        "execution_enabled": False,
    })


@app.post("/v1/ingest/ayar-observation")
async def ingest_ayar_observation(request: Request):
    """Accept signed, bounded AYAR relay observations; persist research-only evidence."""
    secret_value = os.environ.get("AYAR_RELAY_HMAC_SECRET", "")
    database_path = os.environ.get("AYAR_RELAY_DB_PATH", "")
    if len(secret_value.encode("utf-8")) < 32 or not database_path or database_path == ":memory:":
        raise HTTPException(
            status_code=503,
            detail="AYAR relay ingestion is not configured with a secret and persistent database path.",
        )
    content_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if content_type != "application/json":
        raise HTTPException(status_code=415, detail="Content-Type must be application/json.")
    content_length = request.headers.get("content-length")
    if content_length:
        try:
            if int(content_length) > MAX_ENVELOPE_BYTES:
                raise HTTPException(status_code=413, detail="Relay envelope is too large.")
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid Content-Length.")
    chunks = []
    total = 0
    async for chunk in request.stream():
        total += len(chunk)
        if total > MAX_ENVELOPE_BYTES:
            raise HTTPException(status_code=413, detail="Relay envelope is too large.")
        chunks.append(chunk)
    try:
        envelope = json.loads(b"".join(chunks).decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise HTTPException(status_code=400, detail="Relay envelope must be valid UTF-8 JSON.")
    result = accept_signed_envelope(
        envelope,
        secret=secret_value.encode("utf-8"),
        now=datetime.now(timezone.utc),
        replay_store=SQLiteReplayStore(database_path),
    )
    if result.get("reason") == "DUPLICATE_OBSERVATION":
        status_code = 409
    elif result.get("accepted") is True:
        status_code = 202
    elif result.get("reason") == "REPLAY_STORE_UNAVAILABLE":
        status_code = 503
    else:
        status_code = 401 if result.get("reason") == "SIGNATURE_INVALID" else 400
    from fastapi.responses import JSONResponse
    return JSONResponse(status_code=status_code, content={
        **result,
        "signal_eligible": False,
        "execution_enabled": False,
    })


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


@app.get("/v1/market/ayar-trading-state")
async def ayar_trading_state():
    """Expose instrument authorization and session state separately; no guessed schedule."""
    quote = await fetch_ayar_shadow_quote()
    evaluated_at = datetime.now(timezone.utc)
    # No official, instrument-specific calendar adapter is connected yet.
    # Passing no schedule intentionally yields UNKNOWN rather than guessing hours.
    session = evaluate_ayar_trading_state(quote, None, now=evaluated_at)
    state_title = quote.get("market_state")
    instrument_state = (
        "AUTHORIZED" if isinstance(state_title, str) and "مجاز" in state_title
        and not any(token in state_title for token in ("ممنوع", "متوقف", "تعلیق"))
        else "STOPPED_OR_UNKNOWN"
    )
    return {
        "instrument_state": instrument_state,
        "instrument_state_source": "TSETMC",
        "quote_status": quote.get("status", "UNAVAILABLE"),
        "session_state": session["status"],
        "decision": "WAIT",
        "reason_codes": session["reason_codes"],
        "evaluated_at": evaluated_at,
        "schedule_connected": False,
        "signal_eligible": False,
        "execution_enabled": False,
        "notice": "مجاز بودن نماد به معنی باز بودن جلسه معاملاتی نیست؛ تا اتصال تقویم رسمی مختص عیار، وضعیت جلسه UNKNOWN است.",
    }


@app.get("/v1/market/ayar-microstructure")
async def ayar_market_microstructure():
    """Read-only Ayar order-book and trade-tape snapshot; never signal-eligible."""
    return await fetch_ayar_microstructure()


@app.get("/v1/market/ayar-nav")
async def ayar_nav_snapshot():
    """Read-only AYAR redemption/subscription NAV diagnostics; no premium signal."""
    return await fetch_ayar_nav_snapshot()


@app.post("/v1/research/ayar-snapshot-history")
async def capture_ayar_snapshot_history(request: Request):
    """Fetch and append only fresh AYAR quote/NAV observations to configured persistent storage."""
    try:
        quote, nav = await asyncio.gather(
            fetch_ayar_shadow_quote(), fetch_ayar_nav_snapshot()
        )
        store = get_ayar_history_store(request.scope.get("env"))
        if isinstance(store, AyarD1SnapshotStore):
            persistence = await store.append_snapshot(quote, nav)
        else:
            persistence = store.append_snapshot(quote, nav)
        return {
            "status": persistence["status"],
            "quote_status": quote.get("status"),
            "nav_status": nav.get("status"),
            "persistence": persistence,
            "notice": "فقط مشاهدات معتبر و دارای زمان منبع و زمان دریافت ذخیره می‌شوند؛ تاریخچه مصنوعی ساخته نمی‌شود.",
            "signal_eligible": False,
            "execution_enabled": False,
        }
    except HistoryStoreUnavailable as error:
        return {
            "status": "HISTORY_STORE_UNAVAILABLE",
            "reason": str(error),
            "notice": "ذخیره‌سازی تاریخچه در دسترس نیست؛ در Railway باید Volume دائمی به مسیر /data متصل و AYAR_HISTORY_DB_PATH روی /data/ayar_history.sqlite3 تنظیم شود.",
            "signal_eligible": False,
            "execution_enabled": False,
        }


@app.get("/v1/research/ayar-snapshot-history")
async def read_ayar_snapshot_history(
    request: Request,
    observation_type: str = Query(default="QUOTE", pattern="^(QUOTE|NAV)$"),
    limit: int = Query(default=100, ge=1, le=1000),
):
    """Read real append-only AYAR quote or NAV observations; never creates signals."""
    try:
        store = get_ayar_history_store(request.scope.get("env"))
        if isinstance(store, AyarD1SnapshotStore):
            return await store.read_history(observation_type, limit)
        return store.read_history(observation_type, limit)
    except HistoryStoreUnavailable as error:
        return {
            "status": "HISTORY_STORE_UNAVAILABLE",
            "reason": str(error),
            "notice": "ذخیره‌سازی تاریخچه در دسترس نیست؛ در Railway باید Volume دائمی به مسیر /data متصل و AYAR_HISTORY_DB_PATH روی /data/ayar_history.sqlite3 تنظیم شود.",
            "observations": [],
            "signal_eligible": False,
            "execution_enabled": False,
        }


@app.get("/v1/research/ayar-trade-history")
def ayar_trade_history_research(
    min_candles: int = Query(default=200, ge=1, le=1000),
    max_trading_days: int = Query(default=10, ge=1, le=20),
):
    """Fetch bounded TSETMC executed-trade history for AYAR; research-only, always WAIT."""
    return fetch_ayar_executed_trade_history(
        min_candles=min_candles,
        max_trading_days=max_trading_days,
        timeout=5,
    )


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



@app.get("/v1/research/ayar-readiness")
async def ayar_readiness_report():
    """Fetch read-only TSETMC observations and report remaining AYAR research gates."""
    quote, nav, microstructure = await asyncio.gather(
        fetch_ayar_shadow_quote(),
        fetch_ayar_nav_snapshot(),
        fetch_ayar_microstructure(),
    )
    from .ayar_readiness import build_ayar_readiness_report
    return build_ayar_readiness_report(
        quote, nav, microstructure, evaluated_at=datetime.now(timezone.utc)
    )
