# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""The rules of the boss's phones (spec 6.12), part 1: Signin and the laptop's key and
certificate, with no network and no screens. A pretend Boss OK app (helpers.SoftApp)
stands in for the boss's phone; its key signs as the real app's does after the
fingerprint. Since B5 (18 Nov 2026) the app is the only phone way: nothing of the web
page (its pages, passkeys, the shop certificate, the test program) is left."""
import importlib.util
from datetime import datetime, timedelta, timezone

import pytest
from conftest import PROJECT
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID
from helpers import PASSWORD, SoftApp

from pawnshop import security
from pawnshop.phone import certs as certs_module
from pawnshop.phone.signin import (
    ADD_CODE_SECONDS, DEFAULT_PORT, REQUEST_SECONDS, NotAPhone, Phone, Settings, Signin, SigninError, Waiting,
    WrongPassword, app_add_message,
)
from pawnshop.ui.lock import new_password_problem


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


class MemoryStorage:
    """Signin's Storage, kept in memory (the app keeps it in its database: test_phones_app)."""

    def __init__(self):
        self.settings: dict | None = None
        self.phones: list[dict] = []
        self.password = security.hash_password(PASSWORD)
        self.events: list[tuple[str, dict]] = []

    def load_settings(self):
        return self.settings

    def save_settings(self, data):
        self.settings = dict(data)

    def load_phones(self):
        return [dict(p) for p in self.phones]

    def save_phones(self, phones):
        self.phones = [dict(p) for p in phones]

    def has_password(self):
        return self.password is not None

    def check_password(self, password):
        return security.check_password(password, *self.password)

    def set_password(self, password, by=""):
        self.password = security.hash_password(password)

    def log(self, event, details):
        self.events.append((event, details))

    def recent(self, limit):
        return []


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def storage():
    return MemoryStorage()


@pytest.fixture
def signin(storage, clock):
    return Signin(storage, computer="SHOP-PC", clock=clock, now=lambda: datetime(2026, 11, 18, 9, 0))


def add(s: Signin, name: str = "Boss's Samsung") -> SoftApp:
    """The app added with a one-time code (the boss said yes)."""
    app = SoftApp(name)
    code = s.new_add_code()
    _, app.token = s.add_app(code, name, app.public, app.sign(app_add_message(code)))
    return app


def approve(s: Signin, app: SoftApp, request_id: str):
    return s.approve_in_app(app.token, request_id, app.signature(request_id, s.requests[request_id].challenge))


def events(storage: MemoryStorage) -> list[str]:
    return [event for event, _ in storage.events]


# ============================================================== adding


def test_a_phone_is_added_with_the_password_once_and_a_one_time_code(signin, storage, clock):
    with pytest.raises(WrongPassword):
        signin.start_adding("wrong")
    code = signin.start_adding(PASSWORD)
    app = SoftApp()
    phone, token = signin.add_app(code, "  Boss's Samsung  ", app.public, app.sign(app_add_message(code)))
    assert phone.name == "Boss's Samsung" and phone.app_key == app.public and phone.last_used is None
    assert token not in str(storage.phones) and storage.phones[0]["token_hash"] == phone.token_hash  # only its hash
    assert set(storage.phones[0]) == {"id", "name", "added", "token_hash", "app_key", "last_used", "kind", "restore_code_at"}
    other = SoftApp("Another")
    with pytest.raises(SigninError, match="run out or was used"):  # a code works once
        signin.add_app(code, "x", other.public, other.sign(app_add_message(code)))
    first, newest = signin.new_add_code(), signin.new_add_code()
    with pytest.raises(SigninError, match="run out or was used"):  # only the newest QR code works
        signin.add_app(first, "x", other.public, other.sign(app_add_message(first)))
    clock.t += ADD_CODE_SECONDS + 1
    with pytest.raises(SigninError, match="run out"):
        signin.add_app(newest, "x", other.public, other.sign(app_add_message(newest)))
    signin.stop_adding()  # the QR hidden: nothing opens
    assert signin.adding == {}
    assert events(storage) == ["wrong password", "add a phone: QR shown", "phone added",
                               "add a phone: QR shown", "add a phone: QR shown"]


def test_only_an_added_phone_sees_or_answers(signin):
    app = add(signin)
    request = signin.ask("Open Admin")
    for token in (None, "", "someone else's"):
        with pytest.raises(NotAPhone, match="not added"):
            signin.waiting(token)
        with pytest.raises(NotAPhone):
            signin.refuse(token, request.id)
    assert [r["action"] for r in signin.waiting(app.token)] == ["Open Admin"]


def test_removing_a_phone_stops_its_token_at_once(signin, storage):
    app, other = add(signin), add(signin, "Boss's Redmi")
    signin.remove_phone(signin.phones[0].id)
    with pytest.raises(NotAPhone):
        signin.waiting(app.token)
    assert signin.waiting(other.token) == [] and [p["name"] for p in storage.phones] == ["Boss's Redmi"]
    assert ("phone removed", {"phone": "Boss's Samsung"}) in storage.events


