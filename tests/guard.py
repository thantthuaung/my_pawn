# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""The guard that keeps the tests away from the shop's real data folder (spec section 8).

Python raises an "audit event" before every file it opens, every folder it makes, every
rename and delete, and every database it connects to, whichever module does it: open(),
Path.write_text, openpyxl's Excel files, the log file, shutil's copies, tempfile,
sqlite3. The hook below sees them all. One that would write, make, move or delete
anything in the real data folder, or open a database there, fails at once with an
AssertionError, before anything happens. Reading a file there is allowed: it changes
nothing.

conftest.py turns it on for the whole test run; a child process the tests start turns it
on with install() too. Paths are compared the way the computer does: on Windows and
the Mac without minding capitals, and after following shortcuts (symlinks).

The real data folder is the app's own folder, and also the folder PAWNSHOP_DATA_DIR
named before the tests pointed it at a temporary one (the shop laptop keeps its records
in D:\\PawnShop\\Data, 28 Nov 2026): conftest passes that on with also_guard().
"""
from __future__ import annotations

import os
import re
import sys
import threading
from urllib.parse import unquote, urlsplit

_WRITE_FLAGS = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_APPEND | os.O_TRUNC
_IGNORE_CASE = sys.platform in ("win32", "darwin")
_DRIVE = re.compile(r"/?([A-Za-z])[:|](/.*)?$")  # /C:/Users or C:/Users (or C|, as old links wrote it)

_EVENTS = frozenset({
    "open", "sqlite3.connect", "os.mkdir", "os.chmod", "os.remove", "os.rmdir", "os.utime", "os.chown",
    "os.truncate", "os.chflags", "os.rename", "os.link", "os.symlink",
    "shutil.rmtree", "shutil.copyfile", "shutil.copytree", "shutil.move",
})
_real: list[str] = []  # the real data folder, as compared, while the guard is on
_installed: list[bool] = []
_busy = threading.local()  # the hook's own work isn't checked again


def database_file(database: object, windows: bool = os.name == "nt") -> str | None:
    """The file sqlite3.connect would open, from a path or a "file:" link (a URI); None for
    a database in memory. Windows links look like file:///C:/Users/... (the drive after a
    slash), or file://server/share/... for a shared folder."""
    text = os.fsdecode(database)
    if text in ("", ":memory:"):
        return None
    if not text.startswith("file:"):
        return text
    link = urlsplit(text)
    path = unquote(link.path)
    if path in ("", ":memory:") or "mode=memory" in link.query:
        return None
    if not windows:
        return path
    host = link.netloc if link.netloc.lower() not in ("", "localhost") else ""
    drive = _DRIVE.match(path)
    if drive and not host:
        path = f"{drive.group(1).upper()}:{drive.group(2) or '/'}"
    elif host:
        path = f"//{host}{path}"
    return path.replace("/", "\\")


def _compared(path: str) -> str:
    path = os.path.normcase(os.path.realpath(path))
    return path.casefold() if _IGNORE_CASE else path


def _inside_real(path: object) -> str | None:
    """The path, if it is the real data folder or in it."""
    if isinstance(path, int) or path is None:  # an open file's number
        return None
    text = os.fsdecode(path)
    compared = _compared(text)
    for real in _real:
        if compared == real or compared.startswith(real.rstrip(os.sep) + os.sep):
            return text
    return None


def _relative_to_a_folder(dir_fd: object, path: object) -> bool:
    """Made relative to an open folder (shutil.rmtree's inner steps): not a path we can follow.
    The step that opened that folder was checked already. Or an open file's number."""
    if isinstance(path, int):
        return True
    return isinstance(dir_fd, int) and dir_fd != -1 and not os.path.isabs(os.fsdecode(path))


def _touched(event: str, args: tuple) -> list[object]:
    """The paths an event would change (or open, for a database)."""
    if event == "open":
        path, mode, flags = args
        writes = (isinstance(flags, int) and flags & _WRITE_FLAGS) or (
            isinstance(mode, str) and any(letter in mode for letter in "wax+")
        )
        return [path] if writes else []
    if event == "sqlite3.connect":
        file = database_file(args[0])
        return [] if file is None else [file]
    if event in ("os.mkdir", "os.chmod"):
        return [] if _relative_to_a_folder(args[2], args[0]) else [args[0]]
    if event in ("os.remove", "os.rmdir"):
        return [] if _relative_to_a_folder(args[1], args[0]) else [args[0]]
    if event in ("os.utime", "os.chown"):
        return [] if _relative_to_a_folder(args[3], args[0]) else [args[0]]
    if event in ("os.truncate", "os.chflags", "shutil.rmtree"):
        return [args[0]]
    if event == "os.rename":  # also os.replace: moving out of the folder changes it too
        return [path for path, fd in ((args[0], args[2]), (args[1], args[3])) if not _relative_to_a_folder(fd, path)]
    if event in ("os.link", "os.symlink", "shutil.copyfile", "shutil.copytree"):
        return [args[1]]  # copying from the folder only reads it
    if event == "shutil.move":
        return [args[0], args[1]]
    return []


def _hook(event: str, args: tuple) -> None:
    if event not in _EVENTS or not _real or getattr(_busy, "on", False):
        return
    _busy.on = True
    try:
        for path in _touched(event, args):
            found = _inside_real(path)
            if found is not None:
                raise AssertionError(f"a test tried to use {found}, in the real data folder ({event})")
    finally:
        _busy.on = False


ALSO_VARIABLE = "PAWNSHOP_TESTS_GUARD_ALSO"  # more folders install() guards (os.pathsep between them)


def also_folders() -> list[str]:
    """The folders named in ALSO_VARIABLE (inherited by the processes the tests start)."""
    return [os.path.expanduser(name.strip()) for name in os.environ.get(ALSO_VARIABLE, "").split(os.pathsep)
            if name.strip()]


def also_guard(folder: str) -> None:
    """install() guards `folder` too, in this process and in the ones started after this.
    Nothing for "" (PAWNSHOP_DATA_DIR not set)."""
    folder = folder.strip()
    if folder and folder not in also_folders():
        os.environ[ALSO_VARIABLE] = os.pathsep.join([*also_folders(), folder])


def install(real_folder: object) -> None:
    """Guard `real_folder`, and also_folders(), from now on, in this process. Audit hooks can't be removed."""
    _real[:] = [_compared(os.fsdecode(folder)) for folder in (real_folder, *also_folders())]
    if not _installed:
        sys.addaudithook(_hook)
        _installed.append(True)
