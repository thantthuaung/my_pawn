# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""Keyboard-only use (spec phase 7): every job can be done without the mouse.

Only key presses here: typing, Tab, Shift+Tab, Enter, Space, the arrow keys and
the Ctrl+1–4 shortcuts. The keys go wherever the focus is, as on a real PC."""
from datetime import date

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QPushButton

from helpers import PASSWORD, TODAY
from pawnshop.repo import Status


def focus(shop):
    return shop.window.focusWidget()


def press(shop, key, modifiers=Qt.KeyboardModifier.NoModifier, times=1):
    for _ in range(times):
        QTest.keyClick(focus(shop) or shop.window, key, modifiers)
        shop.settle()


def type_text(shop, text):
    QTest.keyClicks(focus(shop), text)
    shop.settle()


def tab_to(shop, widget, limit=60):
    """Press Tab until `widget` has the focus (fails if it can't be reached)."""
    for _ in range(limit):
        if focus(shop) is widget:
            return
        press(shop, Qt.Key.Key_Tab)
    raise AssertionError(f"Tab never reached {widget}")


def unlock_with_keys(shop, shortcut):
    press(shop, shortcut, Qt.KeyboardModifier.ControlModifier)
    type_text(shop, PASSWORD)
    press(shop, Qt.Key.Key_Return)


def start(shop):
    shop.window.activateWindow()
    shop.settle()


def test_counter_redeem_with_the_keyboard_only(shop):
    loan = shop.add_loan(date(2026, 9, 10), 455_000, code="B-14", name="U Kyaw Min")
    start(shop)
    c = shop.counter
    assert focus(shop) is c.date_input.edit  # the cursor waits in the date box
    type_text(shop, "10 Sep 2026")
    press(shop, Qt.Key.Key_Tab)
    type_text(shop, "455000")
    press(shop, Qt.Key.Key_Return)  # search
    assert focus(shop) is c.result_cards[0]
    press(shop, Qt.Key.Key_Return)  # pick the customer
    assert c.loan.id == loan.id
    assert focus(shop) is c.main_button
    press(shop, Qt.Key.Key_Return)  # "Collect ... and release item"
    assert focus(shop) is c.confirm.yes_button
    press(shop, Qt.Key.Key_Return)  # "Yes, money collected"
    assert shop.repo.get_loan(loan.id).status is Status.DONE
    assert focus(shop) is c.next_button
    press(shop, Qt.Key.Key_Return)  # Next customer
    assert focus(shop) is c.date_input.edit


def test_counter_renew_choosing_months_with_the_arrow_keys(shop):
    loan = shop.add_loan(date(2026, 8, 10), 455_000, code="B-14", name="U Kyaw Min")  # 2 months 11 days
    start(shop)
    shop.find(loan)
    c = shop.counter
    c.mode_control.buttons["redeem"].setFocus()
    press(shop, Qt.Key.Key_Right)  # Redeem → Renew
    assert c.mode_control.current() == "renew"
    tab_to(shop, c.month_buttons.buttons[c.month_buttons.current()])
    press(shop, Qt.Key.Key_Left)  # one month fewer than "all"
    assert c.renew_months == 2
    tab_to(shop, c.main_button)
    press(shop, Qt.Key.Key_Return)
    press(shop, Qt.Key.Key_Return)
    assert shop.repo.get_loan(loan.id).current_start_date == date(2026, 10, 10)


def test_the_receipt_strip_with_the_keyboard_only(shop):
    loan = shop.add_loan(date(2026, 9, 10), 455_000, code="B-14", name="U Kyaw Min")
    shop.repo.renew(loan.id, today=TODAY, months_paid=1, expected_total=shop.repo.quote_renew(loan, TODAY, 1).total)
    shop.store.jobs_changed.emit()
    shop.window.resize(1366, 1000)  # tall enough for the full strip
    start(shop)
    strip = shop.counter.strip
    card = strip.cards[0]
    shop.window.tab_bar.setFocus()
    press(shop, Qt.Key.Key_Tab, times=5)  # Boss screen, Customer screen, About, Hide, Given back: the order on screen
    assert focus(shop) is card.given_back_button
    press(shop, Qt.Key.Key_Return)
    assert focus(shop) is card.confirm.yes_button
    press(shop, Qt.Key.Key_Return)  # "Yes, given back"
    assert shop.repo.open_write_jobs() == []


def test_the_tabs_open_with_ctrl_and_a_number_and_unlock_with_enter(shop):
    start(shop)
    press(shop, Qt.Key.Key_3, Qt.KeyboardModifier.ControlModifier)
    assert shop.window.tab_bar.currentIndex() == 2 and shop.window.reports.isVisible()  # open to all
    press(shop, Qt.Key.Key_4, Qt.KeyboardModifier.ControlModifier)
    assert shop.window.tab_bar.currentIndex() == 3
    gate = shop.window.admin_gate
    assert focus(shop) is gate.lock_page.password_input
    type_text(shop, "wrong")
    press(shop, Qt.Key.Key_Return)
    assert gate.lock_page.error.isVisible() and focus(shop) is gate.lock_page.password_input
    type_text(shop, PASSWORD)
    press(shop, Qt.Key.Key_Return)
    assert gate.is_unlocked()
    tab_to(shop, shop.window.lock_button)
    press(shop, Qt.Key.Key_Return)  # Lock
    assert not gate.is_unlocked()
    press(shop, Qt.Key.Key_1, Qt.KeyboardModifier.ControlModifier)
    assert shop.window.tab_bar.currentIndex() == 0
    assert focus(shop) is shop.counter.date_input.edit


def test_send_to_count_and_counted_with_the_keyboard_only(shop):
    loan = shop.add_loan(date(2026, 9, 10), 455_000, code="B-14", name="U Kyaw Min")
    start(shop)
    c = shop.counter
    type_text(shop, "10 Sep 2026")
    press(shop, Qt.Key.Key_Tab)
    type_text(shop, "455000")
    press(shop, Qt.Key.Key_Return)  # search
    press(shop, Qt.Key.Key_Return)  # pick the customer
    assert focus(shop) is c.main_button
    press(shop, Qt.Key.Key_Tab)
    assert focus(shop) is c.send_button
    press(shop, Qt.Key.Key_Return)  # Send to count: nothing saved, ready for the next customer
    assert focus(shop) is c.date_input.edit
    assert shop.repo.get_loan(loan.id).status is Status.ACTIVE
    [card] = c.count_strip.cards
    tab_to(shop, card.counted_button)
    press(shop, Qt.Key.Key_Tab)
    assert focus(shop) is card.cancel_button
    press(shop, Qt.Key.Key_Tab, Qt.KeyboardModifier.ShiftModifier)
    press(shop, Qt.Key.Key_Return)  # Counted ✓
    assert shop.repo.get_loan(loan.id).status is Status.DONE
    assert focus(shop) is c.date_input.edit  # back to work, not lost with the button


def test_the_special_rate_switch_with_the_keyboard_only(shop):
    loan = shop.add_loan(date(2026, 9, 10), 455_000)
    start(shop)
    c = shop.find(loan)
    tab_to(shop, c.special_switch)
    press(shop, Qt.Key.Key_Return)
    assert focus(shop) is c.special_password
    type_text(shop, PASSWORD)
    press(shop, Qt.Key.Key_Return)
    assert shop.repo.get_loan(loan.id).special_rate
    assert focus(shop) is c.special_switch


def test_night_entry_with_the_keyboard_only(shop):
    start(shop)
    unlock_with_keys(shop, Qt.Key.Key_2)
    night = shop.night
    assert focus(shop) is night.name_input
    for text in ("Daw Su Su", "89 Anawrahta Road", "500000"):
        type_text(shop, text)
        press(shop, Qt.Key.Key_Tab)
    type_text(shop, "Gold chain")
    press(shop, Qt.Key.Key_Return)  # adds the loan to tonight's list
    assert [entry.item_code for entry in night.entries] == ["W-1"]
    assert focus(shop) is night.name_input
    tab_to(shop, night.save_button)
    press(shop, Qt.Key.Key_Return)
    assert [loan.item_code for loan in shop.repo.loans_pawned_on(TODAY)] == ["W-1"]


def test_reports_with_the_keyboard_only(shop):
    loan = shop.add_loan(date(2026, 9, 21), 150_000, code="B-02", name="Ma Thida")
    shop.repo.redeem(loan.id, today=TODAY, expected_total=154_500)
    start(shop)
    press(shop, Qt.Key.Key_3, Qt.KeyboardModifier.ControlModifier)  # open to all
    reports = shop.window.reports
    tab_to(shop, reports.interest_tile.eye)  # an eye: the hidden figures
    press(shop, Qt.Key.Key_Return)
    assert focus(shop) is reports.ask_password_box
    type_text(shop, PASSWORD)
    press(shop, Qt.Key.Key_Return)
    assert reports.figures_shown
    tab_to(shop, reports.filters.buttons[None])
    press(shop, Qt.Key.Key_Right)  # All → Redeem
    assert reports.filter is not None
    tab_to(shop, reports.change_button)
    press(shop, Qt.Key.Key_Return)  # opens the calendar on today
    assert reports.calendar.isVisible()
    QTest.keyClick(reports.calendar, Qt.Key.Key_Left)  # the day before
    QTest.keyClick(reports.calendar, Qt.Key.Key_Return)
    shop.settle()
    assert reports.day == date(2026, 10, 20)


def test_admin_forfeit_with_the_keyboard_only(shop):
    old = shop.add_loan(date(2025, 10, 3), 120_000, code="K-07", name="Ko Min Thu")
    start(shop)
    unlock_with_keys(shop, Qt.Key.Key_4)
    admin = shop.window.admin
    tab_to(shop, admin.menu["edit"])  # the menu is one Tab stop: the chosen item
    press(shop, Qt.Key.Key_Down)  # Edit a loan → Forfeit items
    assert admin.forfeit.isVisible()
    press(shop, Qt.Key.Key_Tab)  # straight from the menu to the first item
    assert focus(shop) is admin.forfeit.rows[0]
    press(shop, Qt.Key.Key_Space)  # tick it
    press(shop, Qt.Key.Key_Tab)
    assert focus(shop) is admin.forfeit.forfeit_button
    press(shop, Qt.Key.Key_Return)
    assert focus(shop) is admin.forfeit.confirm.yes_button
    press(shop, Qt.Key.Key_Return)
    assert shop.repo.get_loan(old.id).status is Status.FORFEITED


def test_admin_edit_with_the_keyboard_only(shop):
    loan = shop.add_loan(date(2026, 9, 10), 455_000, code="C-07", name="Daw Hnin Wai")
    start(shop)
    unlock_with_keys(shop, Qt.Key.Key_4)
    edit = shop.window.admin.edit
    tab_to(shop, edit.search.input)
    type_text(shop, "C-07")  # one match: chosen straight away
    press(shop, Qt.Key.Key_Tab)
    assert focus(shop) is edit.search.cards[0]  # the card, then the form
    tab_to(shop, edit.address_input)
    edit.address_input.selectAll()
    type_text(shop, "56 Bogyoke Road, Pabedan")
    tab_to(shop, edit.reason_input)
    type_text(shop, "Typed short")
    press(shop, Qt.Key.Key_Tab)  # out of the reason box (Tab does not type a tab)
    assert focus(shop) is edit.save_button
    press(shop, Qt.Key.Key_Return)
    assert shop.repo.get_loan(loan.id).address == "56 Bogyoke Road, Pabedan"


def test_every_button_on_screen_can_be_reached_with_tab(shop):
    """No button is left out of the Tab order (on the Counter with a loan chosen)."""
    loan = shop.add_loan(date(2026, 9, 10), 455_000, code="B-14", name="U Kyaw Min")
    start(shop)
    shop.find(loan)
    reached = set()
    for _ in range(80):
        reached.add(focus(shop))
        press(shop, Qt.Key.Key_Tab)
    buttons = [b for b in shop.window.findChildren(QPushButton) if b.isVisible() and b.isEnabled()]
    # A group where one is chosen (Redeem | Renew | Partial) is one Tab stop; the arrow keys move inside it.
    missing = [
        b.text() or b.accessibleName() for b in buttons
        if b not in reached and not (b.group() and set(b.group().buttons()) & reached)
    ]
    assert missing == []
