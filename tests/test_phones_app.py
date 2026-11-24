# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""The boss's phones in the app (spec 6.12), part 2: kept in the database (so backups
carry them), the B5 upgrade (migration 14), the change log, the phone link, Admin →
Boss's phones, and the "Use your phone" panel. A pretend Boss OK app (helpers.SoftApp)
stands in for his phone."""
import hashlib
import json
import socket
import sqlite3
from datetime import date
from pathlib import Path

import pytest
from helpers import LAPTOP_ADDRESS, PASSWORD, Shop, SoftApp, add_app, app_approves, app_call
from PySide6.QtWidgets import QLabel

from pawnshop import backup, db, history
from pawnshop.phone import certs as certs_module
from pawnshop.phone.signin import REQUEST_SECONDS, NotAPhone, app_add_message
from pawnshop.repo import PHONE_LOG, InvalidInput, Repo
from pawnshop.ui import strings as s
from pawnshop.ui.admin import log_cells
from pawnshop.ui.boss_check import BossCheck
from pawnshop.ui.lock import new_password_problem
from pawnshop.ui.widgets import Chip


def phone_rows(repo):
    """The change log's rows of the boss's phones, oldest first: (what happened, details)."""
    return [(e.old_value, json.loads(e.new_value)) for e in reversed(repo.audit_entries()) if e.what == PHONE_LOG]


def phones_section(shop):
    admin = shop.open_tab(3)
    admin.show_section("phones")
    shop.settle()
    return admin.phones


def show_add_qr(section):
    """Admin → Add a phone, the first: the boss password once. The QR code's text."""
    section.add_button.click()
    section.first_password.setText(PASSWORD)
    section.first_button.click()
    return section.add_qr_text


# ============================================================== kept and logged


def test_the_phones_are_kept_in_the_database_and_in_the_change_log(shop):
    service, repo = shop.phones, shop.repo
    assert not repo.has_phones() and not shop.store.has_phones()
    app = add_app(service)
    assert repo.has_phones() and shop.store.has_phones()
    [saved] = json.loads(repo.phone_value("phones"))
    assert saved["name"] == "Boss's Samsung" and app.token not in json.dumps(saved)  # only its hash is kept
    assert saved["app_key"] == app.public
    assert repo.phone_value("phone_laptop_key").startswith("-----BEGIN PRIVATE KEY")
    assert repo.phone_value("phone_laptop").startswith("-----BEGIN CERTIFICATE")
    with pytest.raises(InvalidInput):  # never through Admin's plain settings
        repo.set_setting("phones", "[]")
    with pytest.raises(InvalidInput):  # the shop certificate authority is gone (B5)
        repo.phone_value("phone_ca")

    signin = service.signin
    app_approves(signin, app, signin.ask("Open Admin").id)
    with pytest.raises(Exception, match="not the password"):
        signin.approve_on_pc(signin.ask("Open History").id, "wrong")
    assert phone_rows(repo) == [
        ("added", {"phone": "Boss's Samsung", "way": "app", "kind": "approval"}),
        ("approved", {"action": "Open Admin", "how": "the app", "phone": "Boss's Samsung"}),
        ("wrong_password", {"where": "PC", "action": "Open History"}),
    ]  # asking is not a row of its own: how it ended is

    signin.change_password(app.token, PASSWORD, "new-gold-99", "new-gold-99", new_password_problem)
    entry = repo.audit_entries()[0]
    assert (entry.what, entry.reason) == ("password", "Changed on the boss's phone (Boss's Samsung)")
    assert service.storage.check_password("new-gold-99")


