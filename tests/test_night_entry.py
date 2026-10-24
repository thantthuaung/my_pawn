# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""Night entry (spec 6.4), used the way staff would use it (drawn off screen).

The `shop` fixture is in conftest.py, the test shop in helpers.py."""
import json
from datetime import date, datetime, time, timedelta

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QMessageBox

from helpers import TODAY, Shop, visible_texts
from pawnshop import night_draft
from pawnshop.repo import NewLoan, TxType
from pawnshop.ui import strings as s


def open_night_entry(shop):
    return shop.open_tab(1)


def type_loan(night, code="B-16", name="Daw Su Su", address="89 Anawrahta Road, Lanmadaw",
              amount="500000", description="Gold chain · 8 pè"):
    """Type into each box and press Tab between them, then Enter, like staff do.
    Keys go to the window's focus box, which is right even when the window is not active."""
    window = night.window()
    night.code_input.setFocus()
    for text in (code, name, address, amount, description):
        box = window.focusWidget()
        if text.isascii():
            QTest.keyClicks(box, text)
        else:  # QTest can only type plain letters; è and Burmese arrive as text, like from an input method
            box.insert(text)
        QTest.keyClick(box, Qt.Key.Key_Tab)
    QTest.keyClick(night.description_input, Qt.Key.Key_Return)


def test_opens_with_todays_date_and_the_cursor_in_the_item_code(shop):
    night = open_night_entry(shop)
    assert night.date_input.edit.text() == "21 Oct 2026"
    assert shop.window.focusWidget() is night.code_input
    assert night.save_button.text() == "Nothing to save" and not night.save_button.isEnabled()
    assert night.list_empty.isVisible()


def test_tab_goes_through_the_boxes_in_order(shop):
    night = open_night_entry(shop)
    night.date_input.setFocus()
    order = []
    for _ in range(6):
        order.append(shop.window.focusWidget())
        QTest.keyClick(shop.window.focusWidget(), Qt.Key.Key_Tab)
    assert order == [
        night.date_input.edit, night.code_input, night.name_input,
        night.address_input, night.amount_input, night.description_input,
    ]


def test_enter_adds_the_loan_and_the_cursor_goes_back_to_the_item_code(shop):
    night = open_night_entry(shop)
    type_loan(night, code="b-16")
    assert [(e.item_code, e.customer_name, e.original_amount) for e in night.entries] == [
        ("B-16", "Daw Su Su", 500_000)
    ]
    assert night.entries[0].pawn_date == TODAY
    assert "B-16" in visible_texts(night.table)
    assert night.count_text.text() == "1 waiting to save · 500,000 Ks lent"
    assert night.save_button.text() == "Save 1 loan"
    # The boxes are empty again, but the date stays for the next receipt.
    assert night.code_input.text() == night.name_input.text() == night.amount_input.text() == ""
    assert night.date_input.edit.text() == "21 Oct 2026"
    assert shop.window.focusWidget() is night.code_input


def test_item_code_is_typed_in_capitals(shop):
    night = open_night_entry(shop)
    night.code_input.setFocus()
    QTest.keyClicks(night.code_input, "b-16")
    assert night.code_input.text() == "B-16"


def test_rate_chip_follows_the_amount(shop):
    night = open_night_entry(shop)
    assert night.rate_chip.text() == "Rate is set from the amount"
    night.amount_input.setFocus()
    QTest.keyClicks(night.amount_input, "500000")
    assert night.rate_chip.text() == "3% · 2,000,000 or less"
    QTest.keyClicks(night.amount_input, "0")  # 5,000,000
    assert night.rate_chip.text() == "2.5% · over 2,000,000"


def test_every_box_is_needed(shop):
    night = open_night_entry(shop)
    night.code_input.setText("B-16")
    night.add_button.click()
    assert night.form_error.text() == "Still needed: name, address, amount, description."
    assert shop.window.focusWidget() is night.name_input
    assert night.entries == []


def test_amount_must_be_more_than_nothing(shop):
    night = open_night_entry(shop)
    type_loan(night, amount="0")
    assert night.form_error.text() == "Still needed: amount."
    assert night.entries == []


def test_date_must_be_real_and_not_after_today(shop):
    night = open_night_entry(shop)
    night.date_input.edit.setText("31 Feb 2026")
    type_loan(night)
    assert night.form_error.text() == "Type the date like 10 Sep 2026, or pick it from the calendar."
    night.date_input.edit.setText("22 Oct 2026")
    type_loan(night)
    assert night.form_error.text() == "The date on the receipt can't be after today, 21 Oct 2026."
    assert night.entries == []
    night.date_input.edit.setText("20/10/26")  # yesterday's receipts are fine
    type_loan(night)
    assert night.entries[0].pawn_date == date(2026, 10, 20)


