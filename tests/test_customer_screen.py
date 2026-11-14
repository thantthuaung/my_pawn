# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""The Customer screen (spec 6.10): names and amounts for customers, and nothing else."""
import ast
import dataclasses
import json
import os
import subprocess
import sys
import textwrap
import time
from datetime import date
from pathlib import Path

import pytest
from PySide6.QtCore import QRect, QSize, Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QAbstractButton, QLabel, QLineEdit, QWidget

from helpers import TODAY, fully_visible
from pawnshop import app as app_module
from pawnshop import db, security
from pawnshop.repo import (
    BOSS_SCREEN_ON,
    CUSTOMER_SCREEN_ON,
    CUSTOMER_SCREEN_OPEN,
    KEPT_ON_RESTORE,
    CaseStatus,
    ItemType,
    NewLoan,
    NewLostCase,
    Proof,
    Repo,
    Told,
    TxType,
    WaitingLine,
)
from pawnshop.ui import customer_screen as customer_module
from pawnshop.ui import screens
from pawnshop.ui import strings as s
from pawnshop.ui.main_window import MainWindow

START = date(2026, 9, 10)  # 2 months owed on TODAY, 21 Oct 2026: 455,000 redeems for 482,500
SECOND = 1.0


def add(shop, name="U Kyaw Min", amount=455_000, code=None, item_type=ItemType.NORMAL):
    code = code or f"B-{len(shop.repo.all_loans()) + 1}"
    [loan] = shop.repo.add_loans([NewLoan(START, code, name, "12 Bogyoke Road", amount, "Gold necklace", item_type)])
    return loan


def send(shop, loan):
    return shop.store.send_to_count(loan.id, TxType.REDEEM, expected_total=shop.repo.quote_redeem(loan, TODAY).total)


def open_screen(shop):
    shop.window.customer_button.click()
    shop.settle()
    return shop.window.customer_screen


def shown(screen):
    """Everything a customer can read on the window now."""
    return sorted(label.text() for label in screen.findChildren(QLabel) if label.isVisible() and label.text())


def lines(screen):
    return [(card.name.text(), card.amount.text()) for card in screen.cards]


def every_text(screen):
    """All the text the window holds, shown or not, tooltips and names for screen readers too."""
    texts = [screen.windowTitle()]
    for widget in [screen, *screen.findChildren(QWidget)]:
        texts += [widget.toolTip(), widget.accessibleName(), widget.accessibleDescription(), widget.statusTip()]
        if isinstance(widget, QLabel):
            texts.append(widget.text())
    return [text for text in texts if text]


# ===================================================== nothing else, ever


def test_it_shows_the_name_and_the_amount_and_nothing_else_ever(shop):
    """Each loan has everything a customer must not see: its code, type, address and
    description, how it is being paid, its count number; and an ID number, phone and
    village from a lost-receipt case that was closed when the receipt was found."""
    repo, store = shop.repo, shop.store
    first = add(shop, "U Kyaw Min", code="W-1", item_type=ItemType.SMALL_BOX)
    second = add(shop, "Daw Hnin Wai", code="W-2", item_type=ItemType.PACKAGE)
    third = add(shop, "Ko Zaw Lin", code="W-3")
    case = repo.open_lost_case(NewLostCase("U Kyaw Min", "12 Bogyoke Road", "09123456789", Told(), TODAY, first.id), today=TODAY)
    proof = Proof("U Kyaw Min", "12/KaMaYa(N)123456", "U Hla", "Pabedan", TODAY, True)
    repo.record_lost_proof(case.id, proof, today=TODAY)
    repo.close_lost_case(case.id, CaseStatus.RECEIPT_FOUND)
    send(shop, first)
    store.send_to_count(second.id, TxType.RENEW, months_paid=1, expected_total=13_500)
    store.send_to_count(third.id, TxType.PARTIAL, principal_paid=55_000, expected_total=82_500)
    screen = open_screen(shop)

    assert lines(screen) == [("U Kyaw Min", "482,500 Ks"), ("Daw Hnin Wai", "13,500 Ks"), ("Ko Zaw Lin", "82,500 Ks")]
    # Exactly this and no more.
    assert shown(screen) == sorted([
        "Please wait while we count your money",
        "U Kyaw Min", "482,500 Ks", "Daw Hnin Wai", "13,500 Ks", "Ko Zaw Lin", "82,500 Ks",
    ])
    private = [
        "W-1", "W-2", "W-3", "Small box", "Package", "Normal", "Bogyoke", "Gold necklace", "Redeem", "Renew",
        "Partial", "Count 1", "Count 2", "Count 3", "12/KaMaYa(N)123456", "123456", "09123456789", "Pabedan", "U Hla",
    ]
    for text in every_text(screen):
        for word in private:
            assert word not in text, f"{word!r} is in {text!r}"