def test_every_phone_row_reads_in_plain_words(shop):
    service, repo = shop.phones, shop.repo
    loan = shop.add_loan(date(2025, 9, 10), 455_000, code="W-12", name="U Mya")
    app = add_app(service)
    signin = service.signin
    app_approves(signin, app, signin.ask("Allow a payment past the 1-year date · W-12 · U Mya", loan.id).id)
    signin.approve_with_password(app.token, signin.ask("Open History").id, PASSWORD)
    signin.approve_on_pc(signin.ask("Open Night entry").id, PASSWORD)
    signin.refuse(app.token, signin.ask("Open Admin").id)
    expired = signin.ask("Change the date")
    shop.phone_clock.t += REQUEST_SECONDS
    signin.status(expired.id)
    signin.cancel(signin.ask("Show the hidden figures").id)
    request = signin.ask("Open Reports")
    with pytest.raises(Exception):
        signin.approve_in_app(app.token, request.id, app.signature(request.id, b"another challenge"))
    for _ in range(5):
        with pytest.raises(Exception):
            signin.check_password("wrong", "PC", "add a phone")
    with pytest.raises(Exception):
        signin.check_password("wrong", "PC", "add a phone")
    signin.set_port(8444)
    signin.remove_phone(signin.phones[0].id)
    texts = [(cells[2].text, cells[3].text) for cells in map(log_cells, reversed(repo.audit_entries()))
             if cells[2].text in set(s.PHONE_LOG_WHAT.values())]
    assert texts == [
        ("Boss's phones", "Added Boss's Samsung (Boss OK app) as an approval phone"),
        ("Boss's OK", "Allow a payment past the 1-year date · W-12 · U Mya: approved in the Boss OK app on "
                      "Boss's Samsung (fingerprint or the phone's PIN)"),
        ("Boss's OK", "Open History: approved on Boss's Samsung with the password"),
        ("Boss's OK", "Open Night entry: the password typed on the PC"),
        ("Boss's OK", "Open Admin: refused on Boss's Samsung"),
        ("Boss's OK", "Change the date: no answer in 60 seconds"),
        ("Boss's OK", "Show the hidden figures: cancelled"),
        ("Boss's OK", "Open Reports: the fingerprint check failed in the Boss OK app on Boss's Samsung"),
        *[("Wrong password", "Wrong password on the PC (add a phone)")] * 5,
        ("Wrong password", "5 wrong passwords: wait 60 s (the PC)"),
        ("Phone link", "Port 8443 → 8444"),
        ("Boss's phones", "Removed Boss's Samsung"),
    ]
    # The loan's own story (History) has the boss's OK for its payment.
    [event] = [e for e in history.loan_events(repo, loan.id) if e.kind is history.EventKind.ADMIN]
    assert s.change_text(*map(lambda c: getattr(event.changes[0], c), ("what", "old_value", "new_value"))) == (
        "Boss's OK: Allow a payment past the 1-year date · W-12 · U Mya: approved in the Boss OK app on "
        "Boss's Samsung (fingerprint or the phone's PIN)"
    )


def test_rows_from_before_b5_still_read_as_they_did(shop):
    """The change log is never changed: the web page's rows stay, in plain words."""
    old = [
        ("added", {"phone": "Samsung A54", "passkey": True, "discoverable": False}),
        ("added", {"phone": "Redmi", "passkey": False}),
        ("approved", {"action": "Open Admin", "how": "passkey", "phone": "Samsung A54"}),
        ("check_failed", {"action": "Open Admin", "phone": "Samsung A54"}),
        ("name", {"old": "pawnshop.lan", "new": "pawnshop.home", "new_certificate": True}),
        ("address", {"old": "", "new": "192.168.1.50"}),
        ("options", {"discoverable": True, "use_address": False, "port": 8443}),
    ]
    for event, details in old:
        shop.repo.log_phone(event, details)
    texts = [(cells[2].text, cells[3].text) for cells in map(log_cells, reversed(shop.repo.audit_entries()))
             if cells[2].text in set(s.PHONE_LOG_WHAT.values())]
    assert texts == [
        ("Boss's phones", "Added Samsung A54 (fingerprint or face)"),
        ("Boss's phones", "Added Redmi (password only)"),
        ("Boss's OK", "Open Admin: approved on Samsung A54 (fingerprint, face or screen lock)"),
        ("Boss's OK", "Open Admin: the passkey check failed on Samsung A54"),
        ("Phone page", "Name pawnshop.lan → pawnshop.home (new shop certificate)"),
        ("Phone page", "Laptop's address – → 192.168.1.50"),
        ("Phone page", "Port 8443 · QR codes open the name · discoverable passkey On"),
    ]


