# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""Phase 6: the password and locks (spec 6.1), Admin (6.6), backups and restore,
and scripts/reset_password.py. Screens are used the way staff would use them."""
import sqlite3
from datetime import date, datetime
from decimal import Decimal

import pytest
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QFileDialog

from helpers import PASSWORD, TODAY, Shop, fully_visible, visible_texts
from pawnshop import backup, db, security
from pawnshop.repo import InvalidInput, NewLoan, Repo, Status, TxType
from pawnshop.ui import strings as s
from pawnshop.ui.admin import breakable, log_cells
from scripts import reset_password
from scripts import seed_sample_data as seed_script

NIGHT, REPORTS, ADMIN, HISTORY = 1, 2, 3, 4


def gate(shop, index):
    return shop.window.pages.widget(index)


def type_password(shop, index, password):
    page = gate(shop, index).lock_page
    page.password_input.setText(password)
    page.unlock_button.click()
    shop.settle()
    return page


def open_admin(shop, section="edit"):
    admin = shop.open_tab(ADMIN)
    admin.show_section(section)
    shop.settle()
    return admin


# ------------------------------------------------------------ password


def test_password_hash_never_keeps_the_password():
    stored, salt = security.hash_password("gold-1234")
    assert "gold-1234" not in stored and stored.startswith("pbkdf2_sha256$")
    assert security.check_password("gold-1234", stored, salt)
    assert not security.check_password("gold-1235", stored, salt)
    assert security.hash_password("gold-1234") != (stored, salt)  # a new salt every time
    assert not security.check_password("gold-1234", "nonsense", salt)


def test_rounds_can_change_without_breaking_old_passwords(monkeypatch):
    stored, salt = security.hash_password("gold-1234")
    monkeypatch.setattr(security, "ROUNDS", 2_000)
    assert security.check_password("gold-1234", stored, salt)


def test_setting_the_password_is_logged_without_it(tmp_path):
    repo = Repo(db.connect(tmp_path / "p.db"))
    assert repo.password() is None
    stored, salt = security.hash_password("gold-1234")
    repo.set_password(stored, salt, "Changed in Admin")
    assert repo.password() == (stored, salt)
    [entry] = repo.audit_entries()
    assert (entry.what, entry.old_value, entry.new_value, entry.reason) == ("password", None, None, "Changed in Admin")
    with pytest.raises(InvalidInput):
        repo.set_setting("password_hash", "x")


def test_remembered_settings_are_not_logged(tmp_path):
    repo = Repo(db.connect(tmp_path / "p.db"))
    repo.remember("export_folder", "E:\\Reports")
    assert repo.get_setting("export_folder") == "E:\\Reports"
    assert repo.audit_entries() == []
    with pytest.raises(InvalidInput):
        repo.remember("rate_low", "1")


# ------------------------------------------------------------ the locks


def test_night_entry_admin_and_history_start_locked_and_reports_is_open(shop):
    for index in (NIGHT, ADMIN, HISTORY):
        shop.window.tab_bar.setCurrentIndex(index)
        shop.settle()
        assert not gate(shop, index).is_unlocked()
        assert gate(shop, index).lock_page.isVisible()
    assert not shop.window.lock_button.isVisible()
    shop.window.tab_bar.setCurrentIndex(REPORTS)  # anyone can open it (spec 6.5, 15 Nov 2026)
    shop.settle()
    assert gate(shop, REPORTS) is shop.window.reports and shop.window.reports.isVisible()
    assert shop.window.tab_bar.tabIcon(REPORTS).isNull() and not shop.window.tab_bar.tabIcon(ADMIN).isNull()
    assert not shop.window.lock_button.isVisible()


def test_the_lock_page_checks_the_password(shop):
    shop.window.tab_bar.setCurrentIndex(ADMIN)
    shop.settle()
    page = gate(shop, ADMIN).lock_page
    assert page.title.text() == "Admin is locked"
    assert shop.window.focusWidget() is page.password_input
    page.unlock_button.click()
    assert page.error.text() == "Type the password first."
    page = type_password(shop, ADMIN, "wrong")
    assert page.error.text() == "That is not the password. Try again."
    assert page.password_input.text() == ""
    assert not gate(shop, ADMIN).is_unlocked()
    type_password(shop, ADMIN, PASSWORD)
    assert gate(shop, ADMIN).is_unlocked()
    assert shop.window.admin.isVisible()


def test_a_tab_locks_again_when_left_and_with_the_lock_button(shop):
    shop.open_tab(ADMIN)
    assert shop.window.lock_button.isVisible()
    shop.window.tab_bar.setCurrentIndex(0)  # back to the Counter
    shop.settle()
    assert not gate(shop, ADMIN).is_unlocked()
    assert not shop.window.lock_button.isVisible()
    shop.open_tab(NIGHT)
    shop.window.lock_button.click()
    shop.settle()
    assert not gate(shop, NIGHT).is_unlocked()
    assert gate(shop, NIGHT).lock_page.isVisible()
    assert not shop.window.lock_button.isVisible()


def test_one_password_opens_all_three(shop):
    for index in (NIGHT, ADMIN, HISTORY):
        screen = shop.open_tab(index)
        assert gate(shop, index).is_unlocked() and screen.isVisible()


def test_unsaved_night_entry_loans_wait_behind_the_lock(shop):
    night = shop.open_tab(NIGHT)
    night.name_input.setText("Daw Su Su")
    night.address_input.setText("89 Anawrahta Road")
    night.amount_input.set_value(500_000)
    night.description_input.setText("Gold chain")
    night.add()
    shop.window.tab_bar.setCurrentIndex(0)  # locks Night entry
    shop.settle()
    assert len(night.entries) == 1
    shop.open_tab(NIGHT)
    assert night.save_button.text() == "Save 1 loan"


def test_first_use_asks_the_owner_to_set_the_password(tmp_path, qapp):
    shop = Shop(tmp_path, qapp, password=False)
    try:
        assert shop.window.tab_bar.currentIndex() == ADMIN  # asked straight away
        page = gate(shop, ADMIN).lock_page
        assert page.title.text() == "Set the password"
        assert page.repeat_field.isVisible() and page.unlock_button.text() == "Set password"
        page.password_input.setText("12")
        page.repeat_input.setText("12")
        page.unlock_button.click()
        assert page.error.text() == "Use at least 4 letters or numbers."
        page.password_input.setText("gold-1234")
        page.repeat_input.setText("gold-1243")
        page.unlock_button.click()
        assert page.error.text() == "The two passwords are not the same. Type them again."
        page.password_input.setText("gold-1234")
        page.repeat_input.setText("gold-1234")
        page.unlock_button.click()
        shop.settle()
        assert gate(shop, ADMIN).is_unlocked()
        assert security.check_password("gold-1234", *shop.repo.password())
        assert [(e.what, e.reason) for e in shop.repo.audit_entries()] == [
            ("password", "Set when the app was first used")
        ]
        # The other tabs now ask for that password.
        shop.window.tab_bar.setCurrentIndex(HISTORY)
        shop.settle()
        assert gate(shop, HISTORY).lock_page.title.text() == "History is locked"
        type_password(shop, HISTORY, "gold-1234")
        assert gate(shop, HISTORY).is_unlocked()
    finally:
        shop.close()


def test_mark_them_in_admin_opens_forfeit_items_after_the_password(shop):
    shop.add_loan(date(2025, 10, 3), 120_000, code="K-07", name="Ko Min Thu")
    reports = shop.open_tab(REPORTS)
    reports.past_card.subtitle.linkActivated.emit("admin")
    shop.settle()
    assert shop.window.tab_bar.currentIndex() == ADMIN
    assert not gate(shop, ADMIN).is_unlocked()
    type_password(shop, ADMIN, PASSWORD)
    assert shop.window.admin.forfeit.isVisible()


# ------------------------------------------------------------ edit a loan


def test_edit_a_loan_highlights_changes_and_logs_each_one(shop):
    loan = shop.add_loan(date(2026, 9, 10), 455_000, code="C-07", name="Daw Hnin Wai")
    admin = open_admin(shop)
    edit = admin.edit
    edit.search.input.setText("hnin")
    edit.search.search()
    assert edit.form.isVisible() and edit.loan.id == loan.id  # one match: chosen straight away
    edit.address_input.setText("56 Bogyoke Road, Pabedan")
    edit.address_input.textEdited.emit("56 Bogyoke Road, Pabedan")
    edit.current_input.set_value(215_000)
    edit.current_input.textEdited.emit("215,000")
    assert edit.address_input.property("changed") is True
    assert edit.current_box.property("changed") is True
    assert edit.name_input.property("changed") is False
    assert edit.rate_hint.text() == "The rate settings give 3% for 215,000."

    edit.save_button.click()
    assert edit.error.text() == "Type the reason for this change."
    edit.reason_input.setPlainText("Typed short at night entry")
    edit.save_button.click()
    assert edit.saved.text() == "Saved 2 changes. They are in the change log."
    fresh = shop.repo.get_loan(loan.id)
    assert (fresh.address, fresh.current_amount) == ("56 Bogyoke Road, Pabedan", 215_000)
    log = shop.repo.audit_entries()
    assert {(e.what, e.old_value, e.new_value) for e in log[:2]} == {
        ("address", "No. 12, Bogyoke Road", "56 Bogyoke Road, Pabedan"),
        ("current_amount", "455000", "215000"),
    }
    assert all(e.reason == "Typed short at night entry" for e in log[:2])
    assert edit.address_input.property("changed") is False  # the saved values are the new start


def test_a_new_amount_fills_in_the_rate_and_both_are_logged(shop):
    loan = shop.add_loan(date(2026, 9, 10), 2_400_000, code="C-08", name="Ma Ei Phyu")  # 2.5%
    edit = open_admin(shop).edit
    edit.search.input.setText("C-08")
    edit.search.search()
    edit.current_input.setFocus()
    edit.current_input.selectAll()
    QTest.keyClicks(edit.current_input, "1900000")  # paid down: the settings give 3%
    assert edit.rate_input.text() == "3"
    assert edit.rate_box.property("changed") is True
    assert edit.rate_hint.text() == "The rate settings give 3% for 1,900,000."
    edit.rate_input.setText("2.8")  # the boss may still change it
    edit.rate_input.textEdited.emit("2.8")
    edit.reason_input.setPlainText("Partial payment typed in by hand")
    edit.save_button.click()
    fresh = shop.repo.get_loan(loan.id)
    assert (fresh.current_amount, fresh.current_rate) == (1_900_000, Decimal("2.8"))
    log = {(e.what, e.old_value, e.new_value) for e in shop.repo.audit_entries()[:2]}
    assert log == {("current_amount", "2400000", "1900000"), ("current_rate", "2.5", "2.8")}


def test_the_saved_amount_brings_back_the_saved_rate(shop):
    shop.repo.set_rates(Decimal("3.5"), Decimal("2.5"), 2_000_000, "Rates went up")
    shop.add_loan(date(2026, 9, 10), 500_000, code="C-09", name="U Hla")  # given 3.5%
    shop.repo.set_rates(Decimal("3"), Decimal("2.5"), 2_000_000, "Back down")
    edit = open_admin(shop).edit
    edit.search.input.setText("C-09")
    edit.search.search()
    edit.current_input.setFocus()
    edit.current_input.selectAll()
    QTest.keyClicks(edit.current_input, "400000")
    assert edit.rate_input.text() == "3"  # today's settings
    edit.current_input.selectAll()
    QTest.keyClicks(edit.current_input, "500000")
    assert edit.rate_input.text() == "3.5"  # the loan's own rate again
    assert edit.changes() == {}


def test_undo_my_edits(shop):
    shop.add_loan(date(2026, 9, 10), 455_000, code="C-07", name="Daw Hnin Wai")
    edit = open_admin(shop).edit
    edit.search.input.setText("C-07")
    edit.search.search()
    edit.name_input.setText("Daw Hnin")
    edit.status_row.buttons[Status.DONE].click()
    assert set(edit.changes()) == {"customer_name", "status"}
    edit.undo_button.click()
    assert edit.changes() == {}
    assert edit.name_input.text() == "Daw Hnin Wai"
    edit.save_button.click()
    assert edit.error.text() == "Nothing has changed yet."


def test_fixing_the_first_line_lets_the_counter_find_the_loan(shop):
    loan = shop.add_loan(date(2026, 9, 1), 450_000, code="C-07", name="Daw Hnin Wai")  # typed wrong
    edit = open_admin(shop).edit
    edit.search.input.setText("C-07")
    edit.search.search()
    edit.pawn_date_input.set_value(date(2026, 9, 10))
    edit.original_input.set_value(455_000)
    edit.reason_input.setPlainText("Wrong date and amount at night entry")
    edit.save_button.click()
    assert shop.repo.find_loans(date(2026, 9, 10), 455_000)[0].id == loan.id


def test_edit_checks(shop):
    shop.add_loan(date(2026, 9, 10), 455_000, code="C-07", name="Daw Hnin Wai")
    shop.add_loan(date(2026, 9, 11), 300_000, code="B-11", name="U Win Htut")
    edit = open_admin(shop).edit
    edit.search.input.setText("C-07")
    edit.search.search()
    edit.reason_input.setPlainText("Testing")

    edit.code_input.setText("B-11")
    edit.save_button.click()
    assert edit.error.text() == "B-11 is already used by another loan."
    edit.undo()
    edit.reason_input.setPlainText("Testing")
    edit.status_row.buttons[Status.DONE].click()
    edit.save_button.click()
    assert edit.error.text() == "A Done loan needs its done date."
    edit.done_date_input.set_value(TODAY)
    edit.save_button.click()
    assert edit.saved.isVisible()
    assert shop.repo.get_loan(edit.loan.id).status is Status.DONE
    edit.status_row.buttons[Status.ACTIVE].click()
    edit.reason_input.setPlainText("Back to active")
    edit.save_button.click()
    assert edit.error.text() == "An Active loan has no done date. Clear the done date, or change the status."
    edit.undo()
    edit.name_input.setText("")
    edit.reason_input.setPlainText("Testing")
    edit.save_button.click()
    assert edit.error.text() == "Name can't be empty."
    edit.undo()
    edit.rate_input.setText(".")
    edit.reason_input.setPlainText("Testing")
    edit.save_button.click()
    assert edit.error.text() == "Type the rate as a number, e.g. 3 or 2.5."


def test_search_shows_several_matches_to_click(shop):
    shop.add_loan(date(2026, 9, 10), 455_000, code="C-07", name="Daw Hnin Wai")
    shop.add_loan(date(2026, 9, 11), 300_000, code="B-11", name="U Win Htut")
    search = open_admin(shop).edit.search
    search.input.setText("Bogyoke")  # both addresses
    search.search()
    assert len(search.cards) == 2 and search.hint.text() == "Click the loan you want."
    search.input.setText("nobody")
    search.search()
    assert search.cards == [] and search.hint.text() == s.NO_LOAN_MATCHES


def test_lost_receipt_is_no_longer_in_admin(shop):
    """It is its own tab now (Lost receipts), without the password."""
    admin = open_admin(shop, "edit")
    assert "lost" not in admin.menu and "lost" not in admin.sections
    assert "lost_receipt" not in [key for key, _, _ in admin.edit.fields]


# ------------------------------------------------------------ forfeit


def test_forfeit_the_ticked_items_after_a_check(shop):
    keep = shop.add_loan(date(2025, 10, 3), 120_000, code="K-07", name="Ko Min Thu")
    goes = shop.add_loan(date(2025, 10, 19), 90_000, code="A-14", name="Daw Aye Aye")
    admin = open_admin(shop, "forfeit")
    forfeit = admin.forfeit
    assert admin.menu["forfeit"].badge.text() == "2"
    assert [row.isChecked() for row in forfeit.rows] == [False, False]  # nothing ticked at first
    assert forfeit.forfeit_button.text() == "Tick the items to forfeit"
    assert not forfeit.forfeit_button.isEnabled()
    forfeit.rows[0].click()
    forfeit.rows[1].click()
    assert forfeit.forfeit_button.text() == "Mark 2 items as forfeited"
    forfeit.rows[0].click()  # keep K-07 after all
    assert forfeit.forfeit_button.text() == "Mark 1 item as forfeited"
    forfeit.forfeit_button.click()
    assert forfeit.confirm.question.text() == "Mark 1 item as forfeited?"
    assert shop.repo.get_loan(goes.id).status is Status.ACTIVE  # nothing yet
    forfeit.confirm.yes_button.click()
    assert shop.repo.get_loan(goes.id).status is Status.FORFEITED
    assert shop.repo.get_loan(keep.id).status is Status.ACTIVE
    assert shop.repo.transactions_for_loan(goes.id)[-1].type is TxType.FORFEIT
    assert forfeit.done.text() == "Marked 1 item as forfeited. They are in the change log."
    assert admin.menu["forfeit"].badge.text() == "1"


def test_forfeit_items_start_the_day_after_the_1_year_date(shop):
    """Spec 10.5: a loan whose 1-year date is today can be forfeited from tomorrow."""
    due_today = shop.add_loan(date(2025, 10, 21), 120_000, code="K-08", name="Ko Ko")
    yesterday = shop.add_loan(date(2025, 10, 20), 90_000, code="K-09", name="Ma Ma")
    forfeit = open_admin(shop, "forfeit").forfeit
    assert [row.loan_id for row in forfeit.rows] == [yesterday.id]
    assert "90,000 Ks · 1-year date was 20 Oct 2026 (1 day ago)" in visible_texts(forfeit)
    shop.set_today(date(2026, 10, 22))
    forfeit.refresh()
    assert [row.loan_id for row in forfeit.rows] == [yesterday.id, due_today.id]


def test_edit_shows_when_the_item_can_be_forfeited(shop):
    loan = shop.add_loan(date(2026, 11, 10), 455_000, code="C-07", name="Daw Hnin Wai")
    edit = open_admin(shop, "edit").edit
    edit.search.input.setText("C-07")
    edit.search.search()
    shop.settle()
    assert edit.forfeit_hint.text() == "1-year date: 10 Nov 2027 · can be forfeited from 11 Nov 2027"


def test_nothing_to_forfeit(shop):
    forfeit = open_admin(shop, "forfeit").forfeit
    assert forfeit.empty.isVisible() and not forfeit.forfeit_button.isVisible()


# ------------------------------------------------------------ rates


def test_rates_change_for_new_loans(shop):
    rates = open_admin(shop, "rates").rates
    assert (rates.low_input.text(), rates.high_input.text(), rates.threshold_input.text()) == ("3", "2.5", "2,000,000")
    assert rates.low_label.text() == "2,000,000 or less"
    rates.threshold_input.set_value(3_000_000)
    rates.threshold_input.textEdited.emit("3,000,000")
    assert rates.high_label.text() == "Over 3,000,000"
    rates.low_input.setText("")
    rates.save_button.click()
    assert rates.error.text() == "Type each rate as a number more than 0, e.g. 3 or 2.5."
    rates.low_input.setText("3.5")
    rates.save_button.click()
    assert rates.saved.text() == "Saved. New loans use these rates from now on."
    settings = shop.repo.rate_settings()
    assert (settings.rate_low, settings.rate_high, settings.threshold) == (Decimal("3.5"), Decimal("2.5"), 3_000_000)
    assert {e.what for e in shop.repo.audit_entries()} >= {"rate_low", "rate_threshold"}
    night = shop.open_tab(NIGHT)
    night.amount_input.set_value(2_500_000)
    assert night.rate_chip.text() == "3.5% · 3,000,000 or less"


# ------------------------------------------------------------ password section


def test_change_the_password(shop):
    section = open_admin(shop, "password").password
    section.current_input.setText("wrong")
    section.change_button.click()
    assert section.error.text() == "The current password is not right."
    section.current_input.setText(PASSWORD)
    section.new_input.setText("ruby-5678")
    section.repeat_input.setText("ruby-5679")
    section.change_button.click()
    assert section.error.text() == "The two passwords are not the same. Type them again."
    section.current_input.setText(PASSWORD)
    section.new_input.setText("ruby-5678")
    section.repeat_input.setText("ruby-5678")
    section.change_button.click()
    assert section.saved.text() == "Password changed. Use the new one from now on."
    assert security.check_password("ruby-5678", *shop.repo.password())
    entry = shop.repo.audit_entries()[0]
    assert (entry.what, entry.reason) == ("password", "Changed in Admin")
    assert "ruby" not in str(entry)
    shop.window.tab_bar.setCurrentIndex(HISTORY)
    shop.settle()
    assert type_password(shop, HISTORY, PASSWORD).error.isVisible()  # the old one no longer works
    type_password(shop, HISTORY, "ruby-5678")
    assert gate(shop, HISTORY).is_unlocked()


# ------------------------------------------------------------ change log


def test_change_log_reads_like_the_mockup(shop):
    loan = shop.add_loan(date(2026, 9, 10), 455_000, code="C-07", name="Daw Hnin Wai")
    shop.repo.update_loan(loan.id, {"current_amount": 400_000, "pawn_date": date(2026, 9, 11)}, "Typed wrong")
    shop.repo.conn.execute(  # the old Admin "Receipt lost" mark, still in the change log
        "INSERT INTO audit_log (at, loan_id, what, old_value, new_value, reason)"
        " VALUES ('2026-10-21 10:00:00', ?, 'lost_receipt', '0', '1', 'Matched the book')",
        (loan.id,),
    )
    log = open_admin(shop, "log").change_log
    shop.settle()
    rows = [log_cells(e) for e in shop.repo.audit_entries()]
    texts = [[cell.text for cell in row] for row in rows]
    assert ["21 Oct 2026 · 10:00 AM", "C-07 · Normal · Daw Hnin Wai", "Receipt lost", "No → Yes", "Matched the book"] in texts
    assert ["21 Oct 2026 · 10:00 AM", "C-07 · Normal · Daw Hnin Wai", "Current amount", "455,000 → 400,000", "Typed wrong"] in texts
    assert ["21 Oct 2026 · 10:00 AM", "C-07 · Normal · Daw Hnin Wai", "Original date (on the receipt)",
            "10 Sep 2026 → 11 Sep 2026", "Typed wrong"] in texts
    assert ["21 Oct 2026 · 10:00 AM", "–", "Password", "(not shown)", "Set for the test"] in texts
    assert "Matched the book" in visible_texts(log)


def test_change_log_shows_a_page_at_a_time(shop):
    for n in range(120):
        shop.repo.set_setting("backup_folder", f"E:\\Backup{n}", "Testing")
    log = open_admin(shop, "log").change_log
    assert len(log.table.rows) == 100
    assert log.count_text.text() == "Showing the newest 100 of 121 changes."
    log.more_button.click()
    assert len(log.table.rows) == 121 and not log.more_button.isVisible()


# ------------------------------------------------------------ backups


def test_automatic_backups_keep_the_newest_30(tmp_path):
    db_path = tmp_path / "pawnshop.db"
    conn = db.connect(db_path)
    folder = backup.auto_folder(db_path)
    folder.mkdir()
    (folder / "pawnshop_before_restore_2026-01-01_000000.db").write_text("kept")
    (folder / "pawnshop_sample_auto_2026-01-01_000000.db").write_text("another database's")
    for minute in range(32):
        backup.auto_backup(conn, db_path, datetime(2026, 10, 21, 20, minute))
    backup.auto_backup(conn, db_path, datetime(2026, 10, 21, 20, 31))  # same second as the last
    backups = backup.auto_backups(db_path)
    assert len(backups) == 30
    assert backups[0][1].name == "pawnshop_auto_2026-10-21_200300.db"  # 0, 1 and 2 deleted
    assert backups[-1][1].name == "pawnshop_auto_2026-10-21_203100_2.db"
    assert backup.last_auto_backup(db_path)[0] == datetime(2026, 10, 21, 20, 31)
    assert (folder / "pawnshop_before_restore_2026-01-01_000000.db").exists()
    assert (folder / "pawnshop_sample_auto_2026-01-01_000000.db").exists()
    assert not list(folder.glob("*.part"))
    copy = sqlite3.connect(backups[-1][1])
    assert copy.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    copy.close()
    conn.close()


def test_night_entry_save_and_closing_the_app_back_up(shop):
    night = shop.open_tab(NIGHT)
    night.name_input.setText("Daw Su Su")
    night.address_input.setText("89 Anawrahta Road")
    night.amount_input.set_value(500_000)
    night.description_input.setText("Gold chain")
    night.add()
    night.save_button.click()
    [(_, after_save)] = backup.auto_backups(shop.db_path)
    copy = Repo(sqlite3.connect(after_save))
    copy.conn.row_factory = sqlite3.Row
    assert [loan.item_code for loan in copy.all_loans()] == ["W-1"]  # the saved loans are in it
    copy.conn.close()
    shop.window.close()
    assert len(backup.auto_backups(shop.db_path)) == 2


def test_admin_backup_shows_the_last_automatic_backup(shop):
    shop.store.auto_backup()
    section = open_admin(shop, "backup").backup
    assert section.auto_tile.value.text() == "21 Oct 2026 · 10:00 AM"
    assert section.last_tile.value.text() == "Never"
    assert section.folder_tile.value.text() == "Not chosen yet"
    assert breakable(shop.db_path) in section.database_text.text()  # "/" on the Mac, "\\" on Windows


def test_a_long_path_can_wrap_after_each_folder_on_the_mac_and_windows():
    assert breakable("/Users/teddy/PawnShop/pawnshop.db") == "/\u200bUsers/\u200bteddy/\u200bPawnShop/\u200bpawnshop.db"
    assert breakable(r"C:\Users\Teddy\PawnShop\pawnshop.db") == (
        "C:\\\u200bUsers\\\u200bTeddy\\\u200bPawnShop\\\u200bpawnshop.db"
    )


def test_back_up_now_to_a_chosen_folder(shop, tmp_path, monkeypatch):
    usb = tmp_path / "usb"
    usb.mkdir()
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", staticmethod(lambda *a: str(usb)))
    section = open_admin(shop, "backup").backup
    section.backup_button.click()  # asks for the folder the first time
    assert (usb / "pawnshop_2026-10-21_1000.db").exists()
    assert section.result.text().startswith("Backup saved:")
    assert section.last_tile.value.text() == "21 Oct 2026 · 10:00 AM"
    assert shop.repo.get_setting("backup_folder") == str(usb)
    assert shop.repo.audit_entries()[0].what == "backup_folder"
    section.backup_button.click()
    assert (usb / "pawnshop_2026-10-21_1000_2.db").exists()  # same minute: a second file
    usb_gone = tmp_path / "unplugged"
    shop.repo.set_setting("backup_folder", str(usb_gone), "Testing")
    section.backup_button.click()
    assert section.result.text() == s.BACKUP_FOLDER_MISSING.format(folder=usb_gone)


def make_backup_with(tmp_path, codes, sample=False):
    path = tmp_path / "old_backup.db"
    conn = db.connect(path)
    repo = Repo(conn, now=lambda: datetime(2026, 10, 20, 21, 0))
    if sample:
        repo.mark_as_sample()
    repo.add_loans([NewLoan(date(2026, 10, 1), code, "U Old", "Old Road", 100_000, "Ring") for code in codes])
    repo.set_password(*security.hash_password("old-password"), "Old")
    conn.close()
    return path


def test_restore_from_a_backup(shop, tmp_path, monkeypatch):
    shop.add_loan(date(2026, 10, 15), 200_000, code="Z-01", name="Today's customer")
    old = make_backup_with(tmp_path, ["A-01", "A-02"])
    monkeypatch.setattr(QFileDialog, "getOpenFileName", staticmethod(lambda *a: (str(old), "")))
    section = open_admin(shop, "backup").backup
    section.restore_button.click()
    assert section.confirm.question.text() == "Replace all records with old_backup.db?"
    assert section.confirm.detail.text().startswith("It has 2 loans, last changed 20 Oct 2026 · 9:00 PM.")
    shop.settle()
    assert fully_visible(shop.window, section.confirm)  # scrolled into view on a short screen
    assert [loan.item_code for loan in shop.repo.all_loans()] == ["Z-01"]  # nothing yet
    section.confirm.yes_button.click()
    assert [loan.item_code for loan in shop.repo.all_loans()] == ["A-01", "A-02"]
    assert section.result.text().startswith("Restored from old_backup.db.")
    # This computer's password stays; the restore is in the log.
    assert security.check_password(PASSWORD, *shop.repo.password())
    assert (shop.repo.audit_entries()[0].what, shop.repo.audit_entries()[0].new_value) == ("restore", "old_backup.db")
    # The records from before were copied first.
    [before] = backup.auto_folder(shop.db_path).glob("pawnshop_before_restore_*.db")
    copy = sqlite3.connect(before)
    assert copy.execute("SELECT item_code FROM loans").fetchall() == [("Z-01",)]
    copy.close()


@pytest.mark.parametrize("problem", ["text", "sample", "too_new"])
def test_restore_refuses_bad_files(shop, tmp_path, monkeypatch, problem):
    if problem == "text":
        bad = tmp_path / "notes.db"
        bad.write_text("not a database")
        expected = "This file is not a pawn shop backup."
    elif problem == "sample":
        bad = make_backup_with(tmp_path, ["A-01"], sample=True)
        expected = "This is a backup of the sample database, not the shop's records."
    else:
        bad = make_backup_with(tmp_path, ["A-01"])
        conn = sqlite3.connect(bad)
        conn.execute("UPDATE settings SET value = '99' WHERE key = 'schema_version'")
        conn.commit()
        conn.close()
        expected = "This backup was made by a newer version of the app."
    monkeypatch.setattr(QFileDialog, "getOpenFileName", staticmethod(lambda *a: (str(bad), "")))
    section = open_admin(shop, "backup").backup
    section.restore_button.click()
    assert section.result.text() == expected
    assert not section.confirm.isVisible()


def test_restore_puts_an_older_backup_up_to_date(tmp_path):
    old = tmp_path / "v1.db"
    conn = sqlite3.connect(old, isolation_level=None)
    conn.row_factory = sqlite3.Row
    db.MIGRATIONS[0](conn)
    conn.execute("INSERT INTO settings (key, value) VALUES ('schema_version', '1')")
    conn.close()
    live = db.connect(tmp_path / "pawnshop.db")
    backup.restore(live, old)
    assert db.schema_version(live) == db.SCHEMA_VERSION
    live.close()


# ------------------------------------------------------------ the reset script


def answers(*texts):
    queue = list(texts)
    return lambda prompt: queue.pop(0)


def test_reset_password_script(tmp_path):
    path = tmp_path / "pawnshop.db"
    repo = Repo(db.connect(path))
    repo.set_password(*security.hash_password("forgotten"), "Set")
    repo.conn.close()
    said = []
    assert reset_password.reset(path, ask=answers("ab", "ab", "new-9876", "new-9876"), say=said.append) == 0
    assert "Use at least 4 letters or numbers." in said
    repo = Repo(db.connect(path))
    assert security.check_password("new-9876", *repo.password())
    assert (repo.audit_entries()[0].what, repo.audit_entries()[0].reason) == (
        "password", "Reset with scripts/reset_password.py"
    )
    repo.conn.close()


def test_reset_password_script_gives_up_after_three_tries(tmp_path):
    path = tmp_path / "pawnshop.db"
    db.connect(path).close()
    said = []
    tries = answers("aaaa", "bbbb", "aaaa", "bbbb", "aaaa", "bbbb")
    assert reset_password.reset(path, ask=tries, say=said.append) == 1
    assert said[-1] == "Nothing was changed."
    assert reset_password.reset(tmp_path / "missing.db", say=said.append) == 1
    assert not (tmp_path / "missing.db").exists()


def test_the_sample_database_has_a_known_password(tmp_path, capsys):
    target = tmp_path / "sample.db"
    assert seed_script.main(["--db", str(target)]) == 0
    repo = Repo(db.connect(target))
    assert security.check_password("1234", *repo.password())
    assert "Password for Night entry, Reports, Admin and History: 1234" in capsys.readouterr().out
    repo.conn.close()


# ------------------------------------------------------------ Large amounts (spec 6.4)


def test_large_amounts_is_20_million_at_first_and_can_be_changed_logged(shop):
    from pawnshop.repo import DEFAULT_LARGE_AMOUNT

    assert shop.repo.large_amount() == DEFAULT_LARGE_AMOUNT == 20_000_000
    admin = open_admin(shop, "large")
    section = admin.large
    assert section.isVisible() and section.amount_input.value() == 20_000_000
    section.amount_input.set_value(25_000_000)
    section.save_button.click()
    shop.settle()
    assert shop.repo.large_amount() == 25_000_000
    assert section.saved.isVisible() and section.saved.text() == "Saved. It is in the change log."
    [entry] = [e for e in shop.repo.audit_entries() if e.what == "large_amount"]
    assert (entry.old_value, entry.new_value, entry.reason) == ("20000000", "25000000", "Set in Admin")
    assert s.change_text("large_amount", "20000000", "25000000") == "Large amount check: 20,000,000 → 25,000,000"
    section.save_button.click()  # nothing changed
    assert section.saved.text() == s.NOTHING_CHANGED
    assert len([e for e in shop.repo.audit_entries() if e.what == "large_amount"]) == 1


def test_large_amounts_needs_an_amount(shop):
    admin = open_admin(shop, "large")
    admin.large.amount_input.set_value(None)
    admin.large.save_button.click()
    assert admin.large.error.isVisible() and admin.large.error.text() == "Type an amount, e.g. 20,000,000."
    assert shop.repo.large_amount() == 20_000_000