def test_the_window_is_only_ever_given_names_and_amounts(shop):
    """It can't show what it never has: the repository gives it only those two."""
    assert [field.name for field in dataclasses.fields(WaitingLine)] == ["customer_name", "total"]
    send(shop, add(shop))
    assert shop.repo.waiting_lines() == [WaitingLine("U Kyaw Min", 482_500)]
    tree = ast.parse(Path(customer_module.__file__).read_text(encoding="utf-8"))
    read = {
        node.attr for node in ast.walk(tree)
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Attribute) and node.value.attr == "repo"
    }
    assert read == {"waiting_lines", "shop_name"}


def test_it_is_read_only(shop):
    send(shop, add(shop))
    screen = open_screen(shop)
    assert screen.findChildren(QAbstractButton) == [] and screen.findChildren(QLineEdit) == []


def test_all_its_text_comes_from_strings_so_it_can_change_to_burmese(shop, monkeypatch):
    tree = ast.parse(Path(customer_module.__file__).read_text(encoding="utf-8"))
    docstrings = {
        node.body[0].value.value for node in ast.walk(tree)
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef))
        and node.body and isinstance(node.body[0], ast.Expr) and isinstance(node.body[0].value, ast.Constant)
    }
    written_here = {
        node.value for node in ast.walk(tree)
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and node.value not in docstrings
    }
    # Only names for theme.qss, never anything to read.
    assert written_here == {
        "", "customerLine", "customerName", "customerAmount", "customerScreen", "customerTitle", "customerMore",
        "customerShop",
    }

    monkeypatch.setattr(s, "CUSTOMER_TITLE", "ငွေရေတွက်နေပါသည်")
    monkeypatch.setattr(s, "CUSTOMER_AMOUNT", "{amount} ကျပ်")
    monkeypatch.setattr(s, "CUSTOMER_MORE", "နောက်ထပ် {n}")
    for number in range(15):
        send(shop, add(shop, f"Customer {number}"))
    screen = open_screen(shop)
    assert screen.title.text() == "ငွေရေတွက်နေပါသည်"
    assert lines(screen)[0] == ("Customer 0", "482,500 ကျပ်")
    assert screen.more.text() == f"နောက်ထပ် {15 - len(screen.cards)}"
    assert screen.windowTitle() == s.CUSTOMER_WINDOW_TITLE


def test_the_words_as_asked_for():
    assert s.CUSTOMER_TITLE == "Please wait while we count your money"
    assert s.CUSTOMER_MORE.format(n=3) == "+ 3 more"
    assert s.CUSTOMER_AMOUNT.format(amount="482,500") == "482,500 Ks"


# ================================================================ the list


def test_oldest_first_whatever_the_day(shop):
    yesterday = date(2026, 10, 20)
    first, second, third = add(shop, "First"), add(shop, "Second"), add(shop, "Third")
    send(shop, second)  # today, Count 1
    shop.repo.send_to_count(first.id, TxType.REDEEM, today=yesterday, expected_total=475_500)  # yesterday, Count 1
    send(shop, third)  # today, Count 2
    screen = open_screen(shop)
    assert [name for name, _ in lines(screen)] == ["First", "Second", "Third"]