# ============================================================== the B5 upgrade (migration 14)


def database_from_before_b5(path: Path, app: SoftApp, laptop_key: str, app_token: str = "the app's token") -> None:
    """A version 13 database (the app before B5) with the web page's phones (one with a
    passkey, one added at the address), one Boss OK app, the web page's settings, and the
    shop certificate authority."""
    conn = sqlite3.connect(path, isolation_level=None)
    for step in db.MIGRATIONS[:13]:
        step(conn)
    put = "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)"
    conn.execute(put, ("schema_version", "13"))
    conn.execute(put, ("phone_settings", json.dumps({
        "name": "pawnshop.lan", "names": ["pawnshop.lan", "pawnshop.home"], "address": "192.168.1.50", "port": 8450,
        "discoverable": True, "use_address": True})))
    conn.execute(put, ("phones", json.dumps([
        {"id": "a1", "name": "Samsung A54", "added": "2026-11-17 09:00:00", "token_hash": "a" * 64,
         "credential_id": "Y3JlZA", "public_key": "cGs", "sign_count": 4, "user_id": "dQ", "last_used": None,
         "origin": "https://pawnshop.lan:8443", "app_key": None},
        {"id": "b2", "name": "Boss's Samsung", "added": "2026-11-18 09:00:00",
         "token_hash": hashlib.sha256(app_token.encode()).hexdigest(), "credential_id": None, "public_key": None, "sign_count": 0, "user_id": None,
         "last_used": "2026-11-18 10:00:00", "origin": None, "app_key": app.public},
        {"id": "c3", "name": "Redmi (password only)", "added": "2026-11-17 10:00:00", "token_hash": "c" * 64,
         "credential_id": None, "public_key": None, "sign_count": 0, "user_id": None, "last_used": None,
         "origin": "https://192.168.1.50:8443"},
    ], ensure_ascii=False)))
    for key in ("phone_ca", "phone_ca_key", "phone_laptop"):
        conn.execute(put, (key, f"-----BEGIN {key}-----"))
    conn.execute(put, ("phone_laptop_key", laptop_key))
    conn.execute("INSERT INTO audit_log (at, loan_id, what, old_value, new_value, reason)"
                 " VALUES ('2026-11-17 09:00:00', NULL, 'phone', 'added', ?, NULL)",
                 (json.dumps({"phone": "Samsung A54", "passkey": True}),))
    conn.close()


def test_the_upgrade_removes_web_page_phones_with_a_copy_first_and_a_row_each(tmp_path):
    keys = {}
    certs_module.ensure(keys.get, keys.__setitem__)
    app = SoftApp()
    path = tmp_path / "pawnshop.db"
    database_from_before_b5(path, app, keys["laptop_key"])

    conn = db.connect(path)  # the app opening it
    try:
        repo = Repo(conn)
        [copy] = backup.auto_folder(path).glob("pawnshop_before_upgrade_v13_*.db")  # the usual copy, first
        before = sqlite3.connect(copy)
        assert len(json.loads(before.execute("SELECT value FROM settings WHERE key = 'phones'").fetchone()[0])) == 3
        before.close()
        assert db.schema_version(conn) == db.SCHEMA_VERSION == 19
        [kept] = json.loads(repo.phone_value("phones"))
        assert kept == {"id": "b2", "name": "Boss's Samsung", "added": "2026-11-18 09:00:00",
                        "token_hash": hashlib.sha256(b"the app's token").hexdigest(), "app_key": app.public,
                        "last_used": "2026-11-18 10:00:00"}
        assert json.loads(repo.phone_value("phone_settings")) == {"port": 8450}
        assert repo.phone_value("phone_laptop_key") == keys["laptop_key"]  # the app's trust stays
        assert repo.phone_value("phone_laptop") is None
        left = {row[0] for row in conn.execute("SELECT key FROM settings WHERE key LIKE 'phone%'")}
        assert left == {"phones", "phone_settings", "phone_laptop_key"}
        rows = [e for e in repo.audit_entries() if e.what == PHONE_LOG]  # newest first
        assert [(e.old_value, json.loads(e.new_value), e.reason, e.loan_id) for e in rows] == [
            ("removed", {"phone": "Redmi (password only)", "way": "web page"}, "App upgrade: the phone web page is gone",
             None),
            ("removed", {"phone": "Samsung A54", "way": "web page"}, "App upgrade: the phone web page is gone", None),
            ("added", {"phone": "Samsung A54", "passkey": True}, None, None),  # the old row stays as it was
        ]
        assert [(cells[2].text, cells[3].text, cells[4].text) for cells in map(log_cells, rows[:2])] == [
            ("Boss's phones", f"Removed {name} (it used the web page, which is gone: add it again in Boss OK)",
             "App upgrade: the phone web page is gone") for name in ("Redmi (password only)", "Samsung A54")]
        db.migrate(conn)  # opened again: nothing more happens
        assert len([e for e in repo.audit_entries() if e.what == PHONE_LOG]) == 3
    finally:
        conn.close()


