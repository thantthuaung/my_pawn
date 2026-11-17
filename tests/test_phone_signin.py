# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""Stage 1 of the boss's phone sign-in (PHONE_SIGNIN_PLAN.md): the separate test program.

A pretend phone (a software passkey, made and used as Chrome makes and uses one) stands
in for the boss's Android phone, so every rule is checked without a phone. The real
phone test is the plan's home test and shop test."""
import base64
import hashlib
import http.client
import ipaddress
import json
import os
import socket
import ssl
from datetime import datetime, timedelta, timezone

import cbor2
import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID
from cryptography.x509.verification import PolicyBuilder, Store, VerificationError

from pawnshop.phone import certs as certs_module
from pawnshop.phone import web
from pawnshop.phone.signin import (
    ADD_CODE_SECONDS,
    REQUEST_SECONDS,
    NotAPhone,
    Signin,
    SigninError,
    Waiting,
    check_address,
    check_name,
)
from phone_signin_test import folder as folder_module
from phone_signin_test.storage import FileStorage

NAME = "pawnshop.test"
ADDRESS = "192.168.77.7"  # the laptop's fixed address in these tests
PASSWORD = "test-1234"


def b64u(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


class SoftPhone:
    """A pretend phone with one passkey. `uv`: the fingerprint (user verification) was checked."""

    def __init__(self, origin: str):
        self.origin = origin
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.credential_id = os.urandom(16)
        self.count = 0
        self.token: str | None = None

    def _client_data(self, kind: str, challenge: str, origin: str | None = None) -> bytes:
        return json.dumps({"type": kind, "challenge": challenge, "origin": origin or self.origin,
                           "crossOrigin": False}).encode()

    def create(self, options_json: str, uv: bool = True) -> dict:
        options = json.loads(options_json)
        numbers = self.key.public_key().public_numbers()
        cose = {1: 2, 3: -7, -1: 1, -2: numbers.x.to_bytes(32, "big"), -3: numbers.y.to_bytes(32, "big")}
        flags = 0x01 | (0x04 if uv else 0) | 0x40
        auth = (hashlib.sha256(options["rp"]["id"].encode()).digest() + bytes([flags]) + self.count.to_bytes(4, "big")
                + bytes(16) + len(self.credential_id).to_bytes(2, "big") + self.credential_id + cbor2.dumps(cose))
        attestation = cbor2.dumps({"fmt": "none", "attStmt": {}, "authData": auth})
        return {
            "id": b64u(self.credential_id), "rawId": b64u(self.credential_id), "type": "public-key",
            "authenticatorAttachment": "platform", "clientExtensionResults": {},
            "response": {"clientDataJSON": b64u(self._client_data("webauthn.create", options["challenge"])),
                         "attestationObject": b64u(attestation), "transports": ["internal"]},
        }

    def get(self, options_json: str, uv: bool = True, origin: str | None = None) -> dict:
        options = json.loads(options_json)
        self.count += 1
        flags = 0x01 | (0x04 if uv else 0)
        auth = hashlib.sha256(options["rpId"].encode()).digest() + bytes([flags]) + self.count.to_bytes(4, "big")
        client = self._client_data("webauthn.get", options["challenge"], origin)
        signature = self.key.sign(auth + hashlib.sha256(client).digest(), ec.ECDSA(hashes.SHA256()))
        return {
            "id": b64u(self.credential_id), "rawId": b64u(self.credential_id), "type": "public-key",
            "authenticatorAttachment": "platform", "clientExtensionResults": {},
            "response": {"clientDataJSON": b64u(client), "authenticatorData": b64u(auth),
                         "signature": b64u(signature), "userHandle": None},
        }


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def signin(tmp_path, clock):
    storage = FileStorage(tmp_path)
    storage.save_settings({"name": NAME, "names": [NAME], "port": 8443})
    s = Signin(storage, clock=clock, now=lambda: datetime(2026, 11, 17, 10, 0))
    storage.set_password(PASSWORD)
    return s


def add_phone(s: Signin, name: str = "Boss's Samsung") -> SoftPhone:
    phone = SoftPhone(s.settings.origin)
    code = s.start_adding(PASSWORD)
    options = s.add_options(code, name, s.settings.origin)
    _, phone.token = s.finish_adding(code, phone.create(options), s.settings.origin)
    return phone


def ensure(names, address=None, now=None, keys=None):
    """The certificates, kept in `keys` (a dict) as the app keeps them in its database."""
    keys = {} if keys is None else keys
    made = certs_module.ensure(keys.get, keys.__setitem__, names, address, now)
    return made, keys


def approve(s: Signin, phone: SoftPhone, request_id: str, **kwargs):
    return s.approve(phone.token, request_id, phone.get(s.approve_options(phone.token, request_id), **kwargs))


def events(s: Signin) -> list[str]:
    return [line["event"] for line in s.storage.log_lines]


# ============================================================== phones


def test_a_phone_is_added_with_the_password_once_and_a_one_time_code(signin, clock, tmp_path):
    with pytest.raises(SigninError, match="not the password"):
        signin.start_adding("wrong")
    phone = SoftPhone(signin.settings.origin)
    code = signin.start_adding(PASSWORD)
    options = json.loads(signin.add_options(code, "Boss's Samsung", signin.settings.origin))
    assert options["rp"]["id"] == NAME and options["authenticatorSelection"]["userVerification"] == "required"
    assert options["authenticatorSelection"]["authenticatorAttachment"] == "platform"
    with pytest.raises(SigninError, match="not accepted"):  # no fingerprint, face or screen lock
        signin.finish_adding(code, phone.create(json.dumps(options), uv=False), signin.settings.origin)
    added, token = signin.finish_adding(code, phone.create(json.dumps(options)), signin.settings.origin)
    assert added.name == "Boss's Samsung" and signin.phone_for(token) is added
    with pytest.raises(SigninError, match="run out or was used"):  # one time only
        signin.add_options(code, "again", signin.settings.origin)
    saved = json.loads((tmp_path / "phones.json").read_text())
    assert saved[0]["token_hash"] == hashlib.sha256(token.encode()).hexdigest() and token not in json.dumps(saved)
    late = signin.start_adding(PASSWORD)
    clock.t += ADD_CODE_SECONDS + 1
    with pytest.raises(SigninError, match="run out"):
        signin.add_options(late, "late", signin.settings.origin)
    assert "phone added" in events(signin) and "wrong password" in events(signin)


def test_each_phone_gets_its_own_user_so_a_new_passkey_never_replaces_another(signin):
    first, second = add_phone(signin, "Samsung"), add_phone(signin, "Pixel")
    users = {phone.user_id for phone in signin.phones}
    assert len(users) == 2 and first.token != second.token
    code = signin.start_adding(PASSWORD)
    excluded = json.loads(signin.add_options(code, "third", signin.settings.origin))["excludeCredentials"]
    assert {c["id"] for c in excluded} == {b64u(first.credential_id), b64u(second.credential_id)}


def test_only_a_registered_phone_sees_or_answers(signin):
    request = signin.ask("Open Admin")
    for token in (None, "made-up"):
        with pytest.raises(NotAPhone):
            signin.waiting(token)
        with pytest.raises(NotAPhone):
            signin.refuse(token, request.id)
        with pytest.raises(NotAPhone):
            signin.approve_options(token, request.id)
    phone = add_phone(signin)
    [shown] = signin.waiting(phone.token)
    assert (shown["id"], shown["action"], shown["seconds"]) == (request.id, "Open Admin", 60)


def test_removing_a_phone_stops_its_token_at_once(signin):
    phone, other = add_phone(signin, "Lost phone"), add_phone(signin, "Pixel")
    signin.remove_phone(signin.phone_for(phone.token).id)
    request = signin.ask("Open Admin")
    with pytest.raises(NotAPhone):
        signin.waiting(phone.token)
    with pytest.raises(NotAPhone):
        signin.approve_options(phone.token, request.id)
    assert approve(signin, other, request.id).status == "approved"  # the other phone still works
    assert "phone removed" in events(signin)


# ============================================================== requests


def test_approving_needs_this_phones_passkey_with_user_verification(signin):
    phone = add_phone(signin)
    request = signin.ask("Allow a payment past the 1-year date · B-1")
    with pytest.raises(SigninError, match="passkey check failed"):  # no fingerprint, face or screen lock
        approve(signin, phone, request.id, uv=False)
    with pytest.raises(SigninError, match="passkey check failed"):  # from another address
        approve(signin, phone, request.id, origin="https://evil.test")
    done = approve(signin, phone, request.id)
    assert (done.status, done.how, done.by) == ("approved", "passkey", "Boss's Samsung")
    with pytest.raises(SigninError, match="approved: nothing to do"):  # single use
        approve(signin, phone, request.id)
    assert signin.phone_for(phone.token).last_used == "2026-11-17 10:00:00"


def test_a_passkey_check_is_tied_to_its_one_request(signin):
    phone = add_phone(signin)
    first = signin.ask("Open Admin")
    used_for_first = phone.get(signin.approve_options(phone.token, first.id))
    second = signin.ask("Open History")  # a new request (the first is cancelled)
    assert signin.status(first.id).status == "cancelled"
    with pytest.raises(SigninError, match="passkey check failed"):
        signin.approve(phone.token, second.id, used_for_first)  # the first's check can't open the second
    assert signin.status(second.id).status == "waiting"
    assert approve(signin, phone, second.id).status == "approved"


def test_passkeys_synced_between_the_phones_dont_mix_them_up(signin):
    """If Google syncs the passkeys, a phone could hold the other's: the token decides which phone it is."""
    samsung, pixel = add_phone(signin, "Samsung"), add_phone(signin, "Pixel")
    request = signin.ask("Open Admin")
    synced = samsung.get(signin.approve_options(samsung.token, request.id))
    with pytest.raises(SigninError, match="not this phone's"):
        signin.approve(pixel.token, request.id, synced)
    assert signin.status(request.id).status == "waiting"
    assert approve(signin, pixel, request.id).by == "Pixel"


def test_a_request_lasts_60_seconds(signin, clock):
    phone = add_phone(signin)
    request = signin.ask("Open Admin")
    clock.t += REQUEST_SECONDS - 1
    assert signin.seconds_left(request) == 1 and signin.status(request.id).status == "waiting"
    options = signin.approve_options(phone.token, request.id)
    clock.t += 1
    assert signin.status(request.id).status == "expired" and signin.waiting(phone.token) == []
    with pytest.raises(SigninError, match="expired"):
        signin.approve(phone.token, request.id, phone.get(options))
    assert events(signin)[-1] == "expired"


def test_refuse_cancel_and_every_outcome_are_logged(signin, tmp_path):
    phone = add_phone(signin)
    refused = signin.refuse(phone.token, signin.ask("Open Admin").id)
    assert (refused.status, refused.by) == ("refused", "Boss's Samsung")
    cancelled = signin.ask("Open History")
    signin.cancel(cancelled.id)
    assert signin.status(cancelled.id).status == "cancelled"
    lines = [json.loads(line) for line in (tmp_path / "log.jsonl").read_text().splitlines()]
    assert [line["event"] for line in lines if line["event"] in ("request", "refused", "cancelled")] == [
        "request", "refused", "request", "cancelled"
    ]
    assert lines[-1]["action"] == "Open History"


def test_the_password_on_the_phone_or_the_pc_five_tries_then_a_minute(signin, clock):
    phone = add_phone(signin)
    request = signin.ask("Open Admin")
    for _ in range(3):
        with pytest.raises(SigninError, match="not the password"):
            signin.approve_with_password(phone.token, request.id, "wrong")
    with pytest.raises(SigninError, match="not the password"):
        signin.approve_on_pc(request.id, "wrong")
    with pytest.raises(Waiting) as waiting:  # the 5th wrong try in a row, phone and PC together
        signin.approve_on_pc(request.id, "wrong")
    assert waiting.value.seconds == 60
    clock.t += 30
    with pytest.raises(Waiting):  # even the right one waits
        signin.approve_with_password(phone.token, request.id, PASSWORD)
    assert events(signin).count("wrong password") == 5 and "password refused: waiting" in events(signin)
    later = signin.ask("Open Admin")
    clock.t += 31
    done = signin.approve_on_pc(later.id, PASSWORD)
    assert (done.status, done.how) == ("approved", "password on the PC")
    on_phone = signin.approve_with_password(phone.token, signin.ask("Open History").id, PASSWORD)
    assert (on_phone.how, on_phone.by) == ("password on the phone", "Boss's Samsung")


# ============================================================== the name and the certificates


def test_names_are_checked_and_a_new_one_needs_a_new_certificate(signin, tmp_path):
    assert check_name(" PAWNSHOP.Local. ") == "pawnshop.local"
    for bad in ("pawnshop", "192.168.1.50x y", "-bad.lan", "a..b"):
        with pytest.raises(SigninError):
            check_name(bad)
    assert signin.use_name("pawnshop.lan") is True  # not one the certificate may carry yet
    assert signin.use_name(NAME) is False
    saved = json.loads((tmp_path / "settings.json").read_text())
    assert saved["name"] == NAME and saved["names"] == [NAME, "pawnshop.lan"]
    assert signin.settings.origin == "https://pawnshop.test:8443"


def verify(certs: certs_module.Certs, name: str, leaf: x509.Certificate | None = None) -> None:
    store = Store([certs.ca])
    when = datetime.now(timezone.utc)
    verifier = PolicyBuilder().store(store).time(when).build_server_verifier(x509.DNSName(name))
    verifier.verify(leaf or certs.laptop, [])


def test_the_shop_certificate_vouches_only_for_the_shops_names(tmp_path):
    names = ["pawnshop.lan", "pawnshop.local", "macbook.local"]
    made, keys = ensure(names)
    for name in names:
        verify(made, name)
    assert made.names == names and made.fingerprint.count(":") == 31
    assert made.ca.extensions.get_extension_for_class(x509.NameConstraints).critical
    # Even with the authority's key, a certificate for another site is refused (name constraints).
    key = ec.generate_private_key(ec.SECP256R1())
    ca_key = serialization.load_pem_private_key(keys[certs_module.CA_KEY].encode(), None)
    rogue = (
        x509.CertificateBuilder()
        .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "bank.example")]))
        .issuer_name(made.ca.subject).public_key(key.public_key()).serial_number(x509.random_serial_number())
        .not_valid_before(datetime.now(timezone.utc) - timedelta(days=1))
        .not_valid_after(datetime.now(timezone.utc) + timedelta(days=30))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName("bank.example")]), critical=False)
        .sign(ca_key, hashes.SHA256())
    )
    with pytest.raises(VerificationError):
        verify(made, "bank.example", rogue)