def test_the_text_is_big_enough_to_read_from_a_few_metres(shop):
    for number in range(15):
        send(shop, add(shop, f"Customer {number}"))
    screen = open_screen(shop)
    card = screen.cards[0]
    assert card.name.font().pixelSize() >= 48 and card.amount.font().pixelSize() >= 48
    assert screen.title.font().pixelSize() >= 40 and screen.more.font().pixelSize() >= 40
    assert screen.shop_name.font().pixelSize() >= 60


@pytest.mark.parametrize("away", ["on another tab", "minimised"])
def test_it_follows_within_a_second_whatever_the_main_window_shows(shop, away):
    store, repo = shop.store, shop.repo
    kyaw, hnin = add(shop, "U Kyaw Min"), add(shop, "Daw Hnin Wai")
    screen = open_screen(shop)
    if away == "minimised":
        shop.window.showMinimized()
        shop.settle()
        assert shop.window.isMinimized()
    else:
        shop.open_tab(3)  # Admin
    assert shop.window.pages.currentWidget() is not shop.counter or away == "minimised"

    def follows(check):
        start = time.perf_counter()
        while not check():
            shop.qapp.processEvents()
            assert time.perf_counter() - start < SECOND, "the Customer screen did not follow within a second"

    send(shop, kyaw)
    follows(lambda: lines(screen) == [("U Kyaw Min", "482,500 Ks")])
    send(shop, hnin)
    follows(lambda: [name for name, _ in lines(screen)] == ["U Kyaw Min", "Daw Hnin Wai"])
    store.count_job_counted(repo.waiting_count_jobs()[0].id)
    follows(lambda: [name for name, _ in lines(screen)] == ["Daw Hnin Wai"])
    store.cancel_count_job(repo.waiting_count_jobs()[0].id)
    follows(lambda: lines(screen) == [])


def test_a_counted_line_simply_disappears_though_the_counter_says_what_happened(shop):
    first, second = add(shop, "U Kyaw Min"), add(shop, "Daw Hnin Wai")
    send(shop, first)
    send(shop, second)
    screen = open_screen(shop)
    strip = shop.counter.count_strip
    strip.cards[0].counted_button.click()
    shop.settle()
    assert [name for name, _ in lines(screen)] == ["Daw Hnin Wai"]
    assert not any("Saved" in text for text in shown(screen))
    assert len(strip.cards) == 2  # the Counter's card stays a moment
    strip.cards[1].cancel_button.click()
    shop.settle()
    assert lines(screen) == [] and not any("Cancelled" in text for text in shown(screen))


def test_opening_it_shows_what_is_waiting_now(shop):
    screen = open_screen(shop)
    shop.window.customer_button.click()  # closed
    shop.settle()
    send(shop, add(shop))
    assert lines(screen) == []  # closed: it reads nothing
    open_screen(shop)
    assert lines(screen) == [("U Kyaw Min", "482,500 Ks")]


# ------------------------------------------------------------ more than fit


def test_more_lines_than_fit_show_the_oldest_and_how_many_more(shop):
    for number in range(15):
        send(shop, add(shop, f"Customer {number}"))
    screen = open_screen(shop)
    fit = len(screen.cards)
    assert 1 < fit < 15
    assert [name for name, _ in lines(screen)] == [f"Customer {number}" for number in range(fit)]
    assert screen.more.isVisible() and screen.more.text() == f"+ {15 - fit} more"
    assert all(fully_visible(screen, card) for card in screen.cards) and fully_visible(screen, screen.more)
    assert fully_visible(screen, screen.title)

    # The room isn't wasted: one more line and the "+ n more" would not have fitted.
    last, more = screen.cards[-1], screen.more
    bottom = more.mapTo(screen, more.rect().bottomLeft()).y()
    assert bottom + screen.GAP + last.height() > screen.height() - screen.MARGIN_Y

    screen.resize(1100, 1000)  # a taller window: more of them
    shop.settle()
    taller = len(screen.cards)
    assert taller > fit and screen.more.text() == f"+ {15 - taller} more"
    assert all(fully_visible(screen, card) for card in screen.cards)


