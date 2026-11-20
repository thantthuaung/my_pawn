# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""The boss's phones' live copy of the records (spec 6.12, Boss OK 0.3.0), the PC's side.

The PC is the only place records change; each phone keeps a read-only copy. Every row
written gets a running change number (db.install_copy_triggers). A phone asks for the
changes after the number it has and gets each changed row as it is now (or that it is
gone): it replaces the row with that id, so the same change twice changes nothing. A phone
too far behind, or on another generation (the records were upgraded or restored), takes a
fresh full copy. Secrets and this computer's own settings (db.COPY_LEFT_OUT) never leave
the PC.

A fingerprint is a SHA-256 over every copied row in a fixed order and encoding, the same on
the phone: equal fingerprints at the same change number mean equal records.

`Mirror` is what a phone keeps, in Python: the tests check the copy with it, and a PC
restores from a phone's copy with it (stage 5).

No Qt here.
"""
from __future__ import annotations

import functools
import gzip
import hashlib
import io
import json
import sqlite3
import struct
import sys
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path

from pawnshop import about, db

FORMAT = 1  # the copy's own format (the full copy's first line says it)
# The rules and words Boss OK works out on its own while the laptop isn't connected (calc.py, the
# answers in app_storage.py, strings.py): one more whenever they change, together with Boss OK's
# Calc.RULES_VERSION (tests/shared/ has it). A phone with older ones than its copy's shows no totals offline.
RULES = 1
BATCH = 500  # changes in one answer, at most
KEEP_DAYS = 30  # change numbers kept; a phone further behind takes a fresh full copy
BACKUP_PAGES = 256  # a snapshot is taken this many pages at a time, so the Counter never waits long


# Every time stamped on the records, by the PC's clock ("YYYY-MM-DD HH:MM:SS"): the newest of them
# says how new a copy's records are (Boss OK works it out the same way on its copy).
STAMPS = (
    ("audit_log", "at"), ("closing_summaries", "made_at"), ("closing_summary_phones", "sent_at"),
    ("count_jobs", "created_at"), ("count_jobs", "closed_at"), ("fetch_items", "came_out_at"),
    ("fetch_items", "paid_at"), ("fetch_items", "cancelled_at"), ("fetch_items", "done_at"),
    ("loans", "created_at"), ("loans", "updated_at"), ("lost_case_steps", "at"), ("lost_cases", "opened_at"),
    ("lost_cases", "closed_at"), ("transactions", "created_at"), ("write_jobs", "created_at"),
    ("write_jobs", "given_back_at"),
)
RESTORED = "copy_restored"  # what a restore brought back: its generation and change number (left out of the copy)


class CopyError(Exception):
    """A copy that doesn't add up: the phone (or a restore) must not use it."""


# ------------------------------------------------------------ what is copied


def generation(conn: sqlite3.Connection) -> str:
    row = conn.execute("SELECT value FROM settings WHERE key = ?", (db.COPY_GENERATION,)).fetchone()
    return row[0] if row else ""


def latest_change(conn: sqlite3.Connection) -> int:
    """The newest change number given (0 before any)."""
    row = conn.execute("SELECT seq FROM sqlite_sequence WHERE name = 'copy_changes'").fetchone()
    return row[0] if row else 0


def oldest_change(conn: sqlite3.Connection) -> int:
    """The oldest change number still kept (latest + 1 when none are)."""
    row = conn.execute("SELECT MIN(seq) FROM copy_changes").fetchone()
    return row[0] if row[0] is not None else latest_change(conn) + 1


def columns(conn: sqlite3.Connection, table: str) -> list[str]:
    return [row[1] for row in conn.execute(f'PRAGMA table_info("{table}")')]


def _left_out(table: str) -> tuple[str, tuple]:
    """The WHERE that leaves this computer's own settings out."""
    if table != "settings":
        return "", ()
    marks = ", ".join("?" for _ in db.COPY_LEFT_OUT)
    return f" WHERE key NOT IN ({marks})", db.COPY_LEFT_OUT


def rows(conn: sqlite3.Connection, table: str) -> Iterator[tuple]:
    """(rowid, value, value, …) of each copied row, by rowid."""
    where, params = _left_out(table)
    yield from conn.execute(f'SELECT rowid, * FROM "{table}"{where} ORDER BY rowid', params)


