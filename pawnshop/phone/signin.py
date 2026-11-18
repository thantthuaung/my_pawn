# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""The rules of the boss's phone sign-in (spec 6.12, PHONE_SIGNIN_PLAN.md), with no
network and no Qt: the server and the PC both call these, and the tests too.

- A phone is added with the boss password once (on the PC) and a one-time code (the QR),
  then, at the shop's name, its passkey. It gets a token of its own (a cookie), which says
  which phone it is, even if the passkeys sync between the boss's phones through Google.
  At the laptop's address (when no name works) a phone is added without a passkey: it
  approves with the password only (passkeys need a name, the password doesn't).
- A request (an action waiting for the boss) is single-use and lasts 60 seconds. Only a
  registered phone sees it. Approving needs that phone's token and, at the name, its own
  passkey with user verification (fingerprint, face or screen lock) for that one request's
  challenge; or the password, on the phone or (the backup) on the PC: 5 wrong tries,
  then a 1-minute wait, counted together.
- Or the Boss OK app (PHONE_APP_PLAN.md): added with the same one-time code, it brings
  its own key (in the phone's secure chip, usable only after the fingerprint or the
  phone's PIN) and proves it by signing the code. It approves with a signature over that
  one request's challenge, and its token says which phone it is.
- Everything goes to `storage.log`.

Where things are kept is `storage`'s: the app's database, or the test program's folder.
"""
from __future__ import annotations

import hashlib
import ipaddress
import json
import re
import secrets
import socket
import threading
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Protocol

import webauthn
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from webauthn.helpers import base64url_to_bytes, bytes_to_base64url
from webauthn.helpers.structs import (
    AuthenticatorAttachment,
    AuthenticatorSelectionCriteria,
    PublicKeyCredentialDescriptor,
    ResidentKeyRequirement,
    UserVerificationRequirement,
)

REQUEST_SECONDS = 60
ADD_CODE_SECONDS = 5 * 60
WRONG_TRIES = 5  # wrong passwords in a row, then a wait
WAIT_SECONDS = 60
NAME_PATTERN = re.compile(r"^(?=.{1,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)(\.[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)+$")
DEFAULT_PORT = 8443
CERT_PORT = 8080
HISTORY = 20  # the recent boss's OKs the app shows
WAIT_LONGEST = 25  # seconds the app's buzz waits on the laptop for a request (then it asks again)


class SigninError(Exception):
    """Refused: the message says why (the phone page shows it)."""


class NotAPhone(SigninError):
    """The browser has no token of a registered phone (or it was removed)."""


class WrongPassword(SigninError):
    """Not the boss password (logged; the 5th in a row raises Waiting instead)."""


class Waiting(SigninError):
    """Too many wrong passwords: wait."""

    def __init__(self, seconds: int):
        super().__init__(f"Too many wrong passwords. Wait {seconds} seconds.")
        self.seconds = seconds


class Storage(Protocol):
    """Where the settings, the phones, the password and the log are kept."""

    def load_settings(self) -> dict | None: ...
    def save_settings(self, data: dict) -> None: ...
    def load_phones(self) -> list[dict]: ...
    def save_phones(self, phones: list[dict]) -> None: ...
    def has_password(self) -> bool: ...
    def check_password(self, password: str) -> bool: ...
    def set_password(self, password: str, by: str = "") -> None: ...  # `by`: the phone it was changed on
    def log(self, event: str, details: dict) -> None: ...
    def recent(self, limit: int) -> list[dict]: ...  # the boss's OKs, newest first: at, status, action, phone, how


@dataclass
class Phone:
    id: str
    name: str
    added: str
    token_hash: str
    credential_id: str | None = None  # base64url; None: added at the laptop's address, password only
    public_key: str | None = None  # base64url (COSE)
    sign_count: int = 0
    user_id: str | None = None  # base64url: a different one for each phone, so a new passkey never replaces another's
    last_used: str | None = None
    origin: str | None = None  # where it was added (its cookie and passkey work only there)
    app_key: str | None = None  # the Boss OK app's public key (SubjectPublicKeyInfo DER, base64url)

    @property
    def has_passkey(self) -> bool:
        return self.credential_id is not None

    @property
    def is_app(self) -> bool:
        """Added in the Boss OK app (else: the web page)."""
        return self.app_key is not None


@dataclass
class Request:
    id: str
    action: str
    computer: str
    started: float  # the clock's seconds
    challenge: bytes
    loan_id: int | None = None  # the loan it is about, for the change log
    status: str = "waiting"  # approved, refused, expired, cancelled
    how: str = ""  # passkey / password on the phone / password on the PC
    by: str = ""  # which phone
    used: bool = False  # the PC has acted on its approval (once only)


@dataclass
class _Adding:
    code: str
    started: float
    challenge: bytes | None = None
    name: str = ""
    user_id: bytes = b""


@dataclass
class Settings:
    name: str  # the name the phones open (passkeys need a name)
    names: list[str] = field(default_factory=list)  # every name the certificate carries
    address: str = ""  # the laptop's fixed address: the page works there too, password only
    port: int = DEFAULT_PORT
    discoverable: bool = False  # ask for a discoverable passkey (if adding a phone fails without)
    use_address: bool = False  # the QR codes open the address (no name works): password only

    def __post_init__(self) -> None:
        self.names = list(dict.fromkeys([self.name, *self.names]))

    def _origin(self, host: str) -> str:
        return f"https://{host}" + ("" if self.port == 443 else f":{self.port}")

    @property
    def origin(self) -> str:
        """The name's: passkeys and the password."""
        return self._origin(self.name)

    @property
    def address_origin(self) -> str | None:
        """The laptop's address: the password only."""
        return self._origin(self.address) if self.address else None

    @property
    def origins(self) -> list[str]:
        return [self.origin] + ([self.address_origin] if self.address else [])

    @property
    def qr_origin(self) -> str:
        """Where the QR codes on the PC point."""
        return self.address_origin if self.use_address and self.address else self.origin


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


def check_address(address: str) -> str:
    """The laptop's fixed address on the shop network (IPv4), or "" for none."""
    address = address.strip()
    if not address:
        return ""
    try:
        parsed = ipaddress.ip_address(address)
    except ValueError as error:
        raise SigninError(f"“{address}” is not an address like 192.168.1.50") from error
    if parsed.version != 4 or not parsed.is_private:
        raise SigninError(f"{address} is not an address on a shop network (like 192.168.1.50)")
    return str(parsed)


def request_kind(action: str) -> str:
    """What sort of request, with no customer's name or amount: the action up to its first
    " · " ("Turn on the special rate · W-21 · ဦးကျော်မင်း" → "Turn on the special rate").
    The phone's lock screen and Android's own boxes show only this."""
    return action.split(" · ", 1)[0]


def app_add_message(code: str) -> bytes:
    """What the app signs when it is added: the one-time code (PHONE_APP_PLAN.md)."""
    return f"boss-ok:add:{code}".encode()


def app_approve_message(request_id: str, challenge: bytes) -> bytes:
    """What the app signs to approve: that one request and its own challenge."""
    return f"boss-ok:approve:{request_id}:".encode() + challenge


def app_key(text: str) -> ec.EllipticCurvePublicKey:
    """The app's public key: EC P-256, SubjectPublicKeyInfo DER, base64url."""
    try:
        key = serialization.load_der_public_key(base64url_to_bytes(text))
    except (ValueError, TypeError) as error:
        raise SigninError("The app's key can't be read") from error
    if not isinstance(key, ec.EllipticCurvePublicKey) or not isinstance(key.curve, ec.SECP256R1):
        raise SigninError("The app's key must be an EC P-256 key")
    return key


def signed_by(key_text: str, signature: str, message: bytes) -> bool:
    """Did the app's key sign `message` (ECDSA, SHA-256, DER)?"""
    try:
        app_key(key_text).verify(base64url_to_bytes(signature), message, ec.ECDSA(hashes.SHA256()))
    except (InvalidSignature, ValueError, TypeError):
        return False
    return True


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
    def __init__(self, storage: Storage, computer: str | None = None, clock: Callable[[], float] = time.monotonic,
                 now: Callable[[], datetime] = datetime.now):
        self.storage, self.clock, self.now = storage, clock, now
        self.lock = threading.RLock()
        self.changed = threading.Condition(self.lock)  # a new request: the app's buzz is told at once
        self.gate = Gate(clock)
        self.requests: dict[str, Request] = {}
        self.adding: dict[str, _Adding] = {}
        data = storage.load_settings()
        if data is None:
            names = default_names()
            self.settings = Settings(name=names[0], names=names)
        else:
            self.settings = Settings(**data)
        self.phones: list[Phone] = [Phone(**p) for p in storage.load_phones()]
        self.computer = computer or computer_name()

    def log(self, event: str, **details: object) -> None:
        self.storage.log(event, details)

    def _save_phones(self) -> None:
        self.storage.save_phones([asdict(phone) for phone in self.phones])

    def save_settings(self) -> None:
        self.storage.save_settings(asdict(self.settings))

    # ------------------------------------------------------------ settings

    def use_name(self, name: str) -> bool:
        """The name the phones open from now on. True if the certificate authority must be
        made again (a name it may not vouch for yet): the phones then install it again."""
        name = check_name(name)
        with self.lock:
            new_authority = name not in self.settings.names
            self.settings.names = list(dict.fromkeys([name, *self.settings.names]))
            old, self.settings.name = self.settings.name, name
            self.save_settings()
        if old != name:
            self.log("name", old=old, new=name, new_certificate=new_authority)
        return new_authority

    def use_address(self, address: str) -> bool:
        """The laptop's fixed address ("" for none). True if the authority is made again."""
        address = check_address(address)
        with self.lock:
            old = self.settings.address
            self.settings.address = address
            if not address:
                self.settings.use_address = False
            self.save_settings()
        if old != address:
            self.log("address", old=old, new=address, new_certificate=bool(address))
        return bool(address) and address != old

    def set_options(self, *, discoverable: bool | None = None, use_address: bool | None = None,
                    port: int | None = None) -> None:
        with self.lock:
            if discoverable is not None:
                self.settings.discoverable = discoverable
            if use_address is not None:
                if use_address and not self.settings.address:
                    raise SigninError("Set the laptop's fixed address first")
                self.settings.use_address = use_address
            if port is not None:
                if not 1024 <= port <= 65535:
                    raise SigninError("A port from 1024 to 65535")
                self.settings.port = port
            self.save_settings()
        self.log("options", discoverable=self.settings.discoverable, use_address=self.settings.use_address,
                 port=self.settings.port)

    def _check_origin(self, origin: str) -> str:
        if origin not in self.settings.origins:
            raise SigninError(f"Open this page as {self.settings.qr_origin}")
        return origin

    def passkeys_at(self, origin: str) -> bool:
        """Passkeys work only at the name, never at an address."""
        return origin == self.settings.origin

    # ------------------------------------------------------------ the password

    def _password_ok(self, password: str, where: str, action: str = "", loan_id: int | None = None) -> None:
        """Checks the boss password against the 5-tries limit; logs every wrong try (with
        the loan, for a request about one: the change log names it)."""
        if not self.storage.has_password():
            raise SigninError("No password is set yet")
        ok = self.storage.check_password(password)
        try:
            right = self.gate.check(ok)
        except Waiting:
            self.log("password refused: waiting", where=where, action=action, seconds=self.gate.left(),
                     loan_id=loan_id)
            raise
        if not right:
            self.log("wrong password", where=where, action=action, loan_id=loan_id)
            if self.gate.left():  # that was the 5th wrong try in a row
                raise Waiting(self.gate.left())
            raise WrongPassword("That is not the password. Try again.")

    def check_password(self, password: str, where: str, action: str = "") -> None:
        """The password typed for something that is not a phone request (e.g. Add a phone):
        the same limit and log."""
        with self.lock:
            self._password_ok(password, where, action)

    # ------------------------------------------------------------ phones

    def start_adding(self, password: str) -> str:
        """The password once, then a one-time code for the QR (5 minutes)."""
        with self.lock:
            self._password_ok(password, "PC", "add a phone")
            return self.new_add_code()

    def new_add_code(self) -> str:
        """A one-time code for the QR (5 minutes), once the boss has said yes: the
        password (start_adding), or his phone's approval of an "Add a phone" request."""
        with self.lock:
            code = secrets.token_urlsafe(16)
            self.adding = {code: _Adding(code, self.clock())}  # only the newest QR works
        self.log("add a phone: QR shown")
        return code

    def stop_adding(self) -> None:
        """The QR was hidden: its code opens nothing any more."""
        with self.lock:
            self.adding = {}

    def _adding(self, code: str) -> _Adding:
        adding = self.adding.get(code)
        if adding is None or self.clock() - adding.started > ADD_CODE_SECONDS:
            raise SigninError("This code has run out or was used. Show a new QR on the PC.")
        return adding

    @staticmethod
    def _phone_name(name: str) -> str:
        return name.strip()[:40] or "Boss's phone"

    def add_options(self, code: str, phone_name: str, origin: str) -> str:
        """The passkey to make on the phone (JSON for navigator.credentials.create): only at the name."""
        with self.lock:
            if not self.passkeys_at(self._check_origin(origin)):
                raise SigninError("Passkeys need the shop's name: open the page by its name")
            adding = self._adding(code)
            adding.name = self._phone_name(phone_name)
            adding.user_id = secrets.token_bytes(16)
            options = webauthn.generate_registration_options(
                rp_id=self.settings.name,
                rp_name="Pawn shop",
                user_id=adding.user_id,
                user_name=f"boss-{adding.name}",
                user_display_name=f"Boss · {adding.name}",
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
                    PublicKeyCredentialDescriptor(id=base64url_to_bytes(phone.credential_id))
                    for phone in self.phones if phone.has_passkey
                ],
            )
            adding.challenge = options.challenge
            return webauthn.options_to_json(options)

    def _new_phone(self, name: str, origin: str, **passkey: object) -> tuple[Phone, str]:
        token = secrets.token_urlsafe(32)
        phone = Phone(
            id=secrets.token_hex(4), name=name, added=self.now().isoformat(sep=" ", timespec="seconds"),
            token_hash=hashlib.sha256(token.encode()).hexdigest(), origin=origin, **passkey,
        )
        self.phones.append(phone)
        self._save_phones()
        return phone, token

    def finish_adding(self, code: str, credential: dict | str, origin: str) -> tuple[Phone, str]:
        """Checks the new passkey; the phone, and its token (the phone keeps it as a cookie)."""
        with self.lock:
            if not self.passkeys_at(self._check_origin(origin)):
                raise SigninError("Passkeys need the shop's name: open the page by its name")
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
            phone, token = self._new_phone(
                adding.name,
                self.settings.origin,
                credential_id=bytes_to_base64url(verified.credential_id),
                public_key=bytes_to_base64url(verified.credential_public_key),
                sign_count=verified.sign_count,
                user_id=bytes_to_base64url(adding.user_id),
            )
        self.log("phone added", phone=phone.name, passkey=True, discoverable=self.settings.discoverable)
        return phone, token

    def add_without_passkey(self, code: str, phone_name: str, origin: str) -> tuple[Phone, str]:
        """At the laptop's address (no name works): the phone approves with the password only."""
        with self.lock:
            if self.passkeys_at(self._check_origin(origin)):
                raise SigninError("At the shop's name, the phone is added with its passkey")
            self._adding(code)
            del self.adding[code]
            phone, token = self._new_phone(self._phone_name(phone_name), origin)
        self.log("phone added", phone=phone.name, passkey=False)
        return phone, token

    def add_app(self, code: str, phone_name: str, key: str, proof: str) -> tuple[Phone, str]:
        """The Boss OK app: its own key, proved by signing the one-time code (PHONE_APP_PLAN.md)."""
        with self.lock:
            self._adding(code)
            app_key(key)  # readable, and the right kind
            if any(phone.app_key == key for phone in self.phones):
                raise SigninError("This app is added already")
            if not signed_by(key, proof, app_add_message(code)):
                self.log("add a phone: refused", reason="the app's key did not sign the code")
                raise SigninError("The app's key did not sign the code: scan the QR code again")
            del self.adding[code]  # the code is used
            phone, token = self._new_phone(self._phone_name(phone_name), None, app_key=key)
        self.log("phone added", phone=phone.name, way="app")
        return phone, token

    def app_phone_for(self, token: str | None) -> Phone:
        """A phone added in the Boss OK app (a web page's phone is not one)."""
        phone = self.phone_for(token)
        if not phone.is_app:
            raise NotAPhone("This phone is not added in the Boss OK app. On the PC: Add a phone, then scan its QR code.")
        return phone

    def phone_for(self, token: str | None) -> Phone:
        if token:
            digest = hashlib.sha256(token.encode()).hexdigest()
            for phone in self.phones:
                if secrets.compare_digest(phone.token_hash, digest):
                    return phone
        raise NotAPhone("This phone is not added. On the PC: Add a phone, then scan its QR code.")

    def remove_phone(self, phone_id: str) -> Phone:
        """At once: its token opens nothing any more."""
        with self.lock:
            phone = next(p for p in self.phones if p.id == phone_id)
            self.phones.remove(phone)
            self._save_phones()
        self.log("phone removed", phone=phone.name)
        return phone

    def works_here(self, phone: Phone) -> bool:
        """Added where the page is served now (a name changed since: added again)."""
        return phone.origin is None or phone.origin in self.settings.origins

    # ------------------------------------------------------------ requests

    def ask(self, action: str, loan_id: int | None = None) -> Request:
        """The PC asks the boss: a new request (an older one still waiting is cancelled)."""
        with self.lock:
            for old in self.requests.values():
                if old.status == "waiting":
                    self._finish(old, "cancelled")
            request = Request(
                secrets.token_urlsafe(12), action, self.computer, self.clock(), secrets.token_bytes(32), loan_id
            )
            self.requests[request.id] = request
            self.changed.notify_all()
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
        self.log(status, action=request.action, request=request.id, how=how, phone=by, loan_id=request.loan_id)

    def _waiting(self, request_id: str) -> Request:
        if request_id not in self.requests:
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

    def cancel_all(self) -> None:
        """The app is closing: what still waits is cancelled (and logged)."""
        with self.lock:
            for request_id in list(self.requests):
                self.cancel(request_id)

    def use(self, request_id: str) -> bool:
        """The PC acts on an approval once only: True the first time it is approved."""
        with self.lock:
            request = self.status(request_id)
            if request.status != "approved" or request.used:
                return False
            request.used = True
            return True

    def asking(self) -> Request | None:
        """What the PC is asking the boss now, if anything (the Boss screen shows it). One at
        a time: a new request cancels the one before."""
        with self.lock:
            for request in [r for r in self.requests.values() if r.status == "waiting"]:
                if self.status(request.id).status == "waiting":
                    return request
        return None

    def waiting(self, token: str | None) -> list[dict]:
        """What a registered phone sees: the requests still waiting."""
        self.phone_for(token)
        with self.lock:
            shown = []
            for request_id in list(self.requests):
                request = self.status(request_id)
                if request.status == "waiting":
                    shown.append({"id": request.id, "action": request.action, "kind": request_kind(request.action),
                                  "computer": request.computer, "seconds": self.seconds_left(request),
                                  "challenge": bytes_to_base64url(request.challenge)})
            return shown

    def wait_for_request(self, token: str | None, seen: str = "", timeout: float = WAIT_LONGEST) -> list[dict]:
        """The app's buzz (B3): the requests waiting, as soon as there is one it has not
        seen yet, or after `timeout` seconds (at most WAIT_LONGEST) the list as it is then."""
        self.phone_for(token)
        deadline = time.monotonic() + max(0.0, min(timeout, WAIT_LONGEST))
        with self.changed:
            while True:
                shown = self.waiting(token)
                left = deadline - time.monotonic()
                if any(request["id"] != seen for request in shown) or left <= 0:
                    return shown
                self.changed.wait(left)

    def history(self, token: str | None, limit: int = HISTORY) -> list[dict]:
        """What a registered phone sees of the boss's recent OKs, newest first."""
        self.phone_for(token)
        return self.storage.recent(limit)

    def approve_options(self, token: str | None, request_id: str) -> str:
        """The passkey check for this one request: its own challenge, this phone's passkey only."""
        phone = self.phone_for(token)
        with self.lock:
            if not phone.has_passkey:
                raise SigninError("This phone was added without a passkey: use the password")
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
            if not phone.has_passkey or data.get("id") != phone.credential_id:  # only this phone's own passkey
                self.log("approve refused: another passkey", action=request.action, phone=phone.name,
                         loan_id=request.loan_id)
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
                self.log("approve refused", action=request.action, phone=phone.name, reason=str(error),
                         loan_id=request.loan_id)
                raise SigninError(f"The passkey check failed: {error}") from error
            phone.sign_count = verified.new_sign_count
            phone.last_used = self.now().isoformat(sep=" ", timespec="seconds")
            self._save_phones()
            self._finish(request, "approved", "passkey", phone.name)
            return request

    def approve_in_app(self, token: str | None, request_id: str, signature: str) -> Request:
        """The Boss OK app: its own key's signature over this one request's challenge (the
        phone asked for the fingerprint or its PIN first: the key works only after that)."""
        phone = self.app_phone_for(token)
        with self.lock:
            request = self._waiting(request_id)
            if not signed_by(phone.app_key, signature, app_approve_message(request.id, request.challenge)):
                self.log("approve refused", action=request.action, phone=phone.name, way="app",
                         reason="the app's signature does not match", loan_id=request.loan_id)
                raise SigninError("The fingerprint check failed. Try again.")
            phone.last_used = self.now().isoformat(sep=" ", timespec="seconds")
            self._save_phones()
            self._finish(request, "approved", "the app", phone.name)
            return request

    def approve_with_password(self, token: str | None, request_id: str, password: str) -> Request:
        phone = self.phone_for(token)
        with self.lock:
            request = self._waiting(request_id)
            self._password_ok(password, f"phone {phone.name}", request.action, request.loan_id)
            phone.last_used = self.now().isoformat(sep=" ", timespec="seconds")
            self._save_phones()
            self._finish(request, "approved", "password on the phone", phone.name)
            return request

    def approve_on_pc(self, request_id: str, password: str) -> Request:
        """The backup: "Type the password here instead"."""
        with self.lock:
            request = self._waiting(request_id)
            self._password_ok(password, "PC", request.action, request.loan_id)
            self._finish(request, "approved", "password on the PC")
            return request

    def refuse(self, token: str | None, request_id: str) -> Request:
        phone = self.phone_for(token)
        with self.lock:
            request = self._waiting(request_id)
            self._finish(request, "refused", "", phone.name)
            return request

    # ------------------------------------------------------------ the password, changed on the phone

    def change_password(self, token: str | None, current: str, new: str, repeat: str,
                        new_password_problem: Callable[[str, str], str | None]) -> None:
        """From a registered phone, so nobody at the PC sees it typed. `new_password_problem`:
        the app's own rules for a new password."""
        phone = self.phone_for(token)
        with self.lock:
            self._password_ok(current, f"phone {phone.name}", "change the password")
            problem = new_password_problem(new, repeat)
            if problem:
                raise SigninError(problem)
            self.storage.set_password(new, by=phone.name)
        self.log("password changed", phone=phone.name)
