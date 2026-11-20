# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""The boss's phones in the app (spec 6.12): the rules (pawnshop.phone.signin) on the
app's database, and the phone link the Boss OK app talks to.

The phone link runs while the app is open once a phone is added, and while Admin →
Boss's phones adds one; it stops at once when the last phone is removed. Until a phone
is added, nothing else changes: the password is typed on the PC, as before.
"""
from __future__ import annotations

import logging
import sqlite3
import ssl
import time
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from pawnshop.phone import certs as phone_certs
from pawnshop.phone.app_storage import RepoStorage
from pawnshop.phone.certs import Certs
from pawnshop.phone.signin import Phone, Signin
from pawnshop.phone.web import Server, phone_server
from pawnshop.ui import strings as s
from pawnshop.ui.qr import lan_addresses

log = logging.getLogger("pawnshop")
CLOSE_SECONDS = 3.0  # as the app closes, how long it waits for the phones' answers to go out
CONFIRM_SECONDS = 1.5  # ... and for a phone sent a closing summary to say it has it
LAST_ANSWERS_SECONDS = 0.5


class PhoneService:
    def __init__(
        self,
        db_path: Path,
        now: Callable[[], datetime] = datetime.now,
        *,
        host: str = "0.0.0.0",
        port: int | None = None,
        clock: Callable[[], float] = time.monotonic,
        new_password_problem: Callable[[str, str], str | None] | None = None,
        password_reason: Callable[[str], str] = s.password_changed_on_phone,
        addresses: Callable[[], list[str]] = lan_addresses,
    ):
        """`host`, `port`: where the phone link listens (the tests: 127.0.0.1 and 0, a free
        port; port None: the one in the settings)."""
        self.storage = RepoStorage(db_path, now, password_reason)
        self.now, self.clock = now, clock
        self.host, self.port = host, port
        self.new_password_problem = new_password_problem
        self.addresses = addresses
        self.signin = Signin(self.storage, clock=clock, now=now)
        self.server: Server | None = None
        self.error = ""  # why the phone link could not start
        self.closed = False

    # ------------------------------------------------------------ state

    def has_phones(self) -> bool:
        """Until a phone is added, nothing changes: the password on the PC, as before."""
        return bool(self.signin.phones)

    @property
    def running(self) -> bool:
        return self.server is not None

    @property
    def listening_port(self) -> int:
        """The port the phone link answers on (the setting; the tests' free port)."""
        return self.server.port if self.server is not None else self.signin.settings.port

    def certs(self) -> Certs:
        """The laptop's key (kept) and its certificate, made again only when needed."""
        return phone_certs.ensure(self.storage.load_pem, self.storage.save_pem)

    # ------------------------------------------------------------ the phone link

    def start(self) -> bool:
        """The phone link, if it is not running yet. False (and `error`) if it can't start."""
        if self.server is not None:
            return True
        try:
            self.server = phone_server(self.signin, self.certs(), port=self.port, host=self.host,
                                       new_password_problem=self.new_password_problem)
        except (OSError, ssl.SSLError, ValueError) as error:
            self.error = getattr(error, "strerror", None) or str(error)
            log.error("The phone link could not start: %s", error)
            return False
        self.error = ""
        log.info("The phone link is running on port %s", self.server.port)
        return True

    def stop(self) -> None:
        """The phone link stops (the last phone was removed: nothing may reach it now)."""
        if self.server is not None:
            self.server.stop()
            self.server = None
            log.info("The phone link stopped: no phone is added")

    def remove_phone(self, phone_id: str) -> Phone:
        """At once: its token opens nothing any more; with no phone left, the link stops too."""
        phone = self.signin.remove_phone(phone_id)
        if not self.has_phones():
            self.stop()
        return phone

    def add_url(self, code: str) -> str:
        """Admin's Add a phone QR code, for the Boss OK app: the one-time code, then, after
        the #, the laptop key's pin, this laptop's addresses and the port (PHONE_APP_PLAN.md).
        The app finds the laptop at those addresses, else anywhere on the Wi-Fi."""
        addresses = self.addresses()
        port = self.listening_port
        host = addresses[0] if addresses else "localhost"
        return (f"https://{host}:{port}/add/{code}#boss-ok&k={self.certs().laptop_pin}"
                f"&a={','.join(addresses)}&p={port}")

    def start_if_phones(self) -> None:
        """When the app starts: the phone link runs once a phone is added; change numbers older
        than 30 days go (a phone that far behind takes a fresh full copy)."""
        if self.has_phones():
            try:
                self.storage.copy_prune()
            except sqlite3.Error:
                log.error("Old change numbers could not be cleared", exc_info=True)
            self.start()

    def set_port(self, port: int) -> None:
        """Admin → Boss's phones → Save: the new port, and the link on it. Raises SigninError
        for a bad one."""
        self.signin.set_port(port)
        if self.server is not None:
            self.server.stop()
            self.server = None
            self.start()

    def close(self) -> None:
        """The app is closing: what still waits is cancelled (logged); the phones waiting are
        answered (with a closing summary made as it closes, 0.2.4), up to a few seconds; the
        link stops; then nothing more reads the database."""
        if self.closed:
            return
        self.closed = True
        try:
            self.signin.cancel_all()
            self.signin.answer_waits(CLOSE_SECONDS)
            self.signin.wait_for_summaries(CONFIRM_SECONDS)
        finally:
            try:
                if self.server is not None:
                    self.server.stop()
                    self.signin.answer_waits(LAST_ANSWERS_SECONDS)  # any that came in meanwhile
                self.signin.log_unconfirmed()
            finally:
                self.server = None
                self.storage.close()

    def reload(self) -> None:
        """After a restore: the phones and settings as they are now in the database."""
        self.signin.cancel_all()
        self.signin = Signin(self.storage, clock=self.clock, now=self.now)
        if self.server is not None:
            self.server.stop()
            self.server = None
        self.start_if_phones()
