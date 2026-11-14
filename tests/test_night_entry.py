# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""Night entry (spec 6.4), used the way staff would use it (drawn off screen).

The `shop` fixture is in conftest.py, the test shop in helpers.py."""
import json
from datetime import date, datetime, time, timedelta

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QMessageBox

from helpers import TODAY, Shop, cut_off, fully_visible, visible_texts
from pawnshop import night_draft
from pawnshop.repo import ItemType, NewLoan, TxType
from pawnshop.ui import strings as s
from pawnshop.ui.fast_table import HIGHLIGHT
from pawnshop.ui.main_window import MIN_HEIGHT


def open_night_entry(shop):
    return shop.open_tab(1)


def type_loan(night, name="Daw Su Su", address="89 Anawrahta Road, Lanmadaw",
              amount="500000", description="Gold chain · 8 pè"):
    """Type into each box and press Tab between them, then Enter, like staff do.
    Keys go to the window's focus box, which is right even when the window is not active."""
    window = night.window()
    night.name_input.setFocus()
    for text in (name, address, amount, description):
        box = window.focusWidget()
        if text.isascii():
            QTest.keyClicks(box, text)
        else:  # QTest can only type plain letters; è and Burmese arrive as text, like from an input method
            box.insert(text)
        QTest.keyClick(box, Qt.Key.Key_Tab)
    QTest.keyClick(night.description_input, Qt.Key.Key_Return)


def codes(night):
    return [e.item_code for e in night.entries]


def test_opens_with_todays_date_and_the_cursor_in_the_name(shop):
    night = open_night_entry(shop)
    assert night.date_input.edit.text() == "21 Oct 2026"
    assert shop.window.focusWidget() is night.name_input
    assert night.code_input.text() == "W-1"
    assert night.save_button.text() == "Nothing to save" and not night.save_button.isEnabled()
    assert night.list_empty.isVisible()


def test_tab_goes_through_the_boxes_in_order(shop):
    night = open_night_entry(shop)
    night.date_input.setFocus()
    order = []
    for _ in range(7):
        order.append(shop.window.focusWidget())
        QTest.keyClick(shop.window.focusWidget(), Qt.Key.Key_Tab)
    assert order == [
        night.date_input.edit, night.type_row.buttons[ItemType.NORMAL], night.special_switch, night.name_input,
        night.address_input, night.amount_input, night.description_input,
    ]


def test_enter_adds_the_loan_with_the_next_number_and_the_cursor_goes_back_to_the_name(shop):
    night = open_night_entry(shop)
    type_loan(night)
    assert [(e.item_code, e.customer_name, e.original_amount) for e in night.entries] == [
        ("W-1", "Daw Su Su", 500_000)
    ]
    assert night.entries[0].pawn_date == TODAY
    assert "W-1 · Normal" in visible_texts(night.table)
    assert night.count_text.text() == "1 waiting to save · 500,000 Ks lent"
    assert night.save_button.text() == "Save 1 loan"
    # The boxes are empty again, but the date stays for the next receipt.
    assert night.name_input.text() == night.amount_input.text() == ""
    assert night.date_input.edit.text() == "21 Oct 2026"
    assert shop.window.focusWidget() is night.name_input
    assert night.code_input.text() == "W-2"  # the next one


def test_staff_cannot_type_over_the_number(shop):
    night = open_night_entry(shop)
    assert night.code_input.isReadOnly() and night.code_input.focusPolicy() == Qt.FocusPolicy.NoFocus
    QTest.keyClicks(night.code_input, "X-99")
    assert night.code_input.text() == "W-1"
    type_loan(night)
    assert codes(night) == ["W-1"]


def test_what_to_write_on_the_item_has_its_own_box_above_the_form(shop):
    night = open_night_entry(shop)
    assert not night.added.isVisible()
    night.type_row.buttons[ItemType.PACKAGE].click()
    type_loan(night, name="U Kyaw Min", description="Gold chain 8 pè")
    shop.settle()
    assert night.added.isVisible()
    assert night.added_code.text() == "W-1 · Package"
    assert night.added_details.text() == "(U Kyaw Min · Gold chain 8 pè)"
    assert "Added. Write on the item:" in visible_texts(night.added)
    # Out of the form, and above it.
    assert not night.form_card.isAncestorOf(night.added)
    assert night.added.geometry().bottom() < night.form_card.geometry().top()
    assert night.added_code.font().pixelSize() > night.name_input.font().pixelSize()
    assert night.code_input.text() == "W-2"  # the next number stays in the form