def _row(conn: sqlite3.Connection, table: str, row_id: int) -> list | None:
    """A row's values as it is now, or None: gone (or one of this computer's own settings)."""
    where, params = _left_out(table)
    clause = f"{where} AND rowid = ?" if where else " WHERE rowid = ?"
    found = conn.execute(f'SELECT * FROM "{table}"{clause}', (*params, row_id)).fetchone()
    return None if found is None else list(found)


def newest(conn: sqlite3.Connection) -> str:
    """The newest time on the records ("" for none): how new a copy is, whatever its generation."""
    have = set(db.copy_tables(conn))
    parts = [f'SELECT MAX("{column}") AS x FROM "{table}"' for table, column in STAMPS if table in have]
    row = conn.execute(f"SELECT MAX(x) FROM ({' UNION ALL '.join(parts)})").fetchone()
    return row[0] or ""


@functools.lru_cache(maxsize=1)
def pc_build() -> str:
    """This PC app's own build (its program files, or the .exe), so a phone can tell when the PC
    app was updated and check its copy in full (Boss OK 0.3.0)."""
    digest = hashlib.sha256(f"{about.VERSION}|{db.SCHEMA_VERSION}".encode())
    if getattr(sys, "frozen", False):
        exe = Path(sys.executable)
        digest.update(f"{exe.stat().st_size}|{exe.stat().st_mtime_ns}".encode())
    else:
        package = Path(__file__).parent
        for path in sorted(package.rglob("*.py")):
            digest.update(path.relative_to(package).as_posix().encode() + b"\0" + path.read_bytes())
    return digest.hexdigest()[:16]


def restored_from(conn: sqlite3.Connection) -> dict:
    """What the last restore brought back: {generation, change} ({} if none since)."""
    row = conn.execute("SELECT value FROM settings WHERE key = ?", (RESTORED,)).fetchone()
    try:
        return json.loads(row[0]) if row else {}
    except ValueError:
        return {}


@dataclass(frozen=True)
class Newer:
    """A phone came with newer records than this PC (after a restore from an older backup)."""

    phone_change: int
    pc_change: int
    phone_newest: str
    pc_newest: str
    comparable: bool  # the same generation: the change numbers can be compared


def compare(conn: sqlite3.Connection, phone_generation: str, phone_change: int, phone_newest: str) -> Newer | None:
    """Is a phone's copy (that needs a fresh one) newer than these records? By change number when
    it is of the generation this PC was restored from (or this PC's own), else by the newest time."""
    current, latest, mine = generation(conn), latest_change(conn), newest(conn)
    restored = restored_from(conn)
    same_line = phone_generation and phone_generation in (current, restored.get("generation"))
    if same_line:
        base = latest if phone_generation == current else restored.get("change", latest)
        if phone_change > base:
            return Newer(phone_change, latest, phone_newest, mine, True)
        return None
    if phone_newest and phone_newest > mine:
        return Newer(phone_change, latest, phone_newest, mine, False)
    return None


# ------------------------------------------------------------ the fingerprint


def _value(value: object) -> bytes:
    """One value, the same bytes on the phone: n (null), i<digits>; (integer), s<length><utf-8>
    (text), r<8 bytes> (a real, IEEE 754 big-endian), b<length><bytes> (a blob)."""
    if value is None:
        return b"n"
    if isinstance(value, bool):
        value = int(value)
    if isinstance(value, int):
        return b"i" + str(value).encode() + b";"
    if isinstance(value, float):
        return b"r" + struct.pack(">d", value)
    if isinstance(value, str):
        data = value.encode("utf-8")
        return b"s" + struct.pack(">I", len(data)) + data
    if isinstance(value, (bytes, memoryview)):
        data = bytes(value)
        return b"b" + struct.pack(">I", len(data)) + data
    raise CopyError(f"a value of type {type(value).__name__} can't be copied")


def row_bytes(table: str, row: Iterable[object]) -> bytes:
    """One row (its rowid first) as the fingerprint reads it."""
    name = table.encode("utf-8")
    return b"t" + struct.pack(">I", len(name)) + name + b"".join(_value(v) for v in row) + b"."