def test_the_laptop_certificate_starts_days_back_and_is_made_again_only_when_needed(tmp_path):
    now = datetime(2026, 11, 17, 9, 0, tzinfo=timezone.utc)
    first, keys = ensure(["pawnshop.lan", "pawnshop.local"], now=now)
    assert first.laptop.not_valid_before_utc == now - timedelta(days=3)
    assert first.laptop.not_valid_after_utc == now + timedelta(days=397)
    again, _ = ensure(["pawnshop.lan", "pawnshop.local"], now=now + timedelta(days=100), keys=keys)
    assert again.ca == first.ca and again.laptop == first.laptop  # nothing to install again
    later = now + timedelta(days=380)  # within 30 days of the end: a new laptop certificate, same authority
    renewed, _ = ensure(["pawnshop.lan", "pawnshop.local"], now=later, keys=keys)
    assert renewed.ca == first.ca and renewed.laptop.serial_number != first.laptop.serial_number
    other, _ = ensure(["pawnshop.home"], now=later, keys=keys)  # a name it may not vouch for
    assert other.ca != first.ca  # a new authority: the phones install it again


# ============================================================== never the shop's records


def test_the_test_keeps_to_a_folder_of_its_own(tmp_path, monkeypatch):
    shop = tmp_path / "PawnShop"
    shop.mkdir()
    monkeypatch.setattr(folder_module, "shop_data_folder", lambda: shop)
    for bad in (shop, shop / "phones"):
        with pytest.raises(folder_module.NotThisFolder, match="shop's data folder"):
            folder_module.check(bad)
    records = tmp_path / "elsewhere"
    records.mkdir()
    (records / "pawnshop.db").write_bytes(b"")
    with pytest.raises(folder_module.NotThisFolder, match="shop's records"):
        folder_module.check(records)
    own = folder_module.check(tmp_path / "PawnShopPhoneTest")
    assert own.is_dir() and folder_module.default_folder().name == "PawnShopPhoneTest"


