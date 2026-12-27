"""Railway volume persistence contract tests for AYAR research history."""

from app.ayar_history_store import AyarSnapshotStore


def test_history_survives_store_recreation_on_same_volume_path(tmp_path, monkeypatch):
    volume_path = tmp_path / "mounted-volume"
    database_path = volume_path / "ayar_history.sqlite3"
    monkeypatch.setenv("AYAR_HISTORY_DB_PATH", str(database_path))

    quote = {
        "symbol": "AYAR",
        "name": "صندوق طلای عیار مفید",
        "instrument_code": "34144395039913458",
        "status": "LIVE",
        "price": 100000,
        "source": "TSETMC",
        "timestamp": "2026-12-27T10:00:00+03:30",
        "retrieved_at": "2026-12-27T10:00:05+03:30",
    }
    nav = {
        "symbol": "AYAR",
        "name": "صندوق طلای عیار مفید",
        "instrument_code": "34144395039913458",
        "status": "FRESH_UNITS_UNVERIFIED",
        "redemption_value_raw": 100000,
        "subscription_value_raw": 101000,
        "source": "TSETMC",
        "exchange_timestamp": "2026-12-27T10:00:00+03:30",
        "retrieved_at": "2026-12-27T10:00:05+03:30",
    }

    first_process_store = AyarSnapshotStore()
    appended = first_process_store.append_snapshot(quote, nav)
    assert appended["status"] == "APPENDED"
    assert appended["inserted"] == 2

    # A new store instance simulates an API process restart/recreation.
    restarted_store = AyarSnapshotStore()
    history = restarted_store.read_history("QUOTE")
    assert history["status"] == "HISTORY_AVAILABLE"
    assert history["count"] == 1
    assert history["observations"][0]["payload"]["price"] == 100000
    assert history["history_is_synthetic"] is False
    assert history["signal_eligible"] is False
    assert history["execution_enabled"] is False


def test_history_volume_path_is_created_when_missing(tmp_path):
    database_path = tmp_path / "new-volume" / "nested" / "ayar.sqlite3"
    store = AyarSnapshotStore(str(database_path))
    store.initialize()
    assert database_path.is_file()