def test_as_lines_are_counted_the_next_oldest_moves_up(shop):
    for number in range(15):
        send(shop, add(shop, f"Customer {number}"))
    screen = open_screen(shop)
    fit = len(screen.cards)
    shop.store.count_job_counted(shop.repo.waiting_count_jobs()[0].id)
    shop.settle()
    assert [name for name, _ in lines(screen)] == [f"Customer {number}" for number in range(1, fit + 1)]
    assert screen.more.text() == f"+ {14 - fit} more"


def test_when_they_all_fit_it_doesnt_say_more(shop):
    for number in range(15):
        send(shop, add(shop, f"Customer {number}"))
    screen = open_screen(shop)
    fit = len(screen.cards)
    for job in shop.repo.waiting_count_jobs()[fit:]:
        shop.store.cancel_count_job(job.id)
    shop.settle()
    assert len(screen.cards) == fit and not screen.more.isVisible()
    assert all(s.CUSTOMER_MORE.format(n="") not in text for text in shown(screen))


def test_at_the_smallest_window_the_oldest_line_still_shows(shop):
    for number in range(5):
        send(shop, add(shop, f"Customer {number}"))
    screen = open_screen(shop)
    screen.resize(screen.minimumSize())
    shop.settle()
    assert lines(screen)[0][0] == "Customer 0"
    assert all(fully_visible(screen, card) for card in screen.cards) and fully_visible(screen, screen.more)


def test_a_long_name_wraps_and_shows_in_full(shop):
    name = "Daw Khin Mar Mar Aye Thandar Win Htet Aung Kyaw Soe Moe Myint"
    send(shop, add(shop, name, amount=125_000_000))
    send(shop, add(shop, "U Mya"))
    screen = open_screen(shop)
    long_card, short_card = screen.cards
    assert long_card.height() > short_card.height()
    assert long_card.name.text() == name
    assert long_card.name.height() >= long_card.name.heightForWidth(long_card.name.width())
    assert long_card.amount.width() >= long_card.amount.sizeHint().width()
    assert fully_visible(screen, long_card) and fully_visible(screen, short_card)


# ----------------------------------------------------------- nothing waiting


def test_with_nothing_waiting_it_shows_only_the_shop_name(shop):
    shop.repo.set_shop_name("Shwe Tha Min Pawn Shop", "Set for the test")
    screen = open_screen(shop)
    assert shown(screen) == ["Shwe Tha Min Pawn Shop"]
    send(shop, add(shop))
    shop.settle()
    assert "Shwe Tha Min Pawn Shop" not in shown(screen)
    assert shown(screen) == sorted(["Please wait while we count your money", "U Kyaw Min", "482,500 Ks"])
    shop.store.cancel_count_job(shop.repo.waiting_count_jobs()[0].id)
    shop.settle()
    assert shown(screen) == ["Shwe Tha Min Pawn Shop"]


def test_with_no_shop_name_it_is_empty(shop):
    assert shown(open_screen(shop)) == []


def test_a_new_shop_name_from_admin_shows_at_once(shop):
    screen = open_screen(shop)
    shop.store.set_shop_name("Aung Pawn Shop", "Set for the test")
    shop.settle()
    assert shown(screen) == ["Aung Pawn Shop"]


# ============================================================ opening it


