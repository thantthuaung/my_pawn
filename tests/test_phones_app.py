# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""The boss's phones in the app (spec 6.12), part 2: kept in the database (so backups
carry them), the change log, the phone page's server, Admin → Boss's phones, and the
"Use your phone" panel. A pretend phone (test_phone_signin.SoftPhone) stands in for his."""
import json
import socket
import sqlite3
import ssl
from datetime import date

import pytest
from helpers import LAPTOP_ADDRESS, PASSWORD
from PySide6.QtWidgets import QLabel
from test_phone_signin import SoftPhone, call

from pawnshop import history
from pawnshop.phone import certs as certs_module
from pawnshop.phone.signin import REQUEST_SECONDS, NotAPhone
from pawnshop.repo import PHONE_LOG, InvalidInput
from pawnshop.ui import phone_service
from pawnshop.ui import strings as s
from pawnshop.ui.admin import log_cells
from pawnshop.ui.boss_check import BossCheck
from pawnshop.ui.lock import new_password_problem
from pawnshop.ui.widgets import Chip


def add_phone(service, name="Samsung A54"):
    """A phone added at the shop's name, with its passkey (the boss password once), as
    Admin adds it: with the phone page running."""
    assert service.start()
    signin = service.signin
    phone = SoftPhone(signin.settings.origin)
    code = signin.start_adding(PASSWORD)
    options = signin.add_options(code, name, signin.settings.origin)
    _, phone.token = signin.finish_adding(code, phone.create(options), signin.settings.origin)
    return phone


def approve(signin, phone, request_id):
    return signin.approve(phone.token, request_id, phone.get(signin.approve_options(phone.token, request_id)))


def phone_rows(repo):
    """The change log's phone sign-in rows, oldest first: (what happened, details)."""
    return [(e.old_value, json.loads(e.new_value)) for e in reversed(repo.audit_entries()) if e.what == PHONE_LOG]


def ca_context(service):
    return ssl.create_default_context(cadata=service.storage.load_pem("ca"))


def phones_section(shop):
    admin = shop.open_tab(3)
    admin.show_section("phones")
    shop.settle()
    return admin.phones


# ============================================================== kept and logged


def test_phone_sign_in_is_kept_in_the_database_and_in_the_change_log(shop):
    service, repo = shop.phones, shop.repo
    assert not repo.has_phones() and not shop.store.has_phones()
    phone = add_phone(service)
    assert repo.has_phones() and shop.store.has_phones()
    [saved] = json.loads(repo.phone_value("phones"))
    assert saved["name"] == "Samsung A54" and phone.token not in json.dumps(saved)  # only its hash is kept
    assert repo.phone_value("phone_ca").startswith("-----BEGIN CERTIFICATE")
    assert repo.phone_value("phone_ca_key").startswith("-----BEGIN PRIVATE KEY")
    with pytest.raises(InvalidInput):  # never through Admin's plain settings
        repo.set_setting("phones", "[]")

    signin = service.signin
    approve(signin, phone, signin.ask("Open Admin").id)
    with pytest.raises(Exception, match="not the password"):
        signin.approve_on_pc(signin.ask("Open History").id, "wrong")
    assert phone_rows(repo) == [
        ("added", {"phone": "Samsung A54", "passkey": True, "discoverable": False}),
        ("approved", {"action": "Open Admin", "how": "passkey", "phone": "Samsung A54"}),
        ("wrong_password", {"where": "PC", "action": "Open History"}),
    ]  # asking is not a row of its own: how it ended is

    signin.change_password(phone.token, PASSWORD, "new-gold-99", "new-gold-99", new_password_problem)
    entry = repo.audit_entries()[0]
    assert (entry.what, entry.reason) == ("password", "Changed on the boss's phone (Samsung A54)")
    assert service.storage.check_password("new-gold-99")


