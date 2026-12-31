"""Native Cloudflare D1 adapter for AYAR research snapshots."""
from __future__ import annotations
import json
from typing import Any
from .ayar_history_store import HistoryStoreUnavailable, _observation, AyarSnapshotStore

TABLE = "ayar_observations"
BINDING_NAME = "AYAR_HISTORY_DB"

def _d1_rows(result: Any) -> list[dict]:
    rows = getattr(result, "results", None)
    if rows is None and isinstance(result, dict): rows = result.get("results")
    if rows is None: return []
    converter = getattr(rows, "to_py", None)
    if callable(converter): rows = converter()
    return [dict(row) for row in rows]

def _d1_changes(result: Any) -> int:
    meta = getattr(result, "meta", None)
    if meta is None and isinstance(result, dict): meta = result.get("meta")
    changes = getattr(meta, "changes", None)
    if changes is None and isinstance(meta, dict): changes = meta.get("changes")
    return int(changes or 0)

class AyarD1SnapshotStore:
    """Async D1 store; schema is migration-owned and never auto-created."""
    def __init__(self, database: Any):
        if database is None or not callable(getattr(database, "prepare", None)):
            raise HistoryStoreUnavailable("D1_BINDING_INVALID")
        self.database = database

    async def append_snapshot(self, quote: dict, nav: dict) -> dict:
        records = [r for r in (_observation("QUOTE", quote), _observation("NAV", nav)) if r is not None]
        if not records:
            return {"status":"NO_VALID_OBSERVATIONS","inserted":0,"signal_eligible":False,"execution_enabled":False}
        sql = ("INSERT OR IGNORE INTO ayar_observations (observation_type, instrument_code, exchange_timestamp, retrieved_at, source, status, payload_json, content_hash) VALUES (?, ?, ?, ?, ?, ?, ?, ?)")
        statements = [self.database.prepare(sql).bind(r["observation_type"],r["instrument_code"],r["exchange_timestamp"],r["retrieved_at"],r["source"],r["status"],r["payload_json"],r["content_hash"]) for r in records]
        try:
            results = await self.database.batch(statements)
            inserted = sum(_d1_changes(r) for r in results)
        except Exception as error:
            raise HistoryStoreUnavailable("D1_WRITE_FAILED_CHECK_BINDING_AND_APPLIED_MIGRATION") from error
        return {"status":"APPENDED" if inserted else "DUPLICATE_IGNORED","inserted":inserted,"eligible_observation_types":[r["observation_type"] for r in records],"persistence_backend":"CLOUDFLARE_D1","signal_eligible":False,"execution_enabled":False}

    async def read_history(self, observation_type: str, limit: int = 100) -> dict:
        if observation_type not in {"QUOTE","NAV"}: raise ValueError("observation_type must be QUOTE or NAV")
        if type(limit) is not int or not 1 <= limit <= 1000: raise ValueError("limit must be between 1 and 1000")
        try:
            result = await self.database.prepare("SELECT observation_type, instrument_code, exchange_timestamp, retrieved_at, source, status, payload_json FROM ayar_observations WHERE observation_type = ? ORDER BY exchange_timestamp DESC, id DESC LIMIT ?").bind(observation_type,limit).run()
            rows = _d1_rows(result)
        except Exception as error:
            raise HistoryStoreUnavailable("D1_READ_FAILED_CHECK_BINDING_AND_APPLIED_MIGRATION") from error
        observations = []
        for row in rows:
            try: row["payload"] = json.loads(row.pop("payload_json"))
            except (TypeError,ValueError) as error: raise HistoryStoreUnavailable("D1_STORED_PAYLOAD_INVALID") from error
            observations.append(row)
        return {"status":"OK","observation_type":observation_type,"count":len(observations),"observations":observations,"signal_eligible":False,"execution_enabled":False}

def get_ayar_history_store(worker_env: Any = None):
    """Use the request-scoped ASGI env binding in Workers.

    Outside Workers, fall back to the explicitly configured local SQLite
    research adapter. A Workers request with no D1 binding fails closed.
    """
    if worker_env is not None:
        database = getattr(worker_env, BINDING_NAME, None)
        if database is None:
            raise HistoryStoreUnavailable("D1_BINDING_NOT_CONFIGURED")
        return AyarD1SnapshotStore(database)

    try:
        from workers import env
    except (ImportError, ModuleNotFoundError):
        return AyarSnapshotStore()
    except Exception as error:
        raise HistoryStoreUnavailable("WORKERS_ENV_UNAVAILABLE") from error

    try:
        database = getattr(env, BINDING_NAME, None)
    except Exception as error:
        raise HistoryStoreUnavailable("D1_BINDING_LOOKUP_FAILED") from error
    if database is None:
        raise HistoryStoreUnavailable("D1_BINDING_NOT_CONFIGURED")
    return AyarD1SnapshotStore(database)