def test_after_the_upgrade_the_app_phone_still_works_and_trusts_the_same_laptop(tmp_path, qapp):
    """The boss's Samsung, added in Boss OK before B5, keeps working: the same token, and
    the same laptop key (its pin)."""
    keys = {}
    pin = certs_module.ensure(keys.get, keys.__setitem__).laptop_pin
    app = SoftApp()
    app.token = "the app's token"
    database_from_before_b5(tmp_path / "pawnshop.db", app, keys["laptop_key"], app.token)
    shop = Shop(tmp_path, qapp)
    try:
        service = shop.phones
        assert [p.name for p in service.signin.phones] == ["Boss's Samsung"]
        assert service.start() and service.certs().laptop_pin == pin
        app.pin, app.port = pin, service.server.port
        request = service.signin.ask("Open History")
        [waiting] = app.call("GET", "/app/requests")[1]["requests"]
        assert app.call("POST", "/app/approve", app.approval(waiting)) == (200, {"status": "approved"})
        assert request.status == "approved"
    finally:
        shop.close()


# ============================================================== backups


def test_a_backup_carries_the_phones_and_the_laptops_key(shop, tmp_path):
    add_app(shop)
    folder = tmp_path / "usb"
    folder.mkdir()
    path = shop.store.back_up_now(folder)
    copy = sqlite3.connect(path)
    kept = dict(copy.execute("SELECT key, value FROM settings WHERE key LIKE 'phone%'").fetchall())
    copy.close()
    assert json.loads(kept["phones"])[0]["name"] == "Boss's Samsung"
    assert set(kept) == {"phones", "phone_laptop", "phone_laptop_key"}


def test_a_restore_keeps_this_laptops_phones_but_a_new_laptop_takes_the_backups(shop, tmp_path):
    service, repo = shop.phones, shop.repo
    first = add_app(shop, "Boss's Samsung")
    key_then = repo.phone_value("phone_laptop_key")
    folder = tmp_path / "usb"
    folder.mkdir()
    backup_path = shop.store.back_up_now(folder)

    # The same laptop: a phone lost since the backup stays removed; one added since stays.
    second = add_app(shop, "Boss's Redmi")
    service.signin.remove_phone(service.signin.phones[0].id)
    shop.store.restore(backup_path, "Test")
    assert [p.name for p in service.signin.phones] == ["Boss's Redmi"]
    with pytest.raises(NotAPhone):
        service.signin.phone_for(first.token)
    assert service.signin.phone_for(second.token).name == "Boss's Redmi"

    # A laptop with no phone (here: the last one removed, and a new key, as on a new
    # laptop): the backup's phones and the laptop's key come back with it.
    service.signin.remove_phone(service.signin.phones[0].id)
    service.storage.save_pem("laptop_key", "")
    service.storage.save_pem("laptop", "")
    assert service.certs().laptop_pin != first.pin
    shop.store.restore(backup_path, "Test")
    assert [p.name for p in service.signin.phones] == ["Boss's Samsung"]
    assert service.signin.phone_for(first.token).name == "Boss's Samsung"
    assert repo.phone_value("phone_laptop_key") == key_then and service.certs().laptop_pin == first.pin
    assert service.running  # the phone link runs, as the phones are back
    first.port = service.server.port  # (the tests' link is on a new free port each time)
    assert first.call("GET", "/app/requests")[0] == 200