def test_every_phone_row_reads_in_plain_words(shop):
    service, repo = shop.phones, shop.repo
    loan = shop.add_loan(date(2025, 9, 10), 455_000, code="W-12", name="U Mya")
    phone = add_phone(service)
    signin = service.signin
    approve(signin, phone, signin.ask("Allow a payment past the 1-year date · W-12 · U Mya", loan.id).id)
    signin.approve_with_password(phone.token, signin.ask("Open History").id, PASSWORD)
    signin.approve_on_pc(signin.ask("Open Night entry").id, PASSWORD)
    signin.refuse(phone.token, signin.ask("Open Admin").id)
    expired = signin.ask("Change the date")
    shop.phone_clock.t += REQUEST_SECONDS
    signin.status(expired.id)
    signin.cancel(signin.ask("Show the hidden figures").id)
    for _ in range(5):
        with pytest.raises(Exception):
            signin.check_password("wrong", "PC", "add a phone")
    with pytest.raises(Exception):
        signin.check_password("wrong", "PC", "add a phone")
    signin.remove_phone(signin.phones[0].id)
    texts = [(cells[2].text, cells[3].text) for cells in map(log_cells, reversed(repo.audit_entries()))
             if cells[2].text in set(s.PHONE_LOG_WHAT.values())]
    assert texts == [
        ("Boss's phones", "Added Samsung A54 (fingerprint or face)"),
        ("Boss's OK", "Allow a payment past the 1-year date · W-12 · U Mya: approved on Samsung A54 "
                      "(fingerprint, face or screen lock)"),
        ("Boss's OK", "Open History: approved on Samsung A54 with the password"),
        ("Boss's OK", "Open Night entry: the password typed on the PC"),
        ("Boss's OK", "Open Admin: refused on Samsung A54"),
        ("Boss's OK", "Change the date: no answer in 60 seconds"),
        ("Boss's OK", "Show the hidden figures: cancelled"),
        *[("Wrong password", "Wrong password on the PC (add a phone)")] * 5,
        ("Wrong password", "5 wrong passwords: wait 60 s (the PC)"),
        ("Boss's phones", "Removed Samsung A54"),
    ]
    # The loan's own story (History) has the boss's OK for its payment.
    [event] = [e for e in history.loan_events(repo, loan.id) if e.kind is history.EventKind.ADMIN]
    assert s.change_text(*map(lambda c: getattr(event.changes[0], c), ("what", "old_value", "new_value"))) == (
        "Boss's OK: Allow a payment past the 1-year date · W-12 · U Mya: approved on Samsung A54 "
        "(fingerprint, face or screen lock)"
    )


# ============================================================== backups


def test_a_backup_carries_the_phones_and_the_certificates(shop, tmp_path):
    add_phone(shop.phones)
    folder = tmp_path / "usb"
    folder.mkdir()
    path = shop.store.back_up_now(folder)
    copy = sqlite3.connect(path)
    kept = dict(copy.execute("SELECT key, value FROM settings WHERE key LIKE 'phone%'").fetchall())
    copy.close()
    assert json.loads(kept["phones"])[0]["name"] == "Samsung A54"
    assert set(kept) >= {"phones", "phone_ca", "phone_ca_key", "phone_laptop", "phone_laptop_key"}


def test_a_restore_keeps_this_laptops_phones_but_a_new_laptop_takes_the_backups(shop, tmp_path):
    service, repo = shop.phones, shop.repo
    first = add_phone(service, "Samsung A54")
    ca_then = repo.phone_value("phone_ca")
    folder = tmp_path / "usb"
    folder.mkdir()
    backup = shop.store.back_up_now(folder)

    # The same laptop: a phone lost since the backup stays removed; one added since stays.
    second = add_phone(service, "Xiaomi")
    service.signin.remove_phone(service.signin.phones[0].id)
    shop.store.restore(backup, "Test")
    assert [p.name for p in service.signin.phones] == ["Xiaomi"]
    with pytest.raises(NotAPhone):
        service.signin.phone_for(first.token)
    assert service.signin.phone_for(second.token).name == "Xiaomi"

    # A laptop with no phone (here: the last one removed, and a name that made a new
    # certificate): the backup's phones, certificate and settings come back with it.
    service.signin.remove_phone(service.signin.phones[0].id)
    service.save_settings("shop.example", "", service.signin.settings.port, use_address=False, discoverable=False)
    assert repo.phone_value("phone_ca") != ca_then
    shop.store.restore(backup, "Test")
    assert [p.name for p in service.signin.phones] == ["Samsung A54"]
    assert service.signin.phone_for(first.token).name == "Samsung A54"
    assert repo.phone_value("phone_ca") == ca_then and service.signin.settings.name == "pawnshop.lan"
    assert service.running  # its page runs, as the phones are back


# ============================================================== the phone page


