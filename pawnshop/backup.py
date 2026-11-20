# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""Backups and restore (spec 6.6 and section 8). No Qt here.

- Back up now: a copy in the chosen folder (e.g. a USB drive), named
  pawnshop_YYYY-MM-DD_HHMM.db.
- Automatic: a copy every time Night entry is saved and every time the app
  closes, in a "backups" folder next to the database. The newest 30 are kept.
- Restore: first an automatic copy of the current records, then the backup
  file's records replace them.
- Before an upgrade: when a new version of the app opens records from an older
  one, a copy of them is saved first (pawnshop_before_upgrade_v11_...db).

Copies are made with SQLite's backup API, which is safe while the app has the
database open, and go to a temporary name first, so there is never half a
backup file under a real name.
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from pawnshop import db
from pawnshop.repo import SAMPLE_MARKER

AUTO_FOLDER = "backups"
AUTO_KEEP = 30


class BadBackup(Exception):
    """The file can't be restored. `kind` says why, for the message on screen."""

    NOT_DATABASE, DAMAGED, TOO_NEW, NOT_PAWNSHOP, SAMPLE = "not_database", "damaged", "too_new", "not_pawnshop", "sample"

    def __init__(self, kind: str, detail: str = ""):
        super().__init__(f"{kind}: {detail}" if detail else kind)
        self.kind = kind


@dataclass(frozen=True)
class BackupInfo:
    loans: int
    newest_change: str | None  # the last time a loan was saved or changed in it


def copy_database(conn: sqlite3.Connection, target: Path) -> Path:
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(target.name + ".part")
    try:
        copy = sqlite3.connect(temporary)
        try:
            conn.backup(copy)
        finally:
            copy.close()
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)
    return target


def _free_name(path: Path) -> Path:
    """`path`, or path_2, path_3 ... if a file already has that name."""
    number = 2
    free = path
    while free.exists():
        free = path.with_name(f"{path.stem}_{number}{path.suffix}")
        number += 1
    return free


def back_up_to(conn: sqlite3.Connection, folder: Path, db_path: Path, now: datetime) -> Path:
    """Back up now: pawnshop_2026-10-21_2130.db in `folder`."""
    if not folder.is_dir():
        raise FileNotFoundError(2, "The folder can't be found", str(folder))
    return copy_database(conn, _free_name(folder / f"{db_path.stem}_{now:%Y-%m-%d_%H%M}.db"))


# ------------------------------------------------------------ automatic


def auto_folder(db_path: Path) -> Path:
    return db_path.parent / AUTO_FOLDER


def _auto_pattern(db_path: Path) -> re.Pattern[str]:
    return re.compile(rf"^{re.escape(db_path.stem)}_auto_(\d{{4}}-\d\d-\d\d_\d{{6}})(?:_(\d+))?\.db$")


def auto_backups(db_path: Path) -> list[tuple[datetime, Path]]:
    """The automatic backups of this database, oldest first."""
    pattern = _auto_pattern(db_path)
    found = []
    folder = auto_folder(db_path)
    if folder.is_dir():
        for path in folder.iterdir():
            match = pattern.match(path.name)
            if match:
                when = datetime.strptime(match[1], "%Y-%m-%d_%H%M%S")
                found.append((when, int(match[2] or 1), path))
    return [(when, path) for when, _, path in sorted(found)]


def auto_backup(conn: sqlite3.Connection, db_path: Path, now: datetime, keep: int = AUTO_KEEP) -> Path:
    """Copy the database into the backups folder and delete all but the newest `keep`."""
    target = _free_name(auto_folder(db_path) / f"{db_path.stem}_auto_{now:%Y-%m-%d_%H%M%S}.db")
    copy_database(conn, target)
    backups = auto_backups(db_path)
    for _, old in backups[: max(0, len(backups) - keep)]:
        old.unlink(missing_ok=True)
    return target


def last_auto_backup(db_path: Path) -> tuple[datetime, Path] | None:
    backups = auto_backups(db_path)
    return backups[-1] if backups else None


# ------------------------------------------------------------ restore


def _open_read_only(path: Path) -> sqlite3.Connection:
    return sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)


def check_backup(path: Path, into_sample: bool) -> BackupInfo:
    """Make sure `path` is a sound backup of this app that may replace the records.

    A sample database is never restored into the real one."""
    try:
        conn = _open_read_only(path)
    except sqlite3.Error as error:
        raise BadBackup(BadBackup.NOT_DATABASE, str(error)) from error
    try:
        try:
            result = conn.execute("PRAGMA integrity_check").fetchone()[0]
        except sqlite3.DatabaseError as error:
            raise BadBackup(BadBackup.NOT_DATABASE, str(error)) from error
        if result != "ok":
            raise BadBackup(BadBackup.DAMAGED, result)
        version = db.schema_version(conn)
        if version == 0:
            raise BadBackup(BadBackup.NOT_PAWNSHOP)
        if version > db.SCHEMA_VERSION:
            raise BadBackup(BadBackup.TOO_NEW, f"version {version}")
        sample = conn.execute("SELECT value FROM settings WHERE key = ?", (SAMPLE_MARKER,)).fetchone()
        if sample and sample[0] == "1" and not into_sample:
            raise BadBackup(BadBackup.SAMPLE)
        loans, newest = conn.execute("SELECT COUNT(*), MAX(updated_at) FROM loans").fetchone()
        return BackupInfo(loans, newest)
    finally:
        conn.close()


def restore(conn: sqlite3.Connection, source: Path) -> None:
    """Replace everything in the open database with the records in `source`, then
    bring them up to this version of the app (an older backup may need it)."""
    copy = _open_read_only(source)
    try:
        copy.backup(conn)
    finally:
        copy.close()
    restored = live_copy_marks(conn)
    db.migrate(conn)
    if restored is not None:  # what was restored, for telling a phone with newer records apart (Boss OK 0.3.0)
        conn.execute(
            "INSERT INTO settings (key, value) VALUES ('copy_restored', ?)"
            " ON CONFLICT (key) DO UPDATE SET value = excluded.value", (restored,))
    db.refresh_live_copy(conn)  # the phones take a fresh full copy of what was restored (Boss OK 0.3.0)


def live_copy_marks(conn: sqlite3.Connection) -> str | None:
    """The restored records' generation and change number, before the restore gives them a new
    generation (none from a backup before Boss OK 0.3.0: then the phones' copies are told apart by time)."""
    if not db.has_live_copy(conn):
        return json.dumps({})
    gen = conn.execute("SELECT value FROM settings WHERE key = 'copy_generation'").fetchone()
    seq = conn.execute("SELECT seq FROM sqlite_sequence WHERE name = 'copy_changes'").fetchone()
    return json.dumps({"generation": gen[0] if gen else "", "change": seq[0] if seq else 0})


def before_upgrade_copy(conn: sqlite3.Connection, db_path: Path, version: int, now: datetime) -> Path:
    """The copy of the records saved before this version of the app upgrades them from
    an older `version` (spec 8). Never deleted automatically."""
    name = f"{db_path.stem}_before_upgrade_v{version}_{now:%Y-%m-%d_%H%M%S}.db"
    return copy_database(conn, _free_name(auto_folder(db_path) / name))


def before_restore_copy(conn: sqlite3.Connection, db_path: Path, now: datetime) -> Path:
    """The copy of the current records made just before a restore. Never deleted automatically."""
    target = _free_name(auto_folder(db_path) / f"{db_path.stem}_before_restore_{now:%Y-%m-%d_%H%M%S}.db")
    return copy_database(conn, target)
