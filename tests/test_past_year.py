# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""The Counter and a loan past its 1-year date (spec 6.2): a red warning, and no money
until the boss allows it with the password, for that loan and that one payment."""
from datetime import date, datetime, timedelta

import pytest
from openpyxl import load_workbook
from PySide6.QtCore import QPoint
from PySide6.QtTest import QTest

from helpers import PASSWORD, TODAY, visible_texts
from pawnshop import export
from pawnshop.history import EventKind, day_events, loan_events
from pawnshop.repo import PAST_FORFEIT_PAYMENT, InvalidInput, NewLostCase, NotActive, Status, Told
from pawnshop.ui import strings as s
from pawnshop.ui.admin import log_cells

PAWNED = date(2025, 9, 10)  # its 1-year date was 10 Sep 2026: past it from 11 Sep 2026
WARNING = "This item is past its 1-year date (since 11 Sep 2026). Tell the boss before taking money."
ALLOWED = "This item is past its 1-year date (since 11 Sep 2026). The boss allowed this payment."
NEXT = "Past its 1-year date: the boss allows the payment first."


def past_loan(shop, code="K-07", name="U Mya"):
    return shop.add_loan(PAWNED, 455_000, code=code, name=name)


def allow(c, password=PASSWORD):
    c.past_year.allow_button.click()
    c.past_year.password.setText(password)
    c.past_year.yes_button.click()


def oks(repo):
    return [entry for entry in repo.audit_entries() if entry.what == PAST_FORFEIT_PAYMENT]


def test_a_loan_past_its_date_shows_a_red_warning_and_takes_no_money(shop):
    loan = past_loan(shop)
    c = shop.find(loan)
    box = c.past_year
    assert box.isVisible() and box.notice.title.text() == WARNING and box.notice.property("kind") == "danger"
    assert box.allow_button.isVisible() and box.allow_button.text().strip() == "Boss allows this payment"
    assert box.ask.isHidden()
    top = lambda widget: widget.mapTo(shop.window, QPoint()).y()  # noqa: E731
    assert top(box) < top(c.collect_card)  # at the top of the loan
    assert c.total_box.isVisible() and c.total_value.text() != s.NO_TOTAL  # the money it would be is shown
    assert not c.main_button.isEnabled() and not c.send_button.isEnabled()
    assert c.next_text.text() == NEXT
    c._ask_confirm()  # Enter, or any other way to the confirm: nothing
    c._send_to_count()
    assert not c.confirm.isVisible() and shop.repo.waiting_count_jobs() == []
    c.mode_control.buttons["renew"].click()
    assert not c.main_button.isEnabled() and not c.send_button.isEnabled() and c.next_text.text() == NEXT
    c.mode_control.buttons["partial"].click()
    QTest.keyClicks(c.payoff_input, "55000")
    shop.settle()
    assert not c.main_button.isEnabled() and not c.send_button.isEnabled()
    assert shop.repo.transactions_for_loan(loan.id)[-1].type == "pawn" and oks(shop.repo) == []


def test_the_boss_password_allows_this_payment_in_the_change_log_and_history(shop):
    loan = past_loan(shop)
    c = shop.find(loan)
    box = c.past_year
    box.allow_button.click()
    assert box.ask.isVisible() and box.allow_button.isHidden()
    box.yes_button.click()
    assert box.error.text() == "Type the password to allow the payment."
    box.password.setText("wrong")
    box.yes_button.click()
    assert box.error.text() == "That is not the password. Try again." and box.password.text() == ""
    assert not c.main_button.isEnabled() and oks(shop.repo) == []
    box.cancel_button.click()
    assert box.ask.isHidden() and box.allow_button.isVisible() and not c.main_button.isEnabled()

    box.allow_button.click()
    box.password.setText(PASSWORD)
    box.password.returnPressed.emit()  # Enter
    assert c.allowed_past_loan == loan.id
    assert box.isVisible() and box.notice.title.text() == ALLOWED and box.notice.property("kind") == "warning"
    assert box.ask.isHidden() and box.allow_button.isHidden()
    assert c.main_button.isEnabled() and c.send_button.isEnabled() and c.next_text.text() != NEXT
    [ok] = oks(shop.repo)
    assert (ok.loan_id, ok.old_value, ok.new_value, ok.reason) == (
        loan.id, "2026-09-11", None, "Boss allowed a payment past the 1-year date"
    )
    assert [cell.text for cell in log_cells(ok)][1:] == [
        "K-07 · Normal · U Mya", "Payment past the 1-year date", "Allowed · past since 11 Sep 2026",
        "Boss allowed a payment past the 1-year date",
    ]
    assert [e.kind for e in loan_events(shop.repo, loan.id)] == [EventKind.PAWN, EventKind.ADMIN]
    event = loan_events(shop.repo, loan.id)[-1]
    from pawnshop.ui.history import event_lines
    assert event_lines(event, TODAY) == ["Boss allowed a payment past the 1-year date (since 11 Sep 2026)"]

    c.mode_control.buttons["renew"].click()  # this payment, whichever kind
    assert c.main_button.isEnabled() and box.notice.title.text() == ALLOWED
    c.mode_control.buttons["redeem"].click()
    shop.collect()
    assert shop.repo.get_loan(loan.id).status is Status.DONE and c.allowed_past_loan is None
    history = shop.open_tab(4)
    assert any(
        "Boss allowed a payment past the 1-year date (since 11 Sep 2026)" in text for text in visible_texts(history.table)
    )
    assert not any(text.startswith("Reason: Boss allowed") for text in visible_texts(history.table))  # said once


def test_the_excel_history_says_it_once(shop, tmp_path):
    loan = past_loan(shop)
    shop.repo.allow_past_forfeit_payment(loan.id, today=TODAY, reason=s.PAST_YEAR_REASON)
    path = tmp_path / "history.xlsx"
    export.write_history(path, TODAY, day_events(shop.repo, TODAY), sample=False, now=datetime(2026, 10, 21, 21, 0))
    cells = [str(cell) for row in load_workbook(path).active.iter_rows(values_only=True) for cell in row if cell]
    assert "Boss allowed a payment past the 1-year date (since 11 Sep 2026)" in cells


def test_the_boss_allows_one_payment_on_one_loan_at_a_time(shop):
    first = past_loan(shop)
    second = past_loan(shop, code="K-08", name="Daw Hla")
    c = shop.find(first)
    allow(c)
    assert c.main_button.isEnabled()
    c = shop.find(second)  # another loan: asks again
    assert c.allowed_past_loan is None and not c.main_button.isEnabled() and c.past_year.notice.title.text() == WARNING
    c = shop.find(first)  # and back: a new payment, so again
    assert not c.main_button.isEnabled()
    allow(c)
    c.mode_control.buttons["renew"].click()
    list(c.month_buttons.buttons.values())[0].click()  # one month
    shop.collect()  # still past its date, counting from 10 Oct 2025
    loan = shop.repo.get_loan(first.id)
    assert loan.current_start_date == date(2025, 10, 10) and c.allowed_past_loan is None
    for job in shop.repo.open_write_jobs():  # the boss wrote the receipt
        shop.repo.give_back(job.id)
    c.next_customer()
    c = shop.find(loan)
    assert c.past_year.notice.title.text() == WARNING.replace("11 Sep", "11 Oct")  # the year from the renewal
    assert not c.main_button.isEnabled()  # the next payment asks again
    assert len(oks(shop.repo)) == 2


def test_sending_to_count_takes_the_allowed_payment(shop):
    loan = past_loan(shop)
    c = shop.find(loan)
    allow(c)
    c.send_button.click()
    shop.settle()
    [job] = shop.repo.waiting_count_jobs()
    assert job.loan_id == loan.id and c.allowed_past_loan is None
    c = shop.find(loan)  # waiting to be counted: that notice, not this one
    assert c.waiting_notice.isVisible() and c.past_year.isHidden()


def test_a_loan_still_inside_its_year_has_no_warning(shop):
    loan = shop.add_loan(date(2025, 10, 21), 455_000, code="K-09", name="U Mya")  # its 1-year date is today
    c = shop.find(loan)
    assert c.past_year.isHidden() and c.main_button.isEnabled() and c.send_button.isEnabled()
    shop.set_today(TODAY + timedelta(days=1))  # the day after: past it
    c.next_customer()
    c = shop.find(loan)
    assert c.past_year.isVisible() and not c.main_button.isEnabled()
    assert c.past_year.notice.title.text() == (
        "This item is past its 1-year date (since 22 Oct 2026). Tell the boss before taking money."
    )


def test_forfeited_loans_and_lost_receipts_stay_as_they_were(shop):
    forfeited = past_loan(shop)
    shop.repo.forfeit_loans([forfeited.id], today=TODAY)
    c = shop.find(forfeited)
    assert c.past_year.isHidden() and c.done_notice.isVisible() and c.collect_card.isHidden()
    lost = past_loan(shop, code="K-08", name="Daw Hla")
    shop.repo.open_lost_case(NewLostCase("Daw Hla", "Pyay Road", None, Told(), TODAY, lost.id), today=TODAY)
    c = shop.find(lost)
    assert c.past_year.isHidden() and c.lost_block.isVisible()


def test_the_ok_is_only_for_an_active_loan_past_its_date(shop):
    repo = shop.repo
    young = shop.add_loan(date(2026, 9, 10), 455_000, code="B-14")
    with pytest.raises(InvalidInput, match="not past"):
        repo.allow_past_forfeit_payment(young.id, today=TODAY, reason=s.PAST_YEAR_REASON)
    old = past_loan(shop)
    repo.forfeit_loans([old.id], today=TODAY)
    with pytest.raises(NotActive):
        repo.allow_past_forfeit_payment(old.id, today=TODAY, reason=s.PAST_YEAR_REASON)
    with pytest.raises(InvalidInput):
        repo.allow_past_forfeit_payment(past_loan(shop, code="K-08").id, today=TODAY, reason=" ")
    assert oks(repo) == []