# ============================================================== over HTTPS, as the phone talks to it


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class Https(http.client.HTTPSConnection):
    """Connects to this computer but checks the certificate for NAME (or the address), as the phone does."""

    def __init__(self, port: int, context: ssl.SSLContext, host: str = NAME):
        super().__init__(host, port, context=context)
        self.real_port = port

    def connect(self):
        sock = socket.create_connection(("127.0.0.1", self.real_port), timeout=5)
        self.sock = self._context.wrap_socket(sock, server_hostname=self.host)


@pytest.fixture
def served(signin, tmp_path):
    signin.settings.port = free_port()
    signin.settings.address = ADDRESS
    made, _ = ensure([NAME], ADDRESS)
    server = web.phone_server(signin, made, host="127.0.0.1", new_password_problem=lambda new, repeat: None)
    context = ssl.create_default_context(cadata=made.ca.public_bytes(serialization.Encoding.PEM).decode())
    yield signin, made, server, context
    server.stop()


def call(context, port, method, path, body=None, cookie=None, origin: bool | str = True, host: str = NAME):
    connection = Https(port, context, host)
    headers = {"Content-Type": "application/json"}
    if origin:
        headers["Origin"] = origin if isinstance(origin, str) else f"https://{host}:{port}"
    if cookie:
        headers["Cookie"] = cookie
    connection.request(method, path, json.dumps(body) if body is not None else None, headers)
    response = connection.getresponse()
    data = response.read()
    connection.close()
    return response, data


