"""Sanitized timing primitives for read-only TSETMC HTTP requests.

These helpers deliberately record timing and status metadata only. They never
capture request/response bodies, headers, credentials, or full URLs.
"""
from __future__ import annotations

from datetime import datetime, timezone
from time import monotonic
from typing import Any


def begin_request(endpoint: str) -> dict[str, Any]:
    """Start a request span using wall-clock UTC plus a monotonic timer."""
    return {
        "endpoint": endpoint,
        "request_started_at": datetime.now(timezone.utc).isoformat(),
        "_started_monotonic": monotonic(),
    }


def finish_request(span: dict[str, Any], *, http_status: int | None,
                   outcome: str = "HTTP_RESPONSE") -> dict[str, Any]:
    """Return safe request timing fields; omit the internal monotonic marker."""
    received = datetime.now(timezone.utc)
    elapsed_ms = max(0.0, (monotonic() - span["_started_monotonic"]) * 1000)
    return {
        "endpoint": span["endpoint"],
        "request_started_at": span["request_started_at"],
        "response_received_at": received.isoformat(),
        "request_round_trip_ms": round(elapsed_ms, 2),
        "http_status": http_status,
        "outcome": outcome,
    }


def add_source_age(telemetry: dict[str, Any], source_timestamp: datetime | None,
                   *, response_received_at: datetime | None = None) -> dict[str, Any]:
    """Attach exchange-data age separately from HTTP round-trip duration."""
    result = dict(telemetry)
    if source_timestamp is None:
        result["source_data_age_ms"] = None
        result["source_timestamp_quality"] = "MISSING"
        return result
    received = response_received_at or datetime.now(timezone.utc)
    if source_timestamp.tzinfo is None:
        result["source_data_age_ms"] = None
        result["source_timestamp_quality"] = "INVALID_TIMEZONE"
        return result
    age_ms = (received.astimezone(timezone.utc) -
              source_timestamp.astimezone(timezone.utc)).total_seconds() * 1000
    result["source_data_age_ms"] = round(age_ms, 2)
    result["source_timestamp_quality"] = "FUTURE" if age_ms < 0 else "EXCHANGE"
    return result


def failed_request(span: dict[str, Any], error: BaseException) -> dict[str, Any]:
    """Return sanitized failure metadata without exception text or payloads."""
    return finish_request(
        span, http_status=None,
        outcome=f"ERROR_{type(error).__name__.upper()}",
    )