def test_its_button_in_the_header_opens_and_closes_it(shop):
    window, button = shop.window, shop.window.customer_button
    screen = window.customer_screen
    assert not screen.isVisible() and button.property("open") in (None, False)
    assert button.toolTip() == "Customer screen" and button.accessibleName() == "Customer screen"
    button.click()
    shop.settle()
    assert screen.isVisible() and button.property("open") is True
    assert button.toolTip() == "Close the customer screen"
    button.click()
    shop.settle()
    assert not screen.isVisible() and button.property("open") is False
    assert button.toolTip() == "Customer screen"
    assert window.isVisible()  # the app goes on


def test_closing_its_own_window_is_the_same_as_the_button(shop):
    screen = open_screen(shop)
    screen.close()
    shop.settle()
    assert shop.window.customer_button.property("open") is False
    assert shop.repo.get_setting(CUSTOMER_SCREEN_OPEN) == "0"


def test_f11_toggles_full_screen_and_esc_leaves_it(shop):
    screen = open_screen(shop)
    keys = {shortcut.key().toString() for shortcut in screen.findChildren(QShortcut)}
    assert keys == {QKeySequence(Qt.Key.Key_F11).toString(), QKeySequence(Qt.Key.Key_Escape).toString()}
    assert not screen.isFullScreen()  # one screen here: a normal window
    screen.toggle_full_screen()
    shop.settle()
    assert screen.isFullScreen()
    screen.toggle_full_screen()
    shop.settle()
    assert not screen.isFullScreen()


def test_the_main_window_closing_closes_it(shop):
    screen = open_screen(shop)
    shop.window.close()
    shop.settle()
    assert not screen.isVisible()


# --------------------------------------------------------------- next time


def another_start(shop):
    """The app starting again on the same database."""
    window = MainWindow(shop.store, shop.boss, lambda: None, is_sample=False, night_draft=shop.draft_path)
    window.reopen_customer_screen()
    shop.settle()
    return window


def test_if_it_was_open_when_the_app_closed_it_opens_again(shop):
    open_screen(shop)
    assert shop.repo.get_setting(CUSTOMER_SCREEN_OPEN) == "1"  # at once: a power cut loses nothing
    shop.window.close()
    assert shop.repo.get_setting(CUSTOMER_SCREEN_OPEN) == "1"  # the app closing it isn't someone closing it
    again = another_start(shop)
    assert again.customer_screen.isVisible() and again.customer_button.property("open") is True
    again.close()


def test_if_someone_closed_it_it_stays_closed(shop):
    open_screen(shop)
    shop.window.customer_button.click()
    shop.settle()
    shop.window.close()
    again = another_start(shop)
    assert not again.customer_screen.isVisible()
    again.close()


def test_it_doesnt_open_by_itself_the_first_time(shop):
    again = another_start(shop)
    assert not again.customer_screen.isVisible()
    again.close()


def test_the_app_starting_opens_it_again(tmp_path, qapp):
    path = tmp_path / "pawnshop.db"
    conn = db.connect(path)
    repo = Repo(conn)
    repo.set_password(*security.hash_password("1234"), "Set for the test")
    repo.remember(CUSTOMER_SCREEN_OPEN, "1")
    conn.close()
    startup = app_module.Startup(path, sample=False)
    end = time.monotonic() + 10
    while startup.window is None and not startup.failed:
        assert time.monotonic() < end, "timed out"
        qapp.processEvents()
        time.sleep(.005)
    assert startup.window.customer_screen.isVisible()
    startup.intro.finish()
    startup.window.close()
    startup.boss.close()
    startup.conn.close()
    qapp.processEvents()


# =========================================================== which screen


class FakeScreen:
    """As much of a monitor as the choosing looks at."""

    def __init__(self, name, x=1366, serial=""):
        self._name, self._x, self._serial = name, x, serial

    def name(self):
        return self._name

    def serialNumber(self):
        return self._serial

    def geometry(self):
        return QRect(self._x, 0, 1920, 1080)

    def size(self):
        return QSize(1920, 1080)


LEFT, RIGHT = FakeScreen("DELL", 1366), FakeScreen("HP", 3286)


