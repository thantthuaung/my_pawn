# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""The rules of the boss's phone sign-in (PHONE_SIGNIN_PLAN.md), with no network and no Qt:
the server and the PC window both call these, and the tests too.

- A phone is added with the test password once and a one-time code (the QR on the PC),
  then its passkey. It gets a token of its own (a cookie): that token says which phone
  it is, even if the passkeys sync between the boss's phones through Google.
- A request (an action waiting for the boss) is single-use and lasts 60 seconds. Only a
  registered phone sees it. Approving needs that phone's token and its passkey, with user
  verification (fingerprint, face or the phone's screen lock), for that one request's
  challenge, so the check can't be used for another action. Or the password, on the
  phone or (the backup) on the PC: 5 wrong tries, then a 1-minute wait.
- Everything goes in the log.
"""
from __future__ import annotations

import hashlib
import json
import re
import secrets
import socket
import threading
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path

import webauthn
from webauthn.helpers import base64url_to_bytes, bytes_to_base64url
from webauthn.helpers.structs import (
    AuthenticatorAttachment,
    AuthenticatorSelectionCriteria,
    PublicKeyCredentialDescriptor,
    ResidentKeyRequirement,
    UserVerificationRequirement,
)

from pawnshop import security

REQUEST_SECONDS = 60
ADD_CODE_SECONDS = 5 * 60
WRONG_TRIES = 5  # wrong passwords in a row, then a wait
WAIT_SECONDS = 60
NAME_PATTERN = re.compile(r"^(?=.{1,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)(\.[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)+$")
DEFAULT_PORT = 8443
CERT_PORT = 8080


class SigninError(Exception):
    """Refused: the message says why (the phone page shows it)."""


class NotAPhone(SigninError):
    """The browser has no token of a registered phone (or it was removed)."""


class Waiting(SigninError):
    """Too many wrong passwords: wait."""

    def __init__(self, seconds: int):
        super().__init__(f"Too many wrong passwords. Wait {seconds} seconds.")
        self.seconds = seconds


@dataclass
class Phone:
    id: str
    name: str
    added: str
    credential_id: str  # base64url
    public_key: str  # base64url (COSE)
    sign_count: int
    token_hash: str
    user_id: str  # base64url: a different one for each phone, so a new passkey never replaces another's
    last_used: str | None = None


@dataclass
class Request:
    id: str
    action: str
    computer: str
    started: float  # the clock's seconds
    challenge: bytes
    status: str = "waiting"  # approved, refused, expired, cancelled
    how: str = ""  # passkey / password on the phone / password on the PC
    by: str = ""  # which phone


@dataclass
class _Adding:
    code: str
    started: float
    challenge: bytes | None = None
    name: str = ""
    user_id: bytes = b""


@dataclass
class Settings:
    names: list[str]  # the names the certificate may carry: one is tried at a time
    name: str  # the one in use
    port: int = DEFAULT_PORT
    discoverable: bool = False  # ask for a discoverable passkey (try this if the other fails)

    @property
    def origin(self) -> str:
        return f"https://{self.name}" + ("" if self.port == 443 else f":{self.port}")


def computer_name() -> str:
    return socket.gethostname().split(".")[0]


def default_names() -> list[str]:
    """Names to try (PHONE_SIGNIN_PLAN.md): the router's, and this computer's own .local name."""
    own = f"{computer_name().lower()}.local"
    names = ["pawnshop.lan", "pawnshop.home", "pawnshop.local", own]
    return list(dict.fromkeys(name for name in names if NAME_PATTERN.match(name)))


def check_name(name: str) -> str:
    name = name.strip().lower().rstrip(".")
    if not NAME_PATTERN.match(name):
        raise SigninError(f"“{name}” is not a usable name: letters, digits and dashes, with at least one dot")
    return name


class Gate:
    """The password: 5 wrong tries in a row, then a 1-minute wait. Shared by the phone page and the PC."""

    def __init__(self, clock: Callable[[], float]):
        self.clock = clock
        self.wrong = 0
        self.until = 0.0

    def left(self) -> int:
        return max(0, int(self.until - self.clock() + 0.999))

    def check(self, ok: bool) -> bool:
        """Count one try (`ok`: the password was right). Raises Waiting while the wait lasts."""
        if self.left():
            raise Waiting(self.left())
        if ok:
            self.wrong = 0
            return True
        self.wrong += 1
        if self.wrong >= WRONG_TRIES:
            self.wrong = 0
            self.until = self.clock() + WAIT_SECONDS
        return False


class Signin:
    def __init__(self, folder: Path, clock: Callable[[], float] = time.monotonic,
                 now: Callable[[], datetime] = datetime.now):
        self.folder, self.clock, self.now = folder, clock, now
        self.lock = threading.RLock()
        self.gate = Gate(clock)
        self.requests: dict[str, Request] = {}
        self.adding: dict[str, _Adding] = {}
        self.log_lines: list[dict] = []
        self.settings = self._load_settings()
        self.phones: list[Phone] = [Phone(**p) for p in self._read("phones.json", [])]
        self._password = self._read("password.json", None)
        self.computer = computer_name()

    # ------------------------------------------------------------ files

    def _read(self, name: str, default: object) -> object:
        path = self.folder / name
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default

    def _write(self, name: str, data: object) -> None:
        path = self.folder / name
        temporary = path.with_name(name + ".part")
        temporary.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        temporary.replace(path)

    def _load_settings(self) -> Settings:
        data = self._read("settings.json", None)
        if data is None:
            names = default_names()
            return Settings(names=names, name=names[0])
        return Settings(**data)

    def save_settings(self) -> None:
        self._write("settings.json", asdict(self.settings))

    def _save_phones(self) -> None:
        self._write("phones.json", [asdict(phone) for phone in self.phones])

    def log(self, event: str, **details: object) -> None:
        line = {"at": self.now().isoformat(sep=" ", timespec="seconds"), "event": event, **details}
        with self.lock:
            self.log_lines.append(line)
            with (self.folder / "log.jsonl").open("a", encoding="utf-8") as out:
                out.write(json.dumps(line, ensure_ascii=False) + "\n")

    # ------------------------------------------------------------ the name and the test password

    def use_name(self, name: str) -> bool:
        """Use `name` from now on. True if the certificate authority must be made again
        (a name it may not vouch for): the phones must then install it again."""
        name = check_name(name)
        with self.lock:
            new_authority = name not in self.settings.names
            if new_authority:
                self.settings.names.append(name)
            self.settings.name = name
            self.save_settings()
        self.log("name", name=name, new_certificate=new_authority)
        return new_authority

    @property
    def has_password(self) -> bool:
        return self._password is not None

    def set_password(self, password: str) -> None:
        """The test's own password (not the shop's)."""
        if len(password) < 4:
            raise SigninError("Use at least 4 characters")
        digest, salt = security.hash_password(password)
        self._password = {"hash": digest, "salt": salt}
        self._write("password.json", self._password)
        self.log("test password set")

    def _password_ok(self, password: str, where: str, action: str = "") -> None:
        """Checks the test password against the 5-tries limit; logs every wrong try."""
        if self._password is None:
            raise SigninError("No test password yet")
        ok = security.check_password(password, self._password["hash"], self._password["salt"])
        try:
            right = self.gate.check(ok)
        except Waiting:
            self.log("password refused: waiting", where=where, action=action, seconds=self.gate.left())
            raise
        if not right:
            self.log("wrong password", where=where, action=action)
            if self.gate.left():  # that was the 5th wrong try in a row
                raise Waiting(self.gate.left())
            raise SigninError("That is not the password. Try again.")

    # ------------------------------------------------------------ phones

    def start_adding(self, password: str) -> str:
        """The password once, then a one-time code for the QR (5 minutes)."""
        with self.lock:
            self._password_ok(password, "PC", "add a phone")
            code = secrets.token_urlsafe(16)
            self.adding = {code: _Adding(code, self.clock())}  # only the newest QR works
        self.log("add a phone: QR shown")
        return code

    def _adding(self, code: str) -> _Adding:
        adding = self.adding.get(code)
        if adding is None or self.clock() - adding.started > ADD_CODE_SECONDS:
            raise SigninError("This code has run out or was used. Show a new QR on the PC.")
        return adding

    def add_options(self, code: str, phone_name: str) -> str:
        """The passkey to make on the phone (JSON for navigator.credentials.create)."""
        phone_name = phone_name.strip()[:40] or "Boss's phone"
        with self.lock:
            adding = self._adding(code)
            adding.name = phone_name
            adding.user_id = secrets.token_bytes(16)
            options = webauthn.generate_registration_options(
                rp_id=self.settings.name,
                rp_name="Pawn shop",
                user_id=adding.user_id,
                user_name=f"boss-{phone_name}",
                user_display_name=f"Boss · {phone_name}",
                timeout=120_000,
                authenticator_selection=AuthenticatorSelectionCriteria(
                    authenticator_attachment=AuthenticatorAttachment.PLATFORM,
                    resident_key=(
                        ResidentKeyRequirement.REQUIRED if self.settings.discoverable
                        else ResidentKeyRequirement.DISCOURAGED
                    ),
                    require_resident_key=self.settings.discoverable,
                    user_verification=UserVerificationRequirement.REQUIRED,
                ),
                exclude_credentials=[
                    PublicKeyCredentialDescriptor(id=base64url_to_bytes(phone.credential_id)) for phone in self.phones
                ],
            )
            adding.challenge = options.challenge
            return webauthn.options_to_json(options)

    def finish_adding(self, code: str, credential: dict | str, origin: str) -> tuple[Phone, str]:
        """Checks the new passkey; the phone, and its token (the phone keeps it as a cookie)."""
        with self.lock:
            adding = self._adding(code)
            if adding.challenge is None:
                raise SigninError("Start again on the phone")
            try:
                verified = webauthn.verify_registration_response(
                    credential=credential,
                    expected_challenge=adding.challenge,
                    expected_rp_id=self.settings.name,
                    expected_origin=self.settings.origin,
                    require_user_verification=True,
                )
            except Exception as error:  # noqa: BLE001 - the library's own errors: refused
                self.log("add a phone: refused", reason=str(error))
                raise SigninError(f"The passkey was not accepted: {error}") from error
            del self.adding[code]  # the code is used
            token = secrets.token_urlsafe(32)
            phone = Phone(
                id=secrets.token_hex(4),
                name=adding.name,
                added=self.now().isoformat(sep=" ", timespec="seconds"),
                credential_id=bytes_to_base64url(verified.credential_id),
                public_key=bytes_to_base64url(verified.credential_public_key),
                sign_count=verified.sign_count,
                token_hash=hashlib.sha256(token.encode()).hexdigest(),
                user_id=bytes_to_base64url(adding.user_id),
            )
            self.phones.append(phone)
            self._save_phones()
        self.log("phone added", phone=phone.name, origin=origin, discoverable=self.settings.discoverable)
        return phone, token

    def phone_for(self, token: str | None) -> Phone:
        if token:
            digest = hashlib.sha256(token.encode()).hexdigest()
            for phone in self.phones:
                if secrets.compare_digest(phone.token_hash, digest):
                    return phone
        raise NotAPhone("This phone is not added. On the PC: Add a phone, then scan its QR code.")

    def remove_phone(self, phone_id: str) -> None:
        """At once: its token opens nothing any more."""
        with self.lock:
            phone = next(p for p in self.phones if p.id == phone_id)
            self.phones.remove(phone)
            self._save_phones()
        self.log("phone removed", phone=phone.name)

    # ------------------------------------------------------------ requests

    def ask(self, action: str) -> Request:
        """The PC asks the boss: a new request (an older one still waiting is cancelled)."""
        with self.lock:
            for old in self.requests.values():
                if old.status == "waiting":
                    self._finish(old, "cancelled")
            request = Request(secrets.token_urlsafe(12), action, self.computer, self.clock(), secrets.token_bytes(32))
            self.requests[request.id] = request
        self.log("request", action=action, request=request.id)
        return request

    def seconds_left(self, request: Request) -> int:
        return max(0, int(request.started + REQUEST_SECONDS - self.clock() + 0.999))

    def status(self, request_id: str) -> Request:
        """The request as it is now (one past its 60 seconds is expired, and logged)."""
        with self.lock:
            request = self.requests[request_id]
            if request.status == "waiting" and self.clock() - request.started >= REQUEST_SECONDS:
                self._finish(request, "expired")
            return request

    def _finish(self, request: Request, status: str, how: str = "", by: str = "") -> None:
        request.status, request.how, request.by = status, how, by
        self.log(status, action=request.action, request=request.id, how=how, phone=by)

    def _waiting(self, request_id: str) -> Request:
        request = self.requests.get(request_id)
        if request is None:
            raise SigninError("This request is not known here")
        request = self.status(request_id)
        if request.status != "waiting":
            raise SigninError(f"This request is {request.status}: nothing to do")
        return request

    def cancel(self, request_id: str) -> None:
        with self.lock:
            request = self.status(request_id)
            if request.status == "waiting":
                self._finish(request, "cancelled")

    def waiting(self, token: str | None) -> list[dict]:
        """What a registered phone sees: the requests still waiting."""
        self.phone_for(token)
        with self.lock:
            shown = []
            for request_id in list(self.requests):
                request = self.status(request_id)
                if request.status == "waiting":
                    shown.append({"id": request.id, "action": request.action, "computer": request.computer,
                                  "seconds": self.seconds_left(request)})
            return shown

    def approve_options(self, token: str | None, request_id: str) -> str:
        """The passkey check for this one request: its own challenge, this phone's passkey only."""
        phone = self.phone_for(token)
        with self.lock:
            request = self._waiting(request_id)
            options = webauthn.generate_authentication_options(
                rp_id=self.settings.name,
                challenge=request.challenge,
                timeout=REQUEST_SECONDS * 1000,
                allow_credentials=[PublicKeyCredentialDescriptor(id=base64url_to_bytes(phone.credential_id))],
                user_verification=UserVerificationRequirement.REQUIRED,
            )
            return webauthn.options_to_json(options)

    def approve(self, token: str | None, request_id: str, credential: dict | str) -> Request:
        phone = self.phone_for(token)
        with self.lock:
            request = self._waiting(request_id)
            data = json.loads(credential) if isinstance(credential, str) else credential
            if data.get("id") != phone.credential_id:  # only this phone's own passkey
                self.log("approve refused: another passkey", action=request.action, phone=phone.name)
                raise SigninError("That passkey is not this phone's")
            try:
                verified = webauthn.verify_authentication_response(
                    credential=data,
                    expected_challenge=request.challenge,
                    expected_rp_id=self.settings.name,
                    expected_origin=self.settings.origin,
                    credential_public_key=base64url_to_bytes(phone.public_key),
                    credential_current_sign_count=phone.sign_count,
                    require_user_verification=True,
                )
            except Exception as error:  # noqa: BLE001 - the library's own errors: refused
                self.log("approve refused", action=request.action, phone=phone.name, reason=str(error))
                raise SigninError(f"The passkey check failed: {error}") from error
            phone.sign_count = verified.new_sign_count
            phone.last_used = self.now().isoformat(sep=" ", timespec="seconds")
            self._save_phones()
            self._finish(request, "approved", "passkey", phone.name)
            return request

    def approve_with_password(self, token: str | None, request_id: str, password: str) -> Request:
        phone = self.phone_for(token)
        with self.lock:
            request = self._waiting(request_id)
            self._password_ok(password, f"phone {phone.name}", request.action)
            self._finish(request, "approved", "password on the phone", phone.name)
            return request

    def approve_on_pc(self, request_id: str, password: str) -> Request:
        """The backup: "Type the password here instead"."""
        with self.lock:
            request = self._waiting(request_id)
            self._password_ok(password, "PC", request.action)
            self._finish(request, "approved", "password on the PC")
            return request

    def refuse(self, token: str | None, request_id: str) -> Request:
        phone = self.phone_for(token)
        with self.lock:
            request = self._waiting(request_id)
            self._finish(request, "refused", "", phone.name)
            return request
