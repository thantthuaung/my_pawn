# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""Counter screen and Boss screen, used the way staff would use them (drawn off screen).

The `shop` and `qapp` fixtures are in conftest.py, the test shop in helpers.py."""
import ast
from collections import Counter
from datetime import date
from decimal import Decimal
from pathlib import Path
from unittest.mock import Mock

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QFontInfo
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

from helpers import TODAY, fully_visible, texts, visible_texts
from pawnshop import app as app_module
from pawnshop.repo import NewLoan, NewLostCase, Status, Told
from pawnshop.ui.date_picker import parse_date
from pawnshop.ui.fast_table import ROLES, role_font
from pawnshop.ui.main_window import MIN_HEIGHT, MIN_WIDTH, MainWindow
from pawnshop.ui.widgets import Chip, MoneyInput


# ================================================================ words


def test_no_word_is_defined_twice():
    """A second NAME = "..." in strings.py silently replaces the first one everywhere
    (a Reports heading once turned the Counter's "Forfeits after 10 Sep 2027" into "Forfeits")."""
    tree = ast.parse((Path(__file__).parent.parent / "pawnshop" / "ui" / "strings.py").read_text(encoding="utf-8"))
    names = Counter()
    for node in tree.body:
        if isinstance(node, ast.Assign):
            names.update(t.id for t in node.targets if isinstance(t, ast.Name))
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            names[node.target.id] += 1
        elif isinstance(node, (ast.FunctionDef, ast.ClassDef)):
            names[node.name] += 1
    assert [name for name, count in names.items() if count > 1] == []


# ================================================================ inputs


def test_money_input_adds_commas_while_typing(qapp):
    box = MoneyInput()
    QTest.keyClicks(box, "2400000")
    assert box.text() == "2,400,000"
    assert box.value() == 2_400_000
    box.setText("")
    QTest.keyClicks(box, "007")
    assert box.text() == "7"


@pytest.mark.parametrize(
    "typed, expected",
    [
        ("10 Sep 2026", date(2026, 9, 10)),
        ("10 sept 2026", date(2026, 9, 10)),
        ("10 September 2026", date(2026, 9, 10)),
        ("10Sep2026", date(2026, 9, 10)),
        ("10/9/2026", date(2026, 9, 10)),
        ("10-09-26", date(2026, 9, 10)),
        ("10.9.2026", date(2026, 9, 10)),
        ("2026-09-10", date(2026, 9, 10)),
        ("10 Sep", date(2026, 9, 10)),  # no year: this year...
        ("25 Dec", date(2025, 12, 25)),  # ...or last year, as pawn dates are never in the future
        ("31 Feb 2026", None),
        ("10 Ju 2026", None),  # June or July?
        ("10 13 2026", None),
        ("", None),
        ("yesterday", None),
    ],
)
def test_typed_dates_are_read_day_first(typed, expected):
    assert parse_date(typed, today=TODAY) == expected


def test_asks_for_light_colours_even_in_dark_mode(qapp):
    # The off-screen test display ignores the request, so check that it is made.
    app = Mock()
    app_module.apply_style(app)
    app.styleHints().setColorScheme.assert_called_once_with(Qt.ColorScheme.Light)


def test_cursor_waits_in_the_date_box(shop):
    c = shop.counter
    edit = c.date_input.edit
    assert shop.window.focusWidget() is edit  # when the Counter opens
    assert edit.text() == ""  # empty, so typing goes straight in
    assert edit.placeholderText() == "10 Sep 2026"
    assert visible_texts(c.find_card)[:3] == ["1 · ရှာပါ။", "Original date", "Original amount"]  # the shop's Burmese

    loan = shop.add_loan(date(2026, 9, 10), 455_000)
    shop.find(loan)
    shop.collect()
    c.next_button.click()  # Next customer
    shop.settle()
    assert shop.window.focusWidget() is edit
    assert edit.text() == ""
    QTest.keyClicks(QApplication.focusWidget() or edit, "10 Sep")
    assert c.date_input.value() == date(2026, 9, 10)


def test_typing_a_date_and_enter_searches(shop):
    loan = shop.add_loan(date(2026, 9, 10), 455_000)
    c = shop.counter
    c.amount_input.set_value(455_000)
    c.date_input.edit.clear()
    QTest.keyClicks(c.date_input.edit, "10/9/26")
    QTest.keyClick(c.date_input.edit, Qt.Key.Key_Return)
    assert c.date_input.edit.text() == "10 Sep 2026"  # tidied up
    assert [card.loan_id for card in c.result_cards] == [loan.id]


def test_a_date_that_does_not_exist_is_not_searched(shop):
    c = shop.counter
    c.amount_input.set_value(455_000)
    c.date_input.edit.setText("31 Feb 2026")
    QTest.keyClick(c.date_input.edit, Qt.Key.Key_Return)
    assert c.find_message.text() == "Type the date like 10 Sep 2026, or pick it from the calendar."
    assert c.date_input.property("invalid") is True
    assert c.result_cards == []


def test_calendar_picks_a_day(shop):
    c = shop.counter
    c.date_input.set_value(date(2026, 10, 2))
    c.date_input.calendar_button.click()
    popup = c.date_input.popup
    assert popup.isVisible()
    assert (popup.month_title.text(), popup.year_title.text()) == ("October", "2026")
    day = popup.day_buttons[popup.day_dates.index(date(2026, 10, 2))]
    assert day.property("selected") is True
    assert popup.day_buttons[popup.day_dates.index(TODAY)].property("today") is True

    QTest.mouseClick(popup.day_buttons[popup.day_dates.index(date(2026, 10, 9))], Qt.MouseButton.LeftButton)
    assert not popup.isVisible()
    assert c.date_input.value() == date(2026, 10, 9)
    assert c.date_input.edit.text() == "9 Oct 2026"


def test_calendar_months_view_and_keys(shop):
    c = shop.counter
    c.date_input.set_value(date(2026, 10, 2))
    c.date_input.open_calendar()
    popup = c.date_input.popup
    popup.month_title.click()  # the 12 months of 2026
    assert popup.view == "months" and popup.year_title.text() == "2026"
    assert not popup.month_title.isVisible()
    popup.back_button.click()
    assert popup.year_title.text() == "2025"
    popup.month_buttons[8].click()  # Sep
    assert popup.view == "days"
    assert (popup.month_title.text(), popup.year_title.text()) == ("September", "2025")

    popup.open_at(date(2026, 10, 2), TODAY)
    QTest.keyClick(popup, Qt.Key.Key_Down)  # a week later
    QTest.keyClick(popup, Qt.Key.Key_Right)
    QTest.keyClick(popup, Qt.Key.Key_Return)
    assert c.date_input.value() == date(2026, 10, 10)
    assert not popup.isVisible()


def test_calendar_years_view(shop):
    c = shop.counter
    c.date_input.set_value(date(2026, 10, 2))
    c.date_input.open_calendar()
    popup = c.date_input.popup
    popup.year_title.click()  # straight from the days view
    assert popup.view == "years"
    assert popup.range_title.text() == "2015 – 2026"  # 12 years, ending at this year
    assert popup.year_buttons[-1].text() == "2026"
    assert popup.year_buttons[-1].property("today") is True
    assert not popup.forward_button.isEnabled()  # no future years
    popup.back_button.click()
    assert popup.range_title.text() == "2003 – 2014"
    popup.forward_button.click()
    popup.year_buttons[7].click()  # 2022
    assert popup.view == "days"  # back to the view it came from, same month
    assert (popup.month_title.text(), popup.year_title.text()) == ("October", "2022")

    popup.month_title.click()
    popup.year_title.click()  # from the months view
    QTest.keyClick(popup, Qt.Key.Key_Escape)  # Esc: back a view
    assert popup.view == "months"
    popup.year_title.click()
    popup.year_buttons[10].click()  # 2025
    assert popup.view == "months" and popup.year_title.text() == "2025"


def test_header_shows_today(shop):
    assert shop.window.today_label.text() == "Wed 21 Oct 2026"
    assert shop.boss.today_label.text() == "Wed 21 Oct 2026"
    shop.set_today(date(2026, 10, 22))
    assert shop.window.today_label.text() == "Thu 22 Oct 2026"
    assert shop.boss.today_label.text() == "Thu 22 Oct 2026"


def test_every_widget_has_the_apps_fonts_whatever_the_system_gives_each_kind(system_fonts, shop):
    """On the Mac, labels, buttons and tables were in the Mac's system font (with another
    Burmese font) because the Mac gives each kind its own, even after the app set Inter.
    Now every widget has the app's fonts, as on Windows (14 Nov 2026)."""
    families = QApplication.font().families()
    assert QApplication.font("QLabel").families() == ["Courier New"]  # what the system gives labels ...
    for tab in range(6):
        shop.open_tab(tab)
    widgets = [shop.window, shop.boss, *shop.window.findChildren(QWidget), *shop.boss.findChildren(QWidget)]
    odd = set()
    for widget in widgets:
        widget.ensurePolished()
        if widget.font().families() != families:
            odd.add(f"{type(widget).__name__} {widget.objectName()} {widget.font().families()}")
    assert odd == set()  # ... but every widget has the app's


def test_burmese_is_drawn_with_the_apps_own_font_on_every_screen(system_fonts, shop):
    """The shop laptop has Zawgyi-One and many older Burmese fonts (28 Nov 2026), and the app's
    Burmese came out much wider there than in any Unicode font here: Windows had a say in which
    font drew it. Now every screen (the Counter and the other tabs, the Boss screen, the Customer
    screen), History's Table and the Diary draw Burmese with the bundled Noto Sans Myanmar,
    whatever the system gives each kind of widget. Run on the shop laptop, this checks it there."""
    shop.repo.add_loans([NewLoan(date(2026, 9, 10), "W-1", "ဒေါ်ညှို့ညှို့ကြည်", "ကျောက်တံတား", 300_000, "Gold ring")])
    for tab in range(6):
        shop.open_tab(tab)
    shop.window.customer_screen.show()
    windows = [shop.window, shop.boss, shop.window.customer_screen]
    fonts = {}
    for widget in windows + [child for window in windows for child in window.findChildren(QWidget)]:
        widget.ensurePolished()
        fonts[widget.font().key()] = widget.font()
    for role in ROLES:  # the Diary's and History's Table's cells (and their rich text)
        for tabular in (False, True):
            font = role_font(QApplication.font(), role, tabular)
            fonts[font.key()] = font
    odd = {font.key(): used for font in fonts.values()
           if (used := app_module.burmese_families(font, "ဒေါ်ညှို့ညှို့ကြည်")) != {"Noto Sans Myanmar"}}
    assert odd == {}
    shop.window.customer_screen.close()


# ================================================================ finding


def test_no_match_explains_what_to_check(shop):
    c = shop.counter
    c.date_input.set_value(date(2026, 9, 10))
    c.amount_input.set_value(455_000)
    QTest.keyClick(c.amount_input, Qt.Key.Key_Return)  # Enter also searches
    assert c.no_match.text() == (
        "No loan found for 10 Sep 2026 and 455,000. "
        "Check the date and amount on the first line of the receipt."
    )


def test_every_match_is_listed_and_staff_choose(shop):
    shop.add_loan(date(2026, 9, 10), 500_000, code="B-05", name="U Myint Swe")
    other = shop.add_loan(date(2026, 9, 10), 500_000, code="B-06", name="ဒေါ်နီနီဝင်း")
    c = shop.find(other)
    assert len(c.result_cards) == 2
    assert c.match_count.text() == "2 loans match 10 Sep 2026 · 500,000"
    assert c.pick_hint.text() == "Ask the customer's name and address first, then choose."
    assert c.sum_name.text() == "ဒေါ်နီနီဝင်း"
    assert c.sum_forfeit.text() == "Forfeits after 10 Sep 2027"  # forfeited from the day after (spec 10.5)
    assert [card.property("selected") for card in c.result_cards] == [False, True]


def test_the_date_alone_lists_every_loan_from_that_day(shop):
    """Spec 6.2 (14 Nov 2026): with the amount box empty, Search lists every loan whose first
    line has that date, each with its amount, so staff pick the customer by name and address."""
    a = shop.add_loan(date(2026, 9, 10), 500_000, code="B-05", name="U Myint Swe")
    b = shop.add_loan(date(2026, 9, 10), 455_000, code="B-06", name="ဒေါ်နီနီဝင်း")
    shop.add_loan(date(2026, 9, 11), 455_000, code="B-07", name="Daw Hla")
    c = shop.counter
    c.date_input.set_value(date(2026, 9, 10))
    c.search_button.click()
    assert [card.loan_id for card in c.result_cards] == [a.id, b.id]
    assert c.match_count.text() == "2 loans match 10 Sep 2026 · any amount"
    assert "500,000 · Gold necklace, 1 kyattha" in texts(c.result_cards[0])
    assert "455,000 · Gold necklace, 1 kyattha" in texts(c.result_cards[1])
    assert not c.find_message.isVisible() and not c.no_match.isVisible()
    QTest.mouseClick(c.result_cards[1], Qt.MouseButton.LeftButton)
    assert c.loan.id == b.id and c.sum_name.text() == "ဒေါ်နီနီဝင်း"

    c.amount_input.set_value(455_000)  # with the amount, as before
    c.search_button.click()
    assert [card.loan_id for card in c.result_cards] == [b.id]
    assert c.match_count.text() == "1 loan matches 10 Sep 2026 · 455,000"
    assert "Gold necklace, 1 kyattha" in texts(c.result_cards[0])  # the amount is the one searched

    c.amount_input.setText("")
    c.date_input.set_value(date(2026, 9, 9))
    c.search_button.click()
    assert c.no_match.text() == "No loan found for 9 Sep 2026. Check the date on the first line of the receipt."
    c.date_input.clear()
    c.search_button.click()
    assert c.find_message.text() == "Type the date like 10 Sep 2026, or pick it from the calendar."


def test_enter_in_the_date_box_goes_on_to_the_amount_and_enter_there_searches_by_the_date(shop):
    """Typing the date and pressing Enter still moves to the amount, as before; Enter in the
    empty amount box is the search by the date alone."""
    loan = shop.add_loan(date(2026, 9, 10), 455_000)
    shop.window.activateWindow()
    shop.settle()
    c = shop.counter
    QTest.keyClicks(c.date_input.edit, "10 Sep 2026")
    QTest.keyClick(c.date_input.edit, Qt.Key.Key_Return)
    shop.settle()
    assert shop.window.focusWidget() is c.amount_input and c.result_cards == []
    assert not c.find_message.isVisible()
    QTest.keyClick(c.amount_input, Qt.Key.Key_Return)
    shop.settle()
    assert [card.loan_id for card in c.result_cards] == [loan.id]
    assert shop.window.focusWidget() is c.result_cards[0]  # Enter picks the customer, as after any search


def test_a_busy_day_by_the_date_alone_makes_its_cards_a_batch_at_a_time(shop):
    day = date(2026, 9, 10)
    shop.repo.conn.execute("PRAGMA synchronous = OFF")
    shop.repo.add_loans([
        NewLoan(day, f"B-{n}", f"Customer {n}", "Pyay Road", 100_000 + n * 1_000, "Gold ring") for n in range(300)
    ])
    c = shop.counter
    c.date_input.set_value(day)
    c.search_button.click()
    shop.settle()
    assert c.match_count.text() == "300 loans match 10 Sep 2026 · any amount"
    assert len(c.result_cards) < 100  # the first batches only; the rest as the list is scrolled
    asked = []
    shop.repo.conn.set_trace_callback(asked.append)
    shop.repo.find_loans(day)
    shop.repo.conn.set_trace_callback(None)
    plan = " ".join(
        row[3] for sql in asked if "FROM loans" in sql for row in shop.repo.conn.execute(f"EXPLAIN QUERY PLAN {sql}")
    )
    assert "INDEX" in plan and "SCAN loans" not in plan  # read from the date's index, never the whole table


# ================================================================ redeem


def test_redeem_scenario_1(shop):
    loan = shop.add_loan(date(2026, 9, 10), 455_000)
    c = shop.find(loan)
    assert c.r_passed.value.text() == "1 month 11 days"
    assert c.r_owed.value.text() == "2 months"
    assert c.r_owed.detail.text() == "Leftover 11 or more days count as a full month."
    assert c.r_exact.value.text() == "27,300 Ks"
    assert c.r_exact.detail.text() == "455,000 × 3% × 2"
    assert c.r_interest.chip.text() == "Rounded up 200"
    assert c.total_value.text() == "482,500"
    assert c.main_button.text() == "Collect 482,500 Ks and release item"

    c.main_button.click()
    assert c.confirm.question.text() == "Collect 482,500 Ks from U Aung Kyaw?"
    c.confirm.yes_button.click()
    assert c.stack.currentWidget() is c.result_page
    assert c.result_big.text() == "B-14 · ပုံမှန်"
    assert shop.repo.get_loan(loan.id).status is Status.DONE


def test_go_back_saves_nothing(shop):
    loan = shop.add_loan(date(2026, 9, 10), 455_000)
    c = shop.find(loan)
    c.main_button.click()
    c.confirm.no_button.click()
    assert c.main_button.isVisible()
    assert len(shop.repo.transactions_for_loan(loan.id)) == 1


def test_total_that_changed_since_the_screen_showed_it_is_caught(shop):
    loan = shop.add_loan(date(2026, 9, 10), 455_000)
    c = shop.find(loan)
    c.main_button.click()
    shop.today = date(2026, 11, 12)  # the clock moved on while the screen was open
    c.confirm.yes_button.click()
    assert "Nothing was saved" in c.collect_message.text()
    assert shop.repo.get_loan(loan.id).status is Status.ACTIVE
    assert c.total_value.text() == "489,000"  # 2½ months now


def test_done_loan_has_nothing_to_collect(shop):
    loan = shop.add_loan(date(2026, 9, 10), 455_000)
    shop.repo.redeem(loan.id, today=TODAY, expected_total=482_500)
    c = shop.find(loan)
    assert c.done_notice.title.text() == "Redeemed on 21 Oct 2026 · paid 482,500 Ks"
    assert c.done_notice.body.text().startswith("Nothing to collect.")
    assert c.collect_card.isHidden()
    assert c.total_box.isHidden()


def test_next_customer_clears_the_screen(shop):
    loan = shop.add_loan(date(2026, 9, 10), 455_000)
    shop.find(loan)
    shop.collect()
    c = shop.counter
    c.next_button.click()
    assert c.stack.currentWidget() is c.start_page
    assert c.result_cards == []
    assert c.amount_input.text() == ""


# ================================================================= renew


def test_renew_all_scenario_2_reaches_strip_and_boss_screen(shop):
    loan = shop.add_loan(date(2026, 9, 10), 455_000)
    c = shop.find(loan)
    c.mode_control.buttons["renew"].click()
    assert [b.text() for b in c.month_buttons.buttons.values()] == ["1 month", "2 months · all"]
    assert c.total_value.text() == "27,500"
    assert c.r_new_date.value.text() == "10 Nov 2026"
    assert c.r_new_date.detail.text() == "2 months from 10 Sep 2026, not today."
    assert c.boss_note.isVisible()

    shop.collect()
    assert c.result_big.text() == "No. 1 in the list"
    assert c.result_line.text() == "10 Nov 2026 · 455,000"
    assert c.strip.count.text() == "1"
    assert len(c.strip.cards) == 1
    assert c.strip.cards[0].property("fresh") is True  # just collected: highlighted
    assert shop.boss.pill.text() == "1 waiting"
    [card] = shop.boss.cards
    assert card.property("newest") is True
    assert card.line.text() == "10 Nov 2026 · 455,000"


def test_renew_one_month_scenario_3(shop):
    loan = shop.add_loan(date(2026, 9, 10), 455_000)
    c = shop.find(loan)
    c.mode_control.buttons["renew"].click()
    c.month_buttons.buttons[Decimal(1)].click()
    assert c.total_value.text() == "13,500"
    assert c.r_interest.chip.text() == "Rounded down 150"
    assert c.r_new_date.value.text() == "10 Oct 2026"


def test_renew_with_half_month_scenario_4(shop):
    shop.set_today(date(2026, 11, 5))
    loan = shop.add_loan(date(2026, 10, 1), 300_000)
    c = shop.find(loan)
    c.mode_control.buttons["renew"].click()
    assert [b.text() for b in c.month_buttons.buttons.values()] == ["1 month", "All 1½ months"]
    assert c.total_value.text() == "13,500"
    assert c.r_new_date.value.text() == "5 Nov 2026"
    assert c.r_new_date.detail.text() == "Includes a half month, so the new date is today."
    c.month_buttons.buttons[Decimal(1)].click()
    assert c.total_value.text() == "9,000"
    assert c.r_new_date.value.text() == "1 Nov 2026"


def test_paid_ahead_renew_is_disabled_scenario_7(shop):
    loan = shop.add_loan(date(2026, 9, 10), 455_000)
    job = shop.repo.renew(loan.id, today=TODAY, months_paid=2, expected_total=27_500).write_job
    shop.store.give_back(job.id)
    shop.set_today(date(2026, 11, 1))
    c = shop.find(loan)
    assert c.total_value.text() == "455,000"
    c.mode_control.buttons["renew"].click()
    assert c.collect_message.text() == "Already paid until 10 Nov 2026."
    assert c.total_box.isHidden()


# ======================================================= partial payment


def test_partial_payment_scenario_6_warns_about_the_new_rate(shop):
    loan = shop.add_loan(date(2026, 10, 1), 2_400_000)
    c = shop.find(loan)
    c.mode_control.buttons["partial"].click()
    assert c.total_value.text() == "–"
    assert not c.main_button.isEnabled()

    QTest.keyClicks(c.payoff_input, "500000")
    assert c.payoff_input.text() == "500,000"
    assert c.total_value.text() == "560,000"
    assert c.r_new_amount.value.text() == "1,900,000 Ks at 3%"
    assert c.rate_warning.text() == (
        "The new amount is 2,000,000 or less, so the rate goes up from 2.5% to 3%."
    )
    shop.collect()
    assert c.result_line.text() == "21 Oct 2026 · 1,900,000"


def test_partial_payment_of_everything_points_to_redeem(shop):
    loan = shop.add_loan(date(2026, 9, 25), 215_000)
    c = shop.find(loan)
    c.mode_control.buttons["partial"].click()
    c.payoff_input.set_value(215_000)
    assert c.r_payoff.detail.text() == "That covers the whole loan. Use Redeem instead."
    assert not c.main_button.isEnabled()


def test_typing_the_payoff_keeps_the_cursor_in_the_box(shop):
    """Keys go wherever the cursor is, like a person typing (keyClicks on the box
    itself would hide a cursor that jumps out of it after the first digit)."""
    loan = shop.add_loan(date(2026, 10, 1), 2_400_000)
    c = shop.find(loan)
    c.mode_control.buttons["partial"].click()
    shop.window.activateWindow()
    c.payoff_input.setFocus()
    shop.settle()
    for key in "450000":
        QTest.keyClick(QApplication.focusWidget(), key)
        shop.settle()
    assert QApplication.focusWidget() is c.payoff_input
    assert c.payoff_input.text() == "450,000"
    assert c.total_value.text() == "510,000"  # 60,000 interest + 450,000
    assert c.main_button.isEnabled()


# ====================================== receipt still with the boss (3.9)


def test_given_back_check_on_the_strip(shop):
    loan = shop.add_loan(date(2026, 9, 10), 455_000)
    shop.repo.renew(loan.id, today=TODAY, months_paid=2, expected_total=27_500)
    shop.store.jobs_changed.emit()
    strip = shop.counter.strip
    QTest.mouseClick(strip.bar, Qt.MouseButton.LeftButton)  # the minimum size: open the slim bar
    shop.settle()
    [card] = strip.cards
    card.given_back_button.click()
    assert card.confirm.question.text() == "Does the paper now end with 10 Nov 2026 · 455,000?"
    card.confirm.no_button.click()
    assert len(shop.repo.open_write_jobs()) == 1
    assert card.given_back_button.isVisible()

    card.given_back_button.click()
    card.confirm.yes_button.click()
    shop.settle()
    assert shop.repo.open_write_jobs() == []
    assert strip.cards == []
    assert strip.bar.isVisible()  # back to the slim bar, which says the tray is empty
    assert strip.bar_text.text() == "The tray is empty"
    assert shop.boss.pill.text() == "All done"
    assert shop.boss.empty.isVisible()

    shop.window.resize(1366, 1100)  # a tall window shows the full, empty strip
    shop.settle()
    assert strip.empty.isVisible()


def test_renew_and_partial_are_blocked_while_receipt_with_boss(shop):
    loan = shop.add_loan(date(2026, 9, 10), 455_000)
    shop.repo.renew(loan.id, today=TODAY, months_paid=1, expected_total=13_500)
    c = shop.find(loan)
    assert c.receipt_states[-1] == "waiting"
    for mode in ("renew", "partial"):
        c.mode_control.buttons[mode].click()
        assert c.collect_message.text() == "Receipt No. 1 is still with the boss. Press Given back first."
        assert c.total_box.isHidden()


def test_redeem_while_receipt_with_boss_warns_then_closes_the_job(shop):
    loan = shop.add_loan(date(2026, 9, 10), 455_000)
    shop.repo.renew(loan.id, today=TODAY, months_paid=1, expected_total=13_500)
    shop.store.jobs_changed.emit()
    c = shop.find(loan)
    assert c.collect_message.text() == (
        "This receipt is still with the boss — get it back from the tray first"
    )
    assert c.total_value.text() == "468,500"
    shop.collect()
    assert shop.repo.open_write_jobs() == []
    assert c.strip.cards == []
    assert shop.boss.cards == []


# ======================================================= receipt check


def test_receipt_check_shows_the_last_two_lines_until_show_all(shop):
    loan = shop.add_loan(date(2026, 9, 10), 455_000)
    job = shop.repo.renew(loan.id, today=TODAY, months_paid=1, expected_total=13_500).write_job
    shop.repo.give_back(job.id)
    shop.repo.partial_payment(loan.id, today=TODAY, principal_paid=55_000, expected_total=68_500)
    c = shop.find(loan)
    assert c.receipt_states == ["last", "waiting"]
    assert c.show_all_button.text() == "Show all 3 lines"
    assert c.receipt_hint.text().startswith("The newest line is still with the boss.")
    c.show_all_button.click()
    shop.settle()
    assert c.receipt_states == ["normal", "last", "waiting"]
    assert c.show_all_button.text() == "Show only the last 2"
    labels = [t for t in visible_texts(c.receipt_card) if t.startswith(("Pawned", "Renewed", "Partial"))]
    assert labels == ["Pawned", "Renewed 1 month · paid 13,500", "Partial payment · paid 68,500"]


def test_month_buttons_wrap_instead_of_overflowing(shop):
    loan = shop.add_loan(date(2025, 9, 10), 455_000, code="K-14")  # 13½ months owed: 14 buttons
    c = shop.find(loan)
    c.mode_control.buttons["renew"].click()
    shop.settle()
    buttons = list(c.month_buttons.buttons.values())
    assert len(buttons) == 14
    assert len({b.y() for b in buttons}) > 1  # more than one row
    assert all(b.geometry().right() <= c.month_buttons.width() for b in buttons)


def test_focus_ring_keeps_the_field_size(shop):
    c = shop.counter
    field = c.amount_input.parentWidget()
    before = field.size()
    shop.window.activateWindow()  # the Boss screen opened last, so it is the active window
    c.amount_input.setFocus()
    shop.settle()
    assert field.property("focused") is True
    assert field.size() == before


# =================================================== strip, boss screen


def test_strip_is_one_row_and_counts_the_cards_out_of_view(shop):
    for number in range(5):
        loan = shop.add_loan(date(2026, 9, 10), 455_000, code=f"B-{number}")
        shop.repo.renew(loan.id, today=TODAY, months_paid=1, expected_total=13_500)
    shop.store.jobs_changed.emit()
    shop.settle()
    strip = shop.counter.strip
    strip.expand()
    shop.settle()
    assert len(strip.cards) == 5
    assert len({card.y() for card in strip.cards}) == 1  # one row
    assert strip.more.text() == "+2 more →"  # 3 fit at 1366 wide
    assert len(shop.boss.cards) == 5  # the boss screen shows everything


def add_receipts(shop, count):
    for number in range(count):
        loan = shop.add_loan(date(2026, 8, 10), 300_000, code=f"R-{number}", name=f"Receipt {number}")
        shop.repo.renew(loan.id, today=TODAY, months_paid=2, expected_total=18_000)
    shop.store.jobs_changed.emit()
    shop.settle()


def test_short_window_shows_the_receipts_as_a_slim_bar(shop):
    add_receipts(shop, 3)
    strip = shop.counter.strip
    assert strip.bar.isVisible() and not strip.panel.isVisible()
    assert strip.bar_text.text() == "3 receipts for the boss"
    assert strip.bar_show.text() == "Show"
    assert strip.bar.height() <= 50

    QTest.mouseClick(strip.bar, Qt.MouseButton.LeftButton)
    shop.settle()
    assert strip.panel.isVisible() and not strip.bar.isVisible()
    assert strip.hide_button.isVisible()
    assert len(strip.cards) == 3

    strip.hide_button.click()
    shop.settle()
    assert strip.bar.isVisible() and not strip.panel.isVisible()


def test_hide_and_show_on_every_window_size(shop):
    add_receipts(shop, 3)
    shop.window.resize(1366, 1100)
    shop.settle()
    strip = shop.counter.strip
    assert strip.panel.isVisible() and not strip.bar.isVisible()  # tall: starts full

    strip.hide_button.click()  # Hide works on a tall window too
    shop.settle()
    assert strip.bar.isVisible() and not strip.panel.isVisible()
    assert strip.bar_text.text() == "3 receipts for the boss"

    shop.window.resize(MIN_WIDTH, MIN_HEIGHT)  # the choice is kept when the window changes size
    shop.settle()
    assert strip.bar.isVisible()
    QTest.mouseClick(strip.bar, Qt.MouseButton.LeftButton)
    shop.settle()
    assert strip.panel.isVisible()
    shop.window.resize(1366, 1100)
    shop.settle()
    assert strip.panel.isVisible()


def test_strip_goes_back_to_the_size_choice_when_the_tray_empties(shop):
    loan = shop.add_loan(date(2026, 9, 10), 455_000)
    job = shop.repo.renew(loan.id, today=TODAY, months_paid=2, expected_total=27_500).write_job
    shop.store.jobs_changed.emit()
    shop.window.resize(1366, 1100)
    shop.settle()
    strip = shop.counter.strip
    strip.hide_button.click()
    shop.store.give_back(job.id)  # given back from the full list another time
    shop.settle()
    assert strip.panel.isVisible()  # tall and empty: the full, empty strip again
    assert strip.empty.isVisible()


def test_the_window_fits_a_1366x768_screen(shop):
    minimum = shop.window.minimumSize()
    assert (minimum.width(), minimum.height()) == (1366, 690)
    taskbar, title_bar = 48, 30  # Windows 11's taskbar (Windows 10's is 40); a maximized window's title bar
    assert MIN_HEIGHT + taskbar + title_bar <= 768


@pytest.mark.parametrize("height", [728, MIN_HEIGHT])
def test_search_customer_cards_total_and_collect_fit_on_a_1366x768_screen(shop, height):
    """1366×768 less the taskbar (728), and less the title bar too (the minimum)."""
    add_receipts(shop, 3)
    loans = [
        shop.add_loan(date(2026, 9, 10), 455_000, code=f"C-{n}", name=name)
        for n, name in enumerate(["U Kyaw Min", "Daw Hnin Wai", "Ko Zaw Lin"])
    ]
    shop.window.resize(1366, height)
    shop.settle()
    c = shop.find(loans[0])
    assert len(c.result_cards) == 3
    for mode in ("redeem", "renew"):
        c.mode_control.buttons[mode].click()
        shop.settle()
        on_screen = [c.date_input, c.amount_input, c.search_button, *c.result_cards, c.total_value, c.main_button]
        assert all(fully_visible(shop.window, widget) for widget in on_screen)  # without scrolling
    assert fully_visible(shop.window, c.strip.bar)  # the receipts for the boss, in the header


def test_the_receipts_bar_is_in_the_header_on_the_counter_only(shop):
    add_receipts(shop, 1)
    strip = shop.counter.strip
    assert strip.bar.isVisible()
    assert not strip.isVisible()  # nothing above the two columns
    shop.open_tab(1)
    assert not strip.bar.isVisible()
    shop.window.tab_bar.setCurrentIndex(0)
    shop.settle()
    assert strip.bar.isVisible()


@pytest.mark.parametrize("sample, receipts", [(True, 3), (True, 0), (False, 0), (False, 12)])
def test_the_header_fits_at_the_minimum_width(shop, sample, receipts):
    """Six tabs (Lost receipts with a two-digit count), the receipts bar (an empty tray, or a
    two-digit count), the date and the sample label. The Boss screen button is only its icon."""
    add_receipts(shop, receipts)
    for _ in range(12):
        shop.repo.open_lost_case(NewLostCase("U Mya", "Pyay Road", None, Told(), TODAY), today=TODAY)
    window = MainWindow(shop.store, shop.boss, lambda: None, is_sample=sample, night_draft=shop.draft_path)
    window.resize(MIN_WIDTH, MIN_HEIGHT)
    window.show()
    shop.settle()
    assert window.tab_bar.count() == 6
    badge, last_tab = window.lost_badge, window.tab_bar.tabRect(5)
    assert badge.text() == "12" and badge.isVisible()
    assert last_tab.contains(badge.geometry().adjusted(-8, 0, 8, 0))  # inside its tab, clear of the edge
    assert window.boss_button.text() == "" and window.boss_button.toolTip() == "Boss screen"
    assert window.customer_button.text() == "" and window.customer_button.toolTip() == "Customer screen"
    row = [window.tab_bar, window.counter.strip.bar, window.today_label, window.boss_button, window.customer_button]
    for widget in row:
        assert fully_visible(window, widget)
        assert widget.width() >= widget.sizeHint().width()  # not squashed
    for left, right in zip(row, row[1:]):
        assert left.mapTo(window, left.rect().topRight()).x() < right.mapTo(window, right.rect().topLeft()).x()
    chips = [chip for chip in window.findChildren(Chip) if chip.text() == "SAMPLE DATA"]
    if sample:
        [chip] = chips
        assert fully_visible(window, chip)
        assert chip.mapTo(window, chip.rect().topLeft()).y() > window.today_label.mapTo(window, window.today_label.rect().topLeft()).y()  # under the date
    else:
        assert chips == []
    window.close()


def test_inter_and_noto_sans_myanmar_are_bundled_and_used(qapp):
    assert QFontInfo(qapp.font()).family() == "Inter"
    assert qapp.font().families() == ["Inter", "Noto Sans Myanmar"]  # never a font of the PC's own
    names = sorted(path.name for path in app_module.FONT_DIR.iterdir())
    assert names == [
        "Inter-Bold.ttf", "Inter-ExtraBold.ttf", "Inter-Medium.ttf", "Inter-OFL.txt",
        "Inter-Regular.ttf", "Inter-SemiBold.ttf",
        "NotoSansMyanmar-Bold.ttf", "NotoSansMyanmar-OFL.txt", "NotoSansMyanmar-Regular.ttf",
    ]
    for name in ("Inter-OFL.txt", "NotoSansMyanmar-OFL.txt"):  # SIL Open Font License 1.1: its text goes with the font
        assert "SIL Open Font License, Version 1.1" in (app_module.FONT_DIR / name).read_text(encoding="utf-8")
    boss_ok = Path(__file__).parent.parent / "android" / "app" / "src" / "main" / "res" / "font"
    for weight in ("Regular", "Bold"):  # the same files as Boss OK's
        assert (app_module.FONT_DIR / f"NotoSansMyanmar-{weight}.ttf").read_bytes() == \
            (boss_ok / f"noto_sans_myanmar_{weight.lower()}.ttf").read_bytes()
    spec = (Path(__file__).parent.parent / "pawnshop.spec").read_text(encoding="utf-8")
    assert '(str(UI / "fonts"), "pawnshop/ui/fonts")' in spec  # PyInstaller copies them
    assert '(str(UI / "theme.qss"), "pawnshop/ui")' in spec


def test_boss_screen_marks_the_newest_and_older_days(shop):
    first = shop.add_loan(date(2026, 9, 10), 455_000, code="B-01", name="U Hla")
    second = shop.add_loan(date(2026, 9, 10), 455_000, code="B-02", name="Daw Mya")
    shop.repo.renew(first.id, today=date(2026, 10, 20), months_paid=1, expected_total=13_500)
    shop.repo.renew(second.id, today=TODAY, months_paid=1, expected_total=13_500)
    shop.boss.refresh()
    older, newest = shop.boss.cards
    assert "from 20 Oct 2026" in texts(older)
    assert older.property("newest") is False
    assert newest.property("newest") is True
    assert "Newest" in texts(newest)
    assert shop.boss.pill.text() == "2 waiting"


def test_boss_screen_puts_as_many_cards_in_a_row_as_fit(shop):
    for number in range(3):
        loan = shop.add_loan(date(2026, 9, 10), 455_000, code=f"B-{number}")
        shop.repo.renew(loan.id, today=TODAY, months_paid=1, expected_total=13_500)
    shop.store.jobs_changed.emit()
    shop.boss.resize(1280, 800)
    shop.settle()
    assert len({card.y() for card in shop.boss.cards}) == 2  # 2 + 1 at 1280 wide
    shop.boss.resize(1920, 1080)
    shop.settle()
    assert len({card.y() for card in shop.boss.cards}) == 1  # all 3 in one row


# ================================================================ layout


def test_wide_window_puts_collect_beside_the_summary(shop):
    c = shop.counter
    assert c._wide is False
    shop.window.resize(1920, 1080)
    shop.settle()
    assert c._wide is True
