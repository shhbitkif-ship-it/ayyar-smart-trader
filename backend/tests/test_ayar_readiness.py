from datetime import datetime, timedelta, timezone

from app.ayar_readiness import build_ayar_readiness_report

NOW = datetime(2026, 12, 25, 10, 0, tzinfo=timezone.utc)
AYAR_CODE = "34144395039913458"


def live_quote(timestamp=NOW):
    return {
        "source": "TSETMC", "status": "LIVE", "price": 1000,
        "timestamp": timestamp.isoformat(), "instrument_code": AYAR_CODE,
    }


def live_nav(timestamp=NOW):
    return {
        "status": "FRESH_UNITS_VERIFIED", "source": "TSETMC Fund/GetETFByInsCode",
        "instrument_code": AYAR_CODE, "source_unit": "RIAL_PER_UNIT",
        "redemption_value": 1000, "subscription_value": 1000,
        "exchange_timestamp": timestamp.isoformat(),
    }


def live_microstructure():
    return {
        "status": "LIVE",
        "instrument_code": AYAR_CODE,
        "order_book": {
            "status": "LIVE", "source": "TSETMC BestLimits",
            "exchange_timestamp": NOW.isoformat(),
        },
        "trade_tape": {
            "status": "LIVE", "source": "TSETMC Trade",
            "exchange_timestamp": NOW.isoformat(),
        },
    }


def test_readiness_never_approves_even_when_raw_adapters_report_live():
    report = build_ayar_readiness_report(
        live_quote(), {
            "status": "FRESH_UNITS_UNVERIFIED", "source_unit": "UNVERIFIED",
            "redemption_value_raw": 1000, "subscription_value_raw": 1000,
        }, live_microstructure(), evaluated_at=NOW,
    )
    assert report["status"] == "READINESS_BLOCKED"
    assert report["observations"]["quote_observed"] is True
    assert report["observations"]["nav_observed_with_verified_units"] is False
    assert "NAV_UNIT_SEMANTICS_OR_FRESHNESS_NOT_INDEPENDENTLY_VERIFIED" in report["blockers"]
    assert report["decision"] == "WAIT"
    assert report["signal_eligible"] is False
    assert report["execution_enabled"] is False
    assert report["entry"] is report["stop_loss"] is report["take_profit"] is None


def test_readiness_blocks_missing_sources():
    report = build_ayar_readiness_report(None, None, None, evaluated_at=NOW)
    assert report["status"] == "READINESS_BLOCKED"
    assert "FRESH_VERIFIED_TSETMC_AYAR_QUOTE_UNAVAILABLE" in report["blockers"]
    assert "FRESH_ORDER_BOOK_AND_TRADE_TAPE_NOT_BOTH_AVAILABLE" in report["blockers"]
    assert report["decision"] == "WAIT"


def test_readiness_rejects_stale_quote_and_nav_even_when_provider_says_live():
    report = build_ayar_readiness_report(
        live_quote(NOW - timedelta(minutes=3)),
        live_nav(NOW - timedelta(minutes=16)),
        live_microstructure(), evaluated_at=NOW,
    )
    assert report["observations"]["quote_timestamp_fresh"] is False
    assert report["observations"]["nav_timestamp_fresh"] is False
    assert report["observations"]["quote_observed"] is False
    assert report["observations"]["nav_observed_with_verified_units"] is False


def test_readiness_rejects_naive_and_future_timestamps():
    naive_quote = live_quote()
    naive_quote["timestamp"] = "2026-12-25T10:00:00"
    future_nav = live_nav(NOW + timedelta(minutes=2))
    report = build_ayar_readiness_report(
        naive_quote, future_nav, live_microstructure(), evaluated_at=NOW,
    )
    assert report["observations"]["quote_timestamp_fresh"] is False
    assert report["observations"]["nav_timestamp_fresh"] is False


def test_readiness_requires_exact_ayar_instrument_code():
    quote = live_quote()
    quote["instrument_code"] = "123456789"
    report = build_ayar_readiness_report(quote, live_nav(), live_microstructure(), evaluated_at=NOW)
    assert report["observations"]["quote_observed"] is False


def test_readiness_does_not_accept_boolean_or_nonfinite_quote_prices():
    for price in (True, float("nan"), float("inf"), 0, -1):
        quote = live_quote()
        quote["price"] = price
        report = build_ayar_readiness_report(quote, {}, {}, evaluated_at=NOW)
        assert report["observations"]["quote_observed"] is False
        assert "FRESH_VERIFIED_TSETMC_AYAR_QUOTE_UNAVAILABLE" in report["blockers"]


def test_readiness_does_not_accept_unsupported_nav_unit_even_if_status_claims_verified():
    nav = live_nav()
    nav["source_unit"] = "UNVERIFIED"
    report = build_ayar_readiness_report({}, nav, {}, evaluated_at=NOW)
    assert report["observations"]["nav_observed_with_verified_units"] is False