def test_the_phone_pages_over_https_end_to_end(served):
    signin, made, server, context = served
    port = server.port
    response, page = call(context, port, "GET", "/")
    assert response.status == 200 and b"Pawn shop" in page and b"navigator.credentials" in page
    response, data = call(context, port, "GET", "/api/waiting")
    assert response.status == 403 and json.loads(data)["not_a_phone"]  # not added yet: sees nothing

    phone = SoftPhone(signin.settings.origin)
    code = signin.start_adding(PASSWORD)
    response, options = call(context, port, "POST", "/api/add/options", {"code": code, "name": "Samsung"})
    response, _ = call(context, port, "POST", "/api/add/finish", {"code": code, "credential": phone.create(options)})
    cookie_header = response.getheader("Set-Cookie")
    assert response.status == 200 and "HttpOnly" in cookie_header and "Secure" in cookie_header
    cookie = cookie_header.split(";")[0]

    request = signin.ask("Open Admin")
    response, data = call(context, port, "GET", "/api/waiting", cookie=cookie)
    assert [r["action"] for r in json.loads(data)["requests"]] == ["Open Admin"]
    response, options = call(context, port, "POST", "/api/approve/options", {"id": request.id}, cookie=cookie)
    response, data = call(context, port, "POST", "/api/approve", {"id": request.id, "credential": phone.get(options)},
                          cookie=cookie)
    assert json.loads(data) == {"status": "approved"} and signin.status(request.id).how == "passkey"

    refused = signin.ask("Open History")
    for elsewhere in (False, "https://evil.test"):  # a POST must come from the page itself, even with the token
        response, data = call(context, port, "POST", "/api/refuse", {"id": refused.id}, cookie=cookie, origin=elsewhere)
        assert response.status == 403 and json.loads(data)["error"].startswith("Open this page as")
    assert signin.status(refused.id).status == "waiting"
    response, data = call(context, port, "POST", "/api/refuse", {"id": refused.id}, cookie=cookie)
    assert json.loads(data) == {"status": "refused"}
    wrong = signin.ask("Open History")
    response, data = call(context, port, "POST", "/api/password", {"id": wrong.id, "password": "nope"}, cookie=cookie)
    assert response.status == 400 and "not the password" in json.loads(data)["error"]


