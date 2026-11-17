# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""The app keeps phone sign-in in its own database (spec 6.12): the settings, the phones
and the certificates in the settings table, so every backup carries them, and what
happens in the change log.

On a connection of its own: the phone page's server answers in threads of its own, and
the app's main connection is only for the main thread. SQLite lets both write, one at a
time (each waits up to 10 seconds for the other).
"""
from __future__ import annotations

import json
import sqlite3
import threading
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from pawnshop import security
from pawnshop.repo import PHONE_PEMS, PHONE_SETTINGS, PHONES, Repo

# Signin's events as the change log names them; None: not a row of its own (the request
# itself is logged once it ends; a new password is logged as the password change).
EVENTS: dict[str, str | None] = {
    "request": None,
    "approved": "approved",
    "refused": "refused",
    "expired": "expired",
    "cancelled": "cancelled",
    "approve refused": "check_failed",
    "approve refused: another passkey": "check_failed",
    "wrong password": "wrong_password",
    "password refused: waiting": "waiting",
    "add a phone: QR shown": None,
    "add a phone: refused": "add_failed",
    "phone added": "added",
    "phone removed": "removed",
    "password changed": None,
    "name": "name",
    "address": "address",
    "options": "options",
}


class RepoStorage:
    def __init__(self, db_path: Path, now: Callable[[], datetime] = datetime.now,
                 password_reason: Callable[[str], str] = lambda phone: f"Changed on the phone {phone}"):
        """`password_reason`: the change log's reason for a password changed on a phone."""
        self.conn = sqlite3.connect(db_path, isolation_level=None, check_same_thread=False, timeout=10)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.repo = Repo(self.conn, now=now)
        self.password_reason = password_reason
        self.lock = threading.RLock()

    def close(self) -> None:
        with self.lock:
            self.conn.close()

    def _json(self, key: str, default: object) -> object:
        with self.lock:
            text = self.repo.phone_value(key)
        return json.loads(text) if text else default

    def _put(self, key: str, value: str) -> None:
        with self.lock:
            self.repo.put_phone_value(key, value)

    # ------------------------------------------------------------ Signin's Storage

    def load_settings(self) -> dict | None:
        return self._json(PHONE_SETTINGS, None)

    def save_settings(self, data: dict) -> None:
        self._put(PHONE_SETTINGS, json.dumps(data, ensure_ascii=False))

    def load_phones(self) -> list[dict]:
        return self._json(PHONES, [])

    def save_phones(self, phones: list[dict]) -> None:
        self._put(PHONES, json.dumps(phones, ensure_ascii=False))

    def has_password(self) -> bool:
        with self.lock:
            return self.repo.password() is not None

    def check_password(self, password: str) -> bool:
        with self.lock:
            stored = self.repo.password()
        return stored is not None and security.check_password(password, *stored)

    def set_password(self, password: str, by: str = "") -> None:
        """Changed on the phone page (the app's own rules were checked first)."""
        with self.lock:
            self.repo.set_password(*security.hash_password(password), self.password_reason(by))

    def log(self, event: str, details: dict) -> None:
        name = EVENTS.get(event, event)
        if name is None:
            return
        details = {key: value for key, value in details.items() if value not in (None, "")}
        loan_id = details.pop("loan_id", None)
        details.pop("request", None)  # a random id: nothing to people
        with self.lock:
            self.repo.log_phone(name, details, loan_id)

    def recent(self, limit: int) -> list[dict]:
        """The boss's recent OKs from the change log, newest first (the app shows them)."""
        with self.lock:
            entries = self.repo.audit_entries(boss_oks_only=True, limit=limit)
        found = []
        for entry in entries:
            try:
                details = json.loads(entry.new_value or "{}")
            except ValueError:
                details = {}
            found.append({"at": entry.at, "status": entry.old_value, "action": details.get("action", ""),
                          "phone": details.get("phone", ""), "how": details.get("how", "")})
        return found

    # ------------------------------------------------------------ the certificates (certs.ensure)

    def load_pem(self, key: str) -> str | None:
        with self.lock:
            return self.repo.phone_value(PHONE_PEMS[key])

    def save_pem(self, key: str, text: str) -> None:
        self._put(PHONE_PEMS[key], text)
