# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""The boss's phones in the app (spec 6.12): the sign-in rules (pawnshop.phone.signin) on
the app's database, and the phone page's server.

The phone page runs while the app is open once a phone is added, and while Admin →
Boss's phones needs it (adding a phone, Check); it stops at once when the last phone is
removed. The certificate download (port 8080) runs only while Admin shows its QR code.
Until a phone is added, nothing else changes: the password is typed on the PC, as before.
"""
from __future__ import annotations

import logging
import socket
import ssl
import time
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from pawnshop.phone import certs as phone_certs
from pawnshop.phone.app_storage import RepoStorage
from pawnshop.phone.certs import Certs
from pawnshop.phone.signin import CERT_PORT, Phone, Signin, SigninError, check_address, check_name
from pawnshop.phone.web import Server, certificate_server, phone_server
from pawnshop.ui import strings as s
from pawnshop.ui.qr import lan_addresses

log = logging.getLogger("pawnshop")

PROBE_SECONDS = 3


@dataclass(frozen=True)
class NameCheck:
    """What Admin's Check found for a name, on this laptop."""

    name: str
    found: tuple[str, ...]  # the addresses the name gives here (none: not found)
    mine: tuple[str, ...]  # this laptop's addresses now
    answered: bool  # the phone page answered there, with the shop certificate
    error: str = ""

    @property
    def here(self) -> str | None:
        """The address the name gives that is this laptop's, if any."""
        return next((ip for ip in self.found if ip in self.mine), None)


def resolve(name: str) -> list[str]:
    """The IPv4 addresses a name gives on this computer (the router's names, .local, hosts)."""
    found = socket.getaddrinfo(name, None, family=socket.AF_INET, type=socket.SOCK_STREAM)
    return list(dict.fromkeys(item[4][0] for item in found))


def probe(address: str, port: int, name: str, ca_pem: str) -> None:
    """Asks the phone page at `address` for its icon, as `name`: raises unless this app's
    server answers there with a certificate from the shop's own authority."""
    context = ssl.create_default_context(cadata=ca_pem)
    context.check_hostname = False  # a name not saved yet is not in the certificate yet
    with socket.create_connection((address, port), timeout=PROBE_SECONDS) as raw:
        with context.wrap_socket(raw, server_hostname=name) as tls:
            tls.sendall(f"GET /icon.svg HTTP/1.1\r\nHost: {name}:{port}\r\nConnection: close\r\n\r\n".encode())
            status = tls.recv(64).split(b"\r\n")[0]
    if b" 200" not in status:
        raise OSError(f"it answered {status.decode(errors='replace')}")