def fingerprint(conn: sqlite3.Connection, tables: Iterable[str] | None = None) -> tuple[str, int]:
    """(SHA-256 hex, how many rows) over every copied row: tables by name, rows by rowid."""
    digest, count = hashlib.sha256(), 0
    for table in sorted(tables if tables is not None else db.copy_tables(conn)):
        for row in rows(conn, table):
            digest.update(row_bytes(table, row))
            count += 1
    return digest.hexdigest(), count


def counts(conn: sqlite3.Connection, tables: Iterable[str] | None = None) -> dict[str, int]:
    """The quick check after each batch: how many rows each copied table has."""
    found = {}
    for table in sorted(tables if tables is not None else db.copy_tables(conn)):
        where, params = _left_out(table)
        found[table] = conn.execute(f'SELECT COUNT(*) FROM "{table}"{where}', params).fetchone()[0]
    return found


# ------------------------------------------------------------ the PC's answers


def snapshot(conn: sqlite3.Connection) -> sqlite3.Connection:
    """The records as they are now, in memory (never on disk: the secrets are in it), taken a
    few pages at a time so a save at the Counter meanwhile never waits more than a moment."""
    memory = sqlite3.connect(":memory:")
    conn.backup(memory, pages=BACKUP_PAGES, sleep=0.002)
    return memory


@dataclass(frozen=True)
class Full:
    body: bytes  # gzip of JSON lines: a header, the rows, an end line
    change: int
    fingerprint: str
    rows: int


def full_copy(conn: sqlite3.Connection, note: str = "") -> Full:
    """A fresh full copy: the header (the format, the generation, the schema's version, the
    change number it is at, the records' newest time, each table and its columns, and a note for
    the phone if any), every copied row, and an end line with how many rows and their
    fingerprint, so a phone can tell it got all of it."""
    shot = snapshot(conn)
    try:
        tables = db.copy_tables(shot)
        header = {"format": FORMAT, "generation": generation(shot), "schema": db.schema_version(shot),
                  "change": latest_change(shot), "newest": newest(shot), "rules": RULES,
                  "tables": [{"name": t, "columns": columns(shot, t)} for t in tables], "note": note}
        out = io.BytesIO()
        digest, count = hashlib.sha256(), 0
        with gzip.GzipFile(fileobj=out, mode="wb", compresslevel=6, mtime=0) as packed:
            packed.write(_line(header))
            for table in tables:
                for row in rows(shot, table):
                    digest.update(row_bytes(table, row))
                    packed.write(_line([table, *row]))
                    count += 1
            packed.write(_line({"end": True, "rows": count, "fingerprint": digest.hexdigest()}))
        return Full(out.getvalue(), header["change"], digest.hexdigest(), count)
    finally:
        shot.close()


def _line(data: object) -> bytes:
    return json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8") + b"\n"


def changes(conn: sqlite3.Connection, after: int, phone_generation: str = "", limit: int = BATCH) -> dict:
    """What changed after `after`, oldest first, at most `limit`: [number, table, rowid, its
    values now (None: gone)]. `full`: the phone must take a fresh full copy instead (another
    generation, or it is behind what is kept, or ahead of the PC). Once it reaches the
    newest, `check` is the quick check: each table's row count."""
    conn.execute("BEGIN")  # one moment's records: what the batch says belongs together
    try:
        latest, oldest, current = latest_change(conn), oldest_change(conn), generation(conn)
        answer = {"generation": current, "after": after, "to": after, "latest": latest, "full": False,
                  "changes": [], "check": None}
        if phone_generation != current or after > latest or after < oldest - 1:
            answer["full"] = True
            return answer
        found = conn.execute(
            "SELECT seq, tbl, row_id FROM copy_changes WHERE seq > ? ORDER BY seq LIMIT ?", (after, limit)
        ).fetchall()
        expected = after
        for seq, table, row_id in found:
            if seq != expected + 1:  # a number missing on the PC itself: start again from a full copy
                answer["full"] = True
                return answer
            answer["changes"].append([seq, table, row_id, _row(conn, table, row_id)])
            expected = seq
        answer["to"] = expected
        if expected == latest:
            answer["check"] = counts(conn)
        return answer
    finally:
        conn.execute("COMMIT")