def test_the_box_stays_until_the_next_line_is_added_then_shows_that_one(shop):
    night = open_night_entry(shop)
    type_loan(night, name="Daw Su Su")
    night.clear_button.click()
    assert night.added.isVisible() and night.added_code.text() == "W-1 · Normal"
    night.type_row.buttons[ItemType.SMALL_BOX].click()
    type_loan(night, name="U Hla", description="Bangle")
    assert night.added_code.text() == "W-2 · Small box"
    assert night.added_details.text() == "(U Hla · Bangle)"

    # Editing another line isn't adding one: it goes on showing the newest.
    night.edit(0)
    shop.settle()
    assert night.added.isVisible() and night.added_code.text() == "W-2 · Small box"
    night.name_input.setText("Daw Su Su Win")
    night.add_button.click()
    assert night.added_code.text() == "W-2 · Small box"
    assert night.added_details.text() == "(U Hla · Bangle)"

    # Saving isn't either: the number may not be written yet.
    night.save_button.click()
    shop.settle()
    assert night.added.isVisible() and night.added_code.text() == "W-2 · Small box"
    type_loan(night, name="Ko Aye")
    assert night.added_code.text() == "W-3 · Normal"


def test_editing_the_line_the_box_shows_changes_it(shop):
    night = open_night_entry(shop)
    type_loan(night, name="Daw Su Su", description="Gold chain")
    night.edit(0)
    night.name_input.setText("Daw Su Su Win")
    night.type_row.buttons[ItemType.PACKAGE].click()
    night.add_button.click()
    assert night.added_code.text() == "W-1 · Package"
    assert night.added_details.text() == "(Daw Su Su Win · Gold chain)"


def test_removing_the_line_the_box_shows_hides_it(shop):
    """Its number goes to the next loan, so it is not one to write any more."""
    night = open_night_entry(shop)
    type_loan(night)
    type_loan(night, name="U Hla")
    assert night.added_code.text() == "W-2 · Normal"
    night.remove(1)
    assert not night.added.isVisible()
    assert night.code_input.text() == "W-2"
    type_loan(night, name="Ko Aye")
    assert night.added.isVisible() and night.added_code.text() == "W-2 · Normal"


def test_the_form_box_is_the_next_number_greyed_and_smaller(shop):
    night = open_night_entry(shop)
    assert night.code_caption.text() == "Next number"
    assert night.code_input.text() == "W-1"
    night.name_input.setText("W-1")  # the same text, to compare how they are drawn
    shop.settle()
    assert night.code_input.height() < night.name_input.height()
    assert night.code_input.font().pixelSize() < night.name_input.font().pixelSize()

    def darkest(box):
        image = box.grab().toImage()
        # Inside the border: the text is the darkest thing there.
        spots = (image.pixelColor(x, y).lightness() for x in range(8, 70) for y in range(4, image.height() - 4))
        return min(spots)

    assert darkest(night.code_input) > darkest(night.name_input) + 40  # greyed
    night.name_input.clear()


def test_while_editing_the_box_is_that_lines_own_number(shop):
    night = open_night_entry(shop)
    type_loan(night)
    night.edit(0)
    shop.settle()
    assert night.code_caption.text() == "Item number" and night.code_input.text() == "W-1"
    assert night.code_input.property("editing") is True
    night.clear_button.click()  # Cancel
    shop.settle()
    assert night.code_caption.text() == "Next number" and night.code_input.text() == "W-2"
    assert night.code_input.property("editing") is False


def test_the_newest_line_is_highlighted(shop):
    night = open_night_entry(shop)
    type_loan(night)
    assert [row.highlight for row in night.table.rows] == [True]
    type_loan(night, name="U Hla")
    type_loan(night, name="Ko Aye")
    table = night.table
    assert [row.highlight for row in table.rows] == [False, False, True]
    shop.settle()

    def colour_of(index):
        spot = table.row_rect(index).topLeft() + QPoint(6, 6)
        return table.grab().toImage().pixelColor(spot).name().upper()

    assert colour_of(2) == HIGHLIGHT
    assert colour_of(0) != HIGHLIGHT
    night.edit(0)  # editing an earlier line: the newest is still the newest
    shop.settle()
    assert [row.highlight for row in table.rows] == [False, False, True]
    night.clear_button.click()
    night.remove(2)  # the line before it is the newest now
    shop.settle()
    assert [row.highlight for row in table.rows] == [False, True]
    assert colour_of(1) == HIGHLIGHT


