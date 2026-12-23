"""Fail-closed Council coordinator. No voting can override a veto."""
from __future__ import annotations

from .data_integrity import AYAR_INSCODE, AYAR_SYMBOL


def coordinate_ayar_council(*, data_audit: dict, analyst_results: list[dict], risk_clearance: dict | None = None, challenger_clearance: dict | None = None) -> dict:
    """Produce an advisory result; current Council policy is WAIT-only.

    The coordinator deliberately requires explicit independent clearances,
    and still does not emit a BUY/SELL signal until a later separately tested
    release changes the policy. No input result is treated as a price feed.
    """
    base = {
        "agent_id": "council_coordinator", "agent_version": "0.1.0",
        "instrument": AYAR_SYMBOL, "instrument_code": AYAR_INSCODE,
        "candidate": "WAIT", "signal_eligible": False,
        "execution_enabled": False,
    }
    if not isinstance(data_audit, dict) or data_audit.get("status") != "VALID_FOR_DISPLAY":
        return {**base, "status": "VETOED", "blockers": ["DATA_INTEGRITY_GATE_NOT_CLEARED"]}
    if data_audit.get("instrument") != AYAR_SYMBOL or str(data_audit.get("instrument_code")) != AYAR_INSCODE:
        return {**base, "status": "VETOED", "blockers": ["COUNCIL_INSTRUMENT_IDENTITY_MISMATCH"]}
    if not isinstance(analyst_results, list) or not analyst_results:
        return {**base, "status": "VETOED", "blockers": ["ANALYST_RESULTS_MISSING"]}
    blockers = []
    for result in analyst_results:
        if not isinstance(result, dict):
            blockers.append("ANALYST_RESULT_INVALID")
            continue
        if result.get("instrument") != AYAR_SYMBOL:
            blockers.append("ANALYST_INSTRUMENT_MISMATCH")
        if result.get("candidate", "WAIT") != "WAIT":
            blockers.append("DIRECTIONAL_CANDIDATE_NOT_AUTHORIZED")
        if result.get("signal_eligible") is not False or result.get("execution_enabled") is not False:
            blockers.append("ANALYST_ATTEMPTED_TO_BYPASS_SAFETY_POLICY")
        if result.get("blockers"):
            blockers.extend(str(item) for item in result["blockers"])
    if not isinstance(risk_clearance, dict) or risk_clearance.get("cleared") is not True:
        blockers.append("INDEPENDENT_RISK_CLEARANCE_MISSING")
    if not isinstance(challenger_clearance, dict) or challenger_clearance.get("cleared") is not True:
        blockers.append("INDEPENDENT_CHALLENGER_CLEARANCE_MISSING")
    blockers.append("COUNCIL_RELEASE_POLICY_IS_WAIT_ONLY")
    return {
        **base,
        "status": "REVIEW_ONLY",
        "blockers": sorted(set(blockers)),
        "analyst_count": len(analyst_results),
        "explanation": "Council observations are recorded for research. No consensus or vote can authorize a live trade in this release.",
    }
