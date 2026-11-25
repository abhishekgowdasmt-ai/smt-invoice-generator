"""Local-only fallback for driver password hashes and OTPs.

Used when smt_dev is missing migration 010 password_hash grants and/or
migration 019 driver_auth_otps. Never used when SMT_DEV_DATABASE_URL is unset.
File is gitignored.
"""
from __future__ import annotations

import json
import os
import threading
from datetime import datetime, timezone
from pathlib import Path

_LOCK = threading.Lock()
_STORE_PATH = Path(__file__).resolve().parent / ".local_driver_auth.json"


def _enabled():
    dsn = (os.environ.get("SMT_DEV_DATABASE_URL") or "").strip()
    if not dsn:
        return False
    if "127.0.0.1" not in dsn and "localhost" not in dsn:
        return False
    return True


def _empty():
    return {"passwords": {}, "otps": {}}


def _load():
    if not _STORE_PATH.exists():
        return _empty()
    try:
        data = json.loads(_STORE_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return _empty()
    if not isinstance(data, dict):
        return _empty()
    passwords = data.get("passwords") if isinstance(data.get("passwords"), dict) else {}
    otps = data.get("otps") if isinstance(data.get("otps"), dict) else {}
    return {"passwords": passwords, "otps": otps}


def _save(data):
    _STORE_PATH.write_text(json.dumps(data, indent=2, sort_keys=True), encoding="utf-8")


def set_password_hash(phone, password_hash):
    if not _enabled() or not phone or not password_hash:
        return False
    with _LOCK:
        data = _load()
        data["passwords"][phone] = password_hash
        _save(data)
    return True


def get_password_hash(phone):
    if not _enabled() or not phone:
        return None
    with _LOCK:
        data = _load()
        value = data["passwords"].get(phone)
    return value if isinstance(value, str) and value else None


def put_otp(phone, purpose, code_hash, expires_at_iso):
    if not _enabled() or not phone or not purpose or not code_hash:
        return False
    key = f"{phone}:{purpose}"
    with _LOCK:
        data = _load()
        data["otps"][key] = {
            "code_hash": code_hash,
            "attempts": 0,
            "expires_at": expires_at_iso,
            "consumed_at": None,
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        _save(data)
    return True


def latest_otp(phone, purpose):
    if not _enabled() or not phone or not purpose:
        return None
    key = f"{phone}:{purpose}"
    with _LOCK:
        data = _load()
        row = data["otps"].get(key)
    return dict(row) if isinstance(row, dict) else None


def update_otp(phone, purpose, **fields):
    if not _enabled() or not phone or not purpose:
        return False
    key = f"{phone}:{purpose}"
    with _LOCK:
        data = _load()
        row = data["otps"].get(key)
        if not isinstance(row, dict):
            return False
        row.update(fields)
        data["otps"][key] = row
        _save(data)
    return True