def test_the_phone_page_runs_once_a_phone_is_added_and_stops_with_the_app(shop):
    service = shop.phones
    service.start_if_phones()
    assert not service.running  # nothing changes until a phone is added
    add_phone(service)
    service.start_if_phones()
    assert service.running
    port, name = service.server.port, service.signin.settings.name
    phone_service.probe("127.0.0.1", port, name, service.storage.load_pem("ca"))  # it answers, with the shop's certificate
    service.signin.ask("Open Admin")
    service.close()
    assert ("cancelled", {"action": "Open Admin"}) in phone_rows(shop.repo)  # nothing left waiting
    with pytest.raises(OSError):
        socket.create_connection(("127.0.0.1", port), timeout=1).close()


def test_the_name_check_says_where_the_name_leads(shop, monkeypatch):
    section = phones_section(shop)
    service = shop.phones

    def check(name, resolve, mine=(LAPTOP_ADDRESS,)):
        service.resolve, service.addresses = resolve, lambda: list(mine)
        section.name_input.setText(name)
        section.check_button.click()
        assert not section.check_button.isEnabled() and section.check_result.text() == f"Checking {name}…"
        section.check_future.result(timeout=10)
        section._watch_check()
        return section.check_result.text(), section.check_result.property("message")

    def not_found(name):
        raise socket.gaierror(8, "nodename nor servname provided, or not known")

    assert check("pawnshop.lan", not_found) == (
        "pawnshop.lan is not found on this network. Give this laptop that name on the router, or try another one.",
        "danger",
    )
    probed = []
    monkeypatch.setattr(phone_service, "probe", lambda *args: probed.append(args))
    assert check("pawnshop.lan", lambda name: ["192.168.77.99"]) == (
        f"pawnshop.lan leads to 192.168.77.99, which is not this laptop ({LAPTOP_ADDRESS}).", "danger",
    )
    assert probed == []  # another device's address is never called
    monkeypatch.setattr(phone_service, "probe", lambda *args: (_ for _ in ()).throw(ConnectionRefusedError(61, "Connection refused")))
    text, kind = check("pawnshop.lan", lambda name: [LAPTOP_ADDRESS])
    assert kind == "warning" and "did not answer (Connection refused)" in text and "Windows firewall" in text
    monkeypatch.undo()
    # The real probe: the name leads here, and this app's page answers with the shop's certificate.
    text, kind = check("pawnshop.home", lambda name: ["127.0.0.1"], mine=("127.0.0.1",))
    port = service.server.port
    assert (text, kind) == (
        f"pawnshop.home leads to this laptop (127.0.0.1), and the phone page answers there. "
        f"Now open https://pawnshop.home:{port} on the phone.", "success",
    )
    section.name_input.setText("not a name")
    section.check_button.click()
    assert section.check_result.property("message") == "danger" and "not a usable name" in section.check_result.text()


def test_the_page_settings_are_saved_logged_and_the_page_restarts(shop):
    section = phones_section(shop)
    service = shop.phones
    service.start()
    first_server = service.server
    port = str(service.signin.settings.port)
    assert section.name_input.text() == "pawnshop.lan" and section.port_input.text() == "8443"
    section.refresh()
    assert section.port_input.text() == port

    section.port_input.setText("80")
    section.save_button.click()
    assert section.page_error.text() == s.PORT_NOT_NUMBER
    section.port_input.setText(port)
    section.address_switch.click()  # the address, with none set
    section.save_button.click()
    assert section.page_error.text() == "Set the laptop's fixed address first"

    assert section.use_address_button.text() == f"Use {LAPTOP_ADDRESS}"
    section.use_address_button.click()
    section.discoverable_switch.click()
    section.name_input.setText("pawnshop.home")
    ca_before = service.storage.load_pem("ca")
    section.save_button.click()
    settings = service.signin.settings
    assert (settings.name, settings.address, settings.use_address, settings.discoverable) == (
        "pawnshop.home", LAPTOP_ADDRESS, True, True)
    # The address is new to the shop certificate (set it before the phones install it).
    assert section.page_saved.text() == s.PHONE_PAGE_NEW_CA and service.server is not first_server
    assert service.storage.load_pem("ca") != ca_before and LAPTOP_ADDRESS in service.certs().addresses
    assert settings.qr_origin == f"https://{LAPTOP_ADDRESS}:{settings.port}"
    stored = json.loads(shop.repo.phone_value("phone_settings"))
    assert stored["name"] == "pawnshop.home" and stored["discoverable"] is True
    assert [what for what, _ in phone_rows(shop.repo)][-3:] == ["name", "address", "options"]

    # Another of the names it was made for: the same certificate (nothing to install again).
    ca_now, server_now = service.storage.load_pem("ca"), service.server
    section.name_input.setText("pawnshop.local")
    section.save_button.click()
    assert section.page_saved.text() == "Saved." and service.storage.load_pem("ca") == ca_now
    assert service.server is not server_now  # the laptop's certificate names it first now
    # A name new to it, with no phone yet: saved, with a new certificate.
    section.name_input.setText("shop.example")
    section.save_button.click()
    assert section.page_saved.text() == s.PHONE_PAGE_NEW_CA
    assert service.storage.load_pem("ca") != ca_now