def test_readiness_rejects_stale_microstructure_even_when_status_says_live():
    micro = live_microstructure()
    micro["order_book"]["exchange_timestamp"] = (NOW - timedelta(minutes=4)).isoformat()
    micro["trade_tape"]["exchange_timestamp"] = (NOW - timedelta(minutes=4)).isoformat()
    report = build_ayar_readiness_report(live_quote(), live_nav(), micro, evaluated_at=NOW)
    assert report["observations"]["order_book_timestamp_fresh"] is False
    assert report["observations"]["trade_tape_timestamp_fresh"] is False
    assert report["observations"]["order_book_observed"] is False
    assert report["observations"]["trade_tape_observed"] is False
    assert report["decision"] == "WAIT"


def test_readiness_rejects_microstructure_without_exchange_timestamps():
    micro = live_microstructure()
    micro["order_book"].pop("exchange_timestamp")
    micro["trade_tape"].pop("exchange_timestamp")
    report = build_ayar_readiness_report(live_quote(), live_nav(), micro, evaluated_at=NOW)
    assert report["observations"]["order_book_timestamp_fresh"] is False
    assert report["observations"]["trade_tape_timestamp_fresh"] is False
    assert report["observations"]["order_book_observed"] is False
    assert report["observations"]["trade_tape_observed"] is False


def test_readiness_rejects_microstructure_for_wrong_instrument():
    micro = live_microstructure()
    micro["instrument_code"] = "123456789"
    report = build_ayar_readiness_report(live_quote(), live_nav(), micro, evaluated_at=NOW)
    assert report["observations"]["microstructure_instrument_identity_verified"] is False
    assert report["observations"]["order_book_observed"] is False
    assert report["observations"]["trade_tape_observed"] is False



def test_readiness_rejects_order_book_with_unexpected_source_label():
    micro = live_microstructure()
    micro["order_book"]["source"] = "UNVERIFIED_MIRROR"
    report = build_ayar_readiness_report(live_quote(), live_nav(), micro, evaluated_at=NOW)
    assert report["observations"]["order_book_observed"] is False
    assert report["observations"]["trade_tape_observed"] is True
    assert report["decision"] == "WAIT"


def test_readiness_rejects_trade_tape_with_unexpected_source_label():
    micro = live_microstructure()
    micro["trade_tape"]["source"] = "UNVERIFIED_MIRROR"
    report = build_ayar_readiness_report(live_quote(), live_nav(), micro, evaluated_at=NOW)
    assert report["observations"]["order_book_observed"] is True
    assert report["observations"]["trade_tape_observed"] is False
    assert report["decision"] == "WAIT"


def test_readiness_rejects_future_microstructure_exchange_timestamps():
    micro = live_microstructure()
    micro["order_book"]["exchange_timestamp"] = (NOW + timedelta(minutes=1)).isoformat()
    micro["trade_tape"]["exchange_timestamp"] = (NOW + timedelta(minutes=1)).isoformat()
    report = build_ayar_readiness_report(live_quote(), live_nav(), micro, evaluated_at=NOW)
    assert report["observations"]["order_book_timestamp_fresh"] is False
    assert report["observations"]["trade_tape_timestamp_fresh"] is False
    assert report["observations"]["order_book_observed"] is False
    assert report["observations"]["trade_tape_observed"] is False



def test_readiness_rejects_nav_without_exact_ayar_identity_or_source():
    nav = live_nav()
    nav.pop("instrument_code")
    report = build_ayar_readiness_report(live_quote(), nav, live_microstructure(), evaluated_at=NOW)
    assert report["observations"]["nav_instrument_identity_and_source_present"] is False
    assert report["observations"]["nav_observed_with_verified_units"] is False

    nav = live_nav()
    nav["instrument_code"] = "123456789"
    report = build_ayar_readiness_report(live_quote(), nav, live_microstructure(), evaluated_at=NOW)
    assert report["observations"]["nav_instrument_identity_and_source_present"] is False
    assert report["observations"]["nav_observed_with_verified_units"] is False

    nav = live_nav()
    nav.pop("source")
    report = build_ayar_readiness_report(live_quote(), nav, live_microstructure(), evaluated_at=NOW)
    assert report["observations"]["nav_instrument_identity_and_source_present"] is False
    assert report["observations"]["nav_observed_with_verified_units"] is False



def test_readiness_rejects_nav_from_unapproved_source_even_with_ayar_code():
    nav = live_nav()
    nav["source"] = "UNVERIFIED_MIRROR"
    report = build_ayar_readiness_report(live_quote(), nav, live_microstructure(), evaluated_at=NOW)
    assert report["observations"]["nav_instrument_identity_and_source_present"] is False
    assert report["observations"]["nav_observed_with_verified_units"] is False
    assert report["decision"] == "WAIT"


def test_readiness_rejects_raw_unverified_tsetmc_nav_payload():
    raw_nav = {
        "source": "TSETMC Fund/GetETFByInsCode",
        "instrument_code": AYAR_CODE,
        "status": "FRESH_UNITS_UNVERIFIED",
        "source_unit": "UNVERIFIED",
        "redemption_value_raw": 700000,
        "subscription_value_raw": 701000,
        "exchange_timestamp": NOW.isoformat(),
    }
    report = build_ayar_readiness_report(live_quote(), raw_nav, live_microstructure(), evaluated_at=NOW)
    assert report["observations"]["nav_instrument_identity_and_source_present"] is True
    assert report["observations"]["nav_observed_with_verified_units"] is False
    assert report["decision"] == "WAIT"
    assert report["signal_eligible"] is False
