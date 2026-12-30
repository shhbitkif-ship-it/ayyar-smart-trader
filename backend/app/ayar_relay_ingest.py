"""Validation and durable ingestion for signed, read-only AYAR relay envelopes.

Server-to-server HMAC and enrolled-device Ed25519 signatures are supported.
Both paths persist accepted observations with a durable atomic replay ledger;
all accepted data remains research-only.
"""
from __future__ import annotations

from datetime import datetime, timezone
import base64
import binascii
import hashlib
import hmac
import json
import re
from typing import Any, Callable

AYAR_INSTRUMENT_CODE = "34144395039913458"
ALLOWED_HOST = "cdn.tsetmc.com"
MAX_ENVELOPE_BYTES = 1_500_000
MAX_SOURCE_BODY_BYTES = 512_000
MAX_PAYLOAD_BYTES = 512_000
MAX_FUTURE_SKEW_SECONDS = 30
MAX_MESSAGE_AGE_SECONDS = 180

# Observation types are tied to one fixed read-only source route each.
ROUTE_PATTERNS = {
    "QUOTE": re.compile(r"^/api/ClosingPrice/GetClosingPriceInfo/" + AYAR_INSTRUMENT_CODE + r"$"),
    "NAV": re.compile(r"^/api/Fund/GetETFByInsCode/" + AYAR_INSTRUMENT_CODE + r"$"),
    "ORDER_BOOK": re.compile(r"^/api/BestLimits/" + AYAR_INSTRUMENT_CODE + r"$"),
    "TRADE_BATCH": re.compile(r"^/api/Trade/GetTradeHistory/" + AYAR_INSTRUMENT_CODE + r"/[0-9]{8}/false$"),
    "DAILY_RECONCILIATION": re.compile(r"^/api/ClosingPrice/GetClosingPriceDailyList/" + AYAR_INSTRUMENT_CODE + r"/[1-9][0-9]{0,3}$"),
}
REQUIRED_FIELDS = {
    "schema_version", "provider", "instrument_code", "observation_type",
    "source_host", "source_path", "http_status", "content_type",
    "retrieved_at", "exchange_timestamp", "response_bytes",
    "source_body_sha256", "source_body_base64", "observation_id", "payload", "signature",
}