def test_with_phones_a_new_name_or_certificate_is_asked_first(shop):
    section = phones_section(shop)
    service = shop.phones
    add_phone(service)
    section.refresh()
    section.name_input.setText("shop.example")
    section.save_button.click()
    assert section.page_confirm.isVisible()
    assert section.page_confirm.question.text() == "Change the name to shop.example?"
    assert "each phone added at pawnshop.lan must be added again" in section.page_confirm.detail.text()
    section.page_confirm.no_button.click()
    assert service.signin.settings.name == "pawnshop.lan"
    section.name_input.setText("pawnshop.lan")
    section.address_input.setText("10.1.2.3")  # an address new to the certificate
    section.save_button.click()
    assert section.page_confirm.question.text() == s.NEW_CA_QUESTION
    section.page_confirm.yes_button.click()
    assert service.signin.settings.address == "10.1.2.3" and section.page_saved.text() == s.PHONE_PAGE_NEW_CA
    section.refresh()
    assert section.address_note.text() == f"This laptop is not at 10.1.2.3 now (it is at {LAPTOP_ADDRESS})."
    section.name_input.setText("shop.example")
    section.save_button.click()
    section.page_confirm.yes_button.click()
    section.refresh()  # the phone was added at the old name: marked to add again
    assert s.PHONE_ELSEWHERE in [chip.text() for chip in section.phone_rows[0].findChildren(Chip)]


# ============================================================== Admin → Boss's phones


def test_nothing_changes_until_a_phone_is_added(shop):
    section = phones_section(shop)
    assert section.empty.isVisible() and section.empty.text() == s.PHONES_EMPTY
    assert section.page_state.text() == s.PAGE_NOT_RUNNING and not shop.phones.running
    section.add_button.click()
    assert section.first_box.isVisible() and not section.boss_check.isVisible()  # the password, once, on the PC


def test_the_first_phone_is_added_with_the_password_once(shop):
    section = phones_section(shop)
    service = shop.phones
    section.add_button.click()
    section.first_password.setText("wrong")
    section.first_button.click()
    assert section.first_error.text() == "That is not the password. Try again."
    assert phone_rows(shop.repo)[-1] == ("wrong_password", {"where": "PC", "action": "add a phone"})
    section.first_password.setText(PASSWORD)
    section.first_button.click()
    assert section.add_box.isVisible() and not section.first_box.isVisible() and service.running
    url = section.add_url.text()
    origin = service.signin.settings.origin
    assert url.startswith(f"{origin}/add/")
    assert section.page_state.text() == f"The phone page is running: {origin}"

    # The phone scans it: its pages over HTTPS, answered from the server's own threads.
    name, port = service.signin.settings.name, service.server.port
    context, code = ca_context(service), url.rsplit("/", 1)[1]
    phone = SoftPhone(origin)
    _, options = call(context, port, "POST", "/api/add/options", {"code": code, "name": "Samsung A54"}, host=name)
    response, _ = call(context, port, "POST", "/api/add/finish", {"code": code, "credential": phone.create(options)},
                       host=name)
    assert response.status == 200
    section._watch_adding()
    assert not section.add_box.isVisible() and section.add_button.isVisible()
    assert section.result.text() == s.PHONE_ADDED_RESULT.format(name="Samsung A54")
    assert len(section.phone_rows) == 1 and not section.empty.isVisible()
    assert phone_rows(shop.repo)[-1] == ("added", {"phone": "Samsung A54", "passkey": True, "discoverable": False})


def test_the_add_qr_goes_when_hidden_or_after_5_minutes(shop):
    section = phones_section(shop)
    signin = shop.phones.signin
    section.add_button.click()
    section.first_password.setText(PASSWORD)
    section.first_button.click()
    code = section.add_url.text().rsplit("/", 1)[1]
    section.hide_add_button.click()
    assert not section.add_box.isVisible() and not signin.adding  # its code opens nothing now
    with pytest.raises(Exception, match="run out or was used"):
        signin.add_options(code, "x", signin.settings.origin)
    section.add_button.click()
    section.first_password.setText(PASSWORD)
    section.first_button.click()
    shop.phone_clock.t += 5 * 60 + 1
    section._watch_adding()
    assert not section.add_box.isVisible()


