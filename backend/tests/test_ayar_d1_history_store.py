from __future__ import annotations
import asyncio
from types import SimpleNamespace
import pytest
from app.ayar_d1_history_store import AyarD1SnapshotStore, get_ayar_history_store, _d1_rows, _d1_changes
from app.ayar_history_store import HistoryStoreUnavailable

class FakeStatement:
    def __init__(self, db, sql): self.db, self.sql = db, sql
    def bind(self, *values): self.values = values; return self
    async def run(self):
        self.db.calls.append((self.sql, self.values))
        return {"success": True, "meta": {"changes": 1}, "results": []}

class FakeDatabase:
    def __init__(self): self.calls = []
    def prepare(self, sql): return FakeStatement(self, sql)
    async def batch(self, statements): return [await s.run() for s in statements]

def test_d1_result_helpers_read_dict_shape():
    result = {"meta":{"changes":2},"results":[{"id":1}]}
    assert _d1_changes(result) == 2
    assert _d1_rows(result) == [{"id":1}]

def test_d1_adapter_rejects_empty_payloads_without_writes():
    db = FakeDatabase()
    result = asyncio.run(AyarD1SnapshotStore(db).append_snapshot({}, {}))
    assert result["status"] == "NO_VALID_OBSERVATIONS"
    assert db.calls == []

def test_d1_read_rejects_invalid_type_before_query():
    db = FakeDatabase()
    try: asyncio.run(AyarD1SnapshotStore(db).read_history("OTHER", 10))
    except ValueError as error: assert "observation_type" in str(error)
    else: raise AssertionError("invalid observation type was accepted")
    assert db.calls == []

def test_store_uses_request_scoped_d1_binding():
    db = FakeDatabase()
    store = get_ayar_history_store(SimpleNamespace(AYAR_HISTORY_DB=db))
    assert isinstance(store, AyarD1SnapshotStore)
    assert store.database is db


def test_store_fails_closed_when_request_binding_missing():
    with pytest.raises(HistoryStoreUnavailable, match="D1_BINDING_NOT_CONFIGURED"):
        get_ayar_history_store(SimpleNamespace())


def test_d1_append_uses_bound_parameters_and_keeps_execution_disabled():
    db = FakeDatabase()
    store = AyarD1SnapshotStore(db)
    quote = {
        "status": "LIVE", "symbol": "AYAR",
        "instrument_code": "34144395039913458",
        "timestamp": "2026-12-27T10:00:00+03:30",
        "retrieved_at": "2026-12-27T10:00:10+03:30",
        "price": 100000, "source": "TSETMC",
    }
    nav = {
        "status": "FRESH_UNITS_UNVERIFIED", "symbol": "AYAR",
        "instrument_code": "34144395039913458",
        "exchange_timestamp": "2026-12-27T10:00:00+03:30",
        "retrieved_at": "2026-12-27T10:00:10+03:30",
        "redemption_value_raw": 100000, "subscription_value_raw": 99000,
        "source": "TSETMC",
    }
    result = asyncio.run(store.append_snapshot(quote, nav))
    assert result["inserted"] == 2
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False
    assert len(db.calls) == 2
    assert all("?" in sql for sql, _ in db.calls)
    assert all("100000" not in sql for sql, _ in db.calls)
