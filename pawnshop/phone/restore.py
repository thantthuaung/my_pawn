# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""A PC restored from the boss's phone (spec 6.12, Boss OK 0.3.0, stage 5). No Qt here.

Admin → Backup → Restore from the boss's phone shows a QR code with a one-time code (10
minutes) and the laptop key's pin: the phone trusts only this PC, and this PC takes a copy only
from the phone that scanned its screen. The boss picks a copy on the phone (the newest, the one
before the last refresh, or a nightly one) and confirms with the fingerprint: the phone's key
signs the code and the copy's fingerprint. The copy comes over the phone link and is built in a
separate file and checked (live_copy.build_restore) while the phone waits. Nothing is replaced
until the PC's own Yes, restore; then the phone is added to this PC, and its answer tells it so.

The states, as the phone and Admin see them: waiting (for the phone) → checking → ready (Admin
asks) → restored; or failed (the copy didn't pass, nothing changed), or cancelled (on the PC or
the phone).
"""
from __future__ import annotations

import logging
import secrets
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path
from typing import BinaryIO

from pawnshop.live_copy import CopyError, Restorable
from pawnshop.phone.signin import SigninError, app_key, signed_by

log = logging.getLogger("pawnshop")

CODE_SECONDS = 10 * 60  # how long the QR code waits for the phone
LARGEST_COPY = 1024 * 1024 * 1024  # bytes: a copy larger than this is refused (a shop's is a few MB)
WAITING, CHECKING, READY, RESTORED, FAILED, CANCELLED = "waiting", "checking", "ready", "restored", "failed", "cancelled"
KINDS = ("newest", "before-refresh", "nightly")  # which of the phone's copies it sent


def restore_message(code: str, fingerprint: str) -> bytes:
    """What the phone's key signs to send its copy: this PC's one-time code and the copy's fingerprint."""
    return f"boss-ok:restore:{code}:{fingerprint}".encode()


@dataclass(frozen=True)
class Session:
    code: str
    started: float  # the clock's seconds
    state: str = WAITING
    phone: str = ""  # the phone's name, as it said it
    key: str = ""  # its key (added to this PC once restored)
    kind: str = ""  # newest, before-refresh or nightly
    made: str = ""  # the copy's time, by the phone ("2026-11-20 14:14:00")
    info: Restorable | None = None  # the copy, built and checked
    built: Path | None = None  # where it was built
    problem: str = ""  # why it failed
    by_phone: bool = False  # cancelled on the phone
    token: str = ""  # once restored: the phone's token on this PC
    computer: str = ""


