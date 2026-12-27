"""Append-only local research snapshot store for AYAR quote/NAV observations.

This SQLite adapter is opt-in. Configure AYAR_HISTORY_DB_PATH to a persistent
volume path before enabling it. It is not a substitute for a managed durable
database on ephemeral/serverless filesystems.
"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS ayar_observations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    observation_type TEXT NOT NULL CHECK(observation_type IN ('QUOTE','NAV')),
    instrument_code TEXT NOT NULL,
    exchange_timestamp TEXT NOT NULL,
    retrieved_at TEXT NOT NULL,
    source TEXT NOT NULL,
    status TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    content_hash TEXT NOT NULL UNIQUE
);
CREATE INDEX IF NOT EXISTS idx_ayar_observations_type_time
ON ayar_observations(observation_type, exchange_timestamp);
CREATE TRIGGER IF NOT EXISTS ayar_observations_no_update
BEFORE UPDATE ON ayar_observations BEGIN
    SELECT RAISE(ABORT, 'AYAR observations are append-only');
END;
CREATE TRIGGER IF NOT EXISTS ayar_observations_no_delete
BEFORE DELETE ON ayar_observations BEGIN
    SELECT RAISE(ABORT, 'AYAR observations are append-only');
END;
"""


class HistoryStoreUnavailable(RuntimeError):
    pass


def _is_sqlite_error(error: Exception) -> bool:
    try:
        import sqlite3
    except (ImportError, ModuleNotFoundError):
        return False
    return isinstance(error, sqlite3.Error)