@pytest.fixture
def connected(monkeypatch):
    """Say which screens there are besides the main one, and note where windows are put."""
    state = {"others": [LEFT, RIGHT], "placed": []}
    monkeypatch.setattr(screens, "other_screens", lambda: state["others"])
    monkeypatch.setattr(screens, "place", lambda window, screen: state["placed"].append((window, screen)))
    return state


def key(screen, others=(LEFT, RIGHT)):
    return screens.screen_key(screen, list(others))


def test_with_three_screens_each_window_has_its_own(shop, connected):
    assert screens.targets(shop.repo) == screens.Targets(LEFT, RIGHT)


def test_with_two_screens_the_boss_has_the_second_and_the_customer_screen_is_a_normal_window(shop, connected):
    connected["others"] = [LEFT]
    assert screens.targets(shop.repo) == screens.Targets(LEFT, None)


def test_with_one_screen_both_are_normal_windows(shop, connected):
    connected["others"] = []
    assert screens.targets(shop.repo) == screens.Targets(None, None)


def test_the_picked_screens_are_used(shop, connected):
    shop.store.set_screens(key(RIGHT), key(LEFT))
    assert screens.targets(shop.repo) == screens.Targets(RIGHT, LEFT)


def test_picked_as_a_normal_window_it_stays_one_and_the_other_can_have_the_screen(shop, connected):
    connected["others"] = [LEFT]
    shop.store.set_screens(screens.NORMAL, key(LEFT, [LEFT]))
    assert screens.targets(shop.repo) == screens.Targets(None, LEFT)
    shop.store.set_screens(screens.NORMAL, screens.NORMAL)
    assert screens.targets(shop.repo) == screens.Targets(None, None)


def test_a_picked_screen_not_connected_is_remembered_for_when_it_is_back(shop, connected):
    shop.store.set_screens(key(LEFT), key(RIGHT))
    connected["others"] = [RIGHT]  # the left one unplugged: the Boss screen takes what is free, nothing here
    assert screens.targets(shop.repo).customer is RIGHT and screens.targets(shop.repo).boss is None
    assert shop.repo.get_setting(BOSS_SCREEN_ON) == key(LEFT)
    connected["others"] = [LEFT, RIGHT]
    assert screens.targets(shop.repo) == screens.Targets(LEFT, RIGHT)


def test_two_identical_monitors_are_told_apart(shop, connected):
    first, second = FakeScreen("DELL P2419H", 1366), FakeScreen("DELL P2419H", 3286)
    connected["others"] = [first, second]
    assert key(first, [first, second]) != key(second, [first, second])
    shop.store.set_screens(key(second, [first, second]), key(first, [first, second]))
    assert screens.targets(shop.repo) == screens.Targets(second, first)
    with_serials = [FakeScreen("DELL", 1366, "A1"), FakeScreen("DELL", 3286, "B2")]
    assert key(with_serials[0], with_serials) != key(with_serials[1], with_serials)


def test_never_one_screen_for_both(shop, connected):
    shop.repo.remember(BOSS_SCREEN_ON, key(LEFT))
    shop.repo.remember(CUSTOMER_SCREEN_ON, key(LEFT))
    assert screens.targets(shop.repo) == screens.Targets(LEFT, RIGHT)


# --------------------------------------------------------- in Admin


def open_section(shop):
    admin = shop.open_tab(3)
    admin.show_section("screens")
    shop.settle()
    return admin.screens


def test_admin_offers_a_normal_window_and_each_other_screen(shop, connected):
    section = open_section(shop)
    expected = ["A normal window", "Screen 2 · DELL · 1920 × 1080", "Screen 3 · HP · 1920 × 1080"]
    assert [button.text() for button in section.boss_row.buttons.values()] == expected
    assert [button.text() for button in section.customer_row.buttons.values()] == expected
    assert section.boss_row.current() == key(LEFT)  # as it would open with nothing picked
    assert section.customer_row.current() == key(RIGHT)
    assert not section.note.isVisible()