def prune(conn: sqlite3.Connection, days: int = KEEP_DAYS) -> int:
    """Change numbers older than `days` go (a phone that far behind takes a full copy)."""
    with db.transaction(conn):
        return conn.execute(
            "DELETE FROM copy_changes WHERE at < strftime('%Y-%m-%d %H:%M:%S', 'now', 'localtime', ?)",
            (f"-{days} days",),
        ).rowcount


# ------------------------------------------------------------ what a phone keeps (in Python)


class Mirror:
    """A phone's copy, as Boss OK keeps it: each copied table with its columns (no
    constraints: the PC checked the records), each row by its rowid. Built from a full copy,
    kept up to date by applying changes, checked by its fingerprint."""

    def __init__(self, path: Path | str = ":memory:"):
        self.conn = sqlite3.connect(str(path), isolation_level=None)
        self.change = 0
        self.generation = ""
        self.tables: dict[str, list[str]] = {}

    def close(self) -> None:
        self.conn.close()

    @classmethod
    def from_full(cls, body: bytes, path: Path | str = ":memory:") -> Mirror:
        """A full copy, checked: every row there (the end line's count) and its fingerprint."""
        lines = gzip.decompress(body).split(b"\n")
        if not lines or lines[-1] != b"":
            raise CopyError("the copy was cut short")
        header = json.loads(lines[0])
        if header.get("format") != FORMAT:
            raise CopyError(f"a copy of format {header.get('format')}, not {FORMAT}")
        mirror = cls(path)
        mirror.generation, mirror.change = header["generation"], header["change"]
        for table in header["tables"]:
            mirror._make(table["name"], table["columns"])
        end = None
        mirror.conn.execute("BEGIN")
        for line in lines[1:-1]:
            item = json.loads(line)
            if isinstance(item, dict):
                end = item
                break
            mirror._put(item[0], item[1], item[2:])
        mirror.conn.execute("COMMIT")
        if end is None or not end.get("end"):
            raise CopyError("the copy has no end: it was cut short")
        mark, count = mirror.fingerprint()
        if count != end["rows"] or mark != end["fingerprint"]:
            raise CopyError("the copy's rows don't add up to its fingerprint")
        return mirror

    def _make(self, table: str, cols: list[str]) -> None:
        self.tables[table] = cols
        self.conn.execute(f'CREATE TABLE "{table}" ({", ".join(f"{_q(c)}" for c in cols)})')

    def _put(self, table: str, row_id: int, values: list | None) -> None:
        if values is None:
            self.conn.execute(f'DELETE FROM "{table}" WHERE rowid = ?', (row_id,))
            return
        cols = self.tables[table]
        if len(values) != len(cols):
            raise CopyError(f"{table}: {len(values)} values for {len(cols)} columns")
        names = ", ".join(_q(c) for c in cols)
        marks = ", ".join("?" for _ in cols)
        self.conn.execute(f'INSERT OR REPLACE INTO "{table}" (rowid, {names}) VALUES (?, {marks})', (row_id, *values))

    def apply(self, answer: dict) -> bool:
        """One answer of `changes`, all of it or none of it. False if it can't be used (a full
        copy is needed, or numbers are missing): nothing changed then. Changes the copy has
        already are skipped: the same answer twice changes nothing."""
        if answer["full"] or answer["generation"] != self.generation:
            return False
        fresh = [c for c in answer["changes"] if c[0] > self.change]
        if fresh and fresh[0][0] != self.change + 1:
            return False  # a number missing: ask again from this one
        if any(b[0] != a[0] + 1 for a, b in zip(fresh, fresh[1:])):
            return False
        self.conn.execute("BEGIN")
        try:
            for _, table, row_id, values in fresh:
                self._put(table, row_id, values)
        except BaseException:
            self.conn.execute("ROLLBACK")
            raise
        self.conn.execute("COMMIT")
        if fresh:
            self.change = fresh[-1][0]
        return True

    def fingerprint(self) -> tuple[str, int]:
        return fingerprint(self.conn, self.tables)

    def counts(self) -> dict[str, int]:
        return counts(self.conn, self.tables)


def _q(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'