def canonical_envelope_bytes(envelope: dict[str, Any]) -> bytes:
    """Canonical UTF-8 JSON for all fields except the detached signature."""
    unsigned = {key: value for key, value in envelope.items() if key != "signature"}
    return json.dumps(
        unsigned, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")


def expected_observation_id(envelope: dict[str, Any]) -> str:
    """Stable ID bound to source identity, observation type, timestamp and body."""
    stamp = envelope.get("exchange_timestamp") or envelope.get("retrieved_at")
    material = "|".join((
        str(envelope.get("provider", "")),
        str(envelope.get("instrument_code", "")),
        str(envelope.get("observation_type", "")),
        str(envelope.get("source_path", "")),
        str(stamp),
        str(envelope.get("source_body_sha256", "")),
    ))
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


def sign_envelope(envelope: dict[str, Any], secret: bytes) -> str:
    if not isinstance(secret, bytes) or len(secret) < 32:
        raise ValueError("HMAC secret must contain at least 32 bytes")
    return hmac.new(secret, canonical_envelope_bytes(envelope), hashlib.sha256).hexdigest()


def _parse_utc(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return None
    return parsed.astimezone(timezone.utc)


def validate_envelope(
    envelope: Any,
    *,
    secret: bytes | None,
    now: datetime,
    seen_observation_ids: set[str] | None = None,
    signature_verifier: Callable[[dict[str, Any]], bool] | None = None,
) -> dict[str, Any]:
    """Validate an envelope offline; does not persist or claim replay safety."""
    blocked = {"accepted": False, "signal_eligible": False, "execution_enabled": False}
    if not isinstance(envelope, dict):
        return {**blocked, "reason": "ENVELOPE_MUST_BE_OBJECT"}
    expected_fields = REQUIRED_FIELDS if signature_verifier is None else REQUIRED_FIELDS | {"device_id"}
    if set(envelope) != expected_fields:
        return {**blocked, "reason": "ENVELOPE_FIELDS_MISSING_OR_UNKNOWN"}
    if signature_verifier is None and (not isinstance(secret, bytes) or len(secret) < 32):
        return {**blocked, "reason": "INGEST_SECRET_INVALID"}
    if signature_verifier is not None:
        device_id = envelope.get("device_id")
        if not isinstance(device_id, str) or not device_id or len(device_id) > 64:
            return {**blocked, "reason": "DEVICE_ID_INVALID"}
    if now.tzinfo is None or now.utcoffset() is None:
        return {**blocked, "reason": "VALIDATION_TIME_MUST_BE_TIMEZONE_AWARE"}
    try:
        encoded = canonical_envelope_bytes(envelope)
    except (TypeError, ValueError, UnicodeError):
        return {**blocked, "reason": "ENVELOPE_NOT_CANONICAL_JSON"}
    if len(encoded) > MAX_ENVELOPE_BYTES:
        return {**blocked, "reason": "ENVELOPE_TOO_LARGE"}

    if signature_verifier is not None:
        try:
            verified = signature_verifier(envelope)
        except Exception:
            verified = False
        if verified is not True:
            return {**blocked, "reason": "DEVICE_SIGNATURE_INVALID"}
    else:
        signature = envelope.get("signature")
        if not isinstance(signature, str) or not re.fullmatch(r"[0-9a-f]{64}", signature):
            return {**blocked, "reason": "SIGNATURE_MISSING_OR_MALFORMED"}
        expected_signature = hmac.new(secret, encoded, hashlib.sha256).hexdigest()
        if not hmac.compare_digest(signature, expected_signature):
            return {**blocked, "reason": "SIGNATURE_INVALID"}

    if envelope["schema_version"] != "1" or envelope["provider"] != "TSETMC":
        return {**blocked, "reason": "SCHEMA_VERSION_OR_PROVIDER_UNSUPPORTED"}
    if envelope["instrument_code"] != AYAR_INSTRUMENT_CODE:
        return {**blocked, "reason": "INSTRUMENT_NOT_ALLOWLISTED"}
    observation_type = envelope["observation_type"]
    route = ROUTE_PATTERNS.get(observation_type)
    if route is None or not isinstance(envelope["source_path"], str) or not route.fullmatch(envelope["source_path"]):
        return {**blocked, "reason": "OBSERVATION_ROUTE_NOT_ALLOWLISTED"}
    if envelope["source_host"] != ALLOWED_HOST:
        return {**blocked, "reason": "SOURCE_HOST_NOT_ALLOWLISTED"}
    if envelope["http_status"] != 200:
        return {**blocked, "reason": "UPSTREAM_HTTP_STATUS_NOT_ACCEPTED"}
    content_type = envelope["content_type"]
    if not isinstance(content_type, str) or not content_type.lower().startswith("application/json"):
        return {**blocked, "reason": "CONTENT_TYPE_NOT_JSON"}
    response_bytes = envelope["response_bytes"]
    if isinstance(response_bytes, bool) or not isinstance(response_bytes, int) or not 1 <= response_bytes <= MAX_ENVELOPE_BYTES:
        return {**blocked, "reason": "SOURCE_RESPONSE_SIZE_INVALID"}
    body_hash = envelope["source_body_sha256"]
    if not isinstance(body_hash, str) or not re.fullmatch(r"[0-9a-f]{64}", body_hash):
        return {**blocked, "reason": "SOURCE_BODY_HASH_INVALID"}
    body_encoded = envelope["source_body_base64"]
    if not isinstance(body_encoded, str):
        return {**blocked, "reason": "SOURCE_BODY_MISSING"}
    try:
        source_body = base64.b64decode(body_encoded, validate=True)
    except (binascii.Error, ValueError):
        return {**blocked, "reason": "SOURCE_BODY_BASE64_INVALID"}
    if not source_body or len(source_body) > MAX_SOURCE_BODY_BYTES:
        return {**blocked, "reason": "SOURCE_BODY_SIZE_INVALID"}
    if len(source_body) != response_bytes:
        return {**blocked, "reason": "SOURCE_BODY_BYTE_COUNT_MISMATCH"}
    if hashlib.sha256(source_body).hexdigest() != body_hash:
        return {**blocked, "reason": "SOURCE_BODY_HASH_MISMATCH"}
    try:
        decoded_source = json.loads(source_body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return {**blocked, "reason": "SOURCE_BODY_NOT_VALID_JSON"}
    if not isinstance(decoded_source, (dict, list)):
        return {**blocked, "reason": "SOURCE_BODY_JSON_SHAPE_INVALID"}
    payload = envelope["payload"]
    if not isinstance(payload, (dict, list)):
        return {**blocked, "reason": "PAYLOAD_SCHEMA_INVALID"}
    try:
        payload_bytes = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")
    except (TypeError, ValueError, UnicodeError):
        return {**blocked, "reason": "PAYLOAD_NOT_VALID_JSON"}
    if len(payload_bytes) > MAX_PAYLOAD_BYTES:
        return {**blocked, "reason": "PAYLOAD_TOO_LARGE"}
    # Keep ingestion lossless: until a separately versioned parser is
    # introduced, payload must be the exact JSON value in the raw source body.
    if payload != decoded_source:
        return {**blocked, "reason": "PAYLOAD_SOURCE_BODY_MISMATCH"}

    retrieved_at = _parse_utc(envelope["retrieved_at"])
    if retrieved_at is None:
        return {**blocked, "reason": "RETRIEVAL_TIMESTAMP_INVALID"}
    age = (now.astimezone(timezone.utc) - retrieved_at).total_seconds()
    if age < -MAX_FUTURE_SKEW_SECONDS:
        return {**blocked, "reason": "RETRIEVAL_TIMESTAMP_IN_FUTURE"}
    if age > MAX_MESSAGE_AGE_SECONDS:
        return {**blocked, "reason": "ENVELOPE_STALE"}
    exchange_timestamp = envelope["exchange_timestamp"]
    if exchange_timestamp is not None and _parse_utc(exchange_timestamp) is None:
        return {**blocked, "reason": "EXCHANGE_TIMESTAMP_INVALID"}

    observation_id = envelope["observation_id"]
    if not isinstance(observation_id, str) or not re.fullmatch(r"[0-9a-f]{64}", observation_id):
        return {**blocked, "reason": "OBSERVATION_ID_INVALID"}
    if observation_id != expected_observation_id(envelope):
        return {**blocked, "reason": "OBSERVATION_ID_MISMATCH"}
    if seen_observation_ids is not None and observation_id in seen_observation_ids:
        return {**blocked, "reason": "DUPLICATE_OBSERVATION"}

    return {
        "accepted": True,
        "reason": "VALIDATED_RESEARCH_ONLY",
        "observation_id": observation_id,
        "signal_eligible": False,
        "execution_enabled": False,
        "replay_protection": "CALLER_SUPPLIED_SEEN_SET_ONLY_NOT_DURABLE",
    }


class SQLiteReplayStore:
    """Durable atomic replay ledger; configure its path on persistent storage.

    Accepted IDs are retained (not automatically purged), so process restarts
    and concurrent requests cannot re-accept an already committed envelope.
    """

    def __init__(self, path: str):
        from pathlib import Path
        if not isinstance(path, str) or not path.strip() or path == ":memory:":
            raise ValueError("A persistent SQLite file path is required")
        self.path = Path(path)

    def _connect(self):
        import sqlite3
        self.path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(str(self.path), timeout=10, isolation_level="IMMEDIATE")
        connection.execute("""
            CREATE TABLE IF NOT EXISTS ayar_relay_replay (
                observation_id TEXT PRIMARY KEY,
                accepted_at TEXT NOT NULL,
                envelope_sha256 TEXT NOT NULL
            )
        """)
        return connection

    def accept_once(self, observation_id: str, envelope_sha256: str, accepted_at: datetime) -> bool:
        """Atomically record an ID. False means it was already accepted."""
        if not re.fullmatch(r"[0-9a-f]{64}", observation_id or ""):
            raise ValueError("Invalid observation ID")
        if not re.fullmatch(r"[0-9a-f]{64}", envelope_sha256 or ""):
            raise ValueError("Invalid envelope hash")
        if accepted_at.tzinfo is None or accepted_at.utcoffset() is None:
            raise ValueError("Acceptance timestamp must be timezone-aware")
        import sqlite3
        try:
            with self._connect() as connection:
                connection.execute(
                    "INSERT INTO ayar_relay_replay(observation_id, accepted_at, envelope_sha256) VALUES (?, ?, ?)",
                    (observation_id, accepted_at.astimezone(timezone.utc).isoformat(), envelope_sha256),
                )
            return True
        except sqlite3.IntegrityError:
            return False


    def accept_envelope_once(
        self, observation_id: str, envelope_sha256: str,
        accepted_at: datetime, envelope: dict[str, Any],
    ) -> bool:
        """Atomically persist replay key and signed research envelope in one DB."""
        if not re.fullmatch(r"[0-9a-f]{64}", observation_id or ""):
            raise ValueError("Invalid observation ID")
        if not re.fullmatch(r"[0-9a-f]{64}", envelope_sha256 or ""):
            raise ValueError("Invalid envelope hash")
        if accepted_at.tzinfo is None or accepted_at.utcoffset() is None:
            raise ValueError("Acceptance timestamp must be timezone-aware")
        try:
            serialized = json.dumps(
                envelope, sort_keys=True, separators=(",", ":"),
                ensure_ascii=False, allow_nan=False,
            )
        except (TypeError, ValueError, UnicodeError) as error:
            raise ValueError("Envelope cannot be serialized") from error
        import sqlite3
        try:
            with self._connect() as connection:
                connection.execute("""
                    CREATE TABLE IF NOT EXISTS ayar_relay_observations (
                        observation_id TEXT PRIMARY KEY,
                        accepted_at TEXT NOT NULL,
                        envelope_sha256 TEXT NOT NULL,
                        envelope_json TEXT NOT NULL
                    )
                """)
                connection.execute(
                    "INSERT INTO ayar_relay_replay(observation_id, accepted_at, envelope_sha256) VALUES (?, ?, ?)",
                    (observation_id, accepted_at.astimezone(timezone.utc).isoformat(), envelope_sha256),
                )
                connection.execute(
                    "INSERT INTO ayar_relay_observations(observation_id, accepted_at, envelope_sha256, envelope_json) VALUES (?, ?, ?, ?)",
                    (observation_id, accepted_at.astimezone(timezone.utc).isoformat(), envelope_sha256, serialized),
                )
            return True
        except sqlite3.IntegrityError:
            # Treat only the replay-key uniqueness conflict as a duplicate.
            # Other integrity failures (e.g. schema/constraint failures) must
            # fail closed as storage errors, not masquerade as harmless replays.
            try:
                with self._connect() as connection:
                    exists = connection.execute(
                        "SELECT 1 FROM ayar_relay_replay WHERE observation_id = ?",
                        (observation_id,),
                    ).fetchone()
            except sqlite3.Error:
                raise
            if exists:
                return False
            raise

    def read_observation(self, observation_id: str) -> dict[str, Any] | None:
        """Read a previously accepted research envelope by its stable ID."""
        import sqlite3
        try:
            with self._connect() as connection:
                connection.row_factory = sqlite3.Row
                connection.execute("""
                    CREATE TABLE IF NOT EXISTS ayar_relay_observations (
                        observation_id TEXT PRIMARY KEY,
                        accepted_at TEXT NOT NULL,
                        envelope_sha256 TEXT NOT NULL,
                        envelope_json TEXT NOT NULL
                    )
                """)
                row = connection.execute(
                    "SELECT envelope_json FROM ayar_relay_observations WHERE observation_id = ?",
                    (observation_id,),
                ).fetchone()
        except sqlite3.Error:
            # A storage/read failure is not equivalent to an absent observation.
            # Propagate it so callers can report an unavailable audit store.
            raise
        return json.loads(row["envelope_json"]) if row else None


def accept_signed_envelope(
    envelope: Any,
    *,
    secret: bytes,
    now: datetime,
    replay_store: SQLiteReplayStore,
) -> dict[str, Any]:
    """Validate then atomically persist replay ID; research-only acceptance."""
    result = validate_envelope(envelope, secret=secret, now=now)
    if not result.get("accepted"):
        return result
    import sqlite3
    try:
        digest = hashlib.sha256(canonical_envelope_bytes(envelope)).hexdigest()
        persist = getattr(replay_store, "accept_envelope_once", None)
        if callable(persist):
            inserted = persist(result["observation_id"], digest, now, envelope)
        else:
            inserted = replay_store.accept_once(result["observation_id"], digest, now)
    except (OSError, ValueError, sqlite3.Error):
        return {
            "accepted": False,
            "reason": "REPLAY_STORE_UNAVAILABLE",
            "signal_eligible": False,
            "execution_enabled": False,
        }
    if not inserted:
        return {
            "accepted": False,
            "reason": "DUPLICATE_OBSERVATION",
            "signal_eligible": False,
            "execution_enabled": False,
        }
    return {
        "accepted": True,
        "reason": "ACCEPTED_RESEARCH_ONLY",
        "observation_id": result["observation_id"],
        "signal_eligible": False,
        "execution_enabled": False,
        "replay_protection": "DURABLE_SQLITE_UNIQUE_CONSTRAINT",
    }


def accept_device_signed_envelope(
    envelope: Any,
    *,
    registry: Any,
    replay_store: SQLiteReplayStore,
    now: datetime,
) -> dict[str, Any]:
    """Verify an enrolled Ed25519 device, validate source data, and persist once."""
    blocked = {"accepted": False, "signal_eligible": False, "execution_enabled": False}
    if not isinstance(envelope, dict):
        return {**blocked, "reason": "ENVELOPE_MUST_BE_OBJECT"}
    device_id = envelope.get("device_id")
    if not isinstance(device_id, str) or not device_id or len(device_id) > 64:
        return {**blocked, "reason": "DEVICE_ID_INVALID"}
    try:
        public_key = registry.get_active_public_key(device_id)
    except Exception:
        return {**blocked, "reason": "DEVICE_REGISTRY_UNAVAILABLE"}
    if public_key is None:
        return {**blocked, "reason": "DEVICE_UNKNOWN_OR_REVOKED"}
    from .ayar_device_registry import verify_device_signature
    result = validate_envelope(
        envelope, secret=None, now=now,
        signature_verifier=lambda candidate: verify_device_signature(candidate, public_key),
    )
    if not result.get("accepted"):
        return result
    import sqlite3
    try:
        digest = hashlib.sha256(canonical_envelope_bytes(envelope)).hexdigest()
        inserted = replay_store.accept_envelope_once(
            result["observation_id"], digest, now, envelope,
        )
    except (OSError, ValueError, sqlite3.Error):
        return {**blocked, "reason": "REPLAY_STORE_UNAVAILABLE"}
    if not inserted:
        return {**blocked, "reason": "DUPLICATE_OBSERVATION"}
    return {
        "accepted": True,
        "reason": "ACCEPTED_DEVICE_RESEARCH_ONLY",
        "device_id": device_id,
        "observation_id": result["observation_id"],
        "signal_eligible": False,
        "execution_enabled": False,
        "replay_protection": "DURABLE_SQLITE_UNIQUE_CONSTRAINT",
    }