def test_item_code_of_an_active_loan_is_blocked(shop):
    shop.add_loan(date(2026, 9, 10), 455_000, code="B-14", name="U Kyaw Min")
    night = open_night_entry(shop)
    night.code_input.setFocus()
    QTest.keyClicks(night.code_input, "b-14")
    assert night.code_warning.isVisible()
    assert night.code_warning.text() == "B-14 is already used by another loan."
    type_loan(night, code="")  # the code is already typed
    assert night.form_error.text() == "B-14 is already used by another loan. Check the box code."
    assert shop.window.focusWidget() is night.code_input
    assert night.entries == []


def test_codes_of_done_loans_can_be_used_again(shop):
    loan = shop.add_loan(date(2026, 9, 10), 455_000, code="C-07")
    shop.repo.redeem(loan.id, today=TODAY, expected_total=482_500)  # box C-07 is free again
    night = open_night_entry(shop)
    type_loan(night, code="C-07")
    assert [e.item_code for e in night.entries] == ["C-07"]
    assert not night.code_warning.isVisible()


def test_a_code_cannot_be_in_tonights_list_twice(shop):
    night = open_night_entry(shop)
    type_loan(night, code="B-16")
    type_loan(night, code="B-16", name="U Hla")
    assert night.form_error.text() == "B-16 is already in tonight's list. Check the box code."
    assert len(night.entries) == 1


def test_remove_a_row(shop):
    night = open_night_entry(shop)
    type_loan(night, code="B-16")
    type_loan(night, code="B-17", name="U Hla", amount="2400000")
    assert night.count_text.text() == "2 waiting to save · 2,900,000 Ks lent"
    table = night.table
    assert table.rows[0].end_tip == "Remove B-16 Daw Su Su"  # the × button's name
    x = table._end_rect(table.row_rect(0)).center()
    QTest.mouseClick(table, Qt.MouseButton.LeftButton, pos=x)
    assert [e.item_code for e in night.entries] == ["B-17"]
    assert night.count_text.text() == "1 waiting to save · 2,400,000 Ks lent"


def test_only_delete_removes_an_entry_with_the_keyboard(shop):
    night = open_night_entry(shop)
    type_loan(night, code="B-16")
    type_loan(night, code="B-17", name="U Hla", amount="2400000")
    table = night.table
    table.setFocus()
    shop.settle()
    assert table.current() == 0  # the first entry is chosen
    for key in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
        QTest.keyClick(table, key)
    assert [e.item_code for e in night.entries] == ["B-16", "B-17"]  # Enter does nothing on the list
    QTest.keyClick(table, Qt.Key.Key_Down)
    QTest.keyClick(table, Qt.Key.Key_Delete)  # like the row's ×
    assert [e.item_code for e in night.entries] == ["B-16"]


def test_save_writes_every_loan_with_a_pawn_transaction(shop):
    night = open_night_entry(shop)
    type_loan(night, code="B-16")
    type_loan(night, code="B-17", name="U Hla", amount="2400000")
    night.save_button.click()
    assert night.notice.text() == "Saved 2 loans · 2,900,000 Ks lent."
    assert night.entries == []
    assert night.save_button.text() == "Nothing to save"
    loans = shop.repo.loans_pawned_on(TODAY)
    assert sorted((loan.item_code, loan.current_rate) for loan in loans) == [
        ("B-16", 3), ("B-17", 2.5)
    ]
    for loan in loans:
        assert [t.type for t in shop.repo.transactions_for_loan(loan.id)] == [TxType.PAWN]
    # The Counter finds them straight away.
    c = shop.counter
    c.date_input.set_value(TODAY)
    c.amount_input.set_value(2_400_000)
    c.search_button.click()
    assert len(c.result_cards) == 1


def test_burmese_names_are_saved_as_typed(shop):
    night = open_night_entry(shop)
    type_loan(night, code="B-18", name="ဒေါ်နီနီဝင်း", address="၁၂ ဗိုလ်ချုပ်လမ်း")
    assert "ဒေါ်နီနီဝင်း" in visible_texts(night.table)
    night.save_button.click()
    [loan] = shop.repo.loans_pawned_on(TODAY)
    assert (loan.customer_name, loan.address) == ("ဒေါ်နီနီဝင်း", "၁၂ ဗိုလ်ချုပ်လမ်း")


def test_save_is_all_or_nothing(shop):
    night = open_night_entry(shop)
    type_loan(night, code="B-16")
    type_loan(night, code="B-17", name="U Hla")
    shop.add_loan(TODAY, 300_000, code="B-17", name="Someone else")  # taken in the meantime
    night.save_button.click()
    assert night.list_error.text().startswith("Nothing was saved: B-17 is already used by an active loan.")
    assert len(night.entries) == 2  # still in the list
    assert [loan.item_code for loan in shop.repo.loans_pawned_on(TODAY)] == ["B-17"]  # B-16 not saved


