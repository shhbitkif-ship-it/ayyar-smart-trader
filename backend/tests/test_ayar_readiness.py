from datetime import datetime, timezone

from app.ayar_readiness import build_ayar_readiness_report

NOW = datetime(2026, 12, 25, 10, 0, tzinfo=timezone.utc)


def test_readiness_never_approves_even_when_raw_adapters_report_live():
    report = build_ayar_readiness_report(
        {
            "source": "TSETMC", "status": "LIVE", "price": 1000,
            "timestamp": NOW.isoformat(), "instrument_code": "123456789",
        },
        {
            "status": "FRESH_UNITS_UNVERIFIED", "source_unit": "UNVERIFIED",
            "redemption_value_raw": 1000, "subscription_value_raw": 1000,
        },
        {
            "status": "LIVE",
            "order_book": {"status": "LIVE"},
            "trade_tape": {"status": "LIVE"},
        },
        evaluated_at=NOW,
    )
    assert report["status"] == "READINESS_BLOCKED"
    assert report["observations"]["quote_observed"] is True
    assert report["observations"]["nav_observed_with_verified_units"] is False
    assert "NAV_UNIT_AND_SEMANTICS_NOT_INDEPENDENTLY_VERIFIED" in report["blockers"]
    assert report["decision"] == "WAIT"
    assert report["signal_eligible"] is False
    assert report["execution_enabled"] is False
    assert report["entry"] is report["stop_loss"] is report["take_profit"] is None


def test_readiness_blocks_missing_or_stale_raw_sources():
    report = build_ayar_readiness_report(None, None, None, evaluated_at=NOW)
    assert report["status"] == "READINESS_BLOCKED"
    assert "FRESH_TSETMC_AYAR_QUOTE_UNAVAILABLE" in report["blockers"]
    assert "FRESH_ORDER_BOOK_AND_TRADE_TAPE_NOT_BOTH_AVAILABLE" in report["blockers"]
    assert report["decision"] == "WAIT"


def test_readiness_does_not_accept_boolean_or_nonfinite_quote_prices():
    for price in (True, float("nan"), float("inf"), 0, -1):
        report = build_ayar_readiness_report(
            {
                "source": "TSETMC", "status": "LIVE", "price": price,
                "timestamp": NOW.isoformat(), "instrument_code": "123456789",
            },
            {}, {}, evaluated_at=NOW,
        )
        assert report["observations"]["quote_observed"] is False
        assert "FRESH_TSETMC_AYAR_QUOTE_UNAVAILABLE" in report["blockers"]


def test_readiness_does_not_accept_unsupported_nav_unit_even_if_status_claims_verified():
    report = build_ayar_readiness_report(
        {},
        {
            "status": "FRESH_UNITS_VERIFIED", "source_unit": "UNVERIFIED",
            "redemption_value": 1000, "subscription_value": 1000,
            "exchange_timestamp": NOW.isoformat(),
        },
        {}, evaluated_at=NOW,
    )
    assert report["observations"]["nav_observed_with_verified_units"] is False