def test_the_certificate_download_only_while_its_qr_shows(signin, tmp_path):
    made, _ = ensure([NAME])
    port = free_port()
    server = web.certificate_server(signin, made, port, host="127.0.0.1")
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    connection.request("GET", "/shop-ca.crt")
    response = connection.getresponse()
    assert response.status == 200 and response.read() == made.ca_der
    assert response.getheader("Content-Type") == "application/x-x509-ca-cert"
    connection.request("GET", "/api/waiting")  # nothing else over plain HTTP
    response = connection.getresponse()
    assert response.status == 404
    response.read()
    connection.close()
    server.stop()
    with pytest.raises(OSError):
        socket.create_connection(("127.0.0.1", port), timeout=2).close()


# ============================================================== the PC window


@pytest.fixture
def window(signin, qapp):
    from phone_signin_test.window import TestWindow

    signin.settings.port = free_port()
    shown = TestWindow(signin, cert_port=free_port(), listen="127.0.0.1")
    shown.show()
    qapp.processEvents()
    yield shown
    shown.close()


def test_the_pc_shows_the_address_then_use_your_phone(window, signin, clock, qapp):
    assert window.address.text() == signin.settings.origin
    assert "Waiting for phones" in window.server_state.text()
    phone = add_phone(signin)
    window.action_box.setCurrentIndex(1)
    window.ask_button.click()
    assert window.stack.currentIndex() == 3 and window.use_phone.isVisible()
    assert window.request_left.text() == "60 seconds left"
    approve(signin, phone, window.request_id)
    window.tick()
    assert window.request_result.text() == "Approved · passkey · Boss's Samsung" and not window.use_phone.isVisible()
    window.ask_button.click()
    clock.t += REQUEST_SECONDS
    window.tick()
    assert window.request_result.text() == "Expired: no answer in 60 seconds"