@pytest.mark.parametrize("height", [728, MIN_HEIGHT])
def test_it_all_fits_on_a_1366x768_screen(shop, height):
    """1366×768 less the taskbar (728), and less the title bar too (the minimum)."""
    shop.window.resize(1366, height)
    night = open_night_entry(shop)
    night.type_row.buttons[ItemType.SMALL_BOX].click()
    type_loan(
        night, name="Daw Khin Mar Mar Aye Thandar Win", description="Gold necklace with ruby pendant · 1 kyattha 2 pè",
    )
    shop.repo.set_next_item_number(2026, 1234, "From the paper book")
    type_loan(night, name="U Kyaw Min")
    shop.settle()
    on_screen = [
        night.added, night.added_code, night.added_details, night.date_input, night.code_input, night.type_row,
        night.special_switch, night.name_input, night.address_input, night.amount_input, night.description_input,
        night.add_button, night.clear_button, night.save_button,
    ]
    for widget in on_screen:
        assert fully_visible(shop.window, widget), widget
    assert night.added_code.width() >= night.added_code.sizeHint().width()
    assert night.window().width() == 1366


def test_each_item_has_a_type_normal_by_default(shop):
    night = open_night_entry(shop)
    assert list(night.type_row.buttons) == list(ItemType)
    assert [b.text() for b in night.type_row.buttons.values()] == ["Normal", "Small box", "Package"]
    assert night.type_row.current() is ItemType.NORMAL
    night.type_row.buttons[ItemType.PACKAGE].click()
    type_loan(night)
    assert night.entries[0].item_type is ItemType.PACKAGE
    assert night.type_row.current() is ItemType.NORMAL  # back to the default for the next line
    assert "W-1 · Package" in visible_texts(night.table)
    night.save_button.click()
    [loan] = shop.repo.loans_pawned_on(TODAY)
    assert loan.item_type is ItemType.PACKAGE
    assert shop.repo.transactions_for_loan(loan.id)[0].snapshot.item_type is ItemType.PACKAGE


def test_all_types_share_one_series(shop):
    night = open_night_entry(shop)
    for kind in ItemType:
        night.type_row.buttons[kind].click()
        type_loan(night, name=f"Customer {kind}")
    assert codes(night) == ["W-1", "W-2", "W-3"]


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


def test_numbers_carry_on_after_saving_and_a_saved_number_is_never_used_again(shop):
    night = open_night_entry(shop)
    type_loan(night)
    type_loan(night, name="U Hla")
    night.save_button.click()
    assert night.code_input.text() == "W-3"
    loans = shop.repo.loans_pawned_on(TODAY)
    shop.repo.redeem(loans[0].id, today=TODAY, expected_total=shop.repo.quote_redeem(loans[0], TODAY).total)
    night._show_number()
    assert night.code_input.text() == "W-3"  # W-1's loan is done, and W-1 stays used
    type_loan(night, name="Ko Aye")
    assert codes(night) == ["W-3"]


def test_a_number_already_on_a_loan_is_skipped(shop):
    shop.add_loan(TODAY, 300_000, code="W-1", name="Someone else")  # W-1, the next: moves the series on
    shop.repo.conn.execute("UPDATE item_series SET next_number = 1 WHERE letter = 'W'")
    night = open_night_entry(shop)
    assert night.code_input.text() == "W-2"
    type_loan(night)
    night.save_button.click()
    assert night.notice.text() == "Saved 1 loan · 500,000 Ks lent."
    assert night.code_input.text() == "W-3"