def test_restoring_a_backup_from_before_b5_upgrades_it(shop, tmp_path):
    keys = {}
    certs_module.ensure(keys.get, keys.__setitem__)
    old = tmp_path / "usb" / "pawnshop_backup_2026-11-17.db"
    old.parent.mkdir()
    app = SoftApp()
    database_from_before_b5(old, app, keys["laptop_key"])
    shop.store.restore(old, "Test")  # this laptop has no phone: it takes the backup's
    assert [p.name for p in shop.phones.signin.phones] == ["Boss's Samsung"]
    assert shop.phones.signin.settings.port == 8450
    removed = [d["phone"] for what, d in phone_rows(shop.repo) if what == "removed"]
    assert sorted(removed) == ["Redmi (password only)", "Samsung A54"]


# ============================================================== the phone link


def test_the_phone_link_runs_once_a_phone_is_added_and_stops_with_the_app(shop):
    service = shop.phones
    service.start_if_phones()
    assert not service.running  # nothing changes until a phone is added
    app = add_app(service)
    service.start_if_phones()
    assert service.running
    port = service.server.port
    assert app.call("GET", "/app/hello") == (200, {"app": "pawnshop", "api": 5, "computer": service.signin.computer})
    service.signin.ask("Open Admin")
    service.close()
    assert ("cancelled", {"action": "Open Admin"}) in phone_rows(shop.repo)  # nothing left waiting
    with pytest.raises(OSError):
        socket.create_connection(("127.0.0.1", port), timeout=1).close()


def test_the_phone_link_answers_only_the_apps_requests(shop):
    """No web pages, no certificate download: only /app/, and only for the app."""
    app = add_app(shop)
    for path in ("/", "/add/abc", "/r/abc", "/api/waiting", "/icon.svg", "/shop-ca.crt"):
        status, body = app_call(app.port, app.pin, "GET", path, raw=True)
        assert (status, body) == (404, b"Not here. Scan Admin's QR code in the Boss OK app."), path
    for path in ("/api/add/options", "/api/approve", "/api/password"):
        assert app_call(app.port, app.pin, "POST", path, {}, origin="https://pawnshop.lan:8443", raw=True)[0] == 404
    assert app.call("GET", "/app/nothing")[0] == 404
    assert shop.phones.listening_port == app.port and not hasattr(shop.phones, "cert_server")


# ============================================================== Admin → Boss's phones


def test_nothing_changes_until_a_phone_is_added(shop):
    section = phones_section(shop)
    assert section.empty.isVisible() and section.empty.text() == s.PHONES_EMPTY
    assert section.page_state.text() == s.PAGE_NOT_RUNNING and not shop.phones.running
    section.add_button.click()
    assert section.first_box.isVisible() and not section.boss_check.isVisible()  # the password, once, on the PC


