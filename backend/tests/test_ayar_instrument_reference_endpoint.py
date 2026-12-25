from unittest.mock import patch

from app import main


def test_ayar_instrument_reference_endpoint_uses_bounded_read_only_probe():
    expected = {
        "status": "REFERENCE_CAPTURE_BLOCKED",
        "decision": "WAIT",
        "identity_verified": False,
        "signal_eligible": False,
        "execution_enabled": False,
    }
    with patch.object(main, "fetch_ayar_instrument_reference", return_value=expected) as probe:
        result = main.ayar_instrument_reference_research()

    assert result == expected
    probe.assert_called_once_with(timeout=5, max_total_seconds=12)


def test_ayar_instrument_reference_endpoint_preserves_fail_closed_flags():
    expected = {
        "status": "REFERENCE_CAPTURED_UNVERIFIED",
        "decision": "WAIT",
        "identity_verified": False,
        "isin_field_semantics_verified": False,
        "market_segment_verified": False,
        "calendar_eligible": False,
        "signal_eligible": False,
        "execution_enabled": False,
    }
    with patch.object(main, "fetch_ayar_instrument_reference", return_value=expected):
        result = main.ayar_instrument_reference_research()

    assert result["decision"] == "WAIT"
    assert result["identity_verified"] is False
    assert result["isin_field_semantics_verified"] is False
    assert result["market_segment_verified"] is False
    assert result["calendar_eligible"] is False
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False