def test_the_letter_comes_from_the_pawn_date_not_today(shop):
    """31 December's lines typed after midnight still get the old letter."""
    shop.repo.set_year_letter(2027, "X", "New year")
    shop.set_today(date(2027, 1, 1))
    night = open_night_entry(shop)
    assert night.code_input.text() == "X-1"
    night.date_input.edit.setText("31 Dec 2026")
    assert night.code_input.text() == "W-1"
    type_loan(night)
    assert codes(night) == ["W-1"]
    night.date_input.edit.setText("1 Jan 2027")
    assert night.code_input.text() == "X-1"  # every year starts again at 1
    type_loan(night, name="U Hla")
    night.date_input.edit.setText("31 Dec 2026")
    assert night.code_input.text() == "W-2"
    type_loan(night, name="Ko Aye")
    assert codes(night) == ["W-1", "X-1", "W-2"]
    night.save_button.click()
    assert night.notice.text() == "Saved 3 loans · 1,500,000 Ks lent."
    assert shop.repo.next_item_code(2026) == "W-3" and shop.repo.next_item_code(2027) == "X-2"


def test_a_year_with_no_letter_gives_no_number(shop):
    shop.set_today(date(2027, 1, 1))
    night = open_night_entry(shop)
    assert night.code_input.text() == ""
    assert night.code_warning.isVisible() and night.code_warning.text() == "Set the letter for 2027 in Admin"
    type_loan(night)
    assert night.form_error.text() == "Set the letter for 2027 in Admin"
    assert night.entries == []
    night.date_input.edit.setText("31 Dec 2026")  # the old year still has its letter
    assert not night.code_warning.isVisible() and night.code_input.text() == "W-1"
    night.clear_boxes()  # what was typed is still there, and would be typed again
    type_loan(night)
    assert codes(night) == ["W-1"]


def test_only_the_last_line_can_be_removed(shop):
    night = open_night_entry(shop)
    type_loan(night)
    type_loan(night, name="U Hla", amount="2400000")
    assert night.count_text.text() == "2 waiting to save · 2,900,000 Ks lent"
    table = night.table
    assert table.rows[0].end_tip == ""  # no × on the first line
    assert table.rows[1].end_tip == "Remove W-2 U Hla"  # the × button's name
    night.remove(0)  # nothing happens: W-1 may already be on the item
    assert codes(night) == ["W-1", "W-2"]
    x = table._end_rect(table.row_rect(1)).center()
    QTest.mouseClick(table, Qt.MouseButton.LeftButton, pos=x)
    assert codes(night) == ["W-1"]
    assert night.count_text.text() == "1 waiting to save · 500,000 Ks lent"
    assert table.rows[0].end_tip == "Remove W-1 Daw Su Su"  # now it is the last


def test_a_removed_lines_number_goes_to_the_next_line_so_there_is_no_gap(shop):
    night = open_night_entry(shop)
    type_loan(night)
    type_loan(night, name="U Hla")
    night.remove(1)
    assert night.code_input.text() == "W-2" and not night.added.isVisible()
    type_loan(night, name="Ko Aye")
    assert codes(night) == ["W-1", "W-2"]
    night.save_button.click()
    assert [loan.item_code for loan in shop.repo.loans_pawned_on(TODAY)] == ["W-1", "W-2"]


def test_only_delete_removes_an_entry_with_the_keyboard(shop):
    night = open_night_entry(shop)
    type_loan(night)
    type_loan(night, name="U Hla", amount="2400000")
    table = night.table
    table.setFocus()
    shop.settle()
    assert table.current() == 0  # the first entry is chosen
    for key in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
        QTest.keyClick(table, key)
    assert codes(night) == ["W-1", "W-2"]  # Enter does nothing on the list
    assert night.editing is None
    QTest.keyClick(table, Qt.Key.Key_Delete)
    assert codes(night) == ["W-1", "W-2"]  # not the last line
    QTest.keyClick(table, Qt.Key.Key_Down)
    QTest.keyClick(table, Qt.Key.Key_Delete)  # like the row's ×
    assert codes(night) == ["W-1"]


