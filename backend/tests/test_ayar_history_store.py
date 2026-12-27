from datetime import datetime, timezone

import pytest

from app.ayar_history_store import AyarSnapshotStore, HistoryStoreUnavailable


def _quote(*, status="LIVE", stamp="2026-12-26T08:00:00+00:00", retrieved="2026-12-26T08:00:01+00:00"):
    return {
        "symbol": "AYAR", "name": "صندوق طلای عیار مفید",
        "instrument_code": "34144395039913458", "status": status,
        "price": 70000, "close_price": 69900, "unit": "تومان/واحد",
        "source": "TSETMC",
        "source_endpoint": "/api/ClosingPrice/GetClosingPriceInfo/{insCode}",
        "timestamp": stamp, "timestamp_semantics": "provider_last_trade_time",
        "retrieved_at": retrieved,
    }


def _nav(*, status="FRESH_UNITS_UNVERIFIED"):
    return {
        "symbol": "AYAR", "name": "صندوق طلای عیار مفید",
        "instrument_code": "34144395039913458", "status": status,
        "redemption_value_raw": 700000, "subscription_value_raw": 701000,
        "source_unit": "UNVERIFIED", "source": "TSETMC Fund/GetETFByInsCode",
        "source_endpoint": "/api/Fund/GetETFByInsCode/{insCode}",
        "exchange_timestamp": "2026-12-26T08:00:00+00:00",
        "timestamp_semantics": "provider_exchange_timestamp_not_retrieval_time",
        "retrieved_at": "2026-12-26T08:00:02+00:00",
    }


def test_history_store_appends_only_fresh_observations_and_reads_them(tmp_path):
    store = AyarSnapshotStore(str(tmp_path / "history.sqlite3"))
    result = store.append_snapshot(_quote(), _nav())
    assert result["status"] == "APPENDED"
    assert result["inserted"] == 2

    quote_history = store.read_history("QUOTE")
    nav_history = store.read_history("NAV")
    assert quote_history["count"] == 1
    assert nav_history["count"] == 1
    assert quote_history["observations"][0]["payload"]["price"] == 70000
    assert quote_history["history_is_synthetic"] is False
    assert quote_history["execution_enabled"] is False


def test_history_store_is_idempotent_for_identical_snapshot(tmp_path):
    store = AyarSnapshotStore(str(tmp_path / "history.sqlite3"))
    assert store.append_snapshot(_quote(), _nav())["inserted"] == 2
    duplicate = store.append_snapshot(_quote(), _nav())
    assert duplicate["status"] == "DUPLICATE_IGNORED"
    assert duplicate["inserted"] == 0
    assert store.read_history("QUOTE")["count"] == 1


def test_history_store_rejects_stale_or_unverified_observations(tmp_path):
    store = AyarSnapshotStore(str(tmp_path / "history.sqlite3"))
    result = store.append_snapshot(_quote(status="STALE"), _nav(status="STALE"))
    assert result["status"] == "NO_VALID_OBSERVATIONS"
    assert store.read_history("QUOTE")["count"] == 0
    assert store.read_history("NAV")["count"] == 0


def test_history_store_requires_timezone_aware_source_and_retrieval_times(tmp_path):
    store = AyarSnapshotStore(str(tmp_path / "history.sqlite3"))
    quote = _quote(stamp="2026-12-26T08:00:00", retrieved="2026-12-26T08:00:01")
    result = store.append_snapshot(quote, _nav())
    assert result["inserted"] == 1
    assert store.read_history("QUOTE")["count"] == 0
    assert store.read_history("NAV")["count"] == 1


def test_history_store_blocks_update_and_delete(tmp_path):
    import sqlite3

    path = tmp_path / "history.sqlite3"
    store = AyarSnapshotStore(str(path))
    store.append_snapshot(_quote(), _nav())
    with sqlite3.connect(path) as connection:
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            connection.execute("UPDATE ayar_observations SET status='STALE'")
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            connection.execute("DELETE FROM ayar_observations")


