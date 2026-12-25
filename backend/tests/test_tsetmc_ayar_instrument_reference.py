from unittest.mock import patch

from app import tsetmc_ayar_instrument_reference as probe


def test_probe_captures_raw_reference_fields_without_verifying_semantics():
    def fake_get_json(path, timeout=5):
        if path.startswith("Instrument/GetInstrumentSearch/"):
            return {"instrumentSearch": [{
                "insCode": "12345678901234567",
                "lVal18AFC": "عیار",
                "lVal30": "صندوق طلای عیار مفید",
                "cIsin": "IRTKMOFD0001",
                "flow": 8,
                "flowTitle": "sample market",
            }]}
        if path == "Instrument/GetInstrumentIdentity/12345678901234567":
            return {"instrumentIdentity": {
                "insCode": "12345678901234567",
                "cIsin": "IRTKMOFD0006",
                "instrumentID": "IRTKMOFD0001",
            }}
        raise AssertionError(path)

    with patch.object(probe, "_get_json", side_effect=fake_get_json):
        result = probe.fetch_ayar_instrument_reference()

    assert result["status"] == "REFERENCE_CAPTURED_UNVERIFIED"
    assert result["source_instrument_id"] == "12345678901234567"
    assert result["search_fields"]["cIsin"] == "IRTKMOFD0001"
    assert result["identity_fields"]["cIsin"] == "IRTKMOFD0006"
    assert result["identity_fields"]["instrumentID"] == "IRTKMOFD0001"
    assert "flow" in result["search_field_names"]
    assert result["identity_verified"] is False
    assert result["isin_field_semantics_verified"] is False
    assert result["market_segment_verified"] is False
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False
    assert result["decision"] == "WAIT"


def test_probe_blocks_ambiguous_search_results():
    with patch.object(probe, "_get_json", return_value={"instrumentSearch": [
        {"insCode": "123456789", "lVal18AFC": "عیار", "lVal30": "صندوق طلای عیار"},
        {"insCode": "987654321", "lVal18AFC": "عیار", "lVal30": "صندوق طلای عیار"},
    ]}):
        result = probe.fetch_ayar_instrument_reference()

    assert result["status"] == "REFERENCE_CAPTURE_BLOCKED"
    assert result["blockers"] == ["IDENTITY_UNAVAILABLE_OR_AMBIGUOUS"]
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False


def test_probe_blocks_identity_code_mismatch():
    def fake_get_json(path, timeout=5):
        if path.startswith("Instrument/GetInstrumentSearch/"):
            return {"instrumentSearch": [{
                "insCode": "123456789",
                "lVal18AFC": "عیار",
                "lVal30": "صندوق طلای عیار مفید",
            }]}
        return {"instrumentIdentity": {
            "insCode": "999999999",
            "cIsin": "IRTKMOFD0001",
        }}

    with patch.object(probe, "_get_json", side_effect=fake_get_json):
        result = probe.fetch_ayar_instrument_reference()

    assert result["blockers"] == ["INSTRUMENT_IDENTITY_CODE_MISMATCH"]
    assert result["identity_verified"] is False
    assert result["decision"] == "WAIT"


def test_probe_validates_request_bounds():
    try:
        probe.fetch_ayar_instrument_reference(timeout=11)
    except ValueError as error:
        assert "timeout" in str(error)
    else:
        raise AssertionError("expected timeout bound validation")

    try:
        probe.fetch_ayar_instrument_reference(max_total_seconds=31)
    except ValueError as error:
        assert "max_total_seconds" in str(error)
    else:
        raise AssertionError("expected total deadline bound validation")



def test_probe_blocks_tsetmc_non_json_or_http_response_error():
    error = probe.TsetmcResponseError({
        "kind": "HTTP_ERROR",
        "http_status": 502,
        "content_type": "text/html",
        "body_bytes": 128,
        "looks_like_html": True,
    })
    with patch.object(probe, "_get_json", side_effect=error):
        result = probe.fetch_ayar_instrument_reference()

    assert result["status"] == "REFERENCE_CAPTURE_BLOCKED"
    assert result["blockers"] == ["SOURCE_RESPONSE_INVALID"]
    assert result["diagnostics"]["response_diagnostic"]["http_status"] == 502
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False
    assert result["decision"] == "WAIT"
