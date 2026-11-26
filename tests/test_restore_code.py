# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""The restore code (Thant, 24 Nov 2026): a second key, besides the backup phone's PIN, for Restore a
PC from this phone, so that someone who knows the PIN can't send the shop's records to another laptop.
The boss chooses it in Admin (at least 8 digits) when he adds the shop's backup phone, and can change it
with his OK. It goes to the phone over the phone link; the PC never keeps it, only when the phone took
it. The phone keeps only a keyed fingerprint of it (Boss OK's RestoreGuard), and tells this laptop of
wrong tries: they are in the change log and History."""
import time

import pytest
from helpers import PASSWORD, RESTORE_CODE, SoftApp, add_app, app_approves
from test_phones_app import phones_section

from pawnshop import history, live_copy
from pawnshop.phone.signin import APPROVAL, BACKUP, RESTORE_CODE_WAIT, SigninError, restore_code_problem
from pawnshop.repo import PHONE_LOG
from pawnshop.ui import strings as s
from pawnshop.ui.admin import log_cells


def wait(app, **query):
    path = "/app/wait?" + "&".join(f"{k}={v}" for k, v in query.items())
    return app.call("GET", path)[1]


def logged(shop, event):
    return [e for e in shop.repo.audit_entries() if e.what == PHONE_LOG and e.old_value == event]


def test_the_restore_code_is_at_least_8_digits_and_not_too_easy():
    assert restore_code_problem("59031472") is None and restore_code_problem("4096173825") is None
    for short in ("", "1234567", "5903147a", "5903 1472", "５９０３１４７２"):
        assert restore_code_problem(short) == "The restore code must be at least 8 digits, digits only.", short
    for easy in ("11111111", "12345678", "87654321", "0123456789"):
        assert restore_code_problem(easy).startswith("That restore code is too easy to guess."), easy


def test_the_backup_phone_gets_its_code_once_and_the_pc_keeps_none(shop):
    boss = add_app(shop)
    backup = add_app(shop, "Shop phone", kind=BACKUP)
    latest = live_copy.latest_change(shop.repo.conn)
    started = time.monotonic()
    told = wait(backup, timeout=5, copy=latest)
    assert time.monotonic() - started < 2  # at once: a new restore code
    code = told["restore_code"]
    assert code["code"] == RESTORE_CODE
    started = time.monotonic()
    again = wait(backup, timeout=1, copy=latest)  # not taken yet: still there, but the wait doesn't hurry for it
    assert again["restore_code"] == code and time.monotonic() - started >= 0.9
    assert "restore_code" not in wait(boss, timeout=0)  # never to an approval phone
    status, data = backup.call("POST", "/app/restore-code/taken", {"id": code["id"]})
    assert status == 200 and data == {"taken": True}
    [phone] = [p for p in shop.phones.signin.phones if p.kind == BACKUP]
    assert phone.restore_code_at and shop.phones.signin.codes == {}
    assert "restore_code" not in wait(backup, timeout=0, copy=latest)
    assert boss.call("POST", "/app/restore-code/taken", {"id": code["id"]})[0] == 400  # an approval phone has none
    [row] = logged(shop, "restore_code_set")
    assert log_cells(row)[3].text == "Shop phone took its new restore code"
    # The PC keeps none of it: not in the database, its journal, the change log or the phones' setting
    shop.repo.conn.execute("PRAGMA wal_checkpoint(FULL)")
    for file in shop.db_path.parent.glob(shop.db_path.name + "*"):
        assert RESTORE_CODE.encode() not in file.read_bytes(), file
    assert not [e for e in shop.repo.audit_entries() if RESTORE_CODE in f"{e.old_value} {e.new_value} {e.reason}"]


def test_admin_adds_the_backup_phone_with_its_restore_code_typed_twice(shop):
    section = phones_section(shop)
    section.add_backup_button.click()  # the first phone, and the shop's backup phone: its restore code first
    assert section.code_box.isVisible() and not section.first_box.isVisible()
    assert section.code_title.text() == "First, the restore code for the shop's backup phone"
    section.code_input.setText("59031472")
    section.code_repeat.setText("59031473")
    section.code_next_button.click()
    assert section.code_error.text() == "The two codes are not the same. Type them again."
    assert section.code_input.text() == "" and section.code_box.isVisible()
    for easy in ("1234567", "12345678"):
        section.code_input.setText(easy)
        section.code_repeat.setText(easy)
        section.code_next_button.click()
        assert section.code_error.text() == restore_code_problem(easy)
    section.code_input.setText(RESTORE_CODE)
    section.code_repeat.setText(RESTORE_CODE)
    section.code_next_button.click()
    assert not section.code_box.isVisible() and section.first_box.isVisible()  # then the boss password, once
    assert section.code_input.text() == section.code_repeat.text() == ""
    section.first_password.setText(PASSWORD)
    section.first_button.click()
    assert section.add_qr_text and section.new_code is None  # on its way with the QR's code, in memory only
    code = section.add_qr_text.split("/add/")[1].split("#")[0]
    app = SoftApp("Shop phone")
    app.scan(section.add_qr_text)
    status, data = app.call("POST", "/app/add", app.add_body(code), token=None)
    assert status == 200 and data["kind"] == BACKUP
    app.token = data["token"]
    assert wait(app, timeout=0, copy=0)["restore_code"]["code"] == RESTORE_CODE
    section.refresh()
    [row] = section.phone_rows
    assert row.code_line.text() == "Restore code: on its way to the phone…"


def test_a_phone_with_no_restore_code_is_shown_amber_in_admin(shop):
    backup = add_app(shop, "Shop phone", kind=BACKUP)
    shop.phones.signin.codes.clear()  # (as if it never took it)
    section = phones_section(shop)
    [row] = section.phone_rows
    assert row.code_line.text() == "Restore code: not set. Restore a PC from this phone doesn't work until it is."
    assert row.code_line.property("warn") is True
    code = wait(backup, timeout=0, copy=0).get("restore_code")
    assert code is None


def test_admin_changes_the_restore_code_with_the_boss_ok(shop):
    boss = add_app(shop)
    backup = add_app(shop, "Shop phone", kind=BACKUP)
    first = wait(backup, timeout=0, copy=0)["restore_code"]
    backup.call("POST", "/app/restore-code/taken", {"id": first["id"]})
    section = phones_section(shop)
    row = section.phone_rows[1]
    assert row.code_line.text().startswith("Restore code: set ") and row.code_line.property("warn") is False
    assert section.phone_rows[0].code_button is None  # an approval phone has no restore code
    row.code_button.click()
    assert section.code_title.text() == "A new restore code for Shop phone"
    section.code_input.setText("40961738")
    section.code_repeat.setText("40961738")
    section.code_next_button.click()
    request = shop.phones.signin.asking()
    assert request.action == "New restore code for Shop phone"
    assert shop.phones.signin.codes == {}  # nothing before the boss's OK
    app_approves(shop.phones.signin, boss, request.id)
    section.boss_check.poll()
    shop.settle()
    assert section.result.text() == "New restore code for Shop phone: the phone takes it when it next connects (within 10 minutes)."
    assert section.phone_rows[1].code_line.text() == "Restore code: on its way to the phone…"
    new = wait(backup, timeout=0, copy=0)["restore_code"]
    assert new["code"] == "40961738" and new["id"] != first["id"]
    assert backup.call("POST", "/app/restore-code/taken", {"id": first["id"]})[1] == {"taken": False}  # an old one
    assert backup.call("POST", "/app/restore-code/taken", {"id": new["id"]})[1] == {"taken": True}
    assert not [e for e in shop.repo.audit_entries() if "40961738" in f"{e.old_value} {e.new_value} {e.reason}"]
    [asked] = logged(shop, "restore_code_new")
    assert log_cells(asked)[3].text == "New restore code for Shop phone (on its way to the phone; the PC doesn't keep it)"
    assert len(logged(shop, "restore_code_set")) == 2


def test_with_no_approval_phone_the_new_code_takes_the_password(shop):
    add_app(shop, "Shop phone", kind=BACKUP)
    section = phones_section(shop)
    section.phone_rows[0].code_button.click()
    section.code_input.setText("40961738")
    section.code_repeat.setText("40961738")
    section.code_next_button.click()
    assert section.kind_box.isVisible() and section.kind_question.text() == "New restore code for Shop phone?"
    section.kind_password.setText("wrong")
    section.kind_ok_button.click()
    assert section.kind_error.text() == "That is not the password. Try again."
    section.kind_password.setText(PASSWORD)
    section.kind_ok_button.click()
    assert next(iter(shop.phones.signin.codes.values())).code == "40961738"


def test_making_a_phone_the_backup_phone_asks_its_restore_code_first(shop):
    boss = add_app(shop)
    other = add_app(shop, "Shop phone")
    section = phones_section(shop)
    section.phone_rows[1].kind_button.click()
    assert section.code_title.text() == "First, the restore code for Shop phone as the shop's backup phone"
    assert shop.phones.signin.asking() is None
    section.code_input.setText(RESTORE_CODE)
    section.code_repeat.setText(RESTORE_CODE)
    section.code_next_button.click()
    request = shop.phones.signin.asking()
    assert request.action == "Make Shop phone the shop's backup phone"
    app_approves(shop.phones.signin, boss, request.id)
    section.boss_check.poll()
    shop.settle()
    assert shop.phones.signin.phones[1].kind == BACKUP
    assert wait(other, timeout=0, copy=0)["restore_code"]["code"] == RESTORE_CODE
    with pytest.raises(SigninError):  # never without one
        shop.phones.signin.set_kind(shop.phones.signin.phones[0].id, BACKUP)
    # Made an approval phone again: its restore code is no more
    shop.phones.set_kind(shop.phones.signin.phones[1].id, APPROVAL)
    assert shop.phones.signin.phones[1].restore_code_at is None and shop.phones.signin.codes == {}


def test_a_new_code_not_taken_in_10_minutes_is_dropped(shop):
    backup = add_app(shop, "Shop phone", kind=BACKUP)
    signin = shop.phones.signin
    started = signin.clock()
    signin.clock = lambda: started + RESTORE_CODE_WAIT + 1
    assert "restore_code" not in wait(backup, timeout=0, copy=0)
    [row] = logged(shop, "restore_code_lost")
    assert log_cells(row)[3].text == "Shop phone didn't take its new restore code within 10 minutes: set it again"


def test_wrong_restore_codes_typed_on_the_phone_go_in_history(shop):
    backup = add_app(shop, "Shop phone", kind=BACKUP)
    tries = [{"at": "2026-10-21 14:14:00", "pc": "192.168.1.9", "left": 4, "locked": False},
             {"at": "2026-10-21 14:15:30", "pc": "192.168.1.9", "left": 0, "locked": True}]
    status, data = backup.call("POST", "/app/restore-code/wrong", {"tries": tries})
    assert status == 200 and data == {"logged": 2}
    rows = logged(shop, "restore_code_wrong")
    assert [log_cells(row)[3].text for row in reversed(rows)] == [
        "Shop phone: wrong restore code on 21 Oct 2026 · 2:14 PM, to restore the PC at 192.168.1.9"
        " (4 more tries before it locks)",
        "Shop phone: wrong restore code on 21 Oct 2026 · 2:15 PM, to restore the PC at 192.168.1.9:"
        " 5 wrong, Restore locked for an hour",
    ]
    events = history.day_events(shop.repo, shop.repo.now().date())
    shown = [s.change_text(c.what, c.old_value, c.new_value) for e in events for c in e.changes]
    assert "Restore code: Shop phone: wrong restore code on 21 Oct 2026 · 2:15 PM, to restore the PC at" \
           " 192.168.1.9: 5 wrong, Restore locked for an hour" in shown


def test_a_pc_restored_from_the_backup_phone_knows_it_has_its_code(shop):
    app = add_app(shop, kind=BACKUP)
    phone, _ = shop.phones.signin.add_restored_phone("Boss's Samsung", app.public)
    assert phone.restore_code_at  # it checked its code before it sent its copy: it keeps it


def test_a_code_typed_in_admin_is_forgotten_when_admin_is_left(shop):
    section = phones_section(shop)
    section.add_backup_button.click()
    section.code_input.setText(RESTORE_CODE)
    section.code_repeat.setText(RESTORE_CODE)
    section.code_next_button.click()
    assert section.new_code == RESTORE_CODE and section.first_box.isVisible()
    shop.window.tab_bar.setCurrentIndex(0)  # left before the password: nothing kept
    shop.settle()
    assert section.new_code is None and section.code_input.text() == ""
