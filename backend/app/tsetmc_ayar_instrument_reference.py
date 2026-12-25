"""Read-only capture of AYAR's TSETMC instrument-reference fields.

This probe records source field names and values for review. It deliberately
does not decide whether a field is the legal ISIN or certify market-segment
membership; those semantics require an authoritative field specification.
"""
from __future__ import annotations

from datetime import datetime, timezone
import time
import urllib.parse
import urllib.error

from .tsetmc_trade_candles import (
    TsetmcResponseError,
    _get_json,
    _normalize,
    _network_error_diagnostic,
)

REFERENCE_FIELDS = (
    "insCode", "cIsin", "instrumentID", "lVal18AFC", "lVal30",
    "flow", "flowTitle", "market", "marketTitle", "cgrValCot",
    "zTitad", "cgrValCotTitle",
)


def _capture_fields(payload):
    if not isinstance(payload, dict):
        return None
    return {key: payload[key] for key in REFERENCE_FIELDS if key in payload}


def fetch_ayar_instrument_reference(*, timeout: int = 5, max_total_seconds: int = 12):
    """Capture TSETMC search and identity reference fields without approving them."""
    if type(timeout) is not int or not 1 <= timeout <= 10:
        raise ValueError("timeout must be between 1 and 10 seconds")
    if type(max_total_seconds) is not int or not 1 <= max_total_seconds <= 30:
        raise ValueError("max_total_seconds must be between 1 and 30 seconds")

    evaluated_at = datetime.now(timezone.utc)
    deadline = time.monotonic() + max_total_seconds

    def request_timeout():
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("instrument reference probe deadline exceeded")
        return min(float(timeout), remaining)

    try:
        search_payload = _get_json(
            "Instrument/GetInstrumentSearch/" + urllib.parse.quote("عیار"),
            timeout=request_timeout(),
        )
        search_rows = search_payload if isinstance(search_payload, list) else (
            search_payload.get("instrumentSearch") or search_payload.get("instrumentsearch") or []
        ) if isinstance(search_payload, dict) else []
        candidates = [
            row for row in search_rows
            if isinstance(row, dict)
            and _normalize(row.get("lVal18AFC")) == "عیار"
            and "صندوق" in str(row.get("lVal30") or "")
            and str(row.get("insCode") or "").isdigit()
            and 8 <= len(str(row.get("insCode") or "")) <= 20
        ]
        if len(candidates) != 1:
            return _blocked(
                "IDENTITY_UNAVAILABLE_OR_AMBIGUOUS",
                evaluated_at,
                candidate_count=len(candidates),
                search_response_type=type(search_payload).__name__,
            )

        search_row = candidates[0]
        instrument_id = str(search_row["insCode"])
        identity_payload = _get_json(
            f"Instrument/GetInstrumentIdentity/{instrument_id}",
            timeout=request_timeout(),
        )
        identity_row = (
            identity_payload.get("instrumentIdentity")
            if isinstance(identity_payload, dict) else None
        )
        if not isinstance(identity_row, dict):
            return _blocked(
                "IDENTITY_REFERENCE_SCHEMA_UNAVAILABLE",
                evaluated_at,
                source_instrument_id=instrument_id,
                identity_response_type=type(identity_payload).__name__,
            )

        observed_identity_code = str(identity_row.get("insCode") or "")
        if observed_identity_code != instrument_id:
            return _blocked(
                "INSTRUMENT_IDENTITY_CODE_MISMATCH",
                evaluated_at,
                source_instrument_id=instrument_id,
                identity_instrument_id=observed_identity_code,
            )

        return {
            "status": "REFERENCE_CAPTURED_UNVERIFIED",
            "source": "TSETMC",
            "search_endpoint": "Instrument/GetInstrumentSearch/{query}",
            "identity_endpoint": f"Instrument/GetInstrumentIdentity/{instrument_id}",
            "source_instrument_id": instrument_id,
            "search_fields": _capture_fields(search_row),
            "identity_fields": _capture_fields(identity_row),
            "search_field_names": sorted(search_row.keys()),
            "identity_field_names": sorted(identity_row.keys()),
            "evaluated_at": evaluated_at.isoformat(),
            "identity_verified": False,
            "isin_field_semantics_verified": False,
            "market_segment_verified": False,
            "calendar_eligible": False,
            "signal_eligible": False,
            "execution_enabled": False,
            "decision": "WAIT",
            "blockers": [
                "OFFICIAL_FIELD_SEMANTICS_NOT_VERIFIED",
                "AYAR_ISIN_MAPPING_NOT_APPROVED",
                "AYAR_MARKET_SEGMENT_MAPPING_NOT_VERIFIED",
                "OFFICIAL_AYAR_SESSION_CALENDAR_NOT_CONNECTED",
            ],
            "notice": (
                "Captured provider fields are observations only. This endpoint "
                "does not certify cIsin as the legal ISIN or infer market segment."
            ),
        }
    except TimeoutError:
        return _blocked("TOTAL_FETCH_DEADLINE_EXCEEDED", evaluated_at)
    except TsetmcResponseError as error:
        return _blocked(
            "SOURCE_RESPONSE_INVALID",
            evaluated_at,
            response_diagnostic=error.diagnostic,
        )
    except (urllib.error.URLError, OSError, ValueError) as error:
        return _blocked(
            "SOURCE_UNAVAILABLE",
            evaluated_at,
            error_type=type(error).__name__,
            network_diagnostic=_network_error_diagnostic(error),
        )


def _blocked(reason, evaluated_at, **details):
    return {
        "status": "REFERENCE_CAPTURE_BLOCKED",
        "source": "TSETMC",
        "evaluated_at": evaluated_at.isoformat(),
        "identity_verified": False,
        "isin_field_semantics_verified": False,
        "market_segment_verified": False,
        "calendar_eligible": False,
        "signal_eligible": False,
        "execution_enabled": False,
        "decision": "WAIT",
        "blockers": [reason],
        "diagnostics": details,
    }
