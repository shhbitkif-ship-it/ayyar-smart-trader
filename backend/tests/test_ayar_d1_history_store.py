from __future__ import annotations
import asyncio
from app.ayar_d1_history_store import AyarD1SnapshotStore, _d1_rows, _d1_changes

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