class PhoneService:
    def __init__(
        self,
        db_path: Path,
        now: Callable[[], datetime] = datetime.now,
        *,
        host: str = "0.0.0.0",
        port: int | None = None,
        cert_port: int = CERT_PORT,
        clock: Callable[[], float] = time.monotonic,
        new_password_problem: Callable[[str, str], str | None] | None = None,
        password_reason: Callable[[str], str] = s.password_changed_on_phone,
        resolve: Callable[[str], list[str]] = resolve,
        addresses: Callable[[], list[str]] = lan_addresses,
    ):
        """`host`, `port`, `cert_port`: where the servers listen (the tests: 127.0.0.1 and
        0, a free port; port None: the one in the settings)."""
        self.storage = RepoStorage(db_path, now, password_reason)
        self.now, self.clock = now, clock
        self.host, self.port, self.cert_port = host, port, cert_port
        self.new_password_problem = new_password_problem
        self.resolve, self.addresses = resolve, addresses
        self.signin = Signin(self.storage, clock=clock, now=now)
        self.server: Server | None = None
        self.cert_server: Server | None = None
        self.error = ""  # why the phone page could not start
        self.checks = ThreadPoolExecutor(max_workers=1, thread_name_prefix="check a name")
        self.closed = False

    # ------------------------------------------------------------ state

    def has_phones(self) -> bool:
        """Until a phone is added, nothing changes: the password on the PC, as before."""
        return bool(self.signin.phones)

    @property
    def running(self) -> bool:
        return self.server is not None

    def certs(self) -> Certs:
        """The shop certificate authority and the laptop's certificate, made (again) only when needed."""
        settings = self.signin.settings
        return phone_certs.ensure(self.storage.load_pem, self.storage.save_pem, settings.names,
                                  settings.address or None)

    # ------------------------------------------------------------ the phone page

    def start(self) -> bool:
        """The phone page, if it is not running yet. False (and `error`) if it can't start."""
        if self.server is not None:
            return True
        try:
            self.server = phone_server(self.signin, self.certs(), port=self.port, host=self.host,
                                       new_password_problem=self.new_password_problem)
        except (OSError, ssl.SSLError, ValueError) as error:
            self.error = getattr(error, "strerror", None) or str(error)
            log.error("The phone page could not start: %s", error)
            return False
        if self.port == 0:  # the tests' free port: the pages' own addresses use it
            self.signin.settings.port = self.server.port
        self.error = ""
        log.info("The phone page is running on port %s", self.server.port)
        return True

    def stop(self) -> None:
        """The phone page stops (the last phone was removed: nothing may open it now)."""
        if self.server is not None:
            self.server.stop()
            self.server = None
            log.info("The phone page stopped: no phone is added")

    def remove_phone(self, phone_id: str) -> Phone:
        """At once: its token opens nothing any more; with no phone left, the page stops too."""
        phone = self.signin.remove_phone(phone_id)
        if not self.has_phones():
            self.stop()
        return phone

    def add_url(self, code: str) -> str:
        """Admin's Add a phone QR code, for both ways: the phone's camera opens it in Chrome
        (the web page); the Boss OK app reads, after the #, the laptop key's pin, the
        laptop's addresses and the port (PHONE_APP_PLAN.md). The part after # never
        leaves the phone."""
        settings = self.signin.settings
        addresses = list(dict.fromkeys([*([settings.address] if settings.address else []), *self.addresses()]))
        return (f"{settings.qr_origin}/add/{code}#boss-ok&k={self.certs().laptop_pin}"
                f"&a={','.join(addresses)}&p={settings.port}")

    def start_if_phones(self) -> None:
        """When the app starts: the phone page runs once a phone is added."""
        if self.has_phones():
            self.start()

    def restart(self) -> None:
        """After the name, the address or the port changed: the new certificate and port."""
        if self.server is not None:
            self.server.stop()
            self.server = None
            self.start()
        if self.cert_server is not None:
            self.hide_certificate()

    def close(self) -> None:
        """The app is closing: what still waits is cancelled (logged); the servers stop."""
        if self.closed:
            return
        self.closed = True
        try:
            self.signin.cancel_all()
        finally:
            for server in (self.server, self.cert_server):
                if server is not None:
                    server.stop()
            self.server = self.cert_server = None
            self.checks.shutdown(wait=False, cancel_futures=True)
            self.storage.close()

    def reload(self) -> None:
        """After a restore: the phones and settings as they are now in the database."""
        self.signin.cancel_all()
        self.signin = Signin(self.storage, clock=self.clock, now=self.now)
        if self.server is not None:
            self.server.stop()
            self.server = None
        if self.cert_server is not None:
            self.hide_certificate()
        self.start_if_phones()

    # ------------------------------------------------------------ the shop certificate (port 8080)

    def certificate_address(self) -> str:
        """Where a phone that does not trust the shop yet downloads it: plain HTTP, at the
        laptop's address (a name may not be found yet on a new phone)."""
        mine = self.addresses()
        host = self.signin.settings.address or (mine[0] if mine else self.signin.settings.name)
        port = self.cert_server.port if self.cert_server is not None else self.cert_port
        return f"http://{host}" + ("" if port == 80 else f":{port}") + "/"

    def show_certificate(self) -> Certs:
        """Starts the download (only while its QR shows). Raises OSError if the port is taken."""
        certs = self.certs()
        if self.cert_server is None:
            self.cert_server = certificate_server(self.signin, certs, self.cert_port, host=self.host)
        return certs

    def hide_certificate(self) -> None:
        if self.cert_server is not None:
            self.cert_server.stop()
            self.cert_server = None

    # ------------------------------------------------------------ settings (Admin)

    def save_settings(self, name: str, address: str, port: int, *, use_address: bool, discoverable: bool) -> bool:
        """Admin → Boss's phones → Save. True if the shop certificate authority was made
        again (each phone must install it again). Raises SigninError for a bad value."""
        name, address = check_name(name), check_address(address)
        before = self.storage.load_pem("ca")
        if use_address and not address:
            raise SigninError("Set the laptop's fixed address first")
        signin = self.signin
        changed = (name, address, port) != (signin.settings.name, signin.settings.address, signin.settings.port)
        if name != signin.settings.name:
            signin.use_name(name)
        if address != signin.settings.address:
            signin.use_address(address)
        if (use_address, discoverable, port) != (signin.settings.use_address, signin.settings.discoverable,
                                                 signin.settings.port):
            signin.set_options(use_address=use_address, discoverable=discoverable, port=port)
        if changed:
            self.certs()
            self.restart()
        return before is not None and self.storage.load_pem("ca") != before

    def new_authority_needed(self, name: str, address: str) -> bool:
        """Would saving these make a new shop certificate authority (the phones install it again)?"""
        try:
            name, address = check_name(name), check_address(address)
        except SigninError:
            return False
        names = list(dict.fromkeys([name, *self.signin.settings.names]))
        return phone_certs.needs_new_authority(self.storage.load_pem("ca"), names, address or None)

    # ------------------------------------------------------------ Check (Admin)

    def check(self, name: str) -> Future:
        """In the background (finding a name can take seconds): a Future of a NameCheck."""
        name = check_name(name)
        port = self.signin.settings.port
        self.start()
        ca = self.storage.load_pem("ca") or ""
        server_port = self.server.port if self.server is not None else port
        return self.checks.submit(self._check, name, server_port, ca)

    def _check(self, name: str, port: int, ca: str) -> NameCheck:
        mine = tuple(self.addresses())
        try:
            found = tuple(self.resolve(name))
        except OSError as error:
            return NameCheck(name, (), mine, False, str(error))
        target = next((ip for ip in found if ip in mine), None)
        if target is None:
            return NameCheck(name, found, mine, False)
        try:
            probe(target, port, name, ca)
        except (OSError, ssl.SSLError) as error:
            return NameCheck(name, found, mine, False, getattr(error, "strerror", None) or str(error))
        return NameCheck(name, found, mine, True)
