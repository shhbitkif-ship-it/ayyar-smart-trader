import asyncio
import json
from datetime import datetime, timezone

import httpx
import pytest

from app.ayar_relay_collector import (
    build_envelope,
    collect_and_forward,
    source_path,
    validate_ingest_url,
)
from app.ayar_relay_ingest import validate_envelope

SECRET = b"collector-test-secret-with-at-least-32-bytes"
NOW = datetime(2026, 12, 29, 10, 0, tzinfo=timezone.utc)


@pytest.mark.parametrize(
    "kind,kwargs,expected",
    [
        ("QUOTE", {}, "/api/ClosingPrice/GetClosingPriceInfo/34144395039913458"),
        ("NAV", {}, "/api/Fund/GetETFByInsCode/34144395039913458"),
        ("ORDER_BOOK", {}, "/api/BestLimits/34144395039913458"),
        ("TRADE_BATCH", {"trade_date": "20261229"}, "/api/Trade/GetTradeHistory/34144395039913458/20261229/false"),
        ("DAILY_RECONCILIATION", {"days": 90}, "/api/ClosingPrice/GetClosingPriceDailyList/34144395039913458/90"),
    ],
)
def test_collector_builds_only_fixed_allowlisted_routes(kind, kwargs, expected):
    assert source_path(kind, **kwargs) == expected


@pytest.mark.parametrize(
    "kind,kwargs",
    [
        ("QUOTE", {"trade_date": "20261229"}),
        ("QUOTE", {"days": 31}),
        ("NAV", {"trade_date": "20261229"}),
        ("NAV", {"days": 1}),
        ("ORDER_BOOK", {"trade_date": "20261229"}),
        ("ORDER_BOOK", {"days": 2}),
        ("TRADE_BATCH", {"trade_date": "../../other"}),
        ("TRADE_BATCH", {"trade_date": "20261229", "days": 31}),
        ("DAILY_RECONCILIATION", {"days": 0}),
        ("DAILY_RECONCILIATION", {"days": True}),
        ("DAILY_RECONCILIATION", {"trade_date": "20261229", "days": 30}),
        ("UNREVIEWED", {}),
    ],
)
def test_collector_rejects_unreviewed_routes_and_parameters(kind, kwargs):
    with pytest.raises(ValueError):
        source_path(kind, **kwargs)


@pytest.mark.parametrize(
    "url",
    [
        "http://receiver.example",
        "https://user:pass@receiver.example/path",
        "https://receiver.example/path?token=x",
        "https://receiver.example/path#fragment",
        "",
    ],
)
def test_receiver_url_must_be_explicit_safe_https(url):
    with pytest.raises(ValueError):
        validate_ingest_url(url)


def test_build_envelope_is_lossless_signed_and_research_only():
    raw = b'{ "last": 123, "items": [1, 2] }'
    path = source_path("QUOTE")
    envelope = build_envelope("QUOTE", path, raw, secret=SECRET, retrieved_at=NOW)
    assert envelope["source_body_base64"]
    assert envelope["source_body_sha256"]
    assert envelope["response_bytes"] == len(raw)
    assert envelope["payload"] == json.loads(raw)
    result = validate_envelope(envelope, secret=SECRET, now=NOW)
    assert result["accepted"] is True
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False


def test_build_envelope_rejects_mismatched_path_and_non_json():
    with pytest.raises(ValueError):
        build_envelope("QUOTE", "/api/anything", b'{"ok":true}', secret=SECRET, retrieved_at=NOW)
    with pytest.raises(json.JSONDecodeError):
        build_envelope("QUOTE", source_path("QUOTE"), b"<html/>", secret=SECRET, retrieved_at=NOW)


def test_collect_and_forward_uses_only_get_upstream_and_posts_signed_observation():
    requests_seen = []

    def handler(request):
        requests_seen.append((request.method, str(request.url)))
        if request.method == "GET":
            return httpx.Response(200, headers={"content-type": "application/json"}, content=b'{"price":123}')
        body = json.loads(request.content)
        assert body["provider"] == "TSETMC"
        assert body["source_host"] == "cdn.tsetmc.com"
        assert body["observation_type"] == "QUOTE"
        return httpx.Response(202, json={
            "accepted": True,
            "signal_eligible": False,
            "execution_enabled": False,
        })

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler), follow_redirects=False) as client:
            return await collect_and_forward(
                "QUOTE",
                secret=SECRET,
                ingest_url="https://receiver.example",
                client=client,
            )

    result = asyncio.run(run())
    assert result["collector_status"] == "FORWARDED"
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False
    assert requests_seen == [
        ("GET", "https://cdn.tsetmc.com/api/ClosingPrice/GetClosingPriceInfo/34144395039913458"),
        ("POST", "https://receiver.example/v1/ingest/ayar-observation"),
    ]


def test_collect_and_forward_rejects_upstream_redirect_without_following():
    requests_seen = []

    def handler(request):
        requests_seen.append(request.method)
        return httpx.Response(302, headers={"location": "https://attacker.example/steal"})

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler), follow_redirects=False) as client:
            return await collect_and_forward(
                "QUOTE",
                secret=SECRET,
                ingest_url="https://receiver.example",
                client=client,
            )

    with pytest.raises(RuntimeError, match="TSETMC returned HTTP 302"):
        asyncio.run(run())
    assert requests_seen == ["GET"]