def test_closing_with_unsaved_loans_asks_first(shop, monkeypatch):
    night = open_night_entry(shop)
    type_loan(night, code="B-16")
    shop.window.tab_bar.setCurrentIndex(0)
    asked = []

    def answer(button):
        def question(parent, title, text, buttons, default):
            asked.append(text)
            return button
        return question

    monkeypatch.setattr(QMessageBox, "question", answer(QMessageBox.StandardButton.No))
    assert not shop.window.close()  # stays open
    assert asked == [
        "1 loan in Night entry is not saved yet, so the Counter can't find it. "
        "Close the app anyway? The list comes back next time."
    ]
    assert shop.window.tab_bar.currentIndex() == 1  # showing the list
    monkeypatch.setattr(QMessageBox, "question", answer(QMessageBox.StandardButton.Yes))
    assert shop.window.close()


def test_a_date_that_is_not_today_or_yesterday_gets_a_warning_but_is_allowed(shop):
    night = open_night_entry(shop)
    assert not night.date_warning.isVisible()  # today
    night.date_input.edit.setText("20 Oct 2026")  # yesterday: typed in after midnight
    assert not night.date_warning.isVisible()
    night.date_input.edit.setText("12 Oct 2026")
    assert night.date_warning.isVisible()
    assert night.date_warning.text() == "This date is not today — check the receipt."
    type_loan(night)
    assert night.entries[0].pawn_date == date(2026, 10, 12)  # still added
    night.date_input.edit.setText("12 Oc")  # half typed, not a date yet: no warning
    assert not night.date_warning.isVisible()


def test_the_date_warning_follows_the_clock(shop):
    night = open_night_entry(shop)
    shop.set_today(TODAY + timedelta(days=1))  # after midnight, 21 Oct is yesterday
    assert not night.date_warning.isVisible()
    shop.set_today(TODAY + timedelta(days=2))
    assert night.date_warning.isVisible()


def test_opening_with_an_empty_list_starts_the_date_at_today(shop):
    night = open_night_entry(shop)
    night.date_input.set_value(date(2026, 10, 12))
    shop.window.tab_bar.setCurrentIndex(0)
    shop.set_today(TODAY + timedelta(days=1))  # the app stays open into the next day
    night = open_night_entry(shop)
    assert night.date_input.value() == TODAY + timedelta(days=1)
    assert not night.date_warning.isVisible()
    night.date_input.set_value(TODAY)  # last night's receipts, typed in after midnight
    type_loan(night)
    shop.window.tab_bar.setCurrentIndex(0)
    night = open_night_entry(shop)
    assert night.date_input.value() == TODAY  # loans in the list: the date stays
    assert [entry.pawn_date for entry in night.entries] == [TODAY]


@pytest.mark.parametrize(
    "clock, day",
    [(time(0, 0), TODAY), (time(5, 59), TODAY), (time(6, 0), TODAY + timedelta(days=1)), (time(23, 59), TODAY + timedelta(days=1))],
)
def test_opened_between_midnight_and_6_am_the_date_starts_at_yesterday(shop, clock, day):
    """Receipts typed in after midnight are from the evening before."""
    shop.set_today(TODAY + timedelta(days=1))
    shop.repo.now = lambda: datetime.combine(TODAY + timedelta(days=1), clock)
    night = open_night_entry(shop)
    assert night.date_input.value() == day
    assert not night.date_warning.isVisible()


def test_the_list_is_kept_in_a_file_until_it_is_saved(shop):
    night = open_night_entry(shop)
    assert not shop.draft_path.exists()
    type_loan(night, code="B-16", name="ဒေါ်နီနီဝင်း")
    type_loan(night, code="B-17", name="U Hla")
    kept = night_draft.load(shop.draft_path)
    assert kept.day == TODAY
    assert [(e.item_code, e.customer_name) for e in kept.entries] == [("B-16", "ဒေါ်နီနီဝင်း"), ("B-17", "U Hla")]
    night.remove(0)
    assert [e.item_code for e in night_draft.load(shop.draft_path).entries] == ["B-17"]
    night.save_button.click()
    assert not shop.draft_path.exists()


def test_the_file_is_kept_when_saving_fails(shop):
    night = open_night_entry(shop)
    type_loan(night, code="B-17")
    shop.add_loan(TODAY, 300_000, code="B-17", name="Someone else")
    night.save_button.click()
    assert night.list_error.isVisible()
    assert len(night_draft.load(shop.draft_path).entries) == 1