# ============================================================== approving


def test_approving_needs_this_phones_own_key_for_that_one_request(signin, storage):
    app, other = add(signin), add(signin, "Boss's Redmi")
    request = signin.ask("Open History")
    with pytest.raises(SigninError, match="fingerprint check failed"):  # another phone's key, with this token
        signin.approve_in_app(app.token, request.id, other.signature(request.id, request.challenge))
    with pytest.raises(SigninError, match="fingerprint check failed"):  # signed for another request
        signin.approve_in_app(app.token, request.id, app.signature(request.id, b"another request's challenge"))
    with pytest.raises(SigninError, match="fingerprint check failed"):
        signin.approve_in_app(app.token, request.id, "not a signature")
    assert request.status == "waiting"
    approve(signin, app, request.id)
    assert (request.status, request.how, request.by) == ("approved", "the app", "Boss's Samsung")
    assert signin.use(request.id) and not signin.use(request.id)  # acted on once only
    with pytest.raises(SigninError, match="approved: nothing to do"):
        approve(signin, app, request.id)
    assert signin.phones[0].last_used == "2026-11-18 09:00:00"
    assert events(storage)[-4:] == ["approve refused", "approve refused", "approve refused", "approved"]


def test_a_request_lasts_60_seconds_and_a_new_one_cancels_the_one_before(signin, clock, storage):
    app = add(signin)
    first = signin.ask("Open Admin")
    second = signin.ask("Open History")
    assert first.status == "cancelled" and signin.asking() is second
    clock.t += REQUEST_SECONDS - 1
    assert signin.waiting(app.token)[0]["seconds"] == 1
    clock.t += 1
    assert signin.waiting(app.token) == [] and second.status == "expired" and signin.asking() is None
    with pytest.raises(SigninError, match="expired"):
        approve(signin, app, second.id)
    assert events(storage)[-4:] == ["request", "cancelled", "request", "expired"]


def test_refuse_cancel_and_every_outcome_are_logged(signin, storage):
    app = add(signin)
    signin.refuse(app.token, signin.ask("Open Admin").id)
    signin.cancel(signin.ask("Open History").id)
    signin.ask("Show the figures")
    signin.cancel_all()  # the app closing
    ends = [(event, d.get("action"), d.get("phone")) for event, d in storage.events if "action" in d]
    assert ends == [("request", "Open Admin", None), ("refused", "Open Admin", "Boss's Samsung"),
                    ("request", "Open History", None), ("cancelled", "Open History", ""),
                    ("request", "Show the figures", None), ("cancelled", "Show the figures", "")]


def test_the_password_in_the_app_or_on_the_pc_five_tries_then_a_minute(signin, clock, storage):
    app = add(signin)
    request = signin.ask("Open Admin")
    for _ in range(2):
        with pytest.raises(WrongPassword):
            signin.approve_with_password(app.token, request.id, "wrong")
    for _ in range(2):
        with pytest.raises(WrongPassword):
            signin.approve_on_pc(request.id, "wrong")
    with pytest.raises(Waiting) as waited:  # counted together: the 5th
        signin.approve_on_pc(request.id, "wrong")
    assert waited.value.seconds == 60
    with pytest.raises(Waiting):  # even the right one waits
        signin.approve_with_password(app.token, request.id, PASSWORD)
    clock.t += 61
    request = signin.ask("Open Admin")
    signin.approve_with_password(app.token, request.id, PASSWORD)
    assert (request.status, request.how) == ("approved", "password on the phone")
    request = signin.ask("Open History")
    signin.approve_on_pc(request.id, PASSWORD)
    assert (request.status, request.how, request.by) == ("approved", "password on the PC", "")
    wrong = [d["where"] for event, d in storage.events if event == "wrong password"]
    assert wrong == ["phone Boss's Samsung"] * 2 + ["PC"] * 3


def test_the_boss_password_is_changed_on_the_phone(signin, storage):
    app = add(signin)
    with pytest.raises(WrongPassword):
        signin.change_password(app.token, "wrong", "new-gold-99", "new-gold-99", new_password_problem)
    with pytest.raises(SigninError):  # the app's own rules
        signin.change_password(app.token, PASSWORD, "abc", "abc", new_password_problem)
    with pytest.raises(NotAPhone):
        signin.change_password(None, PASSWORD, "new-gold-99", "new-gold-99", new_password_problem)
    signin.change_password(app.token, PASSWORD, "new-gold-99", "new-gold-99", new_password_problem)
    assert storage.check_password("new-gold-99") and events(storage)[-1] == "password changed"


# ============================================================== settings