def test_history_store_requires_explicit_persistent_path(monkeypatch):
    monkeypatch.delenv("AYAR_HISTORY_DB_PATH", raising=False)
    with pytest.raises(HistoryStoreUnavailable, match="AYAR_HISTORY_DB_PATH_NOT_CONFIGURED"):
        AyarSnapshotStore()



def test_history_store_rejects_non_ayar_instrument_and_symbol(tmp_path):
    store = AyarSnapshotStore(str(tmp_path / "history.sqlite3"))
    foreign_quote = _quote()
    foreign_quote["instrument_code"] = "123456789"
    wrong_symbol_nav = _nav()
    wrong_symbol_nav["symbol"] = "OTHER"
    result = store.append_snapshot(foreign_quote, wrong_symbol_nav)
    assert result["status"] == "NO_VALID_OBSERVATIONS"
    assert store.read_history("QUOTE")["count"] == 0
    assert store.read_history("NAV")["count"] == 0


def test_history_store_rejects_observation_age_outside_adapter_limits(tmp_path):
    store = AyarSnapshotStore(str(tmp_path / "history.sqlite3"))
    stale_quote = _quote(
        stamp="2026-12-26T07:55:00+00:00",
        retrieved="2026-12-26T08:00:01+00:00",
    )
    future_nav = _nav()
    future_nav["exchange_timestamp"] = "2026-12-26T08:01:00+00:00"
    future_nav["retrieved_at"] = "2026-12-26T08:00:02+00:00"
    result = store.append_snapshot(stale_quote, future_nav)
    assert result["status"] == "NO_VALID_OBSERVATIONS"
    assert store.read_history("QUOTE")["count"] == 0
    assert store.read_history("NAV")["count"] == 0


def test_history_store_rejects_live_quote_without_positive_price(tmp_path):
    store = AyarSnapshotStore(str(tmp_path / "history.sqlite3"))
    quote = _quote()
    quote["price"] = None
    result = store.append_snapshot(quote, _nav())
    assert result["inserted"] == 1
    assert store.read_history("QUOTE")["count"] == 0
    assert store.read_history("NAV")["count"] == 1


def test_history_store_rejects_memory_path_with_separate_connections():
    with pytest.raises(
        HistoryStoreUnavailable,
        match="SQLITE_IN_MEMORY_NOT_SUPPORTED_WITH_PER_OPERATION_CONNECTIONS",
    ):
        AyarSnapshotStore(":memory:")



def test_history_store_fails_closed_when_sqlite_runtime_is_unavailable(tmp_path, monkeypatch):
    import builtins

    store = AyarSnapshotStore(str(tmp_path / "history.sqlite3"))
    original_import = builtins.__import__

    def import_without_sqlite(name, *args, **kwargs):
        if name == "sqlite3":
            raise ModuleNotFoundError("sqlite3 unavailable in this runtime")
        return original_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", import_without_sqlite)
    with pytest.raises(
        HistoryStoreUnavailable,
        match="SQLITE_RUNTIME_UNSUPPORTED_USE_MANAGED_D1_ADAPTER",
    ):
        store.read_history("QUOTE")



def test_history_store_translates_sqlite_read_errors_to_unavailable(tmp_path, monkeypatch):
    import sqlite3

    store = AyarSnapshotStore(str(tmp_path / "history.sqlite3"))
    monkeypatch.setattr(store, "initialize", lambda: None)

    class BrokenConnection:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def execute(self, *args, **kwargs):
            raise sqlite3.OperationalError("database disk image is malformed")

    monkeypatch.setattr(store, "_connect", lambda: BrokenConnection())
    with pytest.raises(
        HistoryStoreUnavailable,
        match="SQLITE_READ_OPERATION_FAILED_USE_MANAGED_D1_ADAPTER",
    ):
        store.read_history("QUOTE")
