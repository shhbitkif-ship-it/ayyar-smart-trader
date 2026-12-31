"""One-shot, read-only AYAR relay collector.

Run this process on a machine whose network can reach TSETMC. It only issues
GET requests to fixed allowlisted cdn.tsetmc.com paths and POSTs signed,
lossless observations to the explicitly configured HTTPS ingestion URL.
It never places orders or creates trading signals.
"""
from __future__ import annotations

import argparse
import asyncio
import base64
from datetime import datetime, timezone
import hashlib
import json
import os
import re
from typing import Any
from urllib.parse import urlsplit

import httpx

from .ayar_relay_ingest import (
    AYAR_INSTRUMENT_CODE,
    ALLOWED_HOST,
    MAX_SOURCE_BODY_BYTES,
    expected_observation_id,
    sign_envelope,
)

TSETMC_BASE_URL = "https://cdn.tsetmc.com"
MAX_INGEST_RESPONSE_BYTES = 64_000
REQUEST_TIMEOUT = httpx.Timeout(15.0, connect=8.0)


def source_path(observation_type: str, *, trade_date: str | None = None, days: int = 30) -> str:
    """Return one exact reviewed GET route; reject caller-controlled paths."""
    if observation_type == "QUOTE":
        if trade_date is not None or days != 30:
            raise ValueError("QUOTE does not accept trade_date or days parameters")
        return f"/api/ClosingPrice/GetClosingPriceInfo/{AYAR_INSTRUMENT_CODE}"
    if observation_type == "NAV":
        if trade_date is not None or days != 30:
            raise ValueError("NAV does not accept trade_date or days parameters")
        return f"/api/Fund/GetETFByInsCode/{AYAR_INSTRUMENT_CODE}"
    if observation_type == "ORDER_BOOK":
        if trade_date is not None or days != 30:
            raise ValueError("ORDER_BOOK does not accept trade_date or days parameters")
        return f"/api/BestLimits/{AYAR_INSTRUMENT_CODE}"
    if observation_type == "TRADE_BATCH":
        if days != 30:
            raise ValueError("TRADE_BATCH does not accept days")
        if not isinstance(trade_date, str) or not re.fullmatch(r"20[0-9]{6}", trade_date):
            raise ValueError("TRADE_BATCH requires a YYYYMMDD trade_date")
        return f"/api/Trade/GetTradeHistory/{AYAR_INSTRUMENT_CODE}/{trade_date}/false"
    if observation_type == "DAILY_RECONCILIATION":
        if trade_date is not None:
            raise ValueError("DAILY_RECONCILIATION does not accept trade_date")
        if isinstance(days, bool) or not isinstance(days, int) or not 1 <= days <= 1000:
            raise ValueError("DAILY_RECONCILIATION days must be between 1 and 1000")
        return f"/api/ClosingPrice/GetClosingPriceDailyList/{AYAR_INSTRUMENT_CODE}/{days}"
    raise ValueError("Observation type is not allowlisted")


def validate_ingest_url(value: str) -> str:
    """Require an explicit HTTPS endpoint without embedded credentials/query."""
    parsed = urlsplit(value)
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError("AYAR_RELAY_INGEST_URL must be an HTTPS URL without credentials, query, or fragment")
    return value.rstrip("/")


def build_envelope(
    observation_type: str,
    path: str,
    body: bytes,
    *,
    secret: bytes,
    retrieved_at: datetime | None = None,
) -> dict[str, Any]:
    """Build and HMAC-sign an exact-body observation; no data normalization."""
    if path != source_path(
        observation_type,
        trade_date=(path.rsplit("/", 2)[1] if observation_type == "TRADE_BATCH" else None),
        days=(int(path.rsplit("/", 1)[1]) if observation_type == "DAILY_RECONCILIATION" else 30),
    ):
        raise ValueError("Source path does not match the fixed route for this observation type")
    if not isinstance(body, bytes) or not body or len(body) > MAX_SOURCE_BODY_BYTES:
        raise ValueError("TSETMC response body is empty or exceeds the size limit")
    decoded = json.loads(body.decode("utf-8"))
    if not isinstance(decoded, (dict, list)):
        raise ValueError("TSETMC response must be a JSON object or array")
    stamp = retrieved_at or datetime.now(timezone.utc)
    if stamp.tzinfo is None or stamp.utcoffset() is None:
        raise ValueError("retrieved_at must be timezone-aware")
    envelope: dict[str, Any] = {
        "schema_version": "1",
        "provider": "TSETMC",
        "instrument_code": AYAR_INSTRUMENT_CODE,
        "observation_type": observation_type,
        "source_host": ALLOWED_HOST,
        "source_path": path,
        "http_status": 200,
        "content_type": "application/json",
        "retrieved_at": stamp.astimezone(timezone.utc).isoformat(),
        "exchange_timestamp": None,
        "response_bytes": len(body),
        "source_body_sha256": hashlib.sha256(body).hexdigest(),
        "source_body_base64": base64.b64encode(body).decode("ascii"),
        "observation_id": "",
        "payload": decoded,
        "signature": "",
    }
    envelope["observation_id"] = expected_observation_id(envelope)
    envelope["signature"] = sign_envelope(envelope, secret)
    return envelope