def test_only_the_port_is_a_setting_and_a_change_is_logged(signin, storage):
    assert signin.settings == Settings(port=DEFAULT_PORT) and DEFAULT_PORT == 8443
    for bad in (80, 1023, 65536):
        with pytest.raises(SigninError, match="1024 to 65535"):
            signin.set_port(bad)
    signin.set_port(8444)
    signin.set_port(8444)  # the same: no new row
    assert storage.settings == {"port": 8444}
    assert [(e, d) for e, d in storage.events if e == "port"] == [("port", {"old": 8443, "new": 8444})]


def test_settings_and_phones_from_before_b5_are_read_without_the_web_pages_parts(storage, clock):
    """A database the upgrade has not seen (migration 14 cleans the app's own: test_phones_app)."""
    storage.settings = {"name": "pawnshop.lan", "names": ["pawnshop.lan"], "address": "192.168.1.50",
                        "port": 8450, "discoverable": True, "use_address": False}
    app = SoftApp()
    storage.phones = [
        {"id": "a1", "name": "Old web phone", "added": "2026-11-17 09:00:00", "token_hash": "x" * 64,
         "credential_id": "abc", "public_key": "def", "sign_count": 3, "user_id": "u", "origin": "https://pawnshop.lan:8443"},
        {"id": "b2", "name": "Boss's Samsung", "added": "2026-11-18 09:00:00", "token_hash": "y" * 64,
         "credential_id": None, "public_key": None, "sign_count": 0, "user_id": None, "origin": None,
         "last_used": None, "app_key": app.public},
    ]
    signin = Signin(storage, computer="SHOP-PC", clock=clock)
    assert signin.settings.port == 8450
    assert signin.phones == [Phone("b2", "Boss's Samsung", "2026-11-18 09:00:00", "y" * 64, app.public)]


# ============================================================== the laptop's key and certificate


def test_the_laptops_certificate_is_its_own_and_its_key_is_kept():
    keys = {}
    now = datetime(2026, 11, 18, 9, 0, tzinfo=timezone.utc)
    first = certs_module.ensure(keys.get, keys.__setitem__, now)
    assert set(keys) == {"laptop_key", "laptop"}
    cert = first.laptop
    assert cert.issuer == cert.subject  # the laptop's own: no certificate authority
    assert cert.not_valid_before_utc == now - timedelta(days=3)  # the phones' clocks may differ
    assert cert.not_valid_after_utc == now + timedelta(days=397)
    cert.verify_directly_issued_by(cert)
    assert not cert.extensions.get_extension_for_class(x509.BasicConstraints).value.ca
    pin = first.laptop_pin
    assert certs_module.ensure(keys.get, keys.__setitem__, now + timedelta(days=300)).laptop == cert  # not yet
    renewed = certs_module.ensure(keys.get, keys.__setitem__, now + timedelta(days=368))  # 29 days left
    assert renewed.laptop.serial_number != cert.serial_number and renewed.laptop_pin == pin
    assert renewed.key_pem == first.key_pem


def test_a_certificate_from_the_shop_authority_is_made_again_with_the_same_key():
    """Before B5 a certificate authority made the laptop's certificate; the key stays, so
    Boss OK, which trusts the laptop by its key's pin, keeps working."""
    now = datetime(2026, 11, 18, 9, 0, tzinfo=timezone.utc)
    laptop_key, authority = ec.generate_private_key(ec.SECP256R1()), ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "pawnshop.lan")])
    old = (x509.CertificateBuilder().subject_name(name)
           .issuer_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Pawn shop phone sign-in")]))
           .public_key(laptop_key.public_key()).serial_number(1).not_valid_before(now - timedelta(days=3))
           .not_valid_after(now + timedelta(days=397)).sign(authority, hashes.SHA256()))
    keys = {"laptop": old.public_bytes(serialization.Encoding.PEM).decode(),
            "laptop_key": laptop_key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                                   serialization.NoEncryption()).decode()}
    made = certs_module.ensure(keys.get, keys.__setitem__, now)
    assert made.laptop.issuer == made.laptop.subject and made.laptop != old
    assert made.laptop_pin == certs_module.key_pin(laptop_key.public_key())
    other_key = ec.generate_private_key(ec.SECP256R1())  # a certificate for another key: made again too
    keys["laptop_key"] = other_key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                                 serialization.NoEncryption()).decode()
    assert certs_module.ensure(keys.get, keys.__setitem__, now).laptop_pin == certs_module.key_pin(other_key.public_key())


# ============================================================== nothing of the web page is left


def test_nothing_of_the_web_page_is_left():
    assert importlib.util.find_spec("pawnshop.phone.pages") is None
    assert not (PROJECT / "phone_signin_test").exists() and not (PROJECT / "PHONE_SIGNIN_PLAN.md").exists()
    requirements = (PROJECT / "requirements.txt").read_text(encoding="utf-8").lower()
    for package in ("webauthn", "cbor2", "pyopenssl", "pyasn1", "typing-extensions"):
        assert package not in requirements, package
    for path in (PROJECT / "pawnshop").rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        assert "import webauthn" not in text and "from webauthn" not in text, path
