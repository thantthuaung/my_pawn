# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""App size (spec 6.11): a screen with too little room draws the main window smaller, and
nothing on any tab is cut off at the sizes the shop's screens give."""
import json
import os
import subprocess
import sys
import textwrap
from datetime import date
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel
from PySide6.QtTest import QTest

from helpers import PASSWORD, TODAY, add_app, cut_off, fully_visible
from pawnshop import db, security
from pawnshop.repo import APP_SIZE, APP_SIZES, KEPT_ON_RESTORE, InvalidInput, Repo
from pawnshop.ui import app_size
from pawnshop.ui import strings as s
from pawnshop.ui.app_size import MIN_HEIGHT, MIN_WIDTH, fit_percent, percent_for, qt_environment, saved_choice
from test_lost_receipts import new_case, with_loan
from test_night_entry import type_large
from test_reports import mockup_day

# ------------------------------------------------------------ how large


def fits(width, height, percent):
    return width * 100 // percent >= MIN_WIDTH and height * 100 // percent >= MIN_HEIGHT


def test_the_shop_laptop_gets_93_percent():
    """1920 × 1080 at 150%: 1280 × 720 at 100%. Less Windows 11's taskbar (48) and a
    maximized title bar (23), or the whole screen as the tests' screens have no taskbar."""
    assert fit_percent(1280, 720 - 48 - 23) == 93
    assert fit_percent(1280, 720) == 93
    assert (1280 * 100 // 93, 649 * 100 // 93) == (1376, 697)  # what the window has inside: enough
    assert not fits(1280, 649, 94)  # 1361 wide: not enough


@pytest.mark.parametrize("room", [(1366, 690), (1366, 768 - 40 - 23), (1366, 768 - 48 - 23), (1920, 1040), (3840, 2100)])
def test_with_room_enough_it_stays_at_100_and_never_grows(room):
    assert fit_percent(*room) == 100


def test_one_pixel_short_is_99():
    assert fit_percent(1365, 690) == 99
    assert fit_percent(1366, 689) == 99


def test_it_is_always_the_largest_size_that_fits():
    for width in range(700, 1500, 13):
        for height in range(350, 800, 11):
            percent = fit_percent(width, height)
            assert percent <= 100
            if percent < 100:
                assert not fits(width, height, percent + 1)
            if percent > app_size.SMALLEST:
                assert fits(width, height, percent)


def test_100_90_80_75_and_67_are_what_they_say_whatever_the_room():
    for room in [(1280, 649), (1920, 1040)]:
        assert [percent_for(choice, room) for choice in ("100", "90", "80", "75", "67")] == [100, 90, 80, 75, 67]
    assert percent_for("fit", (1280, 649)) == 93
    assert percent_for("fit", (1536, 785)) == 100  # Windows at 125%: room enough, so Fit stays at 100%


# ------------------------------------------------------- what Qt is told


def test_at_150_percent_only_the_main_screens_factor_changes():
    screens = [("Laptop", 1.5), ("DELL P2419H", 1.0), ("HP 24", 1.25)]
    assert qt_environment(93, screens, 0) == {"QT_SCREEN_SCALE_FACTORS": "Laptop=1.395"}
    assert qt_environment(80, screens, 0) == {"QT_SCREEN_SCALE_FACTORS": "Laptop=1.2"}


def test_below_1_the_whole_app_is_scaled_and_the_other_screens_get_it_back():
    """Qt never takes a screen's own factor below 1: 80% at 100%, or the Mac (factor 1)."""
    screens = [("Main", 1.0), ("Boss", 1.25), ("Customer", 1.0)]
    assert qt_environment(80, screens, 0) == {
        "QT_SCALE_FACTOR": "0.8", "QT_SCREEN_SCALE_FACTORS": "Boss=1.5625;Customer=1.25",
    }
    assert qt_environment(90, [("Main", 1.0)], 0) == {"QT_SCALE_FACTOR": "0.9"}
    for index, (_, own) in enumerate(screens[1:], 1):  # each other screen ends where it was
        factor = float(qt_environment(80, screens, 0)["QT_SCREEN_SCALE_FACTORS"].split(";")[index - 1].split("=")[1])
        assert factor * 0.8 == pytest.approx(own)


def test_exactly_1_goes_the_whole_app_way_as_qt_ignores_a_screen_factor_of_1():
    """Windows at 125% and 80%: exactly 1. Told as the main screen's own factor, Qt left it at 1.25,
    so 80% changed nothing (found 11 Dec 2026)."""
    assert qt_environment(80, [("Laptop", 1.25)], 0) == {"QT_SCALE_FACTOR": "0.8"}
    assert qt_environment(80, [("Laptop", 1.25), ("Boss", 1.0)], 0) == {
        "QT_SCALE_FACTOR": "0.8", "QT_SCREEN_SCALE_FACTORS": "Boss=1.25",
    }
    assert qt_environment(90, [("Laptop", 1.25)], 0) == {"QT_SCREEN_SCALE_FACTORS": "Laptop=1.125"}
    assert qt_environment(67, [("Laptop", 1.5)], 0) == {"QT_SCREEN_SCALE_FACTORS": "Laptop=1.005"}


def test_screens_with_one_name_go_by_place_with_every_screen_listed():
    assert qt_environment(93, [("DELL", 1.5), ("DELL", 1.0)], 0) == {"QT_SCREEN_SCALE_FACTORS": "1.395;1"}
    assert qt_environment(80, [("DELL", 1.0), ("DELL", 1.0)], 1) == {
        "QT_SCALE_FACTOR": "0.8", "QT_SCREEN_SCALE_FACTORS": "1.25;1",
    }


# --------------------------------------------------- the choice in Admin


def test_the_choice_is_read_before_the_app_opens_the_database(tmp_path):
    missing = tmp_path / "pawnshop.db"
    assert saved_choice(missing) == "fit"
    assert not missing.exists()  # read-only: nothing is made
    conn = db.connect(missing)
    repo = Repo(conn)
    assert saved_choice(missing) == "fit"  # not set yet
    repo.remember(APP_SIZE, "90")
    assert saved_choice(missing) == "90"
    conn.execute("UPDATE settings SET value = 'huge' WHERE key = ?", (APP_SIZE,))
    assert saved_choice(missing) == "fit"
    assert repo.app_size() == "fit"
    conn.close()
    not_a_database = tmp_path / "notes.db"
    not_a_database.write_text("not a database", encoding="utf-8")
    assert saved_choice(not_a_database) == "fit"


def test_only_the_six_choices_are_kept(tmp_path):
    conn = db.connect(tmp_path / "pawnshop.db")
    repo = Repo(conn)
    with pytest.raises(InvalidInput):
        repo.remember(APP_SIZE, "50")
    for choice in ("fit", "100", "90", "80", "75", "67"):
        repo.remember(APP_SIZE, choice)
        assert repo.app_size() == choice
    conn.close()
    assert list(s.APP_SIZE_NAMES) == list(APP_SIZES)  # a name for each size, nothing more (Admin offers APP_SIZES)


def open_screens_section(shop):
    admin = shop.open_tab(3)
    admin.show_section("screens")
    shop.settle()
    return admin.screens


def yes_and_no_restart(monkeypatch, shop):
    """The app's question answered Yes, and its starting again kept to a note (tests/test_app_restart.py)."""
    from PySide6.QtWidgets import QMessageBox

    monkeypatch.setattr(QMessageBox, "question", lambda *args: QMessageBox.StandardButton.Yes)
    restarts = []
    monkeypatch.setattr(shop.window, "restart", restarts.append)
    return restarts


def test_admin_offers_six_sizes_and_says_what_each_looks_like_here(shop, monkeypatch):
    """Windows at 125% on the shop laptop's screen (1920 × 1080): room 1536 × 785, Fit gives 100%."""
    monkeypatch.setattr(app_size, "in_use", app_size.Size("fit", 100, (1536, 785), 125))
    restarts = yes_and_no_restart(monkeypatch, shop)
    section = open_screens_section(shop)
    assert [button.text() for button in section.size_row.buttons.values()] == [
        "Fit to screen", "100%", "90%", "80%", "75%", "67%"]
    assert section.size_row.buttons["fit"].isChecked()
    assert section.size_looks.text() == (
        "Windows is at 125% on this screen.\n"
        "Fit to screen (100% here): as big as Windows makes it (125%).\n"
        "100%: as big as Windows makes it (125%).\n"
        "90%: looks like 112%.\n"
        "80%: looks like 100%.\n"
        "75%: looks like 94%.\n"
        "67%: looks like 84%."
    )
    assert any("the app starts again by itself" in label.text() for label in section.findChildren(QLabel))
    section.size_row.buttons["80"].click()
    shop.settle()
    assert shop.repo.app_size() == "80" and restarts == ["Size changed to 80%"]


def test_at_150_percent_100_is_said_to_be_too_big_and_67_to_look_like_100(shop, monkeypatch):
    monkeypatch.setattr(app_size, "in_use", app_size.Size("fit", 93, (1280, 649), 150))
    section = open_screens_section(shop)
    lines = section.size_looks.text().split("\n")
    assert lines[0] == "Windows is at 150% on this screen."
    assert lines[1] == "Fit to screen (93% here): looks like 140%."
    assert lines[2] == "100%: too big for this screen: its right side and bottom are cut off."
    assert lines[-1] == "67%: looks like 100%."


def test_the_choice_is_about_this_computer_not_the_change_log_and_a_restore_keeps_it(shop, monkeypatch):
    yes_and_no_restart(monkeypatch, shop)
    section = open_screens_section(shop)
    section.size_row.buttons["80"].click()
    shop.settle()
    assert APP_SIZE in KEPT_ON_RESTORE
    assert APP_SIZE not in {entry.what for entry in shop.repo.audit_entries()}


# ----------------------------------------------- nothing cut off, every tab


def add_receipts(shop):
    for n, name in enumerate(["U Kyaw Min", "Daw Hnin Wai", "Ko Zaw Lin"]):
        loan = shop.add_loan(date(2026, 9, 10), 455_000, code=f"C-{n}", name=name)
        shop.repo.renew(loan.id, today=TODAY, months_paid=2, expected_total=27_500)
    shop.store.jobs_changed.emit()
    shop.settle()


def every_tab(shop):
    """Each tab and its main states, with what is cut off in each (empty lists when all is well)."""
    found = {}

    def check(state):
        shop.settle()
        shop.settle()
        found[state] = cut_off(shop.window)

    mockup_day(shop)
    add_receipts(shop)
    loans = [shop.add_loan(date(2026, 9, 12), 1_234_567, code=f"D-{n}", name=f"Daw Customer {n}") for n in range(3)]
    shop.store.loans_changed.emit()
    c = shop.counter
    check("Counter")
    c.date_input.set_value(loans[0].pawn_date)
    c.amount_input.set_value(loans[0].original_amount)
    c.search_button.click()
    check("Counter, three customer cards")
    QTest.mouseClick(c.result_cards[0], Qt.MouseButton.LeftButton)
    for mode in ("redeem", "renew", "partial"):
        c.mode_control.buttons[mode].click()
        check(f"Counter, {mode}")
    c.mode_control.buttons["redeem"].click()
    c.main_button.click()
    check("Counter, Collect asks")
    c.confirm.no_button.click()
    QTest.mouseClick(c.strip.bar, Qt.MouseButton.LeftButton)
    check("Counter, receipts for the boss")
    c.strip.cards[0].given_back_button.click()
    check("Counter, Given back asks")
    c.strip.cards[0].confirm.no_button.click()
    c.strip.collapse()
    shop.find(shop.add_loan(date(2025, 9, 10), 455_000, code="K-99", name="ဒေါ်နီနီဝင်း"))
    c.past_year.allow_button.click()
    check("Counter, past its 1-year date: the boss's password")
    c.next_customer()
    adding = shop.add_loan(date(2026, 10, 1), 1_234_567, code="E-1", name="ဒေါ်နီနီဝင်း")
    shop.find(adding)
    c.mode_control.buttons["add_money"].click()
    c.added_input.set_value(18_765_433)
    c.pay_when.buttons["now"].click()
    check("Counter, add money")
    c.main_button.click()
    c.confirm.yes_button.click()
    c.next_customer()
    QTest.mouseClick(c.strip.bar, Qt.MouseButton.LeftButton)
    card = next(card for card in c.strip.cards if card.adds_money)
    card.cancel_button.click()
    card.cancel_yes.click()  # no password: the red line too
    check("Counter, the boss cancels an Add money")
    card.cancel_password.setText(PASSWORD)
    card.cancel_yes.click()
    check("Counter, an Add money cancelled")
    c.strip.cards[0].ok_button.click()
    c.strip.collapse()
    night = shop.open_tab(1)
    check("Night entry")
    type_large(night)
    night.add()
    check("Night entry, large amount asks")
    night.large_check.no_button.click()
    reports = shop.open_tab(2)
    check("Reports, some figures hidden")
    reports.interest_tile.eye.click()
    check("Reports, the password asked")
    reports.ask_password_box.setText(PASSWORD)
    reports.ask_yes_button.click()
    check("Reports, every figure showing")
    admin = shop.open_tab(3)
    for key in admin.sections:
        admin.show_section(key)
        check(f"Admin, {key}")
    admin.show_section("phones")  # Boss's phones, busy (spec 6.12)
    phones = admin.phones
    phones.port_input.setText("80")
    phones.save_button.click()
    check("Admin, phones, a port that is not one")
    phones.refresh()
    phones.add_button.click()
    phones.first_password.setText("wrong")
    phones.first_button.click()
    check("Admin, phones, a wrong first password")
    phones.first_password.setText(PASSWORD)
    phones.first_button.click()
    check("Admin, phones, a new phone's QR")
    phones.stop_adding()
    add_app(shop, "Samsung Galaxy A54 5G")
    phones.refresh()
    phones.port_input.setText("8444")
    phones.save_button.click()
    check("Admin, phones, a new port asked")
    phones.port_confirm.no_button.click()
    phones.phone_rows[0].remove_button.click()
    check("Admin, phones, use your phone")
    phones.boss_check.instead_button.click()
    phones.boss_check.password_input.setText("wrong")
    phones.boss_check.ok_button.click()
    check("Admin, phones, the password here instead")
    phones.boss_check.cancel()
    add_app(shop, "Boss's Galaxy S22 Ultra")
    phones.refresh()
    check("Admin, phones, two phones")
    admin.show_section("log")
    admin.change_log.oks_switch.click()
    check("Admin, change log, the boss's OKs only")
    admin.change_log.oks_switch.click()
    for phone in list(shop.phones.signin.phones):  # the other tabs as before
        shop.phones.signin.remove_phone(phone.id)
    history = shop.open_tab(4)
    check("History, diary")
    history.show_table(True)
    check("History, table")
    lost = shop.open_tab(5)
    check("Lost receipts, find a loan")
    lost.find_form.name_input.setText("Daw Customer")
    lost.find_form.address_input.setText("Bogyoke Road")
    lost.find_form.item_input.setText("gold necklace")
    lost.search_timer.timeout.emit()
    check("Lost receipts, the matches")
    lost.find_matches.cards[0].button.click()
    check("Lost receipts, start a case")
    lost.save_case_button.click()
    check("Lost receipts, a case")
    lost.edit_button.click()
    check("Lost receipts, editing the case")
    lost.edit_no.click()
    lost.redeem_button.click()
    lost.redeem_yes.click()
    check("Lost receipts, redeem without the receipt")
    lost.show_list()
    check("Lost receipts, the cases")
    return found


def every_phone_place(shop):
    """Once the boss has a phone (spec 6.12): "Use your phone" in every place, with what is cut off."""
    found = {}

    def check(state):
        shop.settle()
        shop.settle()
        found[state] = cut_off(shop.window)

    mockup_day(shop)
    add_receipts(shop)
    phone = add_app(shop, "Samsung Galaxy A54 5G")
    window = shop.window
    for index, name in ((1, "Night entry"), (3, "Admin"), (4, "History")):
        window.tab_bar.setCurrentIndex(index)
        check(f"{name}'s lock page")
    panel = window.history_gate.lock_page.boss_ok.panel
    panel.instead_button.click()
    panel.password_input.setText("wrong")
    panel.ok_button.click()
    check("History's lock page, a wrong password typed instead")
    night = shop.open_tab(1)
    night.change_date_button.click()
    check("Night entry, Change date")
    night.date_ok.panel.stop_button.click()
    reports = shop.open_tab(2)
    reports.interest_tile.eye.click()
    check("Reports, an eye")
    reports.boss_ok.panel.stop_button.click()
    window.tab_bar.setCurrentIndex(0)
    c = shop.find(shop.add_loan(date(2026, 9, 12), 1_234_567, code="D-1", name="ဒေါ်နီနီဝင်း"))
    c.special_switch.click()
    check("Counter, the special rate")
    c.special_ok.panel.stop_button.click()
    shop.find(shop.add_loan(date(2025, 9, 10), 455_000, code="K-99", name="ဒေါ်နီနီဝင်း"))
    c.past_year.allow_button.click()
    check("Counter, past its 1-year date")
    c.past_year.boss_ok.panel.stop_button.click()
    c.next_customer()
    shop.find(shop.add_loan(date(2026, 10, 1), 1_234_567, code="E-1", name="ဒေါ်နီနီဝင်း"))
    c.mode_control.buttons["add_money"].click()
    c.added_input.set_value(18_765_433)
    c.pay_when.buttons["later"].click()
    c.main_button.click()
    c.confirm.yes_button.click()
    c.next_customer()
    QTest.mouseClick(c.strip.bar, Qt.MouseButton.LeftButton)
    card = next(card for card in c.strip.cards if card.adds_money)
    card.cancel_button.click()
    check("Counter, the boss cancels an Add money")
    shop.phones.signin.refuse(phone.token, card.cancel_ok.panel.request.id)
    card.cancel_ok.panel.poll()
    check("Counter, an Add money's cancel refused on the phone")
    panel = card.cancel_ok.panel
    panel.again_button.click()
    shop.phone_clock.t += 60
    panel.poll()
    check("Counter, an Add money's cancel: no answer in 60 seconds")
    panel.again_button.click()
    other = shop.phones.signin.ask("Open History")  # asked somewhere else: this one is cancelled
    panel.poll()
    check("Counter, an Add money's cancel: asked somewhere else")
    shop.phones.signin.cancel(other.id)
    shop.phones.error = "Address already in use"  # as if the phone link could not start
    panel.again_button.click()
    assert panel.title.text() == "Phone link not running."  # what is looked at (it was wiped once)
    check("Counter, an Add money's cancel: the phone link not running")
    shop.phones.error = ""
    card.cancel_ok.panel.instead_button.click()
    card.cancel_ok.panel.password_input.setText("wrong")
    card.cancel_ok.panel.ok_button.click()
    check("Counter, an Add money's password typed instead")
    for _ in range(4):
        card.cancel_ok.panel.password_input.setText("wrong")
        card.cancel_ok.panel.ok_button.click()
    check("Counter, an Add money's password: a minute's wait")
    card.cancel_ok.panel.stop_button.click()
    c.strip.collapse()
    lost = shop.open_tab(5)
    lost.open_case(shop.repo.open_lost_case(new_case(), today=TODAY).id)
    lost.not_found_button.click()
    lost.not_found_yes.click()
    check("Lost receipts, not found")
    loan = shop.add_loan(date(2026, 9, 10), 455_000, code="B-19", name="ဒေါ်နီနီဝင်း")
    lost.open_case(with_loan(shop.repo, loan).id)
    lost.redeem_button.click()
    lost.proof_checked_box.setChecked(True)
    lost.redeem_yes.click()
    check("Lost receipts, redeem without the receipt")
    admin = shop.open_tab(3)
    admin.show_section("password")
    check("Admin, password, on the phone")
    admin.password.instead_button.click()
    check("Admin, password, typed here instead")
    return found


@pytest.mark.parametrize("size", [
    (MIN_WIDTH, MIN_HEIGHT),  # the least the window has: 1366 × 768 less Windows 11's taskbar and title bar
    (1366, 728),  # 1366 × 768 less Windows 10's taskbar
    (1376, 697),  # the shop laptop, 1920 × 1080 at 150%, drawn at 93%
    (1518, 853),  # 1366 × 768 at 100%, drawn at 90% (Admin)
    (1708, 960),  # ... and at 80%
], ids=lambda size: f"{size[0]}x{size[1]}")
def test_use_your_phone_fits_in_every_place(shop, size):
    shop.window.resize(*size)
    shop.settle()
    found = every_phone_place(shop)
    assert len(found) == 19  # every place was looked at
    assert {state: problems for state, problems in found.items() if problems} == {}


@pytest.mark.parametrize("size", [
    (MIN_WIDTH, MIN_HEIGHT),  # the least the window has: 1366 × 768 less Windows 11's taskbar and title bar
    (1366, 728),  # 1366 × 768 less Windows 10's taskbar
    (1376, 697),  # the shop laptop, 1920 × 1080 at 150%, drawn at 93%
    (1518, 853),  # 1366 × 768 at 100%, drawn at 90% (Admin)
    (1708, 960),  # ... and at 80%
], ids=lambda size: f"{size[0]}x{size[1]}")
def test_nothing_is_cut_off_on_any_tab(shop, size):
    shop.window.resize(*size)
    shop.settle()
    found = every_tab(shop)
    assert len(found) == 46  # every state was looked at
    assert {state: problems for state, problems in found.items() if problems} == {}


def test_in_a_short_window_the_question_takes_the_place_of_the_line_it_shows(shop):
    add_receipts(shop)
    strip = shop.counter.strip
    QTest.mouseClick(strip.bar, Qt.MouseButton.LeftButton)
    shop.settle()
    card = strip.cards[0]
    card.given_back_button.click()
    shop.settle()
    assert card.confirm.question.text() == "Does the paper now end with 10 Nov 2026 · 455,000?"
    assert not card.write_box.isVisible() and not card.first_line.isVisible()
    assert all(fully_visible(shop.window, button) for button in (card.confirm.no_button, card.confirm.yes_button))
    card.confirm.no_button.click()
    shop.settle()
    assert card.write_box.isVisible() and card.first_line.isVisible()


def test_a_tall_window_keeps_the_whole_card_while_it_asks(shop):
    add_receipts(shop)
    shop.window.resize(1366, 1100)
    shop.settle()
    card = shop.counter.strip.cards[0]
    card.given_back_button.click()
    shop.settle()
    shop.settle()  # the strip grows, then the page under it moves down
    assert card.write_box.isVisible() and card.first_line.isVisible()
    assert all(fully_visible(shop.window, button) for button in (card.confirm.no_button, card.confirm.yes_button))


# ------------------------------------------- the real start, on real screens

START = textwrap.dedent(
    """
    import json, os, sys, time
    from datetime import date
    from pathlib import Path
    import guard
    from pawnshop import paths
    guard.install(paths.real_data_folder())  # as in the tests themselves
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtTest import QTest
    from pawnshop import app as app_module
    from pawnshop.ui import app_size
    from helpers import cut_off, fully_visible

    db_path = Path(sys.argv[1])
    first = app_module.new_app()
    app = app_size.start(first, db_path, app_module.new_app)
    app_module.apply_style(app)
    app_module.setup_keyboard(app)
    startup = app_module.Startup(db_path, sample=False)
    end = time.monotonic() + 30
    while startup.window is None and not startup.failed:
        assert time.monotonic() < end, "timed out"
        app.processEvents()
        time.sleep(.005)
    startup.intro.finish()

    def settle():
        for _ in range(6):
            app.processEvents()

    settle()
    window = startup.window

    def where(widget):
        screen = widget.screen()
        return {
            "screen": screen.name(), "ratio": round(widget.devicePixelRatioF(), 4),
            "size": [widget.width(), widget.height()],
            "screen_size": [screen.geometry().width(), screen.geometry().height()],
            "on_it": screen.geometry().contains(widget.frameGeometry()),
        }

    results = {
        "made_again": app is not first, "percent": app_size.in_use.percent,
        "left_in_environment": [name for name in ("QT_SCALE_FACTOR", "QT_SCREEN_SCALE_FACTORS") if name in os.environ],
        "main": where(window), "maximized": window.isMaximized(),
        "boss": where(startup.boss) if startup.boss.isVisible() else None,
        "customer": where(window.customer_screen) if window.customer_screen.isVisible() else None,
    }
    c = window.counter
    c.date_input.set_value(date(2026, 9, 12))
    c.amount_input.set_value(1_234_567)
    c.search_button.click()
    settle()
    QTest.mouseClick(c.result_cards[0], Qt.MouseButton.LeftButton)
    settle()
    on_screen = [c.date_input, c.amount_input, c.search_button, *c.result_cards, c.total_value, c.main_button]
    results["counter_fits"] = len(c.result_cards) == 3 and all(fully_visible(window, w) for w in on_screen)
    results["collect_text"] = c.main_button.text()
    results["counter_cut_off"] = cut_off(window)
    QTest.mouseClick(c.strip.bar, Qt.MouseButton.LeftButton)
    settle()
    card = c.strip.cards[0]
    card.given_back_button.click()
    settle()
    results["given_back_fits"] = all(fully_visible(window, w) for w in (card.confirm.no_button, card.confirm.yes_button))
    results["given_back_cut_off"] = cut_off(window)
    card.confirm.no_button.click()
    window.counter.strip.collapse()
    settle()
    startup.boss.close()
    window.customer_screen.close()
    window.close()
    startup.conn.close()
    print(json.dumps(results))
    """
)


def start_on(tmp_path, screens, choice=None, environment=None):
    """Start the app as main() does, with these monitors (name, width, height, scale %, the
    first is the main one), and say where each window is and how large.

    Each screen's scale is Qt's own factor, as on Windows (logicalDpi). The tests' screens have
    no taskbar, and their windows no frame (a maximized window's sides are off the screen on
    Windows too), so a screen of the room a real one leaves stands for both. Qt reads
    "offscreen:configfile=<file>" up to the next colon, so the file is named without its folder."""
    (tmp_path / "screens.json").write_text(json.dumps({"windowFrameMargins": False, "screens": [
        {"name": name, "x": 4000 * index, "y": 0, "width": width, "height": height,
         "logicalDpi": 96 * scale / 100, "logicalBaseDpi": 96}
        for index, (name, width, height, scale) in enumerate(screens)
    ]}), encoding="utf-8")
    db_path = tmp_path / "pawnshop.db"
    conn = db.connect(db_path)
    repo = Repo(conn)
    repo.set_password(*security.hash_password("1234"), "Set for the test")  # or it opens on Admin to set one
    repo.add_loans([db_loan(f"D-{n}", f"Daw Customer {n}") for n in range(3)])
    for n in range(3):
        [loan] = repo.add_loans([db_loan(f"C-{n}", f"U Receipt {n}", date(2026, 9, 10), 455_000)])
        repo.renew(loan.id, today=TODAY, months_paid=2, expected_total=27_500)
    repo.remember("customer_screen_open", "1")
    if choice:
        repo.remember(APP_SIZE, choice)
    conn.close()
    tests = Path(__file__).resolve().parent
    found = [str(tests.parent), str(tests), *filter(None, [os.environ.get("PYTHONPATH")])]
    env = dict(
        os.environ, QT_QPA_PLATFORM="offscreen:configfile=screens.json", PYTHONDONTWRITEBYTECODE="1",
        PYTHONPATH=os.pathsep.join(found), **(environment or {}),
    )
    for name in ("QT_SCALE_FACTOR", "QT_SCREEN_SCALE_FACTORS"):
        if name not in (environment or {}):
            env.pop(name, None)
    done = subprocess.run(
        [sys.executable, "-c", START, str(db_path)], capture_output=True, text=True, env=env, timeout=120, cwd=tmp_path,
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout.splitlines()[-1])


def db_loan(code, name, pawn_date=date(2026, 9, 12), amount=1_234_567):
    from pawnshop.repo import NewLoan
    return NewLoan(pawn_date, code, name, "No. 12, Bogyoke Road", amount, "Gold necklace, 1 kyattha")


def counter_fits(result):
    assert result["counter_fits"]  # search, the three cards, Total to collect and Collect, without scrolling
    assert result["collect_text"].startswith("Collect")
    assert result["counter_cut_off"] == []
    assert result["given_back_fits"]  # the Yes/No under "Does the paper now end with…"
    assert result["given_back_cut_off"] == []


@pytest.mark.parametrize("height", [1080, 1080 - 72 - 35])  # the whole screen; less the taskbar and title bar
def test_on_the_shop_laptop_the_main_window_fits_and_the_other_screens_keep_their_size(tmp_path, height):
    """1920 × 1080 at 150%, with the Boss screen at 100% and the Customer screen at 125%."""
    result = start_on(tmp_path, [("A laptop", 1920, height, 150), ("B boss", 1920, 1080, 100), ("C customer", 1920, 1080, 125)])
    assert result["made_again"] and result["percent"] == 93
    assert result["left_in_environment"] == []  # nothing the app starts later inherits it
    main = result["main"]
    assert main["screen"] == "A laptop" and main["ratio"] == 1.395  # 150% × 93%: drawn sharp, not stretched
    assert main["size"][0] >= MIN_WIDTH and main["size"][1] >= MIN_HEIGHT
    assert main["on_it"] and result["maximized"]  # not wider or taller than the screen
    assert result["boss"] == {
        "screen": "B boss", "ratio": 1.0, "size": [1920, 1080], "screen_size": [1920, 1080], "on_it": True,
    }
    assert result["customer"] == {
        "screen": "C customer", "ratio": 1.25, "size": [1536, 864], "screen_size": [1536, 864], "on_it": True,
    }
    counter_fits(result)


@pytest.mark.parametrize("height", [768, 768 - 48 - 23])
def test_on_a_1366x768_screen_at_100_nothing_changes(tmp_path, height):
    result = start_on(tmp_path, [("A main", 1366, height, 100), ("B boss", 1920, 1080, 100)])
    assert not result["made_again"] and result["percent"] == 100
    assert result["main"] == {
        "screen": "A main", "ratio": 1.0, "size": [1366, height], "screen_size": [1366, height], "on_it": True,
    }
    assert result["boss"]["ratio"] == 1.0
    counter_fits(result)


def test_80_percent_on_a_screen_at_100_and_the_other_screens_keep_their_size(tmp_path):
    result = start_on(tmp_path, [("A main", 1366, 768, 100), ("B boss", 1920, 1080, 125)], choice="80")
    assert result["made_again"] and result["percent"] == 80
    assert result["main"]["ratio"] == 0.8 and result["main"]["size"] == [1708, 960]  # 1366 / 0.8, rounded
    assert result["boss"] == {
        "screen": "B boss", "ratio": 1.25, "size": [1536, 864], "screen_size": [1536, 864], "on_it": True,
    }
    counter_fits(result)


def test_100_percent_leaves_the_laptop_as_it_was(tmp_path):
    result = start_on(tmp_path, [("A laptop", 1920, 1080, 150)], choice="100")
    assert not result["made_again"] and result["percent"] == 100
    assert result["main"]["ratio"] == 1.5 and result["main"]["screen_size"] == [1280, 720]


@pytest.mark.parametrize("scale, height, choice, ratio", [
    (125, 1080 - 60 - 39, "fit", 1.25),  # 1920 × 1080 at 125%, less the taskbar and title bar: room enough
    (125, 1080 - 60 - 39, "90", 1.125),
    (125, 1080 - 60 - 39, "80", 1.0),  # as at 100%: this changed nothing until 11 Dec 2026
    (125, 1080 - 60 - 39, "75", 0.9375),
    (125, 1080 - 60 - 39, "67", 0.8375),
    (150, 1080 - 72 - 35, "80", 1.2),
    (150, 1080 - 72 - 35, "75", 1.125),
    (150, 1080 - 72 - 35, "67", 1.005),  # about as at 100%
], ids=lambda value: str(value))
def test_every_size_at_125_and_150_percent_is_drawn_at_its_own_scale(tmp_path, scale, height, choice, ratio):
    result = start_on(tmp_path, [("A laptop", 1920, height, scale), ("B boss", 1920, 1080, 100)], choice=choice)
    main = result["main"]
    assert main["ratio"] == ratio and result["boss"]["ratio"] == 1.0  # the Boss screen keeps its size
    assert main["size"] == [round(1920 / ratio), round(height / ratio)] and main["on_it"]
    assert result["left_in_environment"] == []
    # Nothing cut off. (A window this tall keeps the receipts strip open, so the customers' list may
    # scroll, as at Windows 100%: counter_fits is for the small screens, where it folds away.)
    assert result["counter_cut_off"] == [] and result["given_back_cut_off"] == []


def test_a_scale_set_on_the_computer_is_left_to_it(tmp_path):
    result = start_on(tmp_path, [("A laptop", 1920, 1080, 150)], environment={"QT_SCALE_FACTOR": "1"})
    assert not result["made_again"] and result["percent"] is None
    assert result["main"]["ratio"] == 1.5


def test_every_time_fits_its_column(qapp):
    """The change log's and History's times are drawn on one line in a column of their own
    width: the widest one (a two-digit hour, May) must fit, or its end is cut off (it was:
    "18 Nov 2026 · 12:26 PⅯ", 18 Nov 2026). The tables' digits are all the same width."""
    from datetime import datetime

    from PySide6.QtGui import QFontMetrics

    from pawnshop.ui import admin, history
    from pawnshop.ui import strings as s
    from pawnshop.ui.fast_table import FastTable

    metrics = QFontMetrics(FastTable([("When", 100, 0)]).font_for("cellSoft", True))
    moments = [datetime(2026, month, day, hour, minute)
               for month in range(1, 13) for day in (10, 28) for hour in range(24) for minute in (0, 58)]
    widest = max(metrics.horizontalAdvance(s.moment_text(moment)) for moment in moments)
    assert widest <= admin.LOG_COLUMNS[0][0] and widest <= history.LOAN_WIDTHS[0][0]
    assert max(metrics.horizontalAdvance(s.clock_time(moment)) for moment in moments) <= history.DAY_WIDTHS[0][0]