def test_admin_has_only_the_phones_and_this_laptop_on_the_wifi(shop):
    """B5: no shop certificate card, no name with Check, no fixed address, no switches."""
    section = phones_section(shop)
    texts = {w.text() for w in section.findChildren(QLabel)}
    assert {"Boss's phones", "This laptop on the Wi-Fi", "Its address now", LAPTOP_ADDRESS, "Port"} <= texts
    for gone in ("Shop certificate", "Phone page", "Check", "Ask for a discoverable passkey",
                 "QR codes open the address (password only)", "This laptop's fixed address"):
        assert not any(gone in text for text in texts), gone
    for name in ("cert_button", "name_input", "check_button", "address_input", "address_switch", "discoverable_switch"):
        assert not hasattr(section, name), name
    assert section.address_now.text() == LAPTOP_ADDRESS and section.port_input.text() == "8443"
    shop.phones.addresses = lambda: ["192.168.68.126", "10.0.0.4"]
    section.refresh()
    assert section.address_now.text() == "192.168.68.126 · 10.0.0.4"
    shop.phones.addresses = lambda: []
    section.refresh()
    assert section.address_now.text() == "This laptop is on no network now."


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
    port = service.server.port
    assert section.page_state.text() == f"Boss OK reaches this laptop at {LAPTOP_ADDRESS}, port {port}."
    qr = section.add_qr_text
    code = qr.split("#")[0].rsplit("/add/", 1)[1]
    assert qr == (f"https://{LAPTOP_ADDRESS}:{port}/add/{code}#boss-ok&k={service.certs().laptop_pin}"
                  f"&a={LAPTOP_ADDRESS}&p={port}")
    texts = {w.text() for w in section.add_box.findChildren(QLabel)}
    assert s.ADD_PHONE_QR in texts and not any("https://" in text for text in texts)  # nothing to type in Chrome

    app = SoftApp()  # the app scans it: its requests over HTTPS, answered from the server's own threads
    assert app.scan(qr) == code
    status, data = app.call("POST", "/app/add", app.add_body(code), token=None)
    assert status == 200
    section._watch_adding()
    assert not section.add_box.isVisible() and section.add_button.isVisible()
    assert section.result.text() == "Added: Boss's Samsung, in the Boss OK app."
    [row] = section.phone_rows
    assert [chip.text() for chip in row.findChildren(Chip)] == ["Approval phone", "Fingerprint or PIN"]
    assert not section.empty.isVisible()
    assert phone_rows(shop.repo)[-1] == ("added", {"phone": "Boss's Samsung", "way": "app", "kind": "approval"})


def test_the_add_qr_goes_when_hidden_or_after_5_minutes(shop):
    section = phones_section(shop)
    signin = shop.phones.signin
    code = show_add_qr(section).split("#")[0].rsplit("/", 1)[1]
    section.hide_add_button.click()
    assert not section.add_box.isVisible() and not signin.adding  # its code opens nothing now
    app = SoftApp()
    with pytest.raises(Exception, match="run out or was used"):
        signin.add_app(code, "x", app.public, app.sign(app_add_message(code)))
    show_add_qr(section)
    shop.phone_clock.t += 5 * 60 + 1
    section._watch_adding()
    assert not section.add_box.isVisible()


def test_the_port_is_saved_logged_and_the_link_moves_to_it(shop):
    section = phones_section(shop)
    service = shop.phones
    section.port_input.setText("80")
    section.save_button.click()
    assert section.port_error.text() == s.PORT_NOT_NUMBER
    section.port_input.setText("8444")  # no phone yet: saved at once
    section.save_button.click()
    assert section.port_saved.text() == "Saved." and service.signin.settings.port == 8444
    assert json.loads(shop.repo.phone_value("phone_settings")) == {"port": 8444}
    assert phone_rows(shop.repo)[-1] == ("port", {"old": 8443, "new": 8444})

    app = add_app(shop)
    first_server = service.server
    section.refresh()
    section.port_input.setText("8445")  # with phones: asked first (each is added again)
    section.save_button.click()
    assert section.port_confirm.isVisible() and section.port_confirm.question.text() == "Change the port to 8445?"
    assert section.port_confirm.detail.text() == s.NEW_PORT_DETAIL
    section.port_confirm.no_button.click()
    assert service.signin.settings.port == 8444 and service.server is first_server
    section.save_button.click()
    section.port_confirm.yes_button.click()
    assert service.signin.settings.port == 8445 and service.server is not first_server and service.running
    with pytest.raises(OSError):
        app.call("GET", "/app/hello")  # its old port: nothing answers there now
    section.port_input.setText("8445")  # the same: nothing asked
    section.save_button.click()
    assert not section.port_confirm.isVisible() and section.port_saved.text() == "Saved."


def test_removing_a_phone_needs_the_boss_ok_and_ends_its_token_at_once(shop):
    service = shop.phones
    app = add_app(service)
    section = phones_section(shop)
    section.phone_rows[0].remove_button.click()
    check = section.boss_check
    assert check.isVisible() and check.what.text() == "Remove the phone Boss's Samsung"
    app_approves(service.signin, app, check.request.id)
    check.poll()
    assert not check.isVisible() and section.result.text() == s.PHONE_REMOVED_RESULT.format(name="Boss's Samsung")
    with pytest.raises(NotAPhone):
        service.signin.phone_for(app.token)
    assert section.empty.isVisible()
    assert [what for what, _ in phone_rows(shop.repo)][-2:] == ["approved", "removed"]