def test_edit_an_earlier_line_it_keeps_its_number(shop):
    night = open_night_entry(shop)
    type_loan(night)
    type_loan(night, name="U Hla", amount="2400000")
    table = night.table
    QTest.mouseClick(table, Qt.MouseButton.LeftButton, pos=table.row_rect(0).center())
    assert night.editing == 0
    assert night.form_card.title.text() == "Edit W-1"
    assert night.code_input.text() == "W-1"
    assert night.add_button.text() == "Save line" and night.clear_button.text() == "Cancel"
    assert (night.name_input.text(), night.amount_input.value()) == ("Daw Su Su", 500_000)
    assert shop.window.focusWidget() is night.name_input
    night.name_input.setText("Daw Su Su Win")
    night.date_input.set_value(date(2026, 10, 20))
    night.type_row.buttons[ItemType.SMALL_BOX].click()
    night.add_button.click()
    assert codes(night) == ["W-1", "W-2"]  # same numbers, same order
    first = night.entries[0]
    assert (first.customer_name, first.pawn_date, first.item_type) == ("Daw Su Su Win", date(2026, 10, 20), ItemType.SMALL_BOX)
    assert night_draft.load(shop.draft_path).entries[0] == first  # kept in the file too
    assert night.editing is None and night.form_card.title.text() == "Add a loan"
    assert night.add_button.text() == "Add loan" and night.clear_button.text() == "Clear boxes"
    assert night.date_input.value() == TODAY  # the date it had before
    assert night.code_input.text() == "W-3"
    assert night.added_code.text() == "W-2 · Normal"  # it goes on showing the newest line


def test_f2_edits_the_chosen_line(shop):
    night = open_night_entry(shop)
    type_loan(night)
    type_loan(night, name="U Hla")
    table = night.table
    table.setFocus()
    shop.settle()
    QTest.keyClick(table, Qt.Key.Key_Down)
    QTest.keyClick(table, Qt.Key.Key_F2)
    assert night.editing == 1 and night.name_input.text() == "U Hla"


def test_cancel_leaves_the_line_as_it_was(shop):
    night = open_night_entry(shop)
    type_loan(night)
    before = list(night.entries)
    night.edit(0)
    night.name_input.setText("Somebody else")
    night.clear_button.click()
    assert night.entries == before and night.editing is None
    assert night.name_input.text() == "" and night.code_input.text() == "W-2"


def test_an_edited_lines_date_must_stay_in_its_year(shop):
    shop.repo.set_year_letter(2027, "X", "New year")
    shop.set_today(date(2027, 1, 1))
    night = open_night_entry(shop)
    night.date_input.edit.setText("31 Dec 2026")
    type_loan(night)
    night.edit(0)
    night.date_input.edit.setText("1 Jan 2027")
    night.add_button.click()
    assert night.form_error.text() == "W-1 is a number for 2026, so its date must stay in 2026."
    assert night.entries[0].pawn_date == date(2026, 12, 31) and night.editing == 0


def test_saving_waits_while_a_line_is_being_edited(shop):
    night = open_night_entry(shop)
    type_loan(night)
    night.edit(0)
    night.save_button.click()
    assert night.list_error.text() == "Finish editing W-1 first: press Save line or Cancel."
    assert shop.repo.loans_pawned_on(TODAY) == []


def test_removing_the_line_being_edited_goes_back_to_adding(shop):
    night = open_night_entry(shop)
    type_loan(night)
    night.edit(0)
    night.remove(0)
    assert night.entries == [] and night.editing is None and night.code_input.text() == "W-1"
    assert night.add_button.text() == "Add loan"


