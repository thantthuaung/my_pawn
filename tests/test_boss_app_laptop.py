# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""The Boss OK app, the laptop's side (PHONE_APP_PLAN.md, B1; spec 6.12), with a pretend app
that does what the real one will: it reads Admin's QR code, trusts the laptop only by its
key's pin (no certificate authority, name or address), keeps its own key and signs with
it. And: the phones list says app or web page, the change log's "Boss's OKs only", and
the phone page stops with the last phone. The web way's own tests are unchanged."""
import base64
import http.client
import json
import ssl
import threading
import time
from datetime import datetime, timedelta, timezone

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from helpers import LAPTOP_ADDRESS, PASSWORD
from test_phones_app import add_phone, phone_rows, phones_section

from pawnshop.phone import certs as certs_module
from pawnshop.phone.signin import (
    HISTORY, REQUEST_SECONDS, SigninError, app_add_message, app_approve_message, request_kind,
)
from pawnshop.ui import strings as s
from pawnshop.ui.admin import log_cells
from pawnshop.ui.widgets import Chip


def b64u(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def unb64u(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


class SoftApp:
    """A pretend Boss OK app: an EC P-256 key of its own (the phone keeps it in its secure
    chip and uses it only after the fingerprint or its PIN), and the token it was given."""

    def __init__(self, name: str = "Boss's Samsung"):
        self.name = name
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.token: str | None = None
        self.pin = self.port = None

    @property
    def public(self) -> str:
        return b64u(self.key.public_key().public_bytes(serialization.Encoding.DER,
                                                       serialization.PublicFormat.SubjectPublicKeyInfo))

    def sign(self, message: bytes) -> str:
        return b64u(self.key.sign(message, ec.ECDSA(hashes.SHA256())))

    def scan(self, qr: str) -> str:
        """Reads Admin's QR code as the app does: the code, the pin, the addresses, the port."""
        page, _, extra = qr.partition("#")
        parts = extra.split("&")
        assert parts[0] == "boss-ok"
        fields = dict(part.split("=", 1) for part in parts[1:])
        self.pin, self.port, self.addresses = fields["k"], int(fields["p"]), fields["a"].split(",")
        return page.rsplit("/add/", 1)[1]

    def add_body(self, code: str) -> dict:
        return {"code": code, "name": self.name, "key": self.public, "proof": self.sign(app_add_message(code))}

    def approval(self, request: dict) -> dict:
        return {"id": request["id"],
                "signature": self.sign(app_approve_message(request["id"], unb64u(request["challenge"])))}

    def call(self, method: str, path: str, body: dict | None = None, token: str | None = "mine",
             origin: str | None = None) -> tuple[int, dict]:
        token = self.token if token == "mine" else token
        return app_call(self.port, self.pin, method, path, body, token, origin)


class Pinned(http.client.HTTPSConnection):
    """Connects as the app does: the laptop is trusted only if its certificate's key has the
    QR code's pin (not by any certificate authority, name or address)."""

    def __init__(self, port: int, pin: str):
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE  # the pin is the check
        super().__init__("127.0.0.1", port, context=context, timeout=5)
        self.pin = pin

    def connect(self) -> None:
        super().connect()
        cert = x509.load_der_x509_certificate(self.sock.getpeercert(binary_form=True))
        if certs_module.key_pin(cert.public_key()) != self.pin:
            self.sock.close()
            raise ssl.SSLError("not the shop's laptop: its key has another pin")


def app_call(port, pin, method, path, body=None, token=None, origin=None) -> tuple[int, dict]:
    connection = Pinned(port, pin)
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if origin:
        headers["Origin"] = origin
    connection.request(method, path, json.dumps(body) if body is not None else None, headers)
    response = connection.getresponse()
    data = json.loads(response.read() or b"{}")
    connection.close()
    return response.status, data


def add_app(shop, name: str = "Boss's Samsung") -> SoftApp:
    """The app added with a one-time code, as from Admin's QR code (the boss said yes)."""
    service = shop.phones
    assert service.start()
    app = SoftApp(name)
    code = app.scan(service.add_url(service.signin.new_add_code()))
    status, data = app.call("POST", "/app/add", app.add_body(code), token=None)
    assert status == 200, data
    app.token = data["token"]
    return app


def waiting(app: SoftApp) -> list[dict]:
    status, data = app.call("GET", "/app/requests")
    assert status == 200, data
    return data["requests"]


# ============================================================== adding


def test_the_app_is_added_with_admins_qr_code_and_its_own_key(shop):
    section = phones_section(shop)
    section.add_button.click()
    section.first_password.setText(PASSWORD)
    section.first_button.click()  # the first phone: the boss password once
    qr = section.add_qr_text
    service = shop.phones
    settings = service.signin.settings
    # One QR code for both ways: the camera opens the web page in Chrome (nothing after # is
    # sent); the app reads the laptop key's pin, the laptop's addresses and the port.
    code = qr.split("#")[0].rsplit("/add/", 1)[1]
    assert qr.split("#")[0] == f"{settings.qr_origin}/add/{code}" == section.add_url.text()
    app = SoftApp()
    assert app.scan(qr) == code
    assert app.pin == service.certs().laptop_pin and LAPTOP_ADDRESS in app.addresses
    assert app.port == service.server.port
    assert app.call("GET", "/app/hello", token=None)[1]["app"] == "pawnshop"  # how B2 finds the laptop

    status, data = app.call("POST", "/app/add", app.add_body(code), token=None)
    assert status == 200 and data["phone"] == "Boss's Samsung" and data["token"]
    app.token = data["token"]
    section._watch_adding()
    assert section.result.text() == "Added: Boss's Samsung, in the Boss OK app." and not section.add_box.isVisible()
    [row] = section.phone_rows
    assert [chip.text() for chip in row.findChildren(Chip)] == ["Boss OK app", "Fingerprint or PIN"]
    other = SoftApp("Another")  # a code works once
    other.scan(qr)
    assert other.call("POST", "/app/add", other.add_body(code), token=None)[0] == 400
    assert phone_rows(shop.repo)[-1] == ("added", {"phone": "Boss's Samsung", "way": "app"})
    assert log_cells(shop.repo.audit_entries()[0])[3].text == "Added Boss's Samsung (Boss OK app)"


def test_the_app_must_prove_its_key_and_a_code_runs_out(shop):
    signin = shop.phones.signin
    code = signin.new_add_code()
    app, stranger = SoftApp(), SoftApp()
    with pytest.raises(SigninError, match="did not sign the code"):  # another key's proof
        signin.add_app(code, "Boss's Samsung", app.public, stranger.sign(app_add_message(code)))
    rsa_key = rsa.generate_private_key(public_exponent=65537, key_size=2048).public_key()
    with pytest.raises(SigninError, match="EC P-256"):
        signin.add_app(code, "x", b64u(rsa_key.public_bytes(serialization.Encoding.DER,
                                                             serialization.PublicFormat.SubjectPublicKeyInfo)), "")
    with pytest.raises(SigninError, match="can't be read"):
        signin.add_app(code, "x", "not a key", "")
    phone, _ = signin.add_app(code, "Boss's Samsung", app.public, app.sign(app_add_message(code)))  # still good
    assert phone.is_app and phone.origin is None and not phone.has_passkey
    with pytest.raises(SigninError, match="run out or was used"):  # used: even with the QR still showing
        signin.add_app(code, "Twice", stranger.public, stranger.sign(app_add_message(code)))
    again = signin.new_add_code()
    with pytest.raises(SigninError, match="added already"):  # the same app twice
        signin.add_app(again, "Again", app.public, app.sign(app_add_message(again)))
    shop.phone_clock.t += 5 * 60 + 1
    with pytest.raises(SigninError, match="run out"):
        signin.add_app(again, "Late", stranger.public, stranger.sign(app_add_message(again)))
    assert [what for what, _ in phone_rows(shop.repo)] == ["add_failed", "added"]


def test_the_app_trusts_the_laptop_only_by_its_keys_pin(shop):
    app = add_app(shop)
    assert app.call("GET", "/app/hello")[0] == 200
    with pytest.raises(ssl.SSLError, match="another pin"):  # another laptop on the Wi-Fi, or a fake one
        app_call(app.port, b64u(bytes(32)), "GET", "/app/hello")


def test_the_laptop_keeps_its_key_so_the_app_keeps_trusting_it():
    keys = {}
    now = datetime(2026, 11, 18, 9, 0, tzinfo=timezone.utc)
    first = certs_module.ensure(keys.get, keys.__setitem__, ["pawnshop.lan"], "192.168.1.50", now)
    pin = first.laptop_pin
    renewed = certs_module.ensure(keys.get, keys.__setitem__, ["pawnshop.lan"], "192.168.1.50",
                                  now + timedelta(days=380))  # a new laptop certificate
    assert renewed.laptop.serial_number != first.laptop.serial_number and renewed.laptop_pin == pin
    other = certs_module.ensure(keys.get, keys.__setitem__, ["shop.example"], "10.0.0.9", now)  # a new authority
    assert other.ca != first.ca and other.laptop_pin == pin


# ============================================================== approving


def test_the_app_approves_with_its_own_key_for_that_one_request(shop):
    app = add_app(shop)
    other = add_app(shop, "Boss's Redmi")
    window = shop.window
    window.tab_bar.setCurrentIndex(4)  # History asks the boss's phone
    shop.settle()
    panel = window.history_gate.lock_page.boss_ok.panel
    [request] = waiting(app)
    assert request["action"] == "Open History" and request["seconds"] == REQUEST_SECONDS
    assert unb64u(request["challenge"]) == panel.request.challenge

    wrong = dict(request, challenge=b64u(b"another request's challenge....."))
    assert app.call("POST", "/app/approve", app.approval(wrong))[0] == 400  # signed for something else
    stolen = other.approval(request)  # another phone's key, with this phone's token
    assert app.call("POST", "/app/approve", stolen)[0] == 400
    assert not window.history_gate.is_unlocked()

    status, data = app.call("POST", "/app/approve", app.approval(request))
    assert status == 200 and data["status"] == "approved"
    panel.poll()
    shop.settle()
    assert window.history_gate.is_unlocked()
    assert app.call("POST", "/app/approve", app.approval(request))[0] == 400  # once only
    rows = phone_rows(shop.repo)
    assert [what for what, _ in rows[-3:]] == ["check_failed", "check_failed", "approved"]
    assert rows[-1][1] == {"action": "Open History", "how": "the app", "phone": "Boss's Samsung"}
    texts = [log_cells(entry)[3].text for entry in shop.repo.audit_entries()[:3]]
    assert texts == [
        "Open History: approved in the Boss OK app on Boss's Samsung (fingerprint or the phone's PIN)",
        "Open History: the fingerprint check failed in the Boss OK app on Boss's Samsung",
        "Open History: the fingerprint check failed in the Boss OK app on Boss's Samsung",
    ]
    assert shop.phones.signin.phones[0].last_used is not None


def test_the_app_uses_the_password_refuses_and_changes_the_password(shop):
    app = add_app(shop)
    signin = shop.phones.signin
    request = signin.ask("Open Admin")
    for _ in range(4):
        status, data = app.call("POST", "/app/password", {"id": request.id, "password": "wrong"})
        assert status == 400 and data["error"] == "That is not the password. Try again."
    status, data = app.call("POST", "/app/password", {"id": request.id, "password": "wrong"})
    assert data["wait"] == 60  # 5 wrong in a row, counted with the PC and the web page
    shop.phone_clock.t += 61
    request = signin.ask("Open Admin")
    status, data = app.call("POST", "/app/password", {"id": request.id, "password": PASSWORD})
    assert status == 200 and data["status"] == "approved" and request.how == "password on the phone"
    request = signin.ask("Show the figures")
    assert app.call("POST", "/app/refuse", {"id": request.id}) == (200, {"status": "refused"})
    status, data = app.call("POST", "/app/change-password", {"current": PASSWORD, "new": "1", "repeat": "1"})
    assert status == 400  # the app's own rules
    status, data = app.call("POST", "/app/change-password", {"current": PASSWORD, "new": "5678", "repeat": "5678"})
    assert status == 200 and shop.phones.storage.check_password("5678")


def test_only_the_app_with_its_token_and_never_a_web_page(shop):
    app = add_app(shop)
    web = add_phone(shop.phones)  # a phone on the web page: its token is not the app's
    shop.phones.signin.ask("Open History")
    assert app.call("GET", "/app/requests", token=None)[1]["not_a_phone"] is True
    status, data = app.call("GET", "/app/requests", token=web.token)
    assert status == 403 and "not added in the Boss OK app" in data["error"]
    origin = f"https://{shop.phones.signin.settings.name}:{app.port}"
    status, data = app.call("GET", "/app/requests", origin=origin)  # from a web page, even with the token
    assert status == 403 and data["error"] == "Only the Boss OK app"
    assert app.call("POST", "/app/refuse", {"id": "x"}, origin=origin)[0] == 403
    # The app's token as the web page's cookie: the web page's requests are its own, as before.
    connection = Pinned(app.port, app.pin)
    connection.request("GET", "/app/requests", headers={"Cookie": f"boss_phone={app.token}"})
    assert connection.getresponse().status == 403
    connection.close()
    assert waiting(app)  # with its own token in the header: yes


def test_the_app_sees_the_boss_recent_oks(shop):
    app = add_app(shop)
    signin = shop.phones.signin
    approved = signin.ask("Open Admin")
    app.call("POST", "/app/approve", app.approval(waiting(app)[0]))
    refused = signin.ask("Show the figures")
    app.call("POST", "/app/refuse", {"id": refused.id})
    signin.ask("Open History")
    shop.phone_clock.t += REQUEST_SECONDS
    signin.asking()  # runs out
    signin.cancel(signin.ask("Change the date").id)
    status, data = app.call("GET", "/app/history")
    assert status == 200
    assert [(r["status"], r["action"], r["phone"], r["how"]) for r in data["requests"]] == [
        ("cancelled", "Change the date", "", ""),
        ("expired", "Open History", "", ""),
        ("refused", "Show the figures", "Boss's Samsung", ""),
        ("approved", "Open Admin", "Boss's Samsung", "the app"),
    ]
    assert data["requests"][0]["at"] and approved.status == "approved"
    for _ in range(HISTORY + 5):
        signin.cancel(signin.ask("Open Admin").id)
    assert len(app.call("GET", "/app/history")[1]["requests"]) == HISTORY  # the newest 20
    assert app.call("GET", "/app/history", token=None)[0] == 403


def test_the_phone_is_given_the_kind_of_request_with_no_name_or_amount(shop):
    """For the phone's lock screen and Android's own boxes (drawn in the phone's own font,
    maybe Zawgyi): only the kind of request. The full action shows inside the app."""
    app = add_app(shop)
    shop.phones.signin.ask("Turn on the special rate · W-21 · ဦးကျော်မင်း")
    [request] = waiting(app)
    assert request["action"] == "Turn on the special rate · W-21 · ဦးကျော်မင်း"
    assert request["kind"] == "Turn on the special rate"
    # Every request the PC can send: its kind never has a loan, a name or an amount in it.
    for name in dir(s):
        if name.startswith("ACTION_"):
            kind = request_kind(getattr(s, name))
            assert not any(part in kind for part in ("{loan}", "{money}", "{total}", "Ks")), name


def test_the_buzz_is_told_as_soon_as_the_pc_asks(shop):
    """B3: the app waits on the laptop; it is answered the moment the PC asks for a request
    it has not seen yet, or after its time with nothing new."""
    app = add_app(shop)
    signin = shop.phones.signin
    started = time.monotonic()
    status, data = app.call("GET", "/app/wait?timeout=0.3")
    assert status == 200 and data["requests"] == [] and time.monotonic() - started >= 0.3
    request = signin.ask("Open History")
    status, data = app.call("GET", "/app/wait?timeout=5")  # waiting, not seen yet: at once
    assert [r["id"] for r in data["requests"]] == [request.id] and data["requests"][0]["challenge"]
    timer = threading.Timer(0.4, lambda: signin.ask("Open Admin"))  # the next one, while the app waits
    timer.start()
    started = time.monotonic()
    status, data = app.call("GET", f"/app/wait?seen={request.id}&timeout=5")
    timer.join()
    assert [r["action"] for r in data["requests"]] == ["Open Admin"] and 0.3 < time.monotonic() - started < 3
    assert app.call("GET", "/app/wait?timeout=0.1", token=None)[0] == 403
    assert signin.wait_for_request(app.token, timeout=999) == waiting(app)  # never longer than 25 s: here at once


# ============================================================== Admin


def test_the_phones_list_says_app_or_web_page(shop):
    add_phone(shop.phones, "Samsung A54")  # the web page, with its passkey
    add_app(shop, "Boss's Samsung")
    section = phones_section(shop)
    chips = [[chip.text() for chip in row.findChildren(Chip)] for row in section.phone_rows]
    assert chips == [["Web page", "Fingerprint or face"], ["Boss OK app", "Fingerprint or PIN"]]


def test_the_change_log_shows_only_the_boss_oks(shop):
    admin = shop.open_tab(3)  # an OK: Open Admin (no phone yet: not a phone row)
    app = add_app(shop)
    signin = shop.phones.signin
    request = signin.ask("Show the figures")
    app.call("POST", "/app/approve", app.approval(waiting(app)[0]))
    app.call("POST", "/app/password", {"id": signin.ask("Open History").id, "password": "wrong"})
    app.call("POST", "/app/refuse", {"id": signin.ask("Change the date").id})
    admin.show_section("log")
    section = admin.change_log
    assert not section.oks_switch.on and section.oks_switch.text() == "Boss's OKs only"
    every = len(shop.repo.audit_entries())
    assert len(section.table.rows) == every  # every change, as before
    section.oks_switch.click()
    shown = [row.data for row in section.table.rows]
    # Asking for the date cancelled Open History, still waiting after a wrong password.
    assert [(e.what, e.old_value) for e in shown] == [("phone", "refused"), ("phone", "cancelled"),
                                                      ("phone", "approved")]
    assert request.status == "approved" and every > len(shown)  # added, wrong password: not OKs
    section.oks_switch.click()
    assert len(section.table.rows) == every


def test_the_change_log_says_when_there_are_no_oks_yet(shop):
    admin = shop.open_tab(3)
    admin.show_section("log")
    admin.change_log.oks_switch.click()
    assert admin.change_log.empty.isVisible() and admin.change_log.empty.text() == "No boss's OKs yet."


def test_the_phone_page_stops_when_the_last_phone_is_removed(shop):
    service = shop.phones
    first = add_app(shop, "Boss's Samsung")
    add_app(shop, "Boss's Redmi")
    section = phones_section(shop)
    for name, running in (("Boss's Samsung", True), ("Boss's Redmi", False)):
        section.phone_rows[0].remove_button.click()
        check = section.boss_check
        assert check.what.text() == f"Remove the phone {name}"
        check.instead_button.click()
        check.password_input.setText(PASSWORD)
        check.ok_button.click()
        assert service.running is running
    with pytest.raises(OSError):  # nothing answers there now
        app_call(first.port, first.pin, "GET", "/app/hello")
    assert section.page_state.text() == s.PAGE_NOT_RUNNING
    section.add_button.click()  # Add a phone starts it again
    section.first_password.setText(PASSWORD)
    section.first_button.click()
    assert service.running and section.add_box.isVisible()