def test_lost_phones_are_removed_with_the_password_typed_on_the_pc(shop):
    """Every phone lost: Admin opens, and each phone is removed, behind "Type the password
    here instead" (logged). Then the password is typed on the PC again, as before any phone."""
    service = shop.phones
    add_app(service, "Boss's Samsung")
    add_app(service, "Boss's Redmi")
    section = phones_section(shop)  # Admin opened with the password on the PC (helpers.Shop.open_tab)
    for name in ("Boss's Samsung", "Boss's Redmi"):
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
        ("approved", {"action": "Remove the phone Boss's Samsung", "how": "password on the PC"}),
        ("removed", {"phone": "Boss's Samsung"}),
        ("approved", {"action": "Remove the phone Boss's Redmi", "how": "password on the PC"}),
        ("removed", {"phone": "Boss's Redmi"}),
    ]
    window = shop.window
    window.lock()
    window.tab_bar.setCurrentIndex(4)
    shop.settle()
    page = window.history_gate.lock_page
    assert page.password_input.isVisible() and not page.phone_button.isVisible() and not page.boss_ok.panel.isVisible()


def test_another_phone_needs_the_boss_ok_and_the_password_link_is_limited(shop):
    service = shop.phones
    add_app(service)
    section = phones_section(shop)
    section.add_button.click()
    check = section.boss_check
    assert check.isVisible() and not section.first_box.isVisible() and check.what.text() == "Add an approval phone"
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
    assert phone_rows(shop.repo)[-1][1] == {"action": "Add an approval phone", "how": "password on the PC"}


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
    app = add_app(service)
    signin = service.signin
    check.ask("Open History")
    assert check.isVisible() and check.title.text() == "Use your phone" and check.what.text() == "Open History"
    assert check.clock.text() == "1:00" and not check.again_button.isVisible()
    # No QR code (the boss opens Boss OK on his phone; QR codes are only in Admin): no
    # picture bigger than the lock icon.
    pictures = [w for w in check.findChildren(QLabel) if not w.pixmap().isNull()]
    assert [w.pixmap().deviceIndependentSize().width() for w in pictures] == [20]
    assert check.hint.text() == "Open Boss OK on the boss's phone and approve."
    assert check.stop_button.text() == "Stop asking"
    shop.phone_clock.t += 15
    check.poll()
    assert check.clock.text() == "0:45"
    signin.refuse(app.token, check.request.id)
    check.poll()
    assert check.state.text() == "Refused on Boss's Samsung." and check.again_button.isVisible()
    check.again_button.click()
    assert check.request.status == "waiting" and not check.state.isVisible()
    shop.phone_clock.t += REQUEST_SECONDS
    check.poll()
    assert check.state.text() == "No answer in 60 seconds."
    check.again_button.click()
    request = check.request
    app_approves(signin, app, request.id)
    check.poll()
    check.poll()
    assert check.approvals == [1] and not check.isVisible()  # acted on once only
    assert not signin.use(request.id)
    check.ask("Open History")
    check.stop_button.click()
    check.ask("Open History")
    check.hide()  # left: the tab changed, or Lock
    assert [what for what, _ in phone_rows(shop.repo)][-5:] == ["refused", "expired", "approved", "cancelled", "cancelled"]


def test_type_the_password_here_instead_works_even_when_the_link_cant_start(shop, check):
    service = shop.phones
    add_app(service)
    service.server.stop()
    service.server = None
    blocker = socket.socket()
    blocker.bind(("127.0.0.1", 0))
    blocker.listen()
    service.port = blocker.getsockname()[1]  # taken: the link can't start
    try:
        check.ask("Open Admin")
        assert not service.running and check.state.isVisible()
        assert check.state.text().startswith("The phone link is not running (")
        check.instead_button.click()
        check.password_input.setText(PASSWORD)
        check.ok_button.click()
        assert check.approvals == [1]
    finally:
        blocker.close()
    assert phone_rows(shop.repo)[-1] == ("approved", {"action": "Open Admin", "how": "password on the PC"})