class PhoneRestore:
    """One restore from a phone at a time (a new QR code ends the one before)."""

    def __init__(self, folder: Callable[[], Path], check: Callable[[Path, Path], Restorable],
                 clock: Callable[[], float] = time.monotonic, now: Callable[[], datetime] = datetime.now):
        """`folder`: where the copy is received and built (the backups folder); `check`: builds and
        checks it (live_copy.build_restore, and that it may replace these records)."""
        self.folder, self.check, self.clock, self.now = folder, check, clock, now
        self.lock = threading.Lock()
        self._session: Session | None = None
        self._ticket = ""  # the phone's own secret for its answer (its token comes only to it)
        self._received: Path | None = None

    # ------------------------------------------------------------ the PC (Admin)

    def start(self) -> str:
        """A new one-time code for the QR code; any restore before it ends."""
        self.cancel()
        code = secrets.token_urlsafe(16)
        with self.lock:
            self._session = Session(code, self.clock())
            self._ticket = ""
        log.info("Restore from a phone: QR shown")
        return code

    def session(self) -> Session | None:
        """As it is now (Admin shows it). Waiting too long: cancelled."""
        with self.lock:
            s = self._session
            if s is not None and s.state == WAITING and self.clock() - s.started > CODE_SECONDS:
                self._session = s = replace(s, state=CANCELLED, problem="time")
            return s

    def cancel(self, code: str | None = None, by_phone: bool = False) -> None:
        """On the PC (Admin left, Cancel) or on the phone: nothing is restored, the files go."""
        with self.lock:
            s = self._session
            if s is None or (code is not None and code != s.code):
                return
            if s.state not in (RESTORED, FAILED, CANCELLED):
                self._session = replace(s, state=CANCELLED, by_phone=by_phone)
        self._clean()

    def restored(self, token: str, computer: str) -> None:
        """The records were replaced and the phone added: its next answer gives it its token."""
        with self.lock:
            if self._session is not None:
                self._session = replace(self._session, state=RESTORED, token=token, computer=computer)
        self._clean()

    def failed(self, problem: str) -> None:
        problem = problem.strip().rstrip(".")  # the PC and the phone each end it with their own words
        with self.lock:
            if self._session is not None:
                self._session = replace(self._session, state=FAILED, problem=problem)
        self._clean()

    def end(self) -> None:
        """Admin is done with it (left the page): forgotten, unless restored: then the phone may
        still be waiting for its answer (its token), until the next QR code."""
        self.cancel()
        with self.lock:
            if self._session is not None and self._session.state != RESTORED:
                self._session = None

    def _clean(self) -> None:
        """The received copy and the database built from it go (once restored, the records are in use)."""
        with self.lock:
            files = [self._received, self._session.built if self._session else None]
            self._received = None
        for path in files:
            if path is not None:
                for extra in ("", ".part"):
                    path.with_name(path.name + extra).unlink(missing_ok=True)

    # ------------------------------------------------------------ the phone (the phone link)

    def receive(self, code: str, phone: str, key: str, proof: str, ticket: str, kind: str, made: str,
                body: BinaryIO, length: int) -> None:
        """The phone's copy (gzip, `length` bytes): saved, then built and checked in the background.
        Raises SigninError (the phone shows why) for a wrong or old code, a second copy, too much data."""
        if not 0 < length <= LARGEST_COPY:
            raise SigninError("The copy is too large or empty")
        if kind not in KINDS or not ticket or len(ticket) > 100:
            raise SigninError("Bad request: which copy, or the ticket")
        app_key(key)  # readable, and the right kind
        try:  # the copy's time, as the phone says it: shown on the PC only if it is one
            made = datetime.fromisoformat(made[:19]).isoformat(sep=" ", timespec="seconds")
        except ValueError:
            made = ""
        with self.lock:
            s = self._session
            if s is None or s.code != code or s.state != WAITING or self.clock() - s.started > CODE_SECONDS:
                raise SigninError("This code has run out or was used. Show a new QR code on the PC.")
            stamp = self.now().strftime("%Y-%m-%d_%H%M%S")
            folder = self.folder()
            self._received = folder / f"from_phone_{stamp}.copy.gz"
            built = folder / f"from_phone_{stamp}.db"
            self._session = replace(s, state=CHECKING, phone=phone.strip()[:40] or "Boss's phone", key=key,
                                    kind=kind, made=made, built=built)
            self._ticket = ticket
            received = self._received
        try:
            folder.mkdir(parents=True, exist_ok=True)
            with open(received, "wb") as out:
                left = length
                while left:
                    chunk = body.read(min(left, 1 << 20))
                    if not chunk:
                        raise OSError("the copy was cut short on the way")
                    out.write(chunk)
                    left -= len(chunk)
        except OSError as error:
            self.failed(f"the copy didn't arrive whole ({error})")
            raise SigninError("The copy didn't arrive whole. Try again.") from error
        threading.Thread(target=self._build, args=(code, proof, received, built), name="restore-check",
                         daemon=True).start()

    def _build(self, code: str, proof: str, received: Path, built: Path) -> None:
        try:
            info = self.check(received, built)
        except CopyError as error:
            log.warning("Restore from a phone: the copy was refused: %s", error)
            self.failed(str(error))
            return
        except Exception as error:  # noqa: BLE001 - anything else: refused too, and in the log
            log.error("Restore from a phone: the copy could not be checked", exc_info=True)
            self.failed(f"it could not be checked ({error})")
            return
        with self.lock:
            s = self._session
            if s is None or s.code != code or s.state != CHECKING:
                return  # cancelled meanwhile
            key = s.key
        if not signed_by(key, proof, restore_message(code, info.fingerprint)):
            self.failed("the phone's key did not sign this copy")
            return
        with self.lock:
            s = self._session
            if s is not None and s.code == code and s.state == CHECKING:
                self._session = replace(s, state=READY, info=info)
                return
        self._clean()  # cancelled while it was being checked

    def answer(self, code: str, ticket: str) -> dict:
        """What the phone sees while it waits; once restored, its token (only to the phone that sent the copy)."""
        s = self.session()
        if s is None or s.code != code:
            raise SigninError("This code has run out or was used. Show a new QR code on the PC.")
        data = {"state": s.state, "problem": s.problem, "computer": s.computer}
        if s.state == RESTORED and self._ticket and secrets.compare_digest(ticket, self._ticket):
            data["token"] = s.token
        return data