def test_save_writes_every_loan_with_a_pawn_transaction(shop):
    night = open_night_entry(shop)
    type_loan(night)
    type_loan(night, name="U Hla", amount="2400000")
    night.save_button.click()
    assert night.notice.text() == "Saved 2 loans · 2,900,000 Ks lent."
    assert night.entries == []
    assert night.save_button.text() == "Nothing to save"
    loans = shop.repo.loans_pawned_on(TODAY)
    assert sorted((loan.item_code, loan.current_rate) for loan in loans) == [
        ("W-1", 3), ("W-2", 2.5)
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
    type_loan(night, name="ဒေါ်နီနီဝင်း", address="၁၂ ဗိုလ်ချုပ်လမ်း")
    assert "ဒေါ်နီနီဝင်း" in visible_texts(night.table)
    night.save_button.click()
    [loan] = shop.repo.loans_pawned_on(TODAY)
    assert (loan.customer_name, loan.address) == ("ဒေါ်နီနီဝင်း", "၁၂ ဗိုလ်ချုပ်လမ်း")


def test_save_is_all_or_nothing(shop):
    night = open_night_entry(shop)
    type_loan(night)
    type_loan(night, name="U Hla")
    shop.add_loan(TODAY, 300_000, code="W-1", name="Someone else")  # taken in the meantime
    night.save_button.click()
    assert night.list_error.text().startswith("Nothing was saved: W-1 is already used by another loan.")
    assert len(night.entries) == 2  # still in the list
    assert [loan.customer_name for loan in shop.repo.loans_pawned_on(TODAY)] == ["Someone else"]


def test_save_refuses_numbers_out_of_order(shop):
    night = open_night_entry(shop)
    type_loan(night)
    shop.repo.set_next_item_number(2026, 5, "The boss, behind Night entry's back")
    night.save_button.click()
    assert night.list_error.text().startswith("Nothing was saved: W-1 is not the next number, W-5 is.")
    assert shop.repo.loans_pawned_on(TODAY) == []


def test_closing_with_unsaved_loans_asks_first(shop, monkeypatch):
    night = open_night_entry(shop)
    type_loan(night)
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
    type_loan(night, name="ဒေါ်နီနီဝင်း")
    night.type_row.buttons[ItemType.PACKAGE].click()
    type_loan(night, name="U Hla")
    kept = night_draft.load(shop.draft_path)
    assert kept.day == TODAY
    assert [(e.item_code, e.customer_name, e.item_type) for e in kept.entries] == [
        ("W-1", "ဒေါ်နီနီဝင်း", ItemType.NORMAL), ("W-2", "U Hla", ItemType.PACKAGE),
    ]
    night.remove(1)
    assert [e.item_code for e in night_draft.load(shop.draft_path).entries] == ["W-1"]
    night.save_button.click()
    assert not shop.draft_path.exists()


def test_the_file_is_kept_when_saving_fails(shop):
    night = open_night_entry(shop)
    type_loan(night)
    shop.add_loan(TODAY, 300_000, code="W-1", name="Someone else")
    night.save_button.click()
    assert night.list_error.isVisible()
    assert len(night_draft.load(shop.draft_path).entries) == 1


def test_an_unsaved_list_comes_back_when_the_app_opens_again(shop, tmp_path, qapp):
    night = open_night_entry(shop)
    for number in range(5):
        type_loan(night, name=f"Customer {number}")
    shop.window.tab_bar.setCurrentIndex(0)
    # The power goes off: the app never closes. Next time it opens with the same files.
    again = Shop(tmp_path, qapp)
    try:
        assert [e.item_code for e in again.night.entries] == ["W-1", "W-2", "W-3", "W-4", "W-5"]
        assert again.night.code_input.text() == "W-6"  # the numbers stay: they may be on the items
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


def test_a_list_from_before_this_version_keeps_its_codes(tmp_path, qapp):
    """Version 1 of the file: hand-typed codes, no item types. They may be on the boxes."""
    path = tmp_path / "pawnshop_night_draft.json"
    path.write_text(json.dumps({"version": 1, "day": TODAY.isoformat(), "entries": [{
        "pawn_date": TODAY.isoformat(), "item_code": "C-16", "customer_name": "Daw Su Su",
        "address": "89 Anawrahta Road", "original_amount": 500_000, "description": "Gold chain",
    }]}), encoding="utf-8")
    shop = Shop(tmp_path, qapp)
    try:
        assert [(e.item_code, e.item_type) for e in shop.night.entries] == [("C-16", ItemType.NORMAL)]
        shop.open_tab(1)
        assert shop.night.code_input.text() == "W-1"
        shop.night.save_button.click()
        assert shop.repo.loans_pawned_on(TODAY)[0].item_code == "C-16"
    finally:
        shop.close()


def test_a_list_from_last_night_says_so(tmp_path, qapp):
    """One entry is "it", not "them" (14 Nov 2026). The note above the lock is at least as wide
    as the card under it, as tall as its text, with its two lines one under the other."""
    entry = NewLoan(TODAY - timedelta(days=1), "B-16", "Daw Su Su", "89 Anawrahta Road", 500_000, "Gold chain")
    night_draft.save(tmp_path / "pawnshop_night_draft.json", [entry], TODAY - timedelta(days=1))
    shop = Shop(tmp_path, qapp)
    try:
        shop.settle()
        page = shop.window.night_gate.lock_page
        note = page.note
        assert note.text() == "Restored 1 unsaved entry from last night. Unlock Night entry to check it and save it."
        assert note.width() >= page.card.width()
        assert note.title.geometry().bottom() < note.body.geometry().top()
        assert note.height() >= note.heightForWidth(note.width())
        assert cut_off(shop.window) == []
        shop.open_tab(1)
        assert shop.night.notice.text() == (
            "Restored 1 unsaved entry from last night. It is not saved yet. Check it, then press Save."
        )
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
        NewLoan(date(2026, 10, 20), "B-17", "U Hla", "Lanmadaw", 2_400_000, "Bangle", ItemType.SMALL_BOX),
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


# ------------------------------------------------- a very large amount (spec 6.4)


def type_large(night, amount="109200000"):
    night.name_input.setText("U Kyaw Min")
    night.address_input.setText("12 Bogyoke Road")
    night.amount_input.setText("")
    QTest.keyClicks(night.amount_input, amount)
    night.description_input.setText("Gold chain 8 pè")


def test_a_very_large_amount_is_checked_before_the_line_is_added(shop):
    night = open_night_entry(shop)
    type_large(night)
    QTest.keyClick(night.description_input, Qt.Key.Key_Return)
    shop.settle()
    assert night.entries == []  # not yet
    assert night.large_check.isVisible()
    assert night.large_check.question.text() == "This amount is very large: 109,200,000 Ks. Is it right?"
    assert night.large_check.yes_button.text() == "Yes, add it" and night.large_check.no_button.text() == "No, change it"
    assert night.form_card.isAncestorOf(night.large_check)  # in the form, not a pop-up
    assert shop.window.focusWidget() is night.large_check.no_button  # Enter twice can't add it by mistake
    night.large_check.yes_button.click()
    shop.settle()
    assert [(e.item_code, e.original_amount) for e in night.entries] == [("W-1", 109_200_000)]
    assert not night.large_check.isVisible()
    assert shop.window.focusWidget() is night.name_input


def test_no_goes_back_to_the_amount_box(shop):
    night = open_night_entry(shop)
    type_large(night)
    night.add()
    shop.settle()
    QTest.keyClick(night.large_check.no_button, Qt.Key.Key_Return)  # Enter on the chosen button: No
    shop.settle()
    assert night.entries == []
    assert not night.large_check.isVisible()
    assert shop.window.focusWidget() is night.amount_input
    assert night.amount_input.selectedText() == "109,200,000"  # to type over
    QTest.keyClicks(night.amount_input, "10920000")
    night.add()
    shop.settle()
    assert [e.original_amount for e in night.entries] == [10_920_000]  # under the limit: no question


def test_the_limit_itself_and_below_are_not_asked(shop):
    night = open_night_entry(shop)
    type_large(night, "20000000")
    night.add()
    shop.settle()
    assert not night.large_check.isVisible() and len(night.entries) == 1


def test_changing_the_amount_closes_the_question(shop):
    night = open_night_entry(shop)
    type_large(night)
    night.add()
    QTest.keyClicks(night.amount_input, "5")
    shop.settle()
    assert not night.large_check.isVisible() and night.entries == []
    type_large(night)
    night.add()
    night.clear_button.click()
    shop.settle()
    assert not night.large_check.isVisible()


def test_editing_a_line_asks_only_when_its_amount_became_large(shop):
    night = open_night_entry(shop)
    type_large(night)
    night.add()
    night.large_check.yes_button.click()
    night.edit(0)
    night.name_input.setText("U Kyaw Min Oo")  # the amount was checked already
    night.add_button.click()
    shop.settle()
    assert not night.large_check.isVisible() and night.entries[0].customer_name == "U Kyaw Min Oo"

    type_loan(night, name="Daw Su Su")  # 500,000
    night.edit(1)
    night.amount_input.setText("")
    QTest.keyClicks(night.amount_input, "50000000")
    night.add_button.click()
    shop.settle()
    assert night.large_check.isVisible() and night.entries[1].original_amount == 500_000
    night.large_check.yes_button.click()
    assert night.entries[1].original_amount == 50_000_000


def test_the_limit_comes_from_admin(shop):
    shop.store.set_large_amount(5_000_000, "Lower for the test")
    night = open_night_entry(shop)
    type_large(night, "6000000")
    night.add()
    shop.settle()
    assert night.large_check.isVisible()
    assert "over 5,000,000 Ks" in night.large_check.detail.text()


def test_the_question_still_fits_at_1366x768(shop):
    shop.window.resize(1366, 690)
    night = open_night_entry(shop)
    type_large(night)
    night.add()
    shop.settle()
    for widget in (night.large_check.question, night.large_check.yes_button, night.large_check.no_button):
        assert fully_visible(shop.window, widget)