def test_removing_a_phone_needs_the_boss_ok_and_ends_its_token_at_once(shop):
    service = shop.phones
    phone = add_phone(service)
    section = phones_section(shop)
    section.phone_rows[0].remove_button.click()
    check = section.boss_check
    assert check.isVisible() and check.what.text() == "Remove the phone Samsung A54"
    approve(service.signin, phone, check.request.id)
    check.poll()
    assert not check.isVisible() and section.result.text() == s.PHONE_REMOVED_RESULT.format(name="Samsung A54")
    with pytest.raises(NotAPhone):
        service.signin.phone_for(phone.token)
    assert section.empty.isVisible()
    assert [what for what, _ in phone_rows(shop.repo)][-2:] == ["approved", "removed"]


def test_lost_phones_are_removed_with_the_password_typed_on_the_pc(shop):
    """Every phone lost: Admin opens, and each phone is removed, behind "Type the password
    here instead" (logged). Then the password is typed on the PC again, as before any phone."""
    service = shop.phones
    add_phone(service, "Samsung A54")
    add_phone(service, "Redmi Note 13")
    section = phones_section(shop)  # Admin opened with the password on the PC (helpers.Shop.open_tab)
    for name in ("Samsung A54", "Redmi Note 13"):
        section.phone_rows[0].remove_button.click()  # the list is in the order they were added
        check = section.boss_check
        assert check.isVisible() and check.what.text() == f"Remove the phone {name}"
        check.instead_button.click()
        assert check.password_row.isVisible()
        check.password_input.setText(PASSWORD)
        check.ok_button.click()
        assert not check.isVisible() and section.result.text() == s.PHONE_REMOVED_RESULT.format(name=name)
    assert not service.has_phones() and section.empty.isVisible()
    assert phone_rows(shop.repo)[-4:] == [
        ("approved", {"action": "Remove the phone Samsung A54", "how": "password on the PC"}),
        ("removed", {"phone": "Samsung A54"}),
        ("approved", {"action": "Remove the phone Redmi Note 13", "how": "password on the PC"}),
        ("removed", {"phone": "Redmi Note 13"}),
    ]
    window = shop.window
    window.lock()
    window.tab_bar.setCurrentIndex(4)
    shop.settle()
    page = window.history_gate.lock_page
    assert page.password_input.isVisible() and not page.phone_button.isVisible() and not page.boss_ok.panel.isVisible()


def test_another_phone_needs_the_boss_ok_and_the_password_link_is_limited(shop):
    service = shop.phones
    add_phone(service)
    section = phones_section(shop)
    section.add_button.click()
    check = section.boss_check
    assert check.isVisible() and not section.first_box.isVisible() and check.what.text() == "Add a phone"
    check.instead_button.click()
    assert check.password_row.isVisible() and not check.instead_button.isVisible()
    for _ in range(4):
        check.password_input.setText("wrong")
        check.ok_button.click()
        assert check.error.text() == "That is not the password. Try again."
    check.password_input.setText("wrong")
    check.ok_button.click()
    assert check.error.text() == "Too many wrong passwords. Wait 60 seconds."
    check.password_input.setText(PASSWORD)
    check.ok_button.click()  # even the right one waits
    assert check.error.text().startswith("Too many wrong passwords") and not section.add_box.isVisible()
    shop.phone_clock.t += 61  # the minute, and the request's 60 seconds, are over: it asks again by itself
    check.password_input.setText(PASSWORD)
    check.ok_button.click()
    assert not check.isVisible() and section.add_box.isVisible()
    rows = phone_rows(shop.repo)
    assert rows[1] == ("approved", {"action": "Open Admin", "how": "password on the PC"})  # opening Admin
    assert [what for what, _ in rows[2:]] == ["wrong_password"] * 5 + ["waiting", "expired", "approved"]
    assert phone_rows(shop.repo)[-1][1] == {"action": "Add a phone", "how": "password on the PC"}


