# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""Two kinds of phone (Thant, 24 Nov 2026). Approval phones (the boss's, his daughter's: phones that
go out) approve, see Items to fetch, Today and the closing summary, and keep NO copy of the records.
The shop's backup phone never leaves the shop: it keeps the live copy, looks up loans and can restore
a PC, and approves nothing, presses no Done or Put back, sees no money of the day. Admin decides the
kind (with the boss's OK); the laptop holds every phone to it. Also: the USB reminder, and the
backup phone's warning on the PC and in the closing summary."""
from datetime import datetime, timedelta

import pytest
from helpers import PASSWORD, RESTORE_CODE, TODAY, add_app, app_approves
from test_live_copy import loan, redeem
from test_phones_app import phones_section

from pawnshop import live_copy
from pawnshop.live_copy import Mirror
from pawnshop.phone.signin import APPROVAL, BACKUP
from pawnshop.ui import strings as s
from pawnshop.ui.admin import log_cells
from pawnshop.repo import PHONE_LOG


def at(shop, hour, minute=0, day=TODAY):
    moment = datetime.combine(day, datetime.min.time()).replace(hour=hour, minute=minute)
    shop.repo.now = lambda: moment
    shop.phones.now = lambda: moment
    shop.phones.signin.now = lambda: moment


# ============================================================== what the laptop gives each kind


def test_the_shop_backup_phone_only_looks_up_and_keeps_the_copy(shop):
    boss = add_app(shop)
    backup = add_app(shop, "Shop phone", kind=BACKUP)
    redeem(shop, loan(shop, "W-1"))
    shop.phones.signin.ask("Open Admin")
    # what the backup phone gets
    status, data = backup.call("GET", "/app/requests")
    assert status == 200 and data["kind"] == BACKUP and data["requests"] == []  # it sees no OKs to give
    status, data = backup.call("GET", "/app/wait?timeout=0&items=0&summary=0&copy=0")
    assert data["kind"] == BACKUP and data["requests"] == [] and data["items"]["new"] == [] and data.get("summary") is None
    assert data["copy"]["latest"] == live_copy.latest_change(shop.repo.conn)
    for method, path, body in (("GET", "/app/items", None), ("GET", "/app/today", None), ("GET", "/app/history", None),
                               ("POST", "/app/items/done", {"id": 1, "done": True}),
                               ("POST", "/app/refuse", {"id": "x"}),
                               ("POST", "/app/change-password", {"current": PASSWORD, "new": "x", "repeat": "x"})):
        status, data = backup.call(method, path, body)
        assert status == 400 and data["error"] == "The shop's backup phone only looks up loans and keeps the copy of the records.", path
    assert backup.call("GET", "/app/lookup?code=W-1")[0] == 200  # looks up loans
    assert Mirror.from_full(backup.call("GET", "/app/copy/full?reason=first", raw=True)[1]).change > 0
    # what the boss's approval phone gets: no copy at all
    status, data = boss.call("GET", "/app/wait?timeout=0&copy=0")
    assert data["kind"] == APPROVAL and "copy" not in data and data["requests"]
    for path in ("/app/copy/full?reason=first", "/app/copy/changes?after=0", "/app/copy/fingerprint"):
        status, data = boss.call("GET", path)
        assert status == 400 and data["error"] == "An approval phone keeps no copy of the records.", path
    assert boss.call("GET", "/app/items")[0] == 200 and boss.call("GET", "/app/today")[0] == 200
    with pytest.raises(Exception):  # it can't approve either
        app_approves(shop.phones.signin, backup, shop.phones.signin.asking().id)


def test_admin_adds_each_kind_and_changes_one_with_the_boss_ok(shop):
    section = phones_section(shop)
    assert (section.add_button.text().strip(), section.add_backup_button.text().strip()) == (
        "Add an approval phone", "Add the shop's backup phone")
    section.add_button.click()  # the first phone: the boss password once
    section.first_password.setText(PASSWORD)
    section.first_button.click()
    assert section.add_kind_line.text() == "An approval phone: it approves, and keeps no copy of the records."
    boss = add_app(shop)  # (as if it scanned)
    section.stop_adding()
    section.add_backup_button.click()  # later phones: its restore code (24 Nov 2026), then the boss's OK on his phone
    section.code_input.setText(RESTORE_CODE)
    section.code_repeat.setText(RESTORE_CODE)
    section.code_next_button.click()
    request = shop.phones.signin.asking()
    assert request.action == "Add the shop's backup phone"
    app_approves(shop.phones.signin, boss, request.id)
    section.boss_check.poll()
    shop.settle()
    assert section.add_kind_line.text() == "The shop's backup phone: it keeps the copy of the records, and approves nothing."
    code = section.add_qr_text.split("/add/")[1].split("#")[0]
    backup = type(boss)("Shop phone")
    backup.pin, backup.port = boss.pin, boss.port
    status, data = backup.call("POST", "/app/add", backup.add_body(code), token=None)
    assert status == 200 and data["kind"] == BACKUP
    section.refresh()
    rows = section.phone_rows
    assert [r.kind_button.text() for r in rows] == ["Make it the shop's backup phone", "Make it an approval phone"]
    assert not rows[0].copy_line.isVisible() and rows[1].copy_line.isVisibleTo(rows[1])
    # The backup phone becomes an approval phone: the boss's OK, logged; what the PC knew of its copy goes
    backup.token = data["token"]
    backup.call("GET", "/app/wait?timeout=0&copy=0")
    rows[1].kind_button.click()
    request = shop.phones.signin.asking()
    assert request.action == "Make Shop phone an approval phone"
    app_approves(shop.phones.signin, boss, request.id)
    section.boss_check.poll()
    shop.settle()
    assert section.result.text() == ("Shop phone is an approval phone now. It deletes its copy of the records"
                                     " when it next connects.")
    assert [p.kind for p in shop.phones.signin.phones] == [APPROVAL, APPROVAL]
    assert shop.repo.phone_copies() == {}
    assert backup.call("GET", "/app/copy/fingerprint")[0] == 400  # at once: no more of the copy
    [row] = [e for e in shop.repo.audit_entries() if e.what == PHONE_LOG and e.old_value == "kind"]
    assert log_cells(row)[3].text == "Shop phone: now an approval phone (its copy of the records is deleted)"


def test_with_only_the_backup_phone_added_the_password_is_typed_on_the_pc(shop):
    add_app(shop, "Shop phone", kind=BACKUP)
    assert shop.phones.has_phones() and not shop.store.has_phones()  # it approves nothing: no OK asked on it
    section = phones_section(shop)
    section.add_button.click()
    assert section.first_box.isVisible()  # the password, as for the first phone
    section.first_password.setText(PASSWORD)
    section.first_button.click()
    assert section.add_qr_text
    section.stop_adding()
    section.phone_rows[0].kind_button.click()  # its kind changed: the password too
    assert section.kind_box.isVisible() and section.kind_question.text() == "Make Shop phone an approval phone?"
    section.kind_password.setText("wrong")
    section.kind_ok_button.click()
    assert section.kind_error.text() == "That is not the password. Try again." and shop.phones.signin.phones[0].kind == BACKUP
    section.kind_password.setText(PASSWORD)
    section.kind_ok_button.click()
    assert shop.phones.signin.phones[0].kind == APPROVAL


def test_a_pc_restored_from_a_phone_adds_it_back_as_the_shops_backup_phone(shop):
    app = add_app(shop, kind=BACKUP)
    phone, _ = shop.phones.signin.add_restored_phone("Boss's Samsung", app.public)
    assert phone.kind == BACKUP
    other = add_app(shop, "Other")
    phone, _ = shop.phones.signin.add_restored_phone("Other", other.public)  # it sent a copy: the backup phone
    assert phone.kind == BACKUP
    new = type(app)("New phone")  # a phone this PC never had (a new PC)
    phone, _ = shop.phones.signin.add_restored_phone("New phone", new.public)
    assert phone.kind == BACKUP


# ============================================================== the USB backup and the backup phone


def test_admin_backup_is_amber_when_the_usb_backup_is_more_than_a_day_old(shop, tmp_path):
    from test_phone_restore import backup_section

    section = backup_section(shop)
    assert section.last_tile.property("warn") is True and section.last_tile.detail.text() == s.USB_NEVER
    shop.repo.set_setting("backup_folder", str(tmp_path), "Test")
    section.back_up_now()
    assert section.last_tile.property("warn") is False
    at(shop, 11, day=TODAY + timedelta(days=1))  # 25 hours later
    section.refresh()
    assert section.last_tile.property("warn") is True and section.last_tile.detail.text() == s.USB_OLD


def test_the_usb_note_is_a_warning_only_when_more_than_a_day_old():
    now = datetime(2026, 11, 21, 18, 0)
    assert s.usb_note(None, now) == ("No USB backup yet: take one tonight", True)
    assert s.usb_note("2026-11-20 18:05:00", now) == ("Last USB backup: yesterday 6:05 PM", False)
    assert s.usb_note("2026-11-21 09:30:00", now) == ("Last USB backup: today 9:30 AM", False)
    assert s.usb_note("2026-11-20 17:55:00", now) == (
        "Last USB backup: yesterday 5:55 PM: more than a day ago. Take one tonight", True)
    assert s.usb_note("2026-11-17 18:05:00", now)[0].startswith("Last USB backup: 17 Nov 2026 · 6:05 PM: more")


def test_the_backup_phone_up_to_date_or_away_in_the_summary_and_on_the_pc(shop):
    boss = add_app(shop)
    backup = add_app(shop, "Shop phone", kind=BACKUP)
    at(shop, 10, 0)
    mirror = Mirror.from_full(backup.call("GET", "/app/copy/full?reason=first", raw=True)[1])
    backup.call("GET", f"/app/wait?timeout=0&copy={live_copy.latest_change(shop.repo.conn)}")
    assert shop.phones.notes()[1] == {"text": "Shop backup phone: up to date", "warn": False}
    assert shop.store.backup_phone_warning() == ""
    at(shop, 10, 29)  # away 29 minutes: not yet
    assert shop.phones.notes()[1] == {"text": "Shop backup phone: away since 10:00 AM", "warn": True}
    assert shop.store.backup_phone_warning() == ""
    at(shop, 10, 31)  # 30 minutes in the shop's hours: the PC says so in its header
    assert shop.store.backup_phone_warning() == "Backup phone away since 10:00 AM"
    shop.window._show_backup_warning()
    assert shop.window.backup_warning.isVisibleTo(shop.window)
    assert shop.window.backup_warning.text() == "Backup phone away since 10:00 AM"
    at(shop, 19, 0)  # after closing time (6:00 PM): no warning
    assert shop.store.backup_phone_warning() == ""
    at(shop, 18, 0)
    told = boss.call("GET", "/app/wait?timeout=0&summary=0")[1]
    shop.store.check_closing()
    told = boss.call("GET", "/app/wait?timeout=0&summary=0")[1]["summary"]
    assert told["notes"] == [{"text": "No USB backup yet: take one tonight", "warn": True},
                             {"text": "Shop backup phone: away since 10:00 AM", "warn": True}]
    page = boss.call("GET", "/app/today")[1]
    assert page["notes"] == told["notes"]
    assert mirror.change > 0
