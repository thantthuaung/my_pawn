# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""One copy of the app at a time (14 Dec 2026, spec section 8).

On the boss's laptop, pressing the desktop icon while the app was open opened a second copy on
the same records, and again a third: two copies fight over the phones' port (the second has no
phone link, and once the first closes the backup phone hears nothing more that day), share Night
entry's unsaved list, and each sends the boss a closing summary as it closes.

Now the first copy holds a lock in the records folder (one lock for the folder: the practice app
and the real one are one at a time too), and a private line on this computer. A second start
finds the lock held and calls that line:
- the same kind (practice or real): the open window comes to the front (back from the taskbar if
  minimized) and the second start ends without a word;
- the other kind: "Pawn Shop (practice) is open. Close it first, then open Pawn Shop.", and the
  open one comes to the front so it can be closed;
- no answer (the open copy froze): "Pawn Shop is already open but isn't answering. …", and
  nothing opens: never a second copy on top of one that may be in the middle of saving.
A copy that crashed, or a laptop that was switched off, leaves no lock that counts: Qt's lock file
names the program that holds it, and a lock whose program is gone is cleared at the next start.
The app starting again by itself (App size) waits for the old copy to let go, not bring it forward.
"""
from __future__ import annotations

import hashlib
import logging
import os
import sys
import time
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QLockFile, QSysInfo, Qt
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QWidget

from pawnshop.ui import strings as s

log = logging.getLogger("pawnshop")

LOCK_FILE = "pawnshop_open.lock"  # in the records folder, while a copy has it open
PRACTICE, REAL = "practice", "real"  # the practice icon (--sample) and the real one
KIND, SHOW = "kind", "show"  # what a second start asks the open copy
# The open copy may still be starting (its line opens a moment after its lock), and while it builds
# its main window it can't answer for a second or two (more on the shop laptop): a frozen copy is
# one that hasn't answered after this long.
CONNECT_MS = 10_000
ANSWER_MS = 10_000
RESTART_WAIT_MS = 30_000  # started again by itself (App size): the old copy is closing; it waits this long
# What a second start did instead of opening
BROUGHT_FORWARD, OTHER_OPEN, NOT_ANSWERING = "brought forward", "the other one is open", "not answering"


def line_name(folder: Path) -> str:
    """The open copy's private line: one for each records folder, a short name (on the Mac it is a
    file in the temporary folder, whose name has a length limit)."""
    key = os.path.normcase(str(Path(folder).resolve()))
    return "PawnShop-" + hashlib.sha256(key.encode("utf-8")).hexdigest()[:16]


def icon_name(kind: str) -> str:
    return s.ICON_PRACTICE if kind == PRACTICE else s.ICON_REAL


def bring_forward(window: QWidget | None) -> None:
    """The open window to the front: back from the taskbar if minimized (maximized again, as it opens)."""
    if window is None:
        return
    state = window.windowState()
    if state & Qt.WindowState.WindowMinimized:
        window.setWindowState((state & ~Qt.WindowState.WindowMinimized) | Qt.WindowState.WindowActive)
    window.show()
    window.raise_()
    window.activateWindow()


def allow_to_front(pid: int) -> None:
    """Windows lets only the program in front bring a window forward, else it only flashes the
    taskbar. This start was just opened from the icon, so it is in front: it lets the open copy."""
    if sys.platform == "win32":
        import ctypes

        ctypes.windll.user32.AllowSetForegroundWindow(pid)


class Held:
    """This copy has the records folder: its lock, and the line a second start calls."""

    def __init__(self, lock: QLockFile | None, folder: Path, kind: str):
        self.lock, self.folder, self.kind = lock, Path(folder), kind
        self.server: QLocalServer | None = None
        self.window: Callable[[], QWidget | None] = lambda: None

    def listen(self, window: Callable[[], QWidget | None]) -> bool:
        """Open the line (after the app object is made for good: App size may make it again).
        `window`: the window to bring forward then (the intro's, then the main window)."""
        self.window = window
        name = line_name(self.folder)
        QLocalServer.removeServer(name)  # one left by a copy that crashed: this copy has the lock, so none is in use
        server = QLocalServer()
        # This Windows user's only (on the Mac, it also replaces a line's file left by a crash)
        server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        if not server.listen(name):
            log.warning("The line for a second start could not open: %s", server.errorString())
            return False
        server.newConnection.connect(self._called)
        self.server = server
        return True

    def _called(self) -> None:
        while self.server is not None and self.server.hasPendingConnections():
            socket = self.server.nextPendingConnection()
            socket.readyRead.connect(lambda socket=socket: self._answer(socket))
            socket.disconnected.connect(socket.deleteLater)
            self._answer(socket)  # what came with the call itself

    def _answer(self, socket: QLocalSocket) -> None:
        if not socket.canReadLine():
            return
        asked = bytes(socket.readLine().data()).decode("ascii", "replace").strip()
        socket.write(f"{self.kind} {os.getpid()}\n".encode("ascii"))  # its answer first: the caller is waiting
        socket.flush()
        if asked == SHOW:
            bring_forward(self.window())
            log.info("The desktop icon was pressed again: the open window came to the front")
        socket.disconnectFromServer()

    def release(self) -> None:
        """The app is closing: the line closes and the lock goes (before it starts itself again)."""
        if self.server is not None:
            self.server.close()
            self.server = None
        if self.lock is not None:
            self.lock.unlock()
            self.lock = None


def _from_another_computer(lock: QLockFile, path: Path) -> bool:
    """The lock names another computer (the records folder was copied from one, with the lock of a
    copy that crashed there). Qt never clears such a lock by itself: its program can't be checked."""
    found = lock.getLockInfo()
    if not found:
        return False
    _, host, _ = found
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return False
    machine = lines[3] if len(lines) > 3 else ""
    ours = bytes(QSysInfo.machineUniqueId().data()).decode("utf-8", "replace")
    return host != QSysInfo.machineHostName() and machine != ours


def claim(folder: Path, kind: str, *, wait_ms: int = 0, tell: Callable[[str], None]) -> Held | str:
    """This copy's turn on the records in `folder`: Held, and it opens; or what happened instead
    (BROUGHT_FORWARD, OTHER_OPEN, NOT_ANSWERING), and it ends. `kind`: PRACTICE or REAL. `wait_ms`:
    started again by itself, how long it waits for the old copy to close. `tell`: shows a message."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / LOCK_FILE
    lock = QLockFile(str(path))
    lock.setStaleLockTime(0)  # never by its age: the open copy doesn't touch it while it runs
    if lock.tryLock(wait_ms):
        return Held(lock, folder, kind)
    if lock.error() == QLockFile.LockError.LockFailedError and _from_another_computer(lock, path):
        log.warning("A lock from another computer was cleared: %s", path)
        if lock.removeStaleLockFile() and lock.tryLock(0):
            return Held(lock, folder, kind)
    if lock.error() != QLockFile.LockError.LockFailedError:  # the folder can't be written: as before, without one
        log.warning("The app opens without its lock (%s): %s", lock.error().name, path)
        return Held(None, folder, kind)
    return second_start(folder, kind, tell)


def ask(name: str, what: str) -> str | None:
    """One question on the open copy's line, and its answer; None if it can't be reached or doesn't answer."""
    end = time.monotonic() + CONNECT_MS / 1000
    while True:
        socket = QLocalSocket()
        socket.connectToServer(name)
        if socket.waitForConnected(200):
            break
        socket.abort()
        if time.monotonic() >= end:
            return None
        time.sleep(0.2)
    socket.write(f"{what}\n".encode("ascii"))
    socket.flush()
    end = time.monotonic() + ANSWER_MS / 1000
    while not socket.canReadLine():
        left = int((end - time.monotonic()) * 1000)
        if left <= 0 or not socket.waitForReadyRead(left):
            socket.abort()
            return None
    answer = bytes(socket.readLine().data()).decode("ascii", "replace").strip()
    socket.disconnectFromServer()
    return answer


def second_start(folder: Path, kind: str, tell: Callable[[str], None]) -> str:
    """Another copy has these records open: it comes to the front, and this start opens nothing."""
    name = line_name(folder)
    answer = ask(name, KIND)
    if answer is None:
        log.warning("Pawn Shop was started again, but the open copy isn't answering: nothing opened")
        tell(s.ALREADY_OPEN_NOT_ANSWERING)
        return NOT_ANSWERING
    their_kind, _, pid = answer.partition(" ")
    if their_kind != kind:  # the practice app and the real one: one at a time (14 Dec 2026)
        tell(s.OTHER_COPY_OPEN.format(open=icon_name(their_kind), wanted=icon_name(kind)))
    if pid.isdigit():
        allow_to_front(int(pid))
    ask(name, SHOW)  # after the message, so it doesn't go behind the window
    return BROUGHT_FORWARD if their_kind == kind else OTHER_OPEN