def test_an_unsaved_list_comes_back_when_the_app_opens_again(shop, tmp_path, qapp):
    night = open_night_entry(shop)
    for number in range(5):
        type_loan(night, code=f"B-2{number}")
    shop.window.tab_bar.setCurrentIndex(0)
    # The power goes off: the app never closes. Next time it opens with the same files.
    again = Shop(tmp_path, qapp)
    try:
        assert [e.item_code for e in again.night.entries] == ["B-20", "B-21", "B-22", "B-23", "B-24"]
        assert again.window.tab_bar.currentIndex() == 1  # opens on Night entry, locked
        note = again.window.night_gate.lock_page.note
        assert note.isVisible()
        assert note.text() == (
            "Restored 5 unsaved entries from earlier today. Unlock Night entry to check them and save them."
        )
        again.open_tab(1)
        assert again.night.notice.isVisible()
        assert again.night.notice.text() == (
            "Restored 5 unsaved entries from earlier today. They are not saved yet. Check them, then press Save."
        )
        assert again.night.save_button.text() == "Save 5 loans"
        again.night.save_button.click()
        assert len(again.repo.loans_pawned_on(TODAY)) == 5
        assert not again.draft_path.exists()
    finally:
        again.close()


def test_a_list_from_last_night_says_so(tmp_path, qapp):
    entry = NewLoan(TODAY - timedelta(days=1), "B-16", "Daw Su Su", "89 Anawrahta Road", 500_000, "Gold chain")
    night_draft.save(tmp_path / "pawnshop_night_draft.json", [entry], TODAY - timedelta(days=1))
    shop = Shop(tmp_path, qapp)
    try:
        assert shop.night.notice.title.text() == "Restored 1 unsaved entry from last night."
        assert shop.night.entries == [entry]
    finally:
        shop.close()


def test_the_restored_message_names_the_day():
    assert s.restored_text(5, TODAY, TODAY) == "Restored 5 unsaved entries from earlier today."
    assert s.restored_text(5, date(2026, 10, 20), TODAY) == "Restored 5 unsaved entries from last night."
    assert s.restored_text(2, date(2026, 10, 17), TODAY) == "Restored 2 unsaved entries from 17 Oct 2026."


def test_no_list_means_no_message(shop):
    assert not shop.night.restored
    assert not shop.night.notice.isVisible()
    assert shop.window.tab_bar.currentIndex() == 0  # opens on the Counter


def test_a_broken_file_is_moved_aside_not_lost(tmp_path, qapp):
    broken = tmp_path / "pawnshop_night_draft.json"
    broken.write_text('{"version": 1, "entries": [{"item_co', encoding="utf-8")  # cut off
    shop = Shop(tmp_path, qapp)
    try:
        assert shop.night.entries == []
        assert not broken.exists()
        [kept] = tmp_path.glob("pawnshop_night_draft_unreadable_*.json")
        assert kept.read_text(encoding="utf-8").startswith('{"version": 1')
        assert shop.night.notice.text().startswith("The unsaved list from last time couldn't be read")
        assert str(kept) in shop.night.notice.text()
    finally:
        shop.close()


# ------------------------------------------------------------ the file itself


def test_the_file_round_trip(tmp_path):
    path = tmp_path / "pawnshop_night_draft.json"
    entries = [
        NewLoan(date(2026, 10, 21), "B-16", "ဒေါ်နီနီဝင်း", "၁၂ ဗိုလ်ချုပ်လမ်း", 500_000, "Gold chain · 8 pè"),
        NewLoan(date(2026, 10, 20), "B-17", "U Hla", "Lanmadaw", 2_400_000, "Bangle"),
    ]
    night_draft.save(path, entries, TODAY)
    assert night_draft.load(path) == night_draft.Draft(TODAY, entries)
    assert "ဒေါ်နီနီဝင်း" in path.read_text(encoding="utf-8")  # readable, not \u escapes
    assert [p.name for p in tmp_path.iterdir()] == [path.name]  # no half-written file left behind
    night_draft.save(path, [], TODAY)
    assert not path.exists()
    assert night_draft.load(path) is None


def test_a_file_with_wrong_values_is_unreadable(tmp_path):
    path = tmp_path / "pawnshop_night_draft.json"
    night_draft.save(path, [NewLoan(TODAY, "B-16", "A", "B", 500_000, "C")], TODAY)
    data = json.loads(path.read_text(encoding="utf-8"))
    data["entries"][0]["original_amount"] = "500,000"
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(night_draft.DraftUnreadable) as error:
        night_draft.load(path)
    assert error.value.kept_at.exists() and not path.exists()


def test_the_file_sits_next_to_the_database(tmp_path):
    assert night_draft.draft_path(tmp_path / "pawnshop.db") == tmp_path / "pawnshop_night_draft.json"
    assert night_draft.draft_path(tmp_path / "pawnshop_sample.db") == tmp_path / "pawnshop_sample_night_draft.json"
