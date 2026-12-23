from datetime import datetime, timedelta, timezone

from app.council.data_integrity import AYAR_INSCODE
from app.council.pipeline import evaluate_ayar_council

NOW = datetime(2026, 12, 22, 10, 0, tzinfo=timezone.utc)


def quote(**overrides):
    value = {
        "symbol": "AYAR", "instrument_code": AYAR_INSCODE,
        "source": "TSETMC", "status": "LIVE", "price": 653050,
        "unit": "IRR_PER_UNIT",
        "source_timestamp": NOW - timedelta(seconds=5),
        "retrieved_at": NOW - timedelta(seconds=2),
    }
    value.update(overrides)
    return value


def test_pipeline_runs_all_reviewers_and_fails_closed_without_optional_evidence():
    result = evaluate_ayar_council(quote_payload=quote(), now=NOW)
    assert result["data_audit"]["status"] == "VALID_FOR_DISPLAY"
    assert [item["agent_id"] for item in result["analysts"]] == [
        "technical_analyst", "microstructure_analyst", "strategy_evaluator"
    ]
    assert result["risk_audit"]["cleared"] is False
    assert result["challenger"]["cleared"] is False
    assert result["status"] == "REVIEW_ONLY"
    assert result["candidate"] == "WAIT"
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False
    assert len(result["snapshot_sha256"]) == 64


def test_pipeline_rejects_bad_quote_and_never_promotes_it():
    result = evaluate_ayar_council(quote_payload=quote(status="HISTORICAL"), now=NOW)
    assert result["data_audit"]["status"] == "NOT_LIVE"
    assert result["status"] == "VETOED"
    assert result["candidate"] == "WAIT"
    assert result["execution_enabled"] is False


def test_pipeline_is_reproducible_for_identical_inputs():
    first = evaluate_ayar_council(quote_payload=quote(), now=NOW)
    second = evaluate_ayar_council(quote_payload=quote(), now=NOW)
    assert first["snapshot_sha256"] == second["snapshot_sha256"]
    assert first["coordinator"] == second["coordinator"]


def test_pipeline_hash_changes_when_quote_input_changes():
    first = evaluate_ayar_council(quote_payload=quote(), now=NOW)
    second = evaluate_ayar_council(quote_payload=quote(price=653051), now=NOW)
    assert first["snapshot_sha256"] != second["snapshot_sha256"]


def test_pipeline_handles_malformed_risk_inputs_without_crashing():
    result = evaluate_ayar_council(
        quote_payload=quote(), risk_inputs={"unexpected_argument": 1}, now=NOW
    )
    assert result["risk_audit"]["cleared"] is False
    assert "RISK_INPUT_SCHEMA_INVALID" in result["risk_audit"]["blockers"]
    assert result["execution_enabled"] is False


def test_pipeline_handles_malformed_strategy_costs_without_crashing():
    result = evaluate_ayar_council(
        quote_payload=quote(),
        candles=[],
        provenance={"symbol": "AYAR", "instrument_code": AYAR_INSCODE},
        strategy_costs={
            "fee_bps_per_side": 1,
            "slippage_bps_per_side": 1,
            "unexpected": True,
        },
        now=NOW,
    )
    strategy = next(item for item in result["analysts"] if item["agent_id"] == "strategy_evaluator")
    assert strategy["status"] == "BLOCKED"
    assert "STRATEGY_COST_INPUT_SCHEMA_INVALID" in strategy["blockers"]
    assert result["candidate"] == "WAIT"
    assert result["execution_enabled"] is False


def test_pipeline_rejects_non_finite_snapshot_values():
    result = evaluate_ayar_council(
        quote_payload=quote(),
        provenance={"unexpected_metric": float("nan")},
        now=NOW,
    )
    assert result["status"] == "VETOED"
    assert result["candidate"] == "WAIT"
    assert result["execution_enabled"] is False
    assert "SNAPSHOT_NOT_CANONICAL_OR_NON_FINITE" in result["blockers"]


def test_pipeline_vetoes_malformed_candle_snapshot():
    result = evaluate_ayar_council(
        quote_payload=quote(),
        candles=[{"timestamp": "not-a-date", "open": 1}],
        now=NOW,
    )
    assert result["status"] == "VETOED"
    assert result["candidate"] == "WAIT"
    assert result["execution_enabled"] is False
    assert "CANDLE_SNAPSHOT_SCHEMA_INVALID" in result["blockers"]



def test_pipeline_rejects_non_json_serializable_snapshot_objects():
    result = evaluate_ayar_council(
        quote_payload=quote(),
        provenance={"unexpected_object": object()},
        now=NOW,
    )
    assert result["status"] == "VETOED"
    assert result["candidate"] == "WAIT"
    assert result["execution_enabled"] is False
    assert "SNAPSHOT_NOT_CANONICAL_OR_NON_FINITE" in result["blockers"]
