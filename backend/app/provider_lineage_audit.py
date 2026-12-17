from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, model_validator


class ProviderClaim(BaseModel):
    source_id: str = Field(min_length=1, max_length=80)
    provider_name: str = Field(min_length=1, max_length=120)
    upstream_provider: str | None = Field(default=None, max_length=120)
    instrument: str = Field(min_length=1, max_length=32)
    feed_type: Literal["spot", "futures", "cfd", "etf", "index", "unknown"] = "unknown"
    venue: str | None = Field(default=None, max_length=120)
    timestamp_timezone: str | None = Field(default=None, max_length=80)
    retrieved_at: datetime
    payload_sha256: str | None = Field(default=None, pattern=r"^[a-fA-F0-9]{64}$")

    @model_validator(mode="after")
    def retrieval_time_must_be_aware(self):
        if self.retrieved_at.tzinfo is None or self.retrieved_at.utcoffset() is None:
            raise ValueError("retrieved_at must be timezone-aware.")
        return self


class ProviderLineageAuditRequest(BaseModel):
    first: ProviderClaim
    second: ProviderClaim


def audit_provider_lineage(first: ProviderClaim, second: ProviderClaim) -> dict:
    """Compare declared source metadata; claims are never treated as authenticated."""
    first_upstream = (first.upstream_provider or "").strip().casefold()
    second_upstream = (second.upstream_provider or "").strip().casefold()
    first_provider = first.provider_name.strip().casefold()
    second_provider = second.provider_name.strip().casefold()
    same_source_id = first.source_id.strip().casefold() == second.source_id.strip().casefold()
    same_provider = first_provider == second_provider
    same_upstream = bool(first_upstream and second_upstream and first_upstream == second_upstream)
    upstream_missing = not first_upstream or not second_upstream
    same_instrument = first.instrument.strip().casefold() == second.instrument.strip().casefold()
    same_feed_type = first.feed_type == second.feed_type
    same_payload = bool(
        first.payload_sha256 and second.payload_sha256
        and first.payload_sha256.casefold() == second.payload_sha256.casefold()
    )

    if same_source_id or same_provider or same_upstream:
        independence = "NOT_INDEPENDENT_BY_DECLARED_METADATA"
    elif upstream_missing:
        independence = "UNKNOWN_UPSTREAM_LINEAGE"
    else:
        independence = "CLAIMED_DISTINCT_UPSTREAMS_NOT_VERIFIED"

    return {
        "audit_version": "1.0.0",
        "source_claims": {
            "first": first.model_dump(mode="json"),
            "second": second.model_dump(mode="json"),
        },
        "same_source_id_claimed": same_source_id,
        "same_provider_claimed": same_provider,
        "same_upstream_claimed": same_upstream,
        "upstream_missing_from_any_source": upstream_missing,
        "same_instrument_claimed": same_instrument,
        "same_feed_type_claimed": same_feed_type,
        "identical_payload_hash_claimed": same_payload,
        "independence_assessment": independence,
        "provider_identity_verified": False,
        "upstream_lineage_verified": False,
        "market_data_independence_verified": False,
        "trading_eligibility": "NOT_GRANTED_BY_THIS_AUDIT",
        "execution_enabled": False,
        "limitations": [
            "All provider, upstream, venue, instrument and timestamp metadata are caller-declared and unauthenticated.",
            "Different provider names or upstream labels do not prove independent price formation or independent upstream infrastructure.",
            "Matching payload hashes can indicate identical supplied bytes but do not establish who produced them.",
            "This audit does not fetch providers, inspect credentials, validate legal terms, or alter live consensus.",
        ],
    }
