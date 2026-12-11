# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""A short note on a payment (11 Dec 2026): typed at the Counter in 3 · Collect (Redeem, Renew,
Partial payment, Add money) or with a paper payment, in Burmese or English; saved with the payment
(a payment sent to be counted keeps it until Counted ✓). It shows wherever the payment shows:
History (the Diary, the Table and the loan's page), Reports, the Excel files, the receipts for the
boss and the Boss screen; never on the Customer screen. Staff can't change it once saved: Admin
corrects it, with why, in the change log."""
import sqlite3
from datetime import datetime

import pytest
from openpyxl import load_workbook

from helpers import PASSWORD, TODAY, cut_off, fully_visible, visible_texts
from pawnshop import db, export
from pawnshop.history import day_events
from pawnshop.records import RecordList
from pawnshop.repo import NOTE_LONGEST, PAYMENT_NOTE, InvalidInput, Repo, TxType
from pawnshop.reports import day_report
from pawnshop.ui import strings as s
from test_money_to_count import START

NOTE = "ပြန်လာမည် · comes back for the receipt tomorrow"


def collect_with_note(shop, mode, note=NOTE, code="B-1"):
    loan = shop.add_loan(START, 455_000, code=code, name="U Kyaw Min")
    c = shop.find(loan)
    c.mode_control.buttons[mode].click()
    if mode == "partial":
        c.payoff_input.set_value(100_000)
    if mode == "add_money":
        c.added_input.set_value(200_000)
        c.pay_when.buttons["now"].click()
    shop.settle()
    c.loan_scroll.ensureWidgetVisible(c.note_input)  # under the Collect rows: scrolled to, as staff do
    shop.settle()
    assert c.r_note.isVisible() and fully_visible(shop.window, c.note_input), mode
    c.note_input.setText(note)
    shop.collect()
    return loan, shop.repo.transactions_for_loan(loan.id)[-1]


@pytest.mark.parametrize("mode, kind", [
    ("redeem", TxType.REDEEM), ("renew", TxType.RENEW), ("partial", TxType.PARTIAL), ("add_money", TxType.ADD_MONEY),
])
def test_each_action_saves_its_note_with_the_payment(shop, mode, kind):
    loan, t = collect_with_note(shop, mode)
    assert (t.type, t.note) == (kind, NOTE)
    c = shop.counter
    c.next_customer()
    assert c.note_input.text() == ""  # the next customer's payment has a note of its own


def test_without_a_note_none_is_saved_and_a_note_is_one_short_line(shop):
    loan, t = collect_with_note(shop, "renew", note="   ")
    assert t.note is None
    assert shop.counter.note_input.maxLength() == NOTE_LONGEST == 120
    with pytest.raises(InvalidInput):
        shop.repo.renew(loan.id, today=TODAY, months_paid=1, expected_total=1, note="x" * 121)
    other = shop.add_loan(START, 300_000, code="B-2")
    total = shop.repo.quote_renew(other, TODAY, 1).total
    t = shop.repo.renew(other.id, today=TODAY, months_paid=1, expected_total=total, note="two\nlines  here").transaction
    assert t.note == "two lines here"


def test_sent_to_count_the_note_waits_with_it_then_goes_on_the_payment(shop):
    loan = shop.add_loan(START, 455_000, code="B-1", name="U Kyaw Min")
    c = shop.find(loan)
    c.mode_control.buttons["redeem"].click()
    c.note_input.setText(NOTE)
    c.send_button.click()
    shop.settle()
    [job] = shop.repo.waiting_count_jobs()
    assert job.note == NOTE and shop.repo.transactions_for_loan(loan.id)[-1].type is TxType.PAWN
    shop.window.customer_screen.show()
    shop.settle()
    assert not [text for text in visible_texts(shop.window.customer_screen) if "ပြန်လာမည်" in text or "comes back" in text]
    c.count_strip.cards[0].counted_button.click()
    shop.settle()
    assert shop.repo.transactions_for_loan(loan.id)[-1].note == NOTE


def test_the_note_shows_wherever_the_payment_shows(shop, tmp_path):
    loan, renewed = collect_with_note(shop, "renew")
    shop.counter.next_customer()
    note_line = s.NOTE_LINE.format(note=NOTE)
    # the receipts for the boss (the Counter's strip and the Boss screen)
    shop.counter.strip.expand()
    shop.settle()
    [card] = shop.counter.strip.cards
    assert card.note is not None and card.note.toolTip() == note_line
    assert note_line in visible_texts(shop.boss)
    # Reports
    reports = shop.open_tab(2)
    assert note_line in [text for index in range(len(reports.table.rows)) for text in reports.table.texts(index)]
    # History: the Diary, the loan's page and the Table
    history = shop.open_tab(4)
    assert any(note_line in text for text in visible_texts(history.table))
    history.open_loan(loan.id)
    shop.settle()
    assert any(note_line in text for text in visible_texts(history.loan_table))
    history.back_button.click()
    history.show_table(True)
    history.records.lists.buttons[RecordList.PAYMENTS].click()
    shop.settle()
    model = history.records.model
    assert s.PAYMENT_TABLE_COLUMNS[-1] == "Note" and NOTE in [model.cells[row][-1] for row in range(model.rowCount())]
    # Excel: Reports' payments, History's day and its table
    now = datetime(2026, 10, 21, 21, 0)
    repo = shop.repo
    export.write_report(tmp_path / "report.xlsx", day_report(repo, TODAY, TODAY), repo.all_loans(), sample=False, now=now)
    export.write_history(tmp_path / "history.xlsx", TODAY, day_events(repo, TODAY), sample=False, now=now)
    payments = [t for t in repo.transactions_for_loan(loan.id)]
    export.write_records(tmp_path / "table.xlsx", RecordList.PAYMENTS, payments, filters="Every date", sample=False, now=now)
    for name in ("report", "history", "table"):
        cells = [str(cell.value) for sheet in load_workbook(tmp_path / f"{name}.xlsx") for row in sheet.iter_rows()
                 for cell in row if cell.value is not None]
        assert any(NOTE in cell for cell in cells), name
    assert renewed.note == NOTE


def test_staff_cannot_change_it_admin_corrects_it_with_why_in_the_change_log(shop):
    loan, t = collect_with_note(shop, "renew")
    admin = shop.open_tab(3)
    admin.show_section("edit")
    edit = admin.edit
    edit.show_loan(shop.repo.get_loan(loan.id))
    shop.settle()
    assert edit.notes.isVisible() and any(NOTE in text for text in visible_texts(edit.notes))
    edit.note_buttons[t.id].click()
    edit.note_input.setText("comes back on Friday")
    edit.note_save.click()
    assert edit.note_error.text() == s.TYPE_REASON  # why, first
    edit.note_reason.setPlainText("Typed wrong")
    edit.note_save.click()
    shop.settle()
    assert shop.repo.get_transaction(t.id).note == "comes back on Friday"
    [entry] = [entry for entry in shop.repo.audit_entries() if entry.what == PAYMENT_NOTE]
    assert (entry.loan_id, entry.old_value, entry.new_value, entry.reason) == (loan.id, NOTE, "comes back on Friday", "Typed wrong")
    assert s.change_text(entry.what, entry.old_value, entry.new_value) == f"Payment note: {NOTE} → comes back on Friday"
    pawn = [x for x in shop.repo.transactions_for_loan(loan.id) if x.type is TxType.PAWN][0]
    with pytest.raises(InvalidInput):
        shop.repo.set_payment_note(pawn.id, "x", "Why")  # only a payment's (a pawn's, a forfeit's: no)


def test_a_paper_payment_has_its_note_too(shop):
    from test_paper_payments import PAWNED, PAPER, open_paper

    repo = shop.repo
    loan = shop.add_loan(PAWNED, 1_500_000, code="W-1", name="Daw Nu")
    page = open_paper(shop)
    page.day_input.set_value(PAPER)
    page.day_button.click()
    page.day_password.setText(PASSWORD)
    page.day_password_button.click()
    page.item_input.setText("W-1")
    page.find_button.click()
    page.kind.buttons[TxType.REDEEM].click()
    page.written_input.setText(f"{repo.quote_redeem(loan, PAPER).total:,}")
    page.note_input.setText("written by the boss on the sheet")
    page.save_button.click()
    shop.settle()
    t = repo.transactions_for_loan(loan.id)[-1]
    assert (t.type, t.on_paper, t.note) == (TxType.REDEEM, True, "written by the boss on the sheet")
    assert page.note_input.text() == ""


def test_an_older_database_gets_the_note_for_payments_sent_to_be_counted(tmp_path):
    path = tmp_path / "pawnshop.db"
    conn = db.connect(path)
    conn.execute("ALTER TABLE count_jobs DROP COLUMN note")  # as version 20 made it
    conn.execute("UPDATE settings SET value = '20' WHERE key = 'schema_version'")
    conn.close()
    conn = db.connect(path, now=lambda: datetime(2026, 12, 11, 9, 0))
    try:
        assert db.schema_version(conn) == db.SCHEMA_VERSION == 21
        assert "note" in {row[1] for row in conn.execute("PRAGMA table_info(count_jobs)")}
        assert list((tmp_path / "backups").glob("pawnshop_before_upgrade_v20_*.db"))  # a copy first, as always
        Repo(conn)
    finally:
        conn.close()
    with pytest.raises(sqlite3.OperationalError):
        sqlite3.connect(path).execute("ALTER TABLE count_jobs ADD COLUMN note TEXT")  # it is there


@pytest.mark.parametrize("size", [(1366, 690), (1376, 697)], ids=lambda size: f"{size[0]}x{size[1]}")
def test_a_note_fits_at_the_counter_and_on_a_receipt_for_the_boss(shop, size):
    shop.window.resize(*size)
    shop.settle()
    long = "ပြန်လာမည်ဟုပြောသည် " + "comes back for the receipt with the village head's letter tomorrow"
    collect_with_note(shop, "renew", note=long[:NOTE_LONGEST])
    c = shop.counter
    c.next_customer()
    c.strip.expand()
    shop.settle()
    assert cut_off(shop.window) == []
    other = shop.add_loan(START, 300_000, code="B-2", name="Daw Su")
    c = shop.find(other)
    c.mode_control.buttons["renew"].click()
    c.note_input.setText(long[:NOTE_LONGEST])
    shop.settle()
    assert cut_off(shop.window) == [] and fully_visible(shop.window, c.main_button)
