from datetime import datetime, timezone

from app.provider_lineage_audit import ProviderClaim, audit_provider_lineage


def _claim(source, provider, upstream=None, payload=None):
    return ProviderClaim(
        source_id=source,
        provider_name=provider,
        upstream_provider=upstream,
        instrument="XAUUSD",
        feed_type="spot",
        venue="declared venue",
        timestamp_timezone="UTC",
        retrieved_at=datetime(2026, 12, 9, tzinfo=timezone.utc),
        payload_sha256=payload,
    )


def test_same_upstream_is_not_independent_even_with_different_provider_names():
    result = audit_provider_lineage(
        _claim("feed-a", "Provider A", "Shared Upstream"),
        _claim("feed-b", "Provider B", "shared upstream"),
    )
    assert result["independence_assessment"] == "NOT_INDEPENDENT_BY_DECLARED_METADATA"
    assert result["market_data_independence_verified"] is False
    assert result["execution_enabled"] is False


def test_missing_upstream_is_unknown_not_independent():
    result = audit_provider_lineage(
        _claim("feed-a", "Provider A"),
        _claim("feed-b", "Provider B", "Upstream B"),
    )
    assert result["independence_assessment"] == "UNKNOWN_UPSTREAM_LINEAGE"


def test_distinct_upstream_claims_are_not_verified():
    result = audit_provider_lineage(
        _claim("feed-a", "Provider A", "Upstream A"),
        _claim("feed-b", "Provider B", "Upstream B"),
    )
    assert result["independence_assessment"] == "CLAIMED_DISTINCT_UPSTREAMS_NOT_VERIFIED"
    assert result["upstream_lineage_verified"] is False


def test_same_payload_hash_is_reported_without_claiming_identity():
    digest = "a" * 64
    result = audit_provider_lineage(
        _claim("feed-a", "Provider A", "Upstream A", digest),
        _claim("feed-b", "Provider B", "Upstream B", digest),
    )
    assert result["identical_payload_hash_claimed"] is True
    assert result["provider_identity_verified"] is False


def test_provider_lineage_endpoint_is_registered():
    from app.main import app

    assert any(
        getattr(route, "path", None) == "/v1/research/provider-lineage-audit"
        for route in app.routes
    )