def test_the_pc_backup_password_is_limited_and_logged(window, signin):
    window.ask_button.click()
    window.pc_link.click()
    assert window.pc_ask.isVisible()
    for _ in range(4):
        window.pc_password.setText("wrong")
        window.pc_yes.click()
    assert window.pc_error.text() == "That is not the password. Try again."
    window.pc_password.setText("wrong")
    window.pc_yes.click()
    assert window.pc_error.text() == "Too many wrong passwords. Wait 60 seconds."
    assert events(signin).count("wrong password") == 5


def test_the_certificate_qr_starts_and_stops_the_download(window, signin):
    window.cert_button.click()
    assert window.cert_server is not None and window.stack.currentIndex() == 1
    assert window.cert_url.text().startswith("http://") and window.fingerprint.text().startswith("Certificate code")
    port = window.cert_server.port
    window.cert_done.click()
    assert window.cert_server is None
    with pytest.raises(OSError):
        socket.create_connection(("127.0.0.1", port), timeout=2).close()


# ============================================================== the laptop's address: the password only


def test_the_certificate_also_covers_the_laptops_fixed_address_and_no_other(tmp_path):
    made, keys = ensure([NAME, "pawnshop.lan"], ADDRESS)
    assert made.addresses == [ADDRESS] and made.names == [NAME, "pawnshop.lan"]
    store = Store([made.ca])
    when = datetime.now(timezone.utc)
    for name in (x509.IPAddress(ipaddress.ip_address(ADDRESS)), x509.DNSName(NAME)):
        PolicyBuilder().store(store).time(when).build_server_verifier(name).verify(made.laptop, [])
    # Even with the authority's key, a certificate for another address is refused.
    ca_key = serialization.load_pem_private_key(keys[certs_module.CA_KEY].encode(), None)
    key = ec.generate_private_key(ec.SECP256R1())
    other = (
        x509.CertificateBuilder()
        .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "router")]))
        .issuer_name(made.ca.subject).public_key(key.public_key()).serial_number(x509.random_serial_number())
        .not_valid_before(when - timedelta(days=1)).not_valid_after(when + timedelta(days=30))
        .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address("192.168.77.1"))]),
                       critical=False)
        .sign(ca_key, hashes.SHA256())
    )
    with pytest.raises(VerificationError):
        PolicyBuilder().store(store).time(when).build_server_verifier(
            x509.IPAddress(ipaddress.ip_address("192.168.77.1"))
        ).verify(other, [])
    same, _ = ensure([NAME, "pawnshop.lan"], ADDRESS, keys=keys)
    assert same.ca == made.ca and same.laptop == made.laptop  # nothing to install again
    moved, _ = ensure([NAME, "pawnshop.lan"], "192.168.77.8", keys=keys)
    assert moved.ca != made.ca  # another address: a new authority


