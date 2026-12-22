"""Independent adversarial review of Council evidence; never grants clearance."""
from __future__ import annotations

from .data_integrity import AYAR_INSCODE, AYAR_SYMBOL


def challenge_ayar_council(*, data_audit: dict, analyst_results: list[dict],
                           risk_result: dict | None = None) -> dict:
    """Find inconsistencies and missing evidence without voting on direction.

    This reviewer is intentionally fail-closed. Even a clean review does not
    set cleared=True because live signal policy is not released.
    """
    base = {
        "agent_id": "independent_challenger",
        "agent_version": "0.1.0",
        "instrument": AYAR_SYMBOL,
        "instrument_code": AYAR_INSCODE,
        "candidate": "WAIT",
        "cleared": False,
        "signal_eligible": False,
        "execution_enabled": False,
    }
    findings: list[str] = []
    if not isinstance(data_audit, dict):
        findings.append("DATA_AUDIT_MISSING_OR_INVALID")
    else:
        if data_audit.get("status") != "VALID_FOR_DISPLAY":
            findings.append("DATA_AUDIT_NOT_VALID_FOR_DISPLAY")
        if data_audit.get("instrument") != AYAR_SYMBOL:
            findings.append("DATA_AUDIT_SYMBOL_MISMATCH")
        if str(data_audit.get("instrument_code")) != AYAR_INSCODE:
            findings.append("DATA_AUDIT_INSTRUMENT_CODE_MISMATCH")
        if data_audit.get("source") != "TSETMC":
            findings.append("DATA_AUDIT_SOURCE_UNVERIFIED")
        if data_audit.get("unit") != "IRR_PER_UNIT":
            findings.append("DATA_AUDIT_PRICE_UNIT_UNVERIFIED")
        if data_audit.get("source_age_seconds") is None:
            findings.append("SOURCE_AGE_EVIDENCE_MISSING")

    if not isinstance(analyst_results, list) or not analyst_results:
        findings.append("ANALYST_EVIDENCE_MISSING")
    else:
        for index, result in enumerate(analyst_results):
            prefix = f"ANALYST_{index}"
            if not isinstance(result, dict):
                findings.append(f"{prefix}_RESULT_INVALID")
                continue
            if result.get("instrument") != AYAR_SYMBOL:
                findings.append(f"{prefix}_INSTRUMENT_MISMATCH")
            if result.get("candidate") != "WAIT":
                findings.append(f"{prefix}_DIRECTIONAL_OUTPUT_NOT_AUTHORIZED")
            if result.get("signal_eligible") is not False or result.get("execution_enabled") is not False:
                findings.append(f"{prefix}_SAFETY_FLAG_BYPASS")
            if not result.get("agent_id"):
                findings.append(f"{prefix}_AGENT_ID_MISSING")
            if result.get("status") in (None, "INVALID", "BLOCKED", "STALE", "NOT_LIVE"):
                findings.append(f"{prefix}_STATUS_NOT_REVIEWABLE")
            if result.get("blockers"):
                findings.append(f"{prefix}_HAS_UNRESOLVED_BLOCKERS")

    if not isinstance(risk_result, dict):
        findings.append("INDEPENDENT_RISK_EVIDENCE_MISSING")
    else:
        if risk_result.get("cleared") is not True:
            findings.append("RISK_NOT_CLEARED")
        if risk_result.get("signal_eligible") is not False or risk_result.get("execution_enabled") is not False:
            findings.append("RISK_SAFETY_FLAG_BYPASS")

    findings.append("LIVE_COUNCIL_RELEASE_NOT_AUTHORIZED")
    return {
        **base,
        "status": "CHALLENGE_FINDINGS" if len(findings) > 1 else "REVIEW_ONLY",
        "findings": sorted(set(findings)),
        "analyst_count": len(analyst_results) if isinstance(analyst_results, list) else 0,
        "explanation": "Adversarial evidence review only. A clean review cannot authorize a signal or execution in this release.",
    }