@pytest.mark.parametrize("others, note", [([], s.SCREENS_ONE), ([LEFT], s.SCREENS_TWO)])
def test_admin_says_what_fewer_screens_mean(shop, connected, others, note):
    connected["others"] = others
    section = open_section(shop)
    assert section.note.isVisible() and section.note.text() == note
    assert len(section.boss_row.buttons) == len(others) + 1


def test_picking_is_remembered_and_moves_what_is_open(shop, connected):
    shop.window.customer_screen.show()  # placing is left out here: see "on real screens" below
    section = open_section(shop)
    connected["placed"].clear()
    section.customer_row.buttons[screens.NORMAL].click()
    shop.settle()
    assert shop.repo.get_setting(CUSTOMER_SCREEN_ON) == screens.NORMAL
    assert shop.repo.get_setting(BOSS_SCREEN_ON) == key(LEFT)
    assert connected["placed"] == [(shop.boss, LEFT), (shop.window.customer_screen, None)]
    assert section.customer_row.current() == screens.NORMAL  # still chosen after the buttons are made again


def test_a_closed_window_is_not_opened_by_picking(shop, connected):
    section = open_section(shop)
    connected["placed"].clear()
    section.customer_row.buttons[screens.NORMAL].click()
    shop.settle()
    assert connected["placed"] == [(shop.boss, LEFT)]  # the Boss screen is open in this test shop
    assert not shop.window.customer_screen.isVisible()


def test_picking_the_screen_the_other_is_on_swaps_them(shop, connected):
    section = open_section(shop)
    section.customer_row.buttons[key(LEFT)].click()
    shop.settle()
    assert screens.targets(shop.repo) == screens.Targets(RIGHT, LEFT)
    assert section.boss_row.current() == key(RIGHT) and section.customer_row.current() == key(LEFT)
    section.boss_row.buttons[key(LEFT)].click()  # and back
    shop.settle()
    assert screens.targets(shop.repo) == screens.Targets(LEFT, RIGHT)


def test_both_can_be_normal_windows(shop, connected):
    section = open_section(shop)
    section.boss_row.buttons[screens.NORMAL].click()
    shop.settle()
    section.customer_row.buttons[screens.NORMAL].click()
    shop.settle()
    assert screens.targets(shop.repo) == screens.Targets(None, None)


def test_the_choice_is_about_this_computer_not_the_change_log_and_a_restore_keeps_it(shop, connected):
    section = open_section(shop)
    section.boss_row.buttons[key(RIGHT)].click()
    shop.settle()
    open_screen(shop)
    assert {BOSS_SCREEN_ON, CUSTOMER_SCREEN_ON, CUSTOMER_SCREEN_OPEN} <= set(KEPT_ON_RESTORE)
    logged = {entry.what for entry in shop.repo.audit_entries()}
    assert not logged & {BOSS_SCREEN_ON, CUSTOMER_SCREEN_ON, CUSTOMER_SCREEN_OPEN}


# ------------------------------------------------ on real screens, one by one