def test_the_certificate_download_runs_only_while_its_qr_shows(shop):
    service = shop.phones
    section = phones_section(shop)
    section.cert_button.click()
    assert section.cert_box.isVisible() and service.cert_server is not None
    url = service.certificate_address()
    assert url == f"http://{LAPTOP_ADDRESS}:{service.cert_server.port}/"
    assert section.cert_url.text() == f"Or type {url} in Chrome."
    assert service.certs().fingerprint in section.cert_fingerprint.text()
    port = service.cert_server.port
    answer = socket.create_connection(("127.0.0.1", port), timeout=5)
    answer.sendall(b"GET /shop-ca.crt HTTP/1.1\r\nHost: x\r\nConnection: close\r\n\r\n")
    assert b"200" in answer.recv(64)
    answer.close()
    section.hide_cert_button.click()
    assert service.cert_server is None and not section.cert_box.isVisible()
    section.cert_button.click()
    shop.window.admin.show_section("edit")  # leaving the section stops it too
    assert service.cert_server is None


# ============================================================== "Use your phone"


@pytest.fixture
def check(shop):
    widget = BossCheck(shop.store)
    widget.approvals = []
    widget.approved.connect(lambda: widget.approvals.append(1))
    yield widget
    widget.hide()
    widget.deleteLater()


def test_use_your_phone_counts_down_and_says_how_it_ended(shop, check):
    service = shop.phones
    phone = add_phone(service)
    signin = service.signin
    check.ask("Open History")
    assert check.isVisible() and check.title.text() == "Use your phone" and check.what.text() == "Open History"
    assert check.clock.text() == "1:00" and not check.again_button.isVisible()
    # No QR code (the boss opens the shop page on his phone; QR codes are only in Admin):
    # no picture bigger than the lock icon.
    pictures = [w for w in check.findChildren(QLabel) if not w.pixmap().isNull()]
    assert [w.pixmap().deviceIndependentSize().width() for w in pictures] == [20]
    assert check.hint.text() == "Open the shop page on the boss's phone (its icon) and approve."
    assert check.stop_button.text() == "Stop asking"
    shop.phone_clock.t += 15
    check.poll()
    assert check.clock.text() == "0:45"
    signin.refuse(phone.token, check.request.id)
    check.poll()
    assert check.state.text() == "Refused on Samsung A54." and check.again_button.isVisible()
    check.again_button.click()
    assert check.request.status == "waiting" and not check.state.isVisible()
    shop.phone_clock.t += REQUEST_SECONDS
    check.poll()
    assert check.state.text() == "No answer in 60 seconds."
    check.again_button.click()
    request = check.request
    approve(signin, phone, request.id)
    check.poll()
    check.poll()
    assert check.approvals == [1] and not check.isVisible()  # acted on once only
    assert not signin.use(request.id)
    check.ask("Open History")
    check.stop_button.click()
    check.ask("Open History")
    check.hide()  # left: the tab changed, or Lock
    assert [what for what, _ in phone_rows(shop.repo)][-5:] == ["refused", "expired", "approved", "cancelled", "cancelled"]


def test_type_the_password_here_instead_works_even_when_the_page_cant_start(shop, check):
    service = shop.phones
    add_phone(service)
    service.server.stop()
    service.server = None
    blocker = socket.socket()
    blocker.bind(("127.0.0.1", 0))
    blocker.listen()
    service.port = blocker.getsockname()[1]  # taken: the page can't start
    try:
        check.ask("Open Admin")
        assert not service.running and check.state.isVisible()
        assert check.state.text().startswith("The phone page is not running (")
        check.instead_button.click()
        check.password_input.setText(PASSWORD)
        check.ok_button.click()
        assert check.approvals == [1]
    finally:
        blocker.close()
    assert phone_rows(shop.repo)[-1] == ("approved", {"action": "Open Admin", "how": "password on the PC"})


def test_a_certificate_change_is_only_for_what_it_does_not_cover():
    keys = {}
    certs_module.ensure(keys.get, keys.__setitem__, ["pawnshop.lan", "pawnshop.home"], "192.168.1.50")
    ca = keys["ca"]
    assert not certs_module.needs_new_authority(None, ["anything.example"], None)  # none yet
    assert not certs_module.needs_new_authority(ca, ["pawnshop.home"], "192.168.1.50")
    assert not certs_module.needs_new_authority(ca, ["pawnshop.home"], None)
    assert certs_module.needs_new_authority(ca, ["shop.example"], None)
    assert certs_module.needs_new_authority(ca, ["pawnshop.lan"], "192.168.1.51")
