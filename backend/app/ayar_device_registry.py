"""Persistent, single-use pairing registry for AYAR mobile relay devices.

This module stores Ed25519 public keys only. It never accepts or stores private
keys and does not by itself authorize market observations or trading signals.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey


class DeviceRegistryUnavailable(RuntimeError):
    pass


class DevicePairingRejected(ValueError):
    pass


class SQLiteDeviceRegistry:
    def __init__(self, path: str):
        if not isinstance(path, str) or not path.strip() or path == ":memory:":
            raise ValueError("A persistent SQLite file path is required")
        self.path = Path(path)

    def _connect(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(str(self.path), timeout=10, isolation_level="IMMEDIATE")
        connection.execute("PRAGMA busy_timeout=10000")
        connection.execute("""
            CREATE TABLE IF NOT EXISTS ayar_relay_devices (
                device_id TEXT PRIMARY KEY,
                public_key BLOB NOT NULL,
                created_at TEXT NOT NULL,
                revoked_at TEXT
            )
        """)
        connection.execute("""
            CREATE TABLE IF NOT EXISTS ayar_relay_pairing_uses (
                token_sha256 TEXT PRIMARY KEY,
                device_id TEXT NOT NULL UNIQUE,
                used_at TEXT NOT NULL
            )
        """)
        return connection

    @staticmethod
    def _decode_public_key(value: Any) -> bytes:
        if not isinstance(value, str) or len(value) > 128:
            raise DevicePairingRejected("PUBLIC_KEY_INVALID")
        try:
            key = base64.b64decode(value, validate=True)
        except (ValueError, base64.binascii.Error):
            raise DevicePairingRejected("PUBLIC_KEY_INVALID") from None
        if len(key) != 32:
            raise DevicePairingRejected("PUBLIC_KEY_INVALID")
        return key

    def register_once(self, *, pairing_token: str, expected_token: str,
                      public_key_b64: str, now: datetime | None = None) -> dict[str, str]:
        if not isinstance(expected_token, str) or len(expected_token.encode("utf-8")) < 32:
            raise DeviceRegistryUnavailable("PAIRING_NOT_CONFIGURED")
        if not isinstance(pairing_token, str) or not hmac.compare_digest(pairing_token, expected_token):
            raise DevicePairingRejected("PAIRING_TOKEN_INVALID")
        public_key = self._decode_public_key(public_key_b64)
        timestamp = now or datetime.now(timezone.utc)
        if timestamp.tzinfo is None or timestamp.utcoffset() is None:
            raise ValueError("Registration timestamp must be timezone-aware")
        token_digest = hashlib.sha256(expected_token.encode("utf-8")).hexdigest()
        device_id = str(uuid.uuid4())
        try:
            with self._connect() as connection:
                used = connection.execute(
                    "SELECT 1 FROM ayar_relay_pairing_uses WHERE token_sha256 = ?",
                    (token_digest,),
                ).fetchone()
                if used:
                    raise DevicePairingRejected("PAIRING_TOKEN_ALREADY_USED")
                connection.execute(
                    "INSERT INTO ayar_relay_devices(device_id, public_key, created_at, revoked_at) VALUES (?, ?, ?, NULL)",
                    (device_id, public_key, timestamp.astimezone(timezone.utc).isoformat()),
                )
                connection.execute(
                    "INSERT INTO ayar_relay_pairing_uses(token_sha256, device_id, used_at) VALUES (?, ?, ?)",
                    (token_digest, device_id, timestamp.astimezone(timezone.utc).isoformat()),
                )
        except DevicePairingRejected:
            raise
        except sqlite3.IntegrityError as error:
            # A concurrent request may win the one-time token race after both
            # callers performed the initial read. Re-check after rollback.
            try:
                with self._connect() as connection:
                    used = connection.execute(
                        "SELECT 1 FROM ayar_relay_pairing_uses WHERE token_sha256 = ?",
                        (token_digest,),
                    ).fetchone()
            except sqlite3.Error as storage_error:
                raise DeviceRegistryUnavailable("DEVICE_REGISTRY_STORAGE_UNAVAILABLE") from storage_error
            if used:
                raise DevicePairingRejected("PAIRING_TOKEN_ALREADY_USED") from error
            raise DeviceRegistryUnavailable("DEVICE_REGISTRY_STORAGE_UNAVAILABLE") from error
        except sqlite3.Error as error:
            raise DeviceRegistryUnavailable("DEVICE_REGISTRY_STORAGE_UNAVAILABLE") from error
        return {"device_id": device_id, "status": "REGISTERED"}

    def get_active_public_key(self, device_id: str) -> bytes | None:
        try:
            with self._connect() as connection:
                row = connection.execute(
                    "SELECT public_key FROM ayar_relay_devices WHERE device_id = ? AND revoked_at IS NULL",
                    (device_id,),
                ).fetchone()
            return bytes(row[0]) if row else None
        except sqlite3.Error as error:
            raise DeviceRegistryUnavailable("DEVICE_REGISTRY_STORAGE_UNAVAILABLE") from error



    def revoke(self, device_id: str, *, now: datetime | None = None) -> bool:
        """Revoke an enrolled device; subsequent key lookups return no key."""
        if not isinstance(device_id, str) or not device_id or len(device_id) > 64:
            return False
        timestamp = now or datetime.now(timezone.utc)
        if timestamp.tzinfo is None or timestamp.utcoffset() is None:
            raise ValueError("Revocation timestamp must be timezone-aware")
        try:
            with self._connect() as connection:
                cursor = connection.execute(
                    "UPDATE ayar_relay_devices SET revoked_at = ? WHERE device_id = ? AND revoked_at IS NULL",
                    (timestamp.astimezone(timezone.utc).isoformat(), device_id),
                )
                return cursor.rowcount == 1
        except sqlite3.Error as error:
            raise DeviceRegistryUnavailable("DEVICE_REGISTRY_STORAGE_UNAVAILABLE") from error


def canonical_device_message(envelope: dict[str, Any]) -> bytes:
    """Canonical JSON bytes authenticated by a registered device key."""
    if not isinstance(envelope, dict):
        raise DevicePairingRejected("DEVICE_ENVELOPE_INVALID")
    # Signing callers canonicalize the unsigned envelope before adding the
    # detached signature; verification uses the same bytes after removing it.
    unsigned = {key: value for key, value in envelope.items() if key != "signature"}
    try:
        return json.dumps(
            unsigned, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
            allow_nan=False,
        ).encode("utf-8")
    except (TypeError, ValueError, UnicodeError) as error:
        raise DevicePairingRejected("DEVICE_ENVELOPE_NOT_CANONICAL_JSON") from error


def verify_device_signature(envelope: dict[str, Any], public_key: bytes) -> bool:
    """Verify a detached Ed25519 signature against a 32-byte registered key."""
    if not isinstance(public_key, bytes) or len(public_key) != 32:
        return False
    signature_value = envelope.get("signature") if isinstance(envelope, dict) else None
    if not isinstance(signature_value, str) or len(signature_value) > 128:
        return False
    try:
        signature = base64.b64decode(signature_value, validate=True)
        if len(signature) != 64:
            return False
        message = canonical_device_message(envelope)
        Ed25519PublicKey.from_public_bytes(public_key).verify(signature, message)
        return True
    except (ValueError, base64.binascii.Error, InvalidSignature, DevicePairingRejected):
        return False