async def _read_limited(response: httpx.Response, limit: int) -> bytes:
    chunks: list[bytes] = []
    total = 0
    async for chunk in response.aiter_bytes():
        total += len(chunk)
        if total > limit:
            raise ValueError("HTTP response exceeded the configured body limit")
        chunks.append(chunk)
    return b"".join(chunks)


async def collect_and_forward(
    observation_type: str,
    *,
    secret: bytes,
    ingest_url: str,
    trade_date: str | None = None,
    days: int = 30,
    client: httpx.AsyncClient | None = None,
) -> dict[str, Any]:
    """Fetch one fixed TSETMC GET route, then forward its signed envelope."""
    path = source_path(observation_type, trade_date=trade_date, days=days)
    target = validate_ingest_url(ingest_url)
    own_client = client is None
    http = client or httpx.AsyncClient(timeout=REQUEST_TIMEOUT, follow_redirects=False)
    try:
        async with http.stream(
            "GET",
            TSETMC_BASE_URL + path,
            headers={"Accept": "application/json"},
        ) as upstream:
            if upstream.status_code != 200:
                raise RuntimeError(f"TSETMC returned HTTP {upstream.status_code}")
            content_type = upstream.headers.get("content-type", "").split(";", 1)[0].strip().lower()
            if content_type != "application/json":
                raise RuntimeError("TSETMC response Content-Type is not application/json")
            body = await _read_limited(upstream, MAX_SOURCE_BODY_BYTES)
        envelope = build_envelope(observation_type, path, body, secret=secret)
        response = await http.post(
            target + "/v1/ingest/ayar-observation",
            json=envelope,
            headers={"Accept": "application/json"},
        )
        if response.status_code not in (202, 409):
            raise RuntimeError(f"AYAR relay receiver returned HTTP {response.status_code}")
        try:
            receiver_result = response.json()
        except ValueError as error:
            raise RuntimeError("AYAR relay receiver returned invalid JSON") from error
        return {
            "collector_status": "FORWARDED" if response.status_code == 202 else "DUPLICATE",
            "observation_id": envelope["observation_id"],
            "receiver_status_code": response.status_code,
            "receiver": receiver_result,
            "signal_eligible": False,
            "execution_enabled": False,
        }
    finally:
        if own_client:
            await http.aclose()


async def _main(args: argparse.Namespace) -> int:
    secret_text = os.environ.get("AYAR_RELAY_HMAC_SECRET", "")
    if len(secret_text.encode("utf-8")) < 32:
        raise SystemExit("AYAR_RELAY_HMAC_SECRET must contain at least 32 bytes")
    ingest_url = validate_ingest_url(os.environ.get("AYAR_RELAY_INGEST_URL", ""))
    result = await collect_and_forward(
        args.observation_type,
        secret=secret_text.encode("utf-8"),
        ingest_url=ingest_url,
        trade_date=args.trade_date,
        days=args.days,
    )
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description="One-shot read-only AYAR TSETMC relay collector")
    parser.add_argument(
        "observation_type",
        choices=("QUOTE", "NAV", "ORDER_BOOK", "TRADE_BATCH", "DAILY_RECONCILIATION"),
    )
    parser.add_argument("--trade-date", help="YYYYMMDD; required for TRADE_BATCH")
    parser.add_argument("--days", type=int, default=30, help="1..1000; DAILY_RECONCILIATION only")
    args = parser.parse_args()
    raise SystemExit(asyncio.run(_main(args)))


if __name__ == "__main__":
    main()