ON_SCREENS = textwrap.dedent(
    """
    import json, sys
    from datetime import date
    from pathlib import Path
    import guard
    from pawnshop import paths
    guard.install(paths.real_data_folder())  # as in the tests themselves
    from PySide6.QtWidgets import QApplication
    app = QApplication([])
    from pawnshop import app as app_module, db
    from pawnshop.repo import Repo
    from pawnshop.ui import screens
    from pawnshop.ui.boss_screen import BossScreen
    from pawnshop.ui.main_window import MainWindow
    from pawnshop.ui.store import Store

    folder = Path(sys.argv[1])
    conn = db.connect(folder / "pawnshop.db")
    repo = Repo(conn)
    store = Store(repo, db_path=folder / "pawnshop.db")
    boss = BossScreen(store)
    window = MainWindow(store, boss, lambda: app_module.show_boss_screen(boss), False, folder / "draft.json")
    window.show()

    def settle():
        for _ in range(6):
            app.processEvents()

    def where(widget):
        return {
            "screen": widget.screen().name(), "full": widget.isFullScreen(),
            "on_it": widget.screen().geometry().contains(widget.geometry()),
            "fills_it": widget.geometry() == widget.screen().geometry(),
        }

    def both():
        settle()
        return {"boss": where(boss), "customer": where(window.customer_screen)}

    results = {"primary": app.primaryScreen().name()}
    try:  # never there: without the guard, nothing happens
        (paths.real_data_folder() / "pawnshop-guard-check-missing.db").unlink(missing_ok=True)
        results["guarded"] = False
    except AssertionError:
        results["guarded"] = True
    window.boss_button.click()
    window.customer_button.click()
    results["opened"] = both()
    others = screens.other_screens()
    keys = [screens.screen_key(screen, others) for screen in others]
    if len(keys) == 2:
        store.set_screens(keys[1], keys[0])
        results["swapped"] = both()
    store.set_screens(keys[0], screens.NORMAL)
    results["customer_normal"] = both()
    window.customer_screen.toggle_full_screen()
    results["after_f11"] = both()
    window.close()
    conn.close()
    print(json.dumps(results))
    """
)


def on_screens(tmp_path, names):
    """Run the real thing with these monitors, each 1366 wide (the first name is the main screen).

    Qt reads "offscreen:configfile=<file>" up to the next colon, so the file is named without
    its folder: C:\\... on Windows would be cut at the drive letter. The child runs in
    tmp_path and finds the app and guard.py through PYTHONPATH."""
    (tmp_path / "screens.json").write_text(json.dumps({"screens": [
        {"name": name, "x": 1366 * index, "y": 0, "width": 1366, "height": 768} for index, name in enumerate(names)
    ]}), encoding="utf-8")
    tests = Path(__file__).resolve().parent
    found = [str(tests.parent), str(tests), *filter(None, [os.environ.get("PYTHONPATH")])]
    env = dict(
        os.environ, QT_QPA_PLATFORM="offscreen:configfile=screens.json", PYTHONDONTWRITEBYTECODE="1",
        PYTHONPATH=os.pathsep.join(found),
    )
    done = subprocess.run(
        [sys.executable, "-c", ON_SCREENS, str(tmp_path)], capture_output=True, text=True, env=env, timeout=60,
        cwd=tmp_path,
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout.splitlines()[-1])


def test_on_three_real_screens_each_opens_full_screen_on_its_own(tmp_path):
    result = on_screens(tmp_path, ["A main", "B left", "C right"])
    assert result["primary"] == "A main"
    assert result["guarded"]  # the real data folder is guarded in the child too
    full = {"full": True, "on_it": True, "fills_it": True}
    assert result["opened"] == {"boss": {"screen": "B left", **full}, "customer": {"screen": "C right", **full}}
    # Swapped in Admin: each really is on the other screen, not just at its place.
    assert result["swapped"] == {"boss": {"screen": "C right", **full}, "customer": {"screen": "B left", **full}}
    # A normal window comes back to the main screen, and out of full screen.
    normal = result["customer_normal"]
    assert normal["boss"] == {"screen": "B left", **full}
    assert normal["customer"]["screen"] == "A main" and not normal["customer"]["full"]
    assert not normal["customer"]["fills_it"]
    assert result["after_f11"]["customer"]["full"]


def test_on_two_real_screens_the_customer_screen_is_a_normal_window(tmp_path):
    result = on_screens(tmp_path, ["A main", "B other"])
    assert result["opened"]["boss"] == {"screen": "B other", "full": True, "on_it": True, "fills_it": True}
    assert result["opened"]["customer"]["screen"] == "A main" and not result["opened"]["customer"]["full"]
    assert result["opened"]["customer"]["on_it"]
    assert result["after_f11"]["customer"]["full"]  # F11 still makes it full screen where it is