def _aware_iso(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return None
    return parsed.astimezone(timezone.utc).isoformat()


def _observation(kind: str, payload: dict) -> dict | None:
    expected_status = "LIVE" if kind == "QUOTE" else "FRESH_UNITS_UNVERIFIED"
    max_age_seconds = 180 if kind == "QUOTE" else 900
    if kind not in {"QUOTE", "NAV"} or not isinstance(payload, dict):
        return None
    if payload.get("status") != expected_status or payload.get("symbol") != "AYAR":
        return None
    instrument_code = payload.get("instrument_code")
    # TSETMC's resolved AYAR fund code; reject any other instrument before persistence.
    if instrument_code != "34144395039913458":
        return None
    exchange_time = _aware_iso(payload.get("timestamp") if kind == "QUOTE" else payload.get("exchange_timestamp"))
    retrieved_at = _aware_iso(payload.get("retrieved_at"))
    if exchange_time is None or retrieved_at is None:
        return None
    exchange_dt = datetime.fromisoformat(exchange_time)
    retrieved_dt = datetime.fromisoformat(retrieved_at)
    age_seconds = (retrieved_dt - exchange_dt).total_seconds()
    if age_seconds < -30 or age_seconds > max_age_seconds:
        return None
    if kind == "QUOTE":
        price = payload.get("price")
        if isinstance(price, bool) or not isinstance(price, (int, float)) or not math.isfinite(price) or price <= 0:
            return None
    else:
        for field in ("redemption_value_raw", "subscription_value_raw"):
            value = payload.get(field)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
                return None
    # Keep only normalized, provenance-bearing fields; never infer missing values.
    safe_payload = {
        key: payload.get(key) for key in (
            "symbol", "name", "instrument_code", "status", "price", "close_price",
            "unit", "source", "source_endpoint", "timestamp", "timestamp_semantics",
            "redemption_value_raw", "subscription_value_raw", "source_unit",
            "exchange_timestamp", "retrieved_at", "age_seconds", "market_state",
        ) if key in payload
    }
    canonical = json.dumps(safe_payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    digest = hashlib.sha256((kind + ":" + canonical).encode("utf-8")).hexdigest()
    return {
        "observation_type": kind,
        "instrument_code": instrument_code,
        "exchange_timestamp": exchange_time,
        "retrieved_at": retrieved_at,
        "source": str(payload.get("source") or "UNKNOWN"),
        "status": expected_status,
        "payload_json": canonical,
        "content_hash": digest,
    }


class AyarSnapshotStore:
    """SQLite append-only store; path must point to a persistent mounted volume."""

    def __init__(self, path: str | None = None):
        configured = path or os.getenv("AYAR_HISTORY_DB_PATH")
        if not configured:
            raise HistoryStoreUnavailable("AYAR_HISTORY_DB_PATH_NOT_CONFIGURED")
        self.path = Path(configured)
        if str(self.path) == ":memory:":
            raise HistoryStoreUnavailable(
                "SQLITE_IN_MEMORY_NOT_SUPPORTED_WITH_PER_OPERATION_CONNECTIONS"
            )
        self._dsn = str(self.path)

    def _connect(self):
        # Import lazily so unsupported SQLite C extensions cannot prevent the
        # Cloudflare Workers Python application from importing at startup.
        try:
            import sqlite3
        except (ImportError, ModuleNotFoundError) as error:
            raise HistoryStoreUnavailable(
                "SQLITE_RUNTIME_UNSUPPORTED_USE_MANAGED_D1_ADAPTER"
            ) from error
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            connection = sqlite3.connect(self._dsn, timeout=5)
        except (OSError, sqlite3.Error) as error:
            raise HistoryStoreUnavailable(
                "SQLITE_STORAGE_UNAVAILABLE_USE_MANAGED_D1_ADAPTER"
            ) from error
        connection.row_factory = sqlite3.Row
        return connection

    def initialize(self) -> None:
        try:
            with self._connect() as connection:
                connection.executescript(SCHEMA)
        except HistoryStoreUnavailable:
            raise
        except Exception as error:
            if _is_sqlite_error(error):
                raise HistoryStoreUnavailable(
                    "SQLITE_SCHEMA_OPERATION_FAILED_USE_MANAGED_D1_ADAPTER"
                ) from error
            raise

    def append_snapshot(self, quote: dict, nav: dict) -> dict:
        records = [row for row in (_observation("QUOTE", quote), _observation("NAV", nav)) if row]
        if not records:
            return {
                "status": "NO_VALID_OBSERVATIONS",
                "inserted": 0,
                "signal_eligible": False,
                "execution_enabled": False,
            }
        try:
            self.initialize()
            inserted = 0
            with self._connect() as connection:
                for row in records:
                    cursor = connection.execute(
                        """INSERT OR IGNORE INTO ayar_observations
                        (observation_type, instrument_code, exchange_timestamp,
                         retrieved_at, source, status, payload_json, content_hash)
                        VALUES (:observation_type, :instrument_code, :exchange_timestamp,
                                :retrieved_at, :source, :status, :payload_json, :content_hash)""",
                        row,
                    )
                    inserted += cursor.rowcount
        except HistoryStoreUnavailable:
            raise
        except Exception as error:
            if _is_sqlite_error(error):
                raise HistoryStoreUnavailable(
                    "SQLITE_WRITE_OPERATION_FAILED_USE_MANAGED_D1_ADAPTER"
                ) from error
            raise
        return {
            "status": "APPENDED" if inserted else "DUPLICATE_IGNORED",
            "inserted": inserted,
            "eligible_observation_types": [row["observation_type"] for row in records],
            "signal_eligible": False,
            "execution_enabled": False,
        }

    def read_history(self, observation_type: str, limit: int = 100) -> dict:
        if observation_type not in {"QUOTE", "NAV"}:
            raise ValueError("observation_type must be QUOTE or NAV")
        if type(limit) is not int or not 1 <= limit <= 1000:
            raise ValueError("limit must be between 1 and 1000")
        try:
            self.initialize()
            with self._connect() as connection:
                rows = connection.execute(
                    """SELECT observation_type, instrument_code, exchange_timestamp,
                              retrieved_at, source, status, payload_json
                       FROM ayar_observations WHERE observation_type = ?
                       ORDER BY exchange_timestamp DESC, id DESC LIMIT ?""",
                    (observation_type, limit),
                ).fetchall()
        except HistoryStoreUnavailable:
            raise
        except Exception as error:
            if _is_sqlite_error(error):
                raise HistoryStoreUnavailable(
                    "SQLITE_READ_OPERATION_FAILED_USE_MANAGED_D1_ADAPTER"
                ) from error
            raise
        return {
            "status": "HISTORY_AVAILABLE" if rows else "HISTORY_EMPTY",
            "observation_type": observation_type,
            "count": len(rows),
            "observations": [
                {**dict(row), "payload": json.loads(row["payload_json"])}
                for row in rows
            ],
            "history_is_synthetic": False,
            "signal_eligible": False,
            "execution_enabled": False,
        }
