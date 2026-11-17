# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""The test program keeps everything in its own folder (never the shop's records): its
settings, phones, test password, certificates and log, as files."""
from __future__ import annotations

import json
from pathlib import Path

from pawnshop import security
from pawnshop.phone.signin import SigninError


class FileStorage:
    def __init__(self, folder: Path):
        self.folder = folder
        self.log_lines: list[dict] = []  # this run's, for the window
        self.now = None  # set by the window: the clock for the log

    def _read(self, name: str, default: object) -> object:
        path = self.folder / name
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default

    def _write(self, name: str, data: object) -> None:
        path = self.folder / name
        temporary = path.with_name(name + ".part")
        temporary.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        temporary.replace(path)

    def load_settings(self) -> dict | None:
        return self._read("settings.json", None)

    def save_settings(self, data: dict) -> None:
        self._write("settings.json", data)

    def load_phones(self) -> list[dict]:
        return self._read("phones.json", [])

    def save_phones(self, phones: list[dict]) -> None:
        self._write("phones.json", phones)

    def has_password(self) -> bool:
        return (self.folder / "password.json").exists()

    def check_password(self, password: str) -> bool:
        stored = self._read("password.json", None)
        return stored is not None and security.check_password(password, stored["hash"], stored["salt"])

    def set_password(self, password: str, by: str = "") -> None:
        """The test's own password (not the shop's). `by`: the phone it was changed on."""
        if len(password) < 4:
            raise SigninError("Use at least 4 characters")
        digest, salt = security.hash_password(password)
        self._write("password.json", {"hash": digest, "salt": salt})
        self.log("test password set", {"phone": by})

    def log(self, event: str, details: dict) -> None:
        from datetime import datetime

        when = (self.now or datetime.now)()
        line = {"at": when.isoformat(sep=" ", timespec="seconds"), "event": event,
                **{key: value for key, value in details.items() if value not in (None, "")}}
        self.log_lines.append(line)
        with (self.folder / "log.jsonl").open("a", encoding="utf-8") as out:
            out.write(json.dumps(line, ensure_ascii=False) + "\n")

    def recent(self, limit: int) -> list[dict]:
        """The recent OKs from this test's log, newest first."""
        path = self.folder / "log.jsonl"
        lines = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []
        ends = {"approved", "refused", "expired", "cancelled", "approve refused"}
        found = [{"at": line["at"], "status": line["event"], "action": line.get("action", ""),
                  "phone": line.get("phone", ""), "how": line.get("how", "")}
                 for line in reversed(lines) if line.get("event") in ends]
        return found[:limit]

    def load_pem(self, key: str) -> str | None:
        path = self.folder / f"{key}.pem"
        return path.read_text(encoding="utf-8") if path.exists() else None

    def save_pem(self, key: str, text: str) -> None:
        path = self.folder / f"{key}.pem"
        path.write_text(text, encoding="utf-8")
        if key.endswith("key"):
            try:
                path.chmod(0o600)
            except OSError:
                pass
