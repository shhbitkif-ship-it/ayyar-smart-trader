"""Deterministic, fail-closed orchestration for the zero-cost AYAR Council."""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime
import hashlib
import json
from typing import Sequence

from ..schemas import Candle
from .challenger import challenge_ayar_council
from .coordinator import coordinate_ayar_council
from .data_integrity import AYAR_INSCODE, AYAR_SYMBOL, audit_ayar_quote
from .microstructure_analyst import analyze_ayar_microstructure
from .risk_auditor import audit_ayar_risk
from .strategy_evaluator import evaluate_registered_ema_strategy
from .technical_analyst import analyze_ayar_candles


def _canonical_json_value(value):
    """Convert supported snapshot values to strict JSON primitives.

    Datetimes are represented explicitly as ISO-8601 strings; arbitrary objects,
    non-string mapping keys, and unsupported containers are rejected.
    """
    if isinstance(value, datetime):
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("naive datetime is not canonical")
        return value.isoformat()
    if value is None or isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, float):
        if not __import__("math").isfinite(value):
            raise ValueError("non-finite float")
        return value
    if isinstance(value, dict):
        if any(not isinstance(key, str) for key in value):
            raise TypeError("snapshot mapping keys must be strings")
        return {key: _canonical_json_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_canonical_json_value(item) for item in value]
    raise TypeError(f"unsupported snapshot value type: {type(value).__name__}")


def _blocked(agent_id: str, blocker: str) -> dict:
    return {
        "agent_id": agent_id, "agent_version": "0.1.0",
        "instrument": AYAR_SYMBOL, "candidate": "WAIT",
        "status": "BLOCKED", "blockers": [blocker],
        "signal_eligible": False, "execution_enabled": False,
    }


def evaluate_ayar_council(
    *,
    quote_payload: dict,
    candles: Sequence[Candle] | None = None,
    provenance: dict | None = None,
    timeframe: str = "1m",
    microstructure_snapshot: dict | None = None,
    risk_inputs: dict | None = None,
    strategy_costs: dict | None = None,
    now: datetime | None = None,
) -> dict:
    """Run all Council reviewers on one canonical input snapshot.

    The hash fingerprints the exact inputs used for this run. Each reviewer
    receives a defensive copy; no reviewer can mutate another reviewer's input.
    Missing optional evidence is represented as blocked, never fabricated.
    """
    try:
        candle_payload = (
            [Candle.model_validate(item).model_dump(mode="json") for item in candles]
            if candles is not None else None
        )
    except (TypeError, ValueError, AttributeError):
        return {
            "agent_id": "ayyar_council_pipeline", "agent_version": "0.1.0",
            "instrument": AYAR_SYMBOL, "instrument_code": AYAR_INSCODE,
            "status": "VETOED", "candidate": "WAIT",
            "signal_eligible": False, "execution_enabled": False,
            "blockers": ["CANDLE_SNAPSHOT_SCHEMA_INVALID"],
        }
    try:
        raw = {
            "quote_payload": deepcopy(quote_payload),
            "candles": candle_payload,
            "provenance": deepcopy(provenance),
            "timeframe": timeframe,
            "microstructure_snapshot": deepcopy(microstructure_snapshot),
            "risk_inputs": deepcopy(risk_inputs),
            "strategy_costs": deepcopy(strategy_costs),
            "as_of": now.isoformat() if now is not None else None,
        }
        # Strict JSON only: never fingerprint arbitrary objects via repr/str.
        canonical = json.dumps(_canonical_json_value(raw), sort_keys=True, separators=(",", ":"), allow_nan=False)
    except (TypeError, ValueError, RecursionError):
        return {
            "agent_id": "ayyar_council_pipeline", "agent_version": "0.1.0",
            "instrument": AYAR_SYMBOL, "instrument_code": AYAR_INSCODE,
            "status": "VETOED", "candidate": "WAIT",
            "signal_eligible": False, "execution_enabled": False,
            "blockers": ["SNAPSHOT_NOT_CANONICAL_OR_NON_FINITE"],
        }
    snapshot_hash = hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    data_audit = audit_ayar_quote(deepcopy(raw["quote_payload"]), now=now)
    candle_rows = [Candle.model_validate(item) for item in raw["candles"]] if raw["candles"] is not None else []
    technical = analyze_ayar_candles(
        candle_rows, deepcopy(provenance) if provenance is not None else {},
        timeframe=timeframe, now=now,
    )
    microstructure = (
        analyze_ayar_microstructure(deepcopy(microstructure_snapshot), now=now)
        if microstructure_snapshot is not None
        else _blocked("microstructure_analyst", "LIVE_EXCHANGE_BOOK_AND_TAPE_NOT_SUPPLIED")
    )
    analysts = [technical, microstructure]

    if strategy_costs is not None and (
        not isinstance(strategy_costs, dict)
        or set(strategy_costs) != {"fee_bps_per_side", "slippage_bps_per_side"}
    ):
        strategy = _blocked("strategy_evaluator", "STRATEGY_COST_INPUT_SCHEMA_INVALID")
    elif candles is not None and provenance is not None and strategy_costs is not None:
        try:
            strategy = evaluate_registered_ema_strategy(
                candle_rows, deepcopy(provenance), timeframe=timeframe,
                fee_bps_per_side=strategy_costs["fee_bps_per_side"],
                slippage_bps_per_side=strategy_costs["slippage_bps_per_side"],
                now=now,
            )
        except (TypeError, ValueError):
            strategy = _blocked("strategy_evaluator", "STRATEGY_COST_INPUT_SCHEMA_INVALID")
    else:
        strategy = _blocked("strategy_evaluator", "VALIDATED_HISTORICAL_OHLC_AND_COST_ASSUMPTIONS_NOT_SUPPLIED")
    analysts.append(strategy)

    if risk_inputs is not None:
        try:
            risk = audit_ayar_risk(**deepcopy(risk_inputs))
        except (TypeError, ValueError):
            risk = _blocked("risk_auditor", "RISK_INPUT_SCHEMA_INVALID")
            risk["cleared"] = False
    else:
        risk = _blocked("risk_auditor", "EXPLICIT_HYPOTHETICAL_RISK_INPUTS_NOT_SUPPLIED")
        risk["cleared"] = False

    challenge = challenge_ayar_council(
        data_audit=deepcopy(data_audit),
        analyst_results=deepcopy(analysts),
        risk_result=deepcopy(risk),
    )
    coordinator = coordinate_ayar_council(
        data_audit=deepcopy(data_audit),
        analyst_results=deepcopy(analysts),
        risk_clearance=deepcopy(risk),
        challenger_clearance=deepcopy(challenge),
    )
    return {
        "agent_id": "ayyar_council_pipeline", "agent_version": "0.1.0",
        "instrument": AYAR_SYMBOL, "instrument_code": AYAR_INSCODE,
        "snapshot_sha256": snapshot_hash,
        "status": coordinator["status"],
        "candidate": "WAIT", "signal_eligible": False,
        "execution_enabled": False,
        "data_audit": data_audit,
        "analysts": analysts,
        "risk_audit": risk,
        "challenger": challenge,
        "coordinator": coordinator,
        "explanation": "Research-only orchestration. Missing evidence remains blocked; this release cannot authorize BUY, SELL, or execution.",
    }