def test_addresses_are_checked():
    assert check_address(" 192.168.1.50 ") == "192.168.1.50" and check_address("") == ""
    for bad in ("pawnshop.lan", "8.8.8.8", "192.168.1.300", "::1"):
        with pytest.raises(SigninError):
            check_address(bad)


def test_at_the_address_a_phone_is_added_and_approves_with_the_password_only(signin):
    signin.use_address(ADDRESS)
    at_address = signin.settings.address_origin
    assert at_address == f"https://{ADDRESS}:8443" and signin.settings.origins == [signin.settings.origin, at_address]
    code = signin.start_adding(PASSWORD)
    with pytest.raises(SigninError, match="need the shop's name"):
        signin.add_options(code, "Pixel", at_address)  # no passkeys at an address
    with pytest.raises(SigninError, match="Open this page as"):
        signin.add_without_passkey(code, "Pixel", "https://evil.test")
    with pytest.raises(SigninError, match="with its passkey"):
        signin.add_without_passkey(code, "Pixel", signin.settings.origin)  # at the name: the passkey
    phone, token = signin.add_without_passkey(code, "Pixel", at_address)
    assert not phone.has_passkey and signin.phone_for(token) is phone
    request = signin.ask("Open Admin")
    assert [r["id"] for r in signin.waiting(token)] == [request.id]
    with pytest.raises(SigninError, match="use the password"):
        signin.approve_options(token, request.id)
    done = signin.approve_with_password(token, request.id, PASSWORD)
    assert (done.how, done.by) == ("password on the phone", "Pixel")
    signin.set_options(use_address=True)
    assert signin.settings.qr_origin == at_address  # the QR codes open the address
    signin.use_address("")
    assert signin.settings.qr_origin == signin.settings.origin and not signin.settings.use_address


def test_the_test_program_keeps_the_recent_oks(signin, clock):
    """Its own log (the app's: the change log), newest first, for registered phones only."""
    phone = add_phone(signin)
    approve(signin, phone, signin.ask("Open Admin").id)
    signin.refuse(phone.token, signin.ask("Open History").id)
    assert [(r["status"], r["action"]) for r in signin.history(phone.token)] == [
        ("refused", "Open History"), ("approved", "Open Admin")]
    with pytest.raises(NotAPhone):
        signin.history(None)


def test_the_boss_password_is_changed_on_the_phone(signin):
    phone = add_phone(signin)
    rules = lambda new, repeat: "The two new passwords are not the same" if new != repeat else None  # noqa: E731
    with pytest.raises(SigninError, match="not the password"):
        signin.change_password(phone.token, "wrong", "new-pass", "new-pass", rules)
    with pytest.raises(SigninError, match="not the same"):
        signin.change_password(phone.token, PASSWORD, "new-pass", "other", rules)
    with pytest.raises(NotAPhone):
        signin.change_password(None, PASSWORD, "new-pass", "new-pass", rules)
    signin.change_password(phone.token, PASSWORD, "new-pass", "new-pass", rules)
    assert signin.storage.check_password("new-pass") and not signin.storage.check_password(PASSWORD)
    assert "password changed" in events(signin) and "wrong password" in events(signin)


def test_the_pages_at_the_address_are_for_the_password(served):
    signin, made, server, context = served
    port = server.port
    response, page = call(context, port, "GET", "/", host=ADDRESS)  # checked against the address
    assert response.status == 200 and b'passkeysHere = false' in page
    response, page = call(context, port, "GET", "/")
    assert b'passkeysHere = true' in page
    code = signin.start_adding(PASSWORD)
    response, data = call(context, port, "POST", "/api/add/plain", {"code": code, "name": "Pixel"}, host=ADDRESS)
    assert response.status == 200
    cookie = response.getheader("Set-Cookie").split(";")[0]
    response, data = call(context, port, "GET", "/api/waiting", cookie=cookie, host=ADDRESS)
    assert json.loads(data) == {"phone": "Pixel", "passkey": False, "requests": []}
    response, data = call(context, port, "POST", "/api/change-password",
                          {"current": PASSWORD, "new": "new-pass", "repeat": "new-pass"}, cookie=cookie, host=ADDRESS)
    assert json.loads(data) == {"changed": True} and signin.storage.check_password("new-pass")
