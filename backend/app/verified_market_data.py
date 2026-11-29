"""Authenticated, server-to-server retrieval of provider-consensus OHLC candles."""
from __future__ import annotations

import math
import os
from urllib.parse import urlencode
from datetime import datetime, timezone

import httpx

WORKER_INTERVALS = {"15m": "15m", "1h": "60m", "1d": "1d"}
MAX_CANDLES = 5000
MIN_CANDLES = 60


async def _fetch_worker_payload(url: str, token: str, interval: str) -> dict:
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
    query = urlencode({"symbol": "xau", "interval": interval})
    try:
        from pyodide.http import pyfetch
    except ImportError:
        async with httpx.AsyncClient(timeout=12.0, follow_redirects=False) as client:
            response = await client.get(
                f"{url}/v1/internal/market/candles?{query}", headers=headers
            )
            if response.status_code != 200:
                raise RuntimeError(f"Worker returned HTTP {response.status_code}")
            return response.json()
    response = await pyfetch(
        f"{url}/v1/internal/market/candles?{query}", method="GET", headers=headers
    )
    if not response.ok:
        raise RuntimeError(f"Worker returned HTTP {response.status}")
    return await response.json()


async def fetch_server_verified_candles(symbol: str, timeframe: str) -> dict:
    """Fetch candles only from the authenticated Worker consensus endpoint.

    Client-provided OHLC is never used as a fallback. Missing configuration,
    provider disagreement, malformed candles, or transport errors fail closed.
    """
    if symbol.upper() != "XAUUSD":
        return {"status": "BLOCKED", "reason": "SERVER_OHLC_UNSUPPORTED_SYMBOL",
                "candles": [], "metadata": {"provenance_verified": False}}
    interval = WORKER_INTERVALS.get(timeframe)
    if interval is None:
        return {"status": "BLOCKED", "reason": "SERVER_OHLC_UNSUPPORTED_TIMEFRAME",
                "candles": [], "metadata": {"provenance_verified": False}}

    base_url = os.getenv("WORKER_CANDLES_URL", "").strip().rstrip("/")
    token = os.getenv("BACKEND_CANDLES_TOKEN", "").strip()
    if not base_url or not token or len(token) < 32:
        return {"status": "UNAVAILABLE", "reason": "SERVER_OHLC_AUTH_NOT_CONFIGURED",
                "candles": [], "metadata": {"provenance_verified": False}}

    try:
        body = await _fetch_worker_payload(base_url, token, interval)
        if not isinstance(body, dict):
            raise ValueError("Worker response must be a JSON object")
        metadata = {
            "origin": body.get("origin"),
            "provider": body.get("provider"),
            "source_quality": body.get("source_quality"),
            "source_consensus": body.get("source_consensus"),
            "data_quality": body.get("data_quality"),
            "last_candle_at": body.get("last_candle_at"),
            "interval": body.get("interval"),
            "provenance_verified": body.get("provenance_verified") is True,
            "source_independence_verified": body.get("source_independence_verified") is True,
            "source_independence_status": (
                body.get("source_consensus", {}).get("independence_status")
                if isinstance(body.get("source_consensus"), dict) else None
            ),
        }
        if (
            body.get("status") != "LIVE"
            or body.get("analysis_ready") is not True
            or body.get("origin") != "SERVER_PROVIDER_CONSENSUS"
            or body.get("provenance_verified") is not True
            or body.get("source_independence_verified") is not True
            or not isinstance(body.get("source_consensus"), dict)
            or body["source_consensus"].get("independence_status") != "VERIFIED"
            or body.get("source_quality") != "CONVERGED"
            or not isinstance(body.get("source_consensus"), dict)
            or body["source_consensus"].get("status") != "CONVERGED"
            or not isinstance(body.get("data_quality"), dict)
            or body["data_quality"].get("status") != "CLEAN"
            or body.get("interval") != interval
        ):
            return {"status": "UNAVAILABLE", "reason": "SERVER_OHLC_PROVENANCE_OR_QUALITY_FAILED",
                    "candles": [], "metadata": metadata}

        raw_candles = body.get("candles")
        if not isinstance(raw_candles, list) or not MIN_CANDLES <= len(raw_candles) <= MAX_CANDLES:
            return {"status": "UNAVAILABLE", "reason": "SERVER_OHLC_CANDLE_COUNT_INVALID",
                    "candles": [], "metadata": metadata}
        validated = []
        previous_timestamp = None
        for row in raw_candles:
            if not isinstance(row, dict):
                raise ValueError("Candle row must be an object")
            stamp = row.get("timestamp")
            parsed = datetime.fromisoformat(stamp.replace("Z", "+00:00")) if isinstance(stamp, str) else None
            if parsed is None or parsed.tzinfo is None:
                raise ValueError("Candle timestamp must be timezone-aware")
            parsed = parsed.astimezone(timezone.utc)
            values = [row.get(key) for key in ("open", "high", "low", "close")]
            if any(isinstance(value, bool) or not isinstance(value, (int, float)) or
                   not math.isfinite(value) or value <= 0 or value > 1e15 for value in values):
                raise ValueError("OHLC values must be finite positive numbers")
            opened, high, low, close = values
            if high < max(opened, close, low) or low > min(opened, close, high):
                raise ValueError("OHLC bounds are inconsistent")
            if previous_timestamp is not None and parsed <= previous_timestamp:
                raise ValueError("Candle timestamps must be strictly increasing")
            previous_timestamp = parsed
            validated.append({"timestamp": parsed, "open": opened, "high": high, "low": low,
                              "close": close})
        return {"status": "LIVE", "reason": None, "candles": validated,
                "metadata": metadata}
    except Exception:
        return {"status": "UNAVAILABLE", "reason": "SERVER_OHLC_RESPONSE_INVALID_OR_UNREACHABLE",
                "candles": [], "metadata": {"provenance_verified": False}}
