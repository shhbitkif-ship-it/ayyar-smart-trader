"""Read-only, authenticated proxy for Cloudflare's live source diagnostics."""
from __future__ import annotations

import os
from urllib.parse import urlencode


async def _request_worker_diagnostic(url: str, token: str) -> dict:
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
    query = urlencode([
        ("symbol", "xau"), ("interval", "15m"),
        ("interval", "60m"), ("interval", "1d"),
    ])
    endpoint = f"{url}/v1/internal/market/consensus-diagnostic?{query}"
    try:
        from pyodide.http import pyfetch
    except ImportError:
        import httpx
        async with httpx.AsyncClient(timeout=12.0, follow_redirects=False) as client:
            response = await client.get(endpoint, headers=headers)
            if response.status_code != 200:
                raise RuntimeError("Worker diagnostic request failed")
            return response.json()
    response = await pyfetch(endpoint, method="GET", headers=headers)
    if not response.ok:
        raise RuntimeError("Worker diagnostic request failed")
    return await response.json()


async def get_live_source_diagnostic() -> dict:
    """Expose sanitized source health only; never returns prices or enables trading."""
    base = {
        "status": "UNAVAILABLE",
        "symbol": "XAUUSD",
        "signal_eligible": False,
        "execution_enabled": False,
        "source_independence_verified": False,
    }
    url = os.getenv("WORKER_CANDLES_URL", "").strip().rstrip("/")
    token = os.getenv("BACKEND_CANDLES_TOKEN", "").strip()
    if not url or len(token) < 32:
        return {**base, "reason": "SOURCE_DIAGNOSTIC_AUTH_NOT_CONFIGURED",
                "intervals": []}
    try:
        body = await _request_worker_diagnostic(url, token)
        if not isinstance(body, dict):
            raise ValueError("Invalid Worker diagnostic payload")
        rows = body.get("intervals")
        if not isinstance(rows, list) or len(rows) != 3:
            raise ValueError("Incomplete Worker diagnostic payload")
        allowed = {"15m", "60m", "1d"}
        if {row.get("interval") for row in rows if isinstance(row, dict)} != allowed:
            raise ValueError("Unexpected diagnostic intervals")
        sanitized = []
        for row in rows:
            if not isinstance(row, dict):
                raise ValueError("Invalid interval diagnostic")
            providers = row.get("providers") if isinstance(row.get("providers"), list) else []
            consensus = row.get("consensus") if isinstance(row.get("consensus"), dict) else {}
            sanitized.append({
                "interval": row["interval"],
                "status": row.get("status", "UNAVAILABLE"),
                "source_quality": row.get("source_quality", "UNKNOWN"),
                "analysis_ready": row.get("analysis_ready") is True,
                "candle_count": row.get("candle_count", 0),
                "last_candle_at": row.get("last_candle_at"),
                "data_quality": row.get("data_quality", "UNKNOWN"),
                "providers": [{
                    "provider": item.get("provider"),
                    "request_status": item.get("request_status"),
                    "failure_class": item.get("failure_class"),
                    "candle_count": item.get("candle_count", 0),
                    "last_candle_close_at": item.get("last_candle_close_at"),
                    "age_seconds": item.get("age_seconds"),
                    "freshness_limit_seconds": item.get("freshness_limit_seconds"),
                    "data_quality": item.get("data_quality", "UNKNOWN"),
                } for item in providers if isinstance(item, dict)],
                "consensus": {
                    "status": consensus.get("status", "UNCONFIRMED"),
                    "overlap_candles": consensus.get("overlap_candles", 0),
                    "latest_timestamp_match": consensus.get("latest_timestamp_match") is True,
                    "latest_common_candle_at": consensus.get("latest_common_candle_at"),
                    "max_ohlc_spread_pct": consensus.get("max_ohlc_spread_pct"),
                    "tolerance_pct": consensus.get("tolerance_pct"),
                    "independence_status": consensus.get("independence_status", "UNVERIFIED"),
                    "independence_evidence": consensus.get("independence_evidence", "NOT_ATTESTED"),
                },
            })
        all_ready = all(
            row["status"] == "LIVE" and row["analysis_ready"] is True
            and row["source_quality"] == "CONVERGED"
            and row["consensus"]["status"] == "CONVERGED"
            and row["consensus"]["independence_status"] == "VERIFIED"
            and row["data_quality"] == "CLEAN"
            for row in sanitized
        )
        return {
            **base,
            "status": "CONVERGED" if all_ready else "UNCONFIRMED",
            "intervals": sanitized,
            "source_independence_verified": all(
                row["consensus"]["independence_status"] == "VERIFIED"
                for row in sanitized
            ),
            "reason": None if all_ready else "ONE_OR_MORE_INTERVALS_FAILED_SOURCE_QUALITY_OR_INDEPENDENCE_GATES",
            "note": "Read-only diagnostics. No prices are exposed, no provider metadata is authenticated by this endpoint, and price agreement alone does not prove independent upstream lineage.",
        }
    except Exception as exc:
        return {**base, "reason": "SOURCE_DIAGNOSTIC_UNAVAILABLE_OR_INVALID",
                "diagnostic_error_type": type(exc).__name__, "intervals": []}
