# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""The rules of the boss's phones (spec 6.12, PHONE_APP_PLAN.md), with no network and no
Qt: the server and the PC both call these, and the tests too.

- A phone is the Boss OK app on it. It is added with the boss password once (on the PC)
  and a one-time code (Admin's QR code); it brings its own key (in the phone's secure
  chip, usable only after the fingerprint or the phone's PIN) and proves it by signing
  the code. It gets a token of its own, which says which phone it is.
- A request (an action waiting for the boss) is single-use and lasts 60 seconds. Only an
  added phone sees it. Approving needs that phone's token and its key's signature over
  that one request's challenge; or the password, in the app or (the backup) on the PC:
  5 wrong tries, then a 1-minute wait, counted together.
- Everything goes to `storage.log`.

Where things are kept is `storage`'s: the app's database.
"""
from __future__ import annotations

import base64
import hashlib
import itertools
import secrets
import socket
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass, fields
from datetime import date, datetime
from typing import Protocol

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

REQUEST_SECONDS = 60
ADD_CODE_SECONDS = 5 * 60
WRONG_TRIES = 5  # wrong passwords in a row, then a wait
WAIT_SECONDS = 60
DEFAULT_PORT = 8443
# The two kinds of phone (Thant, 24 Nov 2026). An approval phone (the boss's, his daughter's: phones that
# go out) approves, sees Items to fetch, Today and the closing summary, and keeps NO copy of the records.
# The shop's backup phone (it never leaves the shop) keeps the live copy, looks up loans (from the copy
# when the laptop is off) and can restore a PC; it approves nothing, presses no Done or Put back, and
# sees no money of the day. Admin decides the kind; the laptop holds every phone to it.
APPROVAL, BACKUP = "approval", "backup"
KINDS = (APPROVAL, BACKUP)
NOT_ON_BACKUP = "The shop's backup phone only looks up loans and keeps the copy of the records."
NO_COPY = "An approval phone keeps no copy of the records."
HISTORY = 20  # the recent boss's OKs the app shows
# The restore code (Thant, 24 Nov 2026): a second key, besides the backup phone's PIN, for Restore a PC
# from this phone. The boss chooses it in Admin; it goes to the backup phone over the phone link and is
# never kept on the PC (only when the phone took it). The phone keeps only a keyed fingerprint of it.
RESTORE_CODE_DIGITS = 8
RESTORE_CODE_WAIT = 10 * 60  # seconds a new restore code waits for the backup phone to take it
RESTORE_REPORTS_MOST = 50  # wrong tries a phone reports at once (more are left out)
WAIT_LONGEST = 25  # seconds the app's buzz waits on the laptop for a request (then it asks again)
ITEM_CHECK_SECONDS = 0.5  # while it waits, how often it looks for a new item to fetch (spec 6.12)


class SigninError(Exception):
    """Refused: the message says why (the app shows it)."""


class NotAPhone(SigninError):
    """No token of an added phone (or it was removed)."""


class WrongKind(SigninError):
    """Not for this kind of phone (Admin decides it)."""


def restore_code_problem(code: str) -> str | None:
    """What is wrong with a restore code the boss chose, or None: at least 8 digits, digits only, and
    not one digit again and again or a straight run (12345678, 87654321)."""
    if not (code.isascii() and code.isdigit()) or len(code) < RESTORE_CODE_DIGITS:
        return f"The restore code must be at least {RESTORE_CODE_DIGITS} digits, digits only."
    steps = {int(b) - int(a) for a, b in zip(code, code[1:])}
    if len(set(code)) == 1 or steps in ({1}, {-1}):
        return "That restore code is too easy to guess. Choose another (not one digit again and again, or 12345678)."
    return None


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
    # Boss OK's Items to fetch and Look up (spec 6.12), as the phone shows them.
    def fetch_list(self) -> dict: ...
    def fetch_detail(self, item_id: int) -> dict | None: ...
    def set_fetch_done(self, item_id: int, done: bool, phone: str) -> dict | None: ...
    def latest_fetch(self) -> int: ...
    def fetch_after(self, item_id: int) -> list[dict]: ...
    def lookup(self, typed: str) -> dict: ...
    def find(self, day: date, amount: int | None) -> dict: ...  # Look up by the first line (0.2.3)
    def loan(self, loan_id: int) -> dict: ...
    # The closing summary (0.2.4): today's newest (its id, 0 if none), as the buzz shows it,
    # once sent to a phone (logged once for each), and the live Today page.
    def latest_summary_id(self) -> int: ...
    def latest_summary(self) -> dict | None: ...
    def summary_got(self, summary_id: int, phone_id: str, phone: str, at: str | None = None) -> bool: ...
    def today_page(self) -> dict: ...
    # The phones' live copy (0.3.0): the generation and newest change number, the changes after
    # one, a fresh full copy, the fingerprint now, and how far each phone's copy is.
    def copy_latest(self) -> tuple[str, int]: ...
    def copy_changes(self, after: int, generation: str, limit: int = ...) -> dict: ...
    def copy_full(self, note: str = "") -> object: ...
    def copy_compare(self, generation: str, change: int, newest: str) -> object: ...
    def copy_phone_newer(self, phone: str, newer: object) -> None: ...
    def copy_phone_deleted(self, phone: str, on: str, reason: str) -> None: ...
    def copy_phone_forget(self, phone_id: str) -> None: ...
    def copy_fingerprint(self) -> tuple[str, int, str, int]: ...
    def copy_phone_at(self, phone_id: str, phone: str, change: int) -> None: ...
    def copy_phone_checked(self, phone_id: str, phone: str, change: int, agreed: bool) -> None: ...
    def copy_phone_full(self, phone_id: str, phone: str, change: int, reason: str) -> None: ...


def b64u(data: bytes) -> str:
    """base64url, no padding (as the app sends and reads it)."""
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def unb64u(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


@dataclass
class Phone:
    """A phone with the Boss OK app on it."""

    id: str
    name: str
    added: str
    token_hash: str
    app_key: str  # the app's public key (SubjectPublicKeyInfo DER, base64url)
    last_used: str | None = None
    kind: str = APPROVAL  # an approval phone, or the shop's backup phone (24 Nov 2026)
    restore_code_at: str | None = None  # the backup phone took its restore code then (never the code itself)

    @classmethod
    def load(cls, data: dict) -> Phone:
        return cls(**{f.name: data[f.name] for f in fields(cls) if f.name in data})


@dataclass
class Request:
    id: str
    action: str
    computer: str
    started: float  # the clock's seconds
    challenge: bytes
    loan_id: int | None = None  # the loan it is about, for the change log
    status: str = "waiting"  # approved, refused, expired, cancelled
    how: str = ""  # the app / password on the phone / password on the PC
    by: str = ""  # which phone
    used: bool = False  # the PC has acted on its approval (once only)


@dataclass
class _Adding:
    code: str
    started: float
    kind: str = APPROVAL  # what the phone added with this code will be
    restore_code: str | None = None  # the shop's backup phone's, until it has it (in memory only)


@dataclass
class _NewCode:
    """A restore code on its way to the shop's backup phone (in memory only, until the phone took it)."""

    id: int
    code: str
    started: float
    sent: bool = False  # in a wait's answer already (the next waits don't hurry for it)


@dataclass
class Settings:
    port: int = DEFAULT_PORT  # where the phone link listens (the app saved it from the QR code)

    @classmethod
    def load(cls, data: dict | None) -> Settings:
        """From the database (older keys, from the web page's time, are left out)."""
        return cls(**{f.name: data[f.name] for f in fields(cls) if f.name in (data or {})})


def computer_name() -> str:
    return socket.gethostname().split(".")[0]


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
        key = serialization.load_der_public_key(unb64u(text))
    except (ValueError, TypeError) as error:
        raise SigninError("The app's key can't be read") from error
    if not isinstance(key, ec.EllipticCurvePublicKey) or not isinstance(key.curve, ec.SECP256R1):
        raise SigninError("The app's key must be an EC P-256 key")
    return key


def signed_by(key_text: str, signature: str, message: bytes) -> bool:
    """Did the app's key sign `message` (ECDSA, SHA-256, DER)?"""
    try:
        app_key(key_text).verify(unb64u(signature), message, ec.ECDSA(hashes.SHA256()))
    except (InvalidSignature, ValueError, TypeError):
        return False
    return True


class Gate:
    """The password: 5 wrong tries in a row, then a 1-minute wait. Shared by the phones and the PC."""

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
        self.settings = Settings.load(storage.load_settings())
        self.phones: list[Phone] = [Phone.load(p) for p in storage.load_phones() if p.get("app_key")]
        self.computer = computer or computer_name()
        self.closing = False  # the app is closing: the buzz's waits answer at once
        self.started = now()  # 24 Nov 2026: when each phone was last heard from (in memory), for the backup phone
        self.seen: dict[str, datetime] = {}
        self.notes: Callable[[], list[dict]] | None = None  # the closing summary's notes (PhoneService sets it)
        self._answering: set[threading.Event] = set()  # the buzz's waits being answered now
        self.codes: dict[str, _NewCode] = {}  # phone id → its new restore code, until it took it
        self._code_ids = itertools.count(1)
        # Closing summaries sent, until the phone says it has them: (phone id, summary id) → (phone, when
        # sent, sent as the app closes)
        self._unconfirmed: dict[tuple[str, int], tuple[str, str, bool]] = {}

    def log(self, event: str, **details: object) -> None:
        self.storage.log(event, details)

    def _save_phones(self) -> None:
        self.storage.save_phones([asdict(phone) for phone in self.phones])

    def save_settings(self) -> None:
        self.storage.save_settings(asdict(self.settings))

    # ------------------------------------------------------------ settings

    def set_port(self, port: int) -> None:
        """Where the phone link listens. Each phone added before must be added again (its app
        saved the port from the QR code): Admin asks first."""
        if not 1024 <= port <= 65535:
            raise SigninError("A port from 1024 to 65535")
        with self.lock:
            old, self.settings.port = self.settings.port, port
            self.save_settings()
        if old != port:
            self.log("port", old=old, new=port)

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

    def start_adding(self, password: str, kind: str = APPROVAL, restore_code: str | None = None) -> str:
        """The password once, then a one-time code for the QR (5 minutes)."""
        self._check_kind(kind, restore_code)
        with self.lock:
            self._password_ok(password, "PC", "add a phone")
            return self.new_add_code(kind, restore_code)

    @staticmethod
    def _check_kind(kind: str, restore_code: str | None) -> None:
        if kind not in KINDS:
            raise SigninError(f"No such kind of phone: {kind}")
        if kind == BACKUP:
            problem = restore_code_problem(restore_code or "")
            if problem:
                raise SigninError(problem)

    def new_add_code(self, kind: str = APPROVAL, restore_code: str | None = None) -> str:
        """A one-time code for the QR (5 minutes), once the boss has said yes: the
        password (start_adding), or his phone's approval of an "Add a phone" request. `kind`:
        the phone added with it is an approval phone or the shop's backup phone, which gets
        `restore_code` (the boss chose it) when it is added."""
        self._check_kind(kind, restore_code)
        with self.lock:
            code = secrets.token_urlsafe(16)
            # only the newest QR works
            self.adding = {code: _Adding(code, self.clock(), kind, restore_code if kind == BACKUP else None)}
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

    def _new_phone(self, name: str, key: str, kind: str = APPROVAL) -> tuple[Phone, str]:
        token = secrets.token_urlsafe(32)
        phone = Phone(
            id=secrets.token_hex(4), name=name, added=self.now().isoformat(sep=" ", timespec="seconds"),
            token_hash=hashlib.sha256(token.encode()).hexdigest(), app_key=key, kind=kind,
        )
        self.phones.append(phone)
        self._save_phones()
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
            adding = self.adding.pop(code)  # the code is used
            phone, token = self._new_phone(self._phone_name(phone_name), key, adding.kind)
            if adding.restore_code:
                self._offer_code(phone, adding.restore_code)
        self.log("phone added", phone=phone.name, way="app", kind=phone.kind)
        return phone, token

    def add_restored_phone(self, phone_name: str, key: str) -> tuple[Phone, str]:
        """Boss OK 0.3.0: the phone this PC was just restored from (its key signed the copy it sent,
        pawnshop.phone.restore). Already added (the same key): a new token for it."""
        with self.lock:
            app_key(key)
            phone = next((p for p in self.phones if p.app_key == key), None)
            if phone is None:  # only the shop's backup phone keeps a copy to restore from
                phone, token = self._new_phone(self._phone_name(phone_name), key, BACKUP)
            else:
                token = secrets.token_urlsafe(32)
                phone.token_hash = hashlib.sha256(token.encode()).hexdigest()
                phone.kind = BACKUP
            # it has its restore code (the phone checked it before sending its copy): it keeps it
            phone.restore_code_at = self.now().isoformat(sep=" ", timespec="seconds")
            self._save_phones()
        self.log("phone added", phone=phone.name, way="restore", kind=phone.kind)
        return phone, token

    def set_kind(self, phone_id: str, kind: str, restore_code: str | None = None) -> bool:
        """Admin, with the boss's OK: an approval phone or the shop's backup phone (with the restore
        code the boss chose). One that becomes an approval phone deletes its copy and its restore code
        when it next connects (the laptop sends it no more of its copy from now on). False if it
        didn't change."""
        self._check_kind(kind, restore_code)
        with self.lock:
            phone = next(p for p in self.phones if p.id == phone_id)
            if phone.kind == kind:
                return False
            old, phone.kind = phone.kind, kind
            if kind == BACKUP:
                self._offer_code(phone, restore_code or "")
            else:
                phone.restore_code_at = None
                self.codes.pop(phone.id, None)
            self._save_phones()
        if kind == APPROVAL:
            forget = getattr(self.storage, "copy_phone_forget", None)
            if forget is not None:
                forget(phone.id)
        self.log("phone kind", phone=phone.name, old=old, new=kind)
        return True

    # ------------------------------------------------------------ the restore code (24 Nov 2026)

    def _offer_code(self, phone: Phone, code: str) -> None:
        """The backup phone gets `code` with its next wait (in memory only; the lock is held)."""
        self.codes[phone.id] = _NewCode(next(self._code_ids), code, self.clock())
        self.changed.notify_all()

    def set_restore_code(self, phone_id: str, code: str) -> None:
        """Admin, with the boss's OK: a new restore code for the shop's backup phone. It takes it when
        it next connects (within 10 minutes; Admin shows whether it has)."""
        problem = restore_code_problem(code)
        if problem:
            raise SigninError(problem)
        with self.lock:
            phone = next(p for p in self.phones if p.id == phone_id)
            if phone.kind != BACKUP:
                raise WrongKind("Only the shop's backup phone has a restore code.")
            self._offer_code(phone, code)
        self.log("restore code new", phone=phone.name)

    def _code_waiting(self, phone: Phone) -> _NewCode | None:
        """Its new restore code still on its way (one not taken in 10 minutes is dropped, and logged)."""
        new = self.codes.get(phone.id)
        if new is not None and self.clock() - new.started > RESTORE_CODE_WAIT:
            del self.codes[phone.id]
            self.log("restore code not taken", phone=phone.name)
            return None
        return new

    def restore_code_waiting(self, phone_id: str) -> bool:
        """Admin: a new restore code is on its way to that phone."""
        with self.lock:
            phone = next((p for p in self.phones if p.id == phone_id), None)
            return phone is not None and self._code_waiting(phone) is not None

    def code_for(self, token: str | None) -> dict | None:
        """The backup phone's new restore code, in its wait's answer, until it says it took it."""
        phone = self.phone_for(token)
        if phone.kind != BACKUP:
            return None
        with self.lock:
            new = self._code_waiting(phone)
            if new is None:
                return None
            new.sent = True
            return {"id": new.id, "code": new.code}

    def code_taken(self, token: str | None, code_id: int) -> bool:
        """The backup phone keeps the new code now (only its keyed fingerprint): the PC forgets the
        code and keeps only when. False if that was not the newest one (a newer is on its way)."""
        phone = self._backup(token)
        with self.lock:
            new = self.codes.get(phone.id)
            if new is None or new.id != code_id:
                return False
            del self.codes[phone.id]
            phone.restore_code_at = self.now().isoformat(sep=" ", timespec="seconds")
            self._save_phones()
        self.log("restore code set", phone=phone.name)
        return True

    def code_wrong(self, token: str | None, tries: list) -> int:
        """The phone tells of wrong restore codes typed on it (when it next reaches this laptop): each
        is in the change log and History, with when, the PC it was for, and whether Restore locked."""
        phone = self.phone_for(token)
        logged = 0
        for one in tries[:RESTORE_REPORTS_MOST]:
            if not isinstance(one, dict):
                continue
            self.log("restore code wrong", phone=phone.name, at=str(one.get("at", ""))[:19],
                     pc=str(one.get("pc", ""))[:60], left=int(one.get("left", 0) or 0), locked=bool(one.get("locked")))
            logged += 1
        return logged

    def _approval(self, token: str | None) -> Phone:
        phone = self.phone_for(token)
        if phone.kind != APPROVAL:
            raise WrongKind(NOT_ON_BACKUP)
        return phone

    def _backup(self, token: str | None) -> Phone:
        phone = self.phone_for(token)
        if phone.kind != BACKUP:
            raise WrongKind(NO_COPY)
        return phone

    def phone_for(self, token: str | None) -> Phone:
        if token:
            digest = hashlib.sha256(token.encode()).hexdigest()
            for phone in self.phones:
                if secrets.compare_digest(phone.token_hash, digest):
                    self.seen[phone.id] = self.now()  # heard from just now (the backup phone's warning)
                    return phone
        raise NotAPhone("This phone is not added. On the PC: Admin → Boss's phones → Add …, then scan its QR code.")

    def remove_phone(self, phone_id: str) -> Phone:
        """At once: its token opens nothing any more."""
        with self.lock:
            phone = next(p for p in self.phones if p.id == phone_id)
            self.phones.remove(phone)
            self.codes.pop(phone.id, None)
            self._save_phones()
        forget = getattr(self.storage, "copy_phone_forget", None)  # 0.3.0: what the PC knew of its copy
        if forget is not None:
            forget(phone.id)
        self.log("phone removed", phone=phone.name)
        return phone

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
        """What an added phone sees: the requests still waiting (the shop's backup phone: none)."""
        if self.phone_for(token).kind != APPROVAL:
            return []
        with self.lock:
            shown = []
            for request_id in list(self.requests):
                request = self.status(request_id)
                if request.status == "waiting":
                    shown.append({"id": request.id, "action": request.action, "kind": request_kind(request.action),
                                  "computer": request.computer, "seconds": self.seconds_left(request),
                                  "challenge": b64u(request.challenge)})
            return shown

    def wait_for_request(self, token: str | None, seen: str = "", timeout: float = WAIT_LONGEST,
                         items_after: int | None = None, summary_after: int | None = None,
                         copy_after: int | None = None) -> tuple[list[dict], int]:
        """The app's buzz (B3): the requests waiting, as soon as there is one it has not
        seen yet, or a new item to fetch (after `items_after`, if given), or (0.2.4) a
        closing summary of today's newer than `summary_after` (if given), or (0.3.0) a change
        to the records after `copy_after` (if given), or after `timeout` seconds (at most
        WAIT_LONGEST), or at once when the app is closing; with the newest item's id. The shop's
        backup phone waits only for the copy; an approval phone, never for the copy."""
        phone = self.phone_for(token)
        if phone.kind == APPROVAL:
            copy_after = None
        else:
            items_after = summary_after = None
        deadline = time.monotonic() + max(0.0, min(timeout, WAIT_LONGEST))
        with self.changed:
            while True:
                shown = self.waiting(token)
                latest = self.storage.latest_fetch()
                left = deadline - time.monotonic()
                new_item = items_after is not None and latest > items_after
                new_summary = summary_after is not None and self.storage.latest_summary_id() > summary_after
                new_change = copy_after is not None and self.storage.copy_latest()[1] != copy_after
                code = self.codes.get(phone.id)
                new_code = code is not None and not code.sent  # a restore code for the backup phone: at once
                if (any(request["id"] != seen for request in shown) or new_item or new_summary or new_change
                        or new_code or left <= 0 or self.closing):
                    return shown, latest
                self.changed.wait(min(left, ITEM_CHECK_SECONDS))

    @contextmanager
    def answering(self) -> Iterator[None]:
        """Around one of the buzz's waits, until its answer has gone out (the app closing
        waits for it: a closing summary just made goes to the phones waiting)."""
        done = threading.Event()
        with self.lock:
            self._answering.add(done)
        try:
            yield
        finally:
            with self.lock:
                self._answering.discard(done)
            done.set()

    def wake(self) -> None:
        """Something new for the buzz (a closing summary): the waits look at once."""
        with self.changed:
            self.changed.notify_all()

    def answer_waits(self, seconds: float) -> None:
        """The app is closing: the buzz's waits answer now, with what they have (a closing
        summary just made goes with them), and this waits up to `seconds` for those answers
        to go out; then nothing more reads the database."""
        with self.changed:
            self.closing = True
            pending = list(self._answering)
            self.changed.notify_all()
        deadline = time.monotonic() + seconds
        for done in pending:
            done.wait(max(0.0, deadline - time.monotonic()))

    # ------------------------------------------------------------ the closing summary (0.2.4)

    def summary_for(self, token: str | None, after: int) -> dict | None:
        """Today's newest closing summary, if it is newer than the one the phone has (approval
        phones only: it says the day's money). With the notes (the last USB backup, the backup phone)."""
        if self.phone_for(token).kind != APPROVAL:
            return None
        found = self.storage.latest_summary()
        if found is None or found["id"] <= after:
            return None
        return {**found, "notes": self.notes()} if self.notes is not None else found

    def summary_sent(self, token: str | None, summary_id: int) -> None:
        """Its answer went out to this phone: logged once the phone says it has it (its next
        wait names it), so a phone that went out of reach meanwhile is never logged as having it."""
        phone = self.phone_for(token)
        with self.lock:
            self._unconfirmed[(phone.id, summary_id)] = (
                phone.name, self.now().isoformat(sep=" ", timespec="seconds"), self.closing)

    def summary_had(self, token: str | None, had: int) -> None:
        """The newest summary the phone has, as its buzz asks: today's, logged once (now: when it had it)."""
        phone = self.phone_for(token)
        with self.lock:
            self._unconfirmed.pop((phone.id, had), None)
        if had > 0:
            self.storage.summary_got(had, phone.id, phone.name)

    def _sent_as_closing(self) -> list[tuple[tuple[str, int], tuple[str, str, bool]]]:
        with self.lock:
            return [(key, sent) for key, sent in self._unconfirmed.items() if sent[2]]

    def wait_for_summaries(self, seconds: float) -> None:
        """The app is closing: a moment for the phones just sent a summary to say they have it."""
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline and self._sent_as_closing():
            time.sleep(0.05)

    def log_unconfirmed(self) -> None:
        """The app is closing: a summary that went out as it closed but wasn't confirmed before
        the link stopped is logged as sent, at the time it went out. One sent earlier and never
        confirmed (the phone went out of reach) is not: that phone may not have it."""
        left = self._sent_as_closing()
        with self.lock:
            self._unconfirmed = {}
        for (phone_id, summary_id), (name, at, _) in left:
            self.storage.summary_got(summary_id, phone_id, name, at)

    def today(self, token: str | None) -> dict:
        """Boss OK's Today page, live and read-only (approval phones only)."""
        self._approval(token)
        page = self.storage.today_page()
        return {**page, "notes": self.notes()} if self.notes is not None else page

    # ------------------------------------------------------------ the phones' live copy (0.3.0)

    def copy_at(self, token: str | None, change: int) -> None:
        """The phone says how far its copy is (each wait, each batch): Admin shows it (the backup phone's)."""
        phone = self.phone_for(token)
        if phone.kind == BACKUP:
            self.storage.copy_phone_at(phone.id, phone.name, change)

    def copy_latest(self, token: str | None) -> dict | None:
        """The generation and newest change number, and this PC app's build (a new build: the
        phone checks its copy in full). None for an approval phone: it keeps no copy."""
        if self.phone_for(token).kind != BACKUP:
            return None
        current, latest = self.storage.copy_latest()
        from pawnshop.live_copy import RULES, pc_build

        return {"generation": current, "latest": latest, "pc": pc_build(), "rules": RULES,
                "now": self.now().isoformat(sep=" ", timespec="seconds")}  # the PC's clock: the phone checks its date

    def copy_changes(self, token: str | None, after: int, generation: str, limit: int | None = None) -> dict:
        """The changes after the phone's number (read-only for the phone; never a secret)."""
        phone = self._backup(token)
        answer = self.storage.copy_changes(after, generation, *(() if limit is None else (limit,)))
        if not answer["full"]:
            self.storage.copy_phone_at(phone.id, phone.name, after)
        return answer

    def copy_full(self, token: str | None, had: int = 0, had_generation: str = "", had_newest: str = "",
                  note_newer: Callable[[str, object], str] | None = None):
        """A fresh full copy. `had…`: the copy the phone has now (it keeps it as "Copy before the
        refresh"). If it is newer than these records (this PC restored from an older backup),
        History says so and the copy's header carries the note for the phone (`note_newer`
        words it)."""
        phone = self._backup(token)
        note = ""
        if had_generation:
            newer = self.storage.copy_compare(had_generation, had, had_newest)
            if newer is not None:
                self.storage.copy_phone_newer(phone.name, newer)
                note = note_newer(phone.name, newer) if note_newer else "newer"
        return self.storage.copy_full(note)

    def copy_deleted(self, token: str | None, on: str, reason: str) -> None:
        """The phone deleted its copy by itself (90 days without reaching the laptop): History."""
        phone = self.phone_for(token)
        self.storage.copy_phone_deleted(phone.name, on[:10], reason[:80])

    def copy_full_sent(self, token: str | None, change: int, reason: str) -> None:
        """A fresh full copy went out to this phone: in History, with why."""
        phone = self._backup(token)
        self.storage.copy_phone_full(phone.id, phone.name, change, reason)

    def copy_fingerprint(self, token: str | None, change: int | None = None, mine: str = "") -> dict:
        """The records' fingerprint now. With the phone's own (`mine`, at `change`): whether they
        agree (None if the phone is at another change number: it catches up and asks again).
        A difference is in History; the phone then takes a fresh full copy."""
        phone = self._backup(token)
        current, latest, mark, rows = self.storage.copy_fingerprint()
        agree = None
        if mine and change == latest:
            agree = mine == mark
            self.storage.copy_phone_checked(phone.id, phone.name, latest, agree)
        return {"generation": current, "change": latest, "fingerprint": mark, "rows": rows, "agree": agree}

    # ------------------------------------------------------------ Items to fetch, Look up (spec 6.12)

    def items(self, token: str | None) -> dict:
        self._approval(token)
        return self.storage.fetch_list()

    def items_after(self, token: str | None, item_id: int) -> list[dict]:
        if self.phone_for(token).kind != APPROVAL:
            return []
        return self.storage.fetch_after(item_id)

    def item(self, token: str | None, item_id: int) -> dict:
        self._approval(token)
        found = self.storage.fetch_detail(item_id)
        if found is None:
            raise SigninError("This item is not in the list")
        return found

    def item_done(self, token: str | None, item_id: int, done: bool) -> dict:
        """Done (or undone, after a mistake) on this phone: every phone sees it, and the
        change log has it."""
        phone = self._approval(token)
        found = self.storage.set_fetch_done(item_id, bool(done), phone.name)
        if found is None:
            raise SigninError("This item is not in the list")
        return found

    def lookup(self, token: str | None, typed: str) -> dict:
        """A loan by its item number, read-only."""
        self.phone_for(token)
        return self.storage.lookup(typed)

    def find(self, token: str | None, day: date, amount: int | None) -> dict:
        """The loans of a receipt's first line (the date, and the amount or none), read-only (0.2.3)."""
        self.phone_for(token)
        return self.storage.find(day, amount)

    def loan(self, token: str | None, loan_id: int) -> dict:
        """One of them, as Look up shows a loan, read-only (0.2.3)."""
        self.phone_for(token)
        return self.storage.loan(loan_id)

    def history(self, token: str | None, limit: int = HISTORY) -> list[dict]:
        """What an added phone sees of the boss's recent OKs, newest first."""
        self._approval(token)
        return self.storage.recent(limit)

    def approve_in_app(self, token: str | None, request_id: str, signature: str) -> Request:
        """The Boss OK app: its own key's signature over this one request's challenge (the
        phone asked for the fingerprint or its PIN first: the key works only after that)."""
        phone = self._approval(token)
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
        phone = self._approval(token)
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
        phone = self._approval(token)
        with self.lock:
            request = self._waiting(request_id)
            self._finish(request, "refused", "", phone.name)
            return request

    # ------------------------------------------------------------ the password, changed on the phone

    def change_password(self, token: str | None, current: str, new: str, repeat: str,
                        new_password_problem: Callable[[str, str], str | None]) -> None:
        """From an added phone, so nobody at the PC sees it typed. `new_password_problem`:
        the app's own rules for a new password."""
        phone = self._approval(token)
        with self.lock:
            self._password_ok(current, f"phone {phone.name}", "change the password")
            problem = new_password_problem(new, repeat)
            if problem:
                raise SigninError(problem)
            self.storage.set_password(new, by=phone.name)
        self.log("password changed", phone=phone.name)
