# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""Boss OK 0.3.0 stage 6 (25 Nov 2026): payments taken on paper while the PC was off, entered later.
Each is worked out with its own day's rules, checked against the amount written on the sheet, and
saved on that day with the boss's OK for that day; marked "Entered later from paper" in Reports,
History and Excel; in the change log. For one loan, in date order. A paper redeem adds no line to
Items to fetch (no buzz); a paper renewal or partial payment, no receipt job (the boss wrote its line
by hand). After each, the day's paper total, to check against the sheet."""
from datetime import date, datetime, timedelta

import pytest
from helpers import PASSWORD, TODAY, add_app, app_approves, visible_texts
from openpyxl import load_workbook

from pawnshop import export
from pawnshop.history import EventKind, day_events, loan_events
from pawnshop.reports import day_report
from pawnshop.repo import (
    PAPER_DAY,
    PAPER_PAYMENT,
    InvalidInput,
    LineState,
    NotAsWritten,
    PaperOutOfOrder,
    PastForfeitDate,
    Status,
    TxType,
)
from pawnshop.ui import strings as s
from pawnshop.ui.admin import log_cells
from pawnshop.ui.fast_table import cell_texts

PAWNED = date(2026, 9, 10)
PAPER = date(2026, 10, 9)  # the PC was off; TODAY is 21 Oct 2026


def ok_for(shop, day=PAPER):
    return shop.repo.allow_paper_day(day, today=TODAY, by="the password on the PC")


def paper(shop, loan, kind, day=PAPER, written=None, ok=None, **extra):
    repo = shop.repo
    current = repo.get_loan(loan.id)
    if written is None:
        written = {TxType.REDEEM: lambda: repo.quote_redeem(current, day).total,
                   TxType.RENEW: lambda: repo.quote_renew(current, day, extra["months_paid"]).total,
                   TxType.PARTIAL: lambda: repo.quote_partial(current, day, extra["principal_paid"]).total}[kind]()
    return repo.paper_payment(loan.id, kind, day=day, today=TODAY, written_total=written,
                              ok=ok if ok is not None else ok_for(shop, day), **extra)


# ============================================================== the rules


def test_a_paper_redeem_is_worked_out_with_its_own_day_and_saved_on_that_day(shop):
    repo = shop.repo
    app = add_app(shop)  # a phone is added: a redeem at the Counter would add a line to Items to fetch
    loan = shop.add_loan(PAWNED, 1_500_000, code="W-1", name="Daw Nu")
    on_paper = repo.quote_redeem(loan, PAPER).total
    today = repo.quote_redeem(loan, TODAY).total
    assert on_paper != today  # that day's rules, not today's
    ok = ok_for(shop)
    with pytest.raises(NotAsWritten) as wrong:
        paper(shop, loan, TxType.REDEEM, written=today, ok=ok)
    assert (wrong.value.written, wrong.value.total, wrong.value.day) == (today, on_paper, PAPER)
    assert repo.get_loan(loan.id).status is Status.ACTIVE  # nothing saved
    latest = repo.latest_fetch_buzz()
    result = paper(shop, loan, TxType.REDEEM, written=on_paper, ok=ok)
    t = result.transaction
    assert (t.business_date, t.total_paid, t.on_paper, t.paper_ok, t.paper_ok_by) == (
        PAPER, on_paper, True, ok, "the password on the PC")
    assert t.paper_entered_at.startswith(TODAY.isoformat())
    assert (repo.get_loan(loan.id).status, repo.get_loan(loan.id).done_date) == (Status.DONE, PAPER)
    assert repo.latest_fetch_buzz() == latest and app.call("GET", "/app/items")[1]["items"] == []  # no line, no buzz
    [row] = [e for e in repo.audit_entries() if e.what == PAPER_PAYMENT]
    assert log_cells(row)[3].text == f"Redeem of 9 Oct 2026 · {on_paper:,} Ks"
    [asked] = [e for e in repo.audit_entries() if e.what == PAPER_DAY]
    assert log_cells(asked)[3].text == "the boss's OK to enter 9 Oct 2026 (the password on the PC)"
    assert [p.id for p in repo.paper_payments_on(PAPER)] == [t.id]


def test_a_paper_renewal_or_partial_has_no_receipt_job_its_line_was_written_by_hand(shop):
    repo = shop.repo
    a = shop.add_loan(PAWNED, 1_000_000, code="W-1")
    b = shop.add_loan(PAWNED, 1_000_000, code="W-2")
    renewed = paper(shop, a, TxType.RENEW, months_paid=1)
    assert renewed.write_job is None and repo.open_jobs_for_loan(a.id) == []
    assert repo.get_loan(a.id).current_start_date == renewed.transaction.new_start_date
    assert repo.receipt_lines(a.id)[-1].state is LineState.WRITTEN
    part = paper(shop, b, TxType.PARTIAL, principal_paid=200_000)
    assert part.write_job is None and repo.get_loan(b.id).current_amount == 800_000
    assert repo.receipt_lines(b.id)[-1].state is LineState.WRITTEN


def test_paper_payments_for_one_loan_go_in_date_order_never_in_the_future(shop):
    repo = shop.repo
    loan = shop.add_loan(PAWNED, 1_000_000, code="W-1")
    later = date(2026, 10, 15)
    paper(shop, loan, TxType.RENEW, day=later, months_paid=1)
    with pytest.raises(PaperOutOfOrder) as error:  # (the order is checked first: whatever the sheet says)
        paper(shop, loan, TxType.RENEW, day=PAPER, months_paid=1, written=1)
    assert (error.value.item_code, error.value.newest, error.value.day) == ("W-1", later, PAPER)
    assert s.PAPER_OUT_OF_ORDER.format(code="W-1", newest="15 Oct 2026", date="9 Oct 2026") == (
        "Enter the older paper payments for W-1 first. It already has a payment saved on 15 Oct 2026, after 9 Oct 2026.")
    paper(shop, loan, TxType.REDEEM, day=later)  # the same day is in order
    other = shop.add_loan(PAWNED, 1_000_000, code="W-2")
    with pytest.raises(InvalidInput):
        repo.allow_paper_day(TODAY + timedelta(days=1), today=TODAY, by="x")
    with pytest.raises(InvalidInput):
        paper(shop, other, TxType.REDEEM, day=TODAY + timedelta(days=1), ok=ok_for(shop))
    repo.redeem(other.id, today=TODAY, expected_total=repo.quote_redeem(other, TODAY).total)  # at the Counter, today
    with pytest.raises(Exception):  # done now; and a paper payment never before one saved
        paper(shop, other, TxType.REDEEM, day=PAPER)


def test_the_boss_ok_is_for_that_day_and_given_today(shop):
    repo = shop.repo
    loan = shop.add_loan(PAWNED, 1_000_000, code="W-1")
    for ok in (None, ok_for(shop, date(2026, 10, 8))):  # none, or another day's
        with pytest.raises(InvalidInput):
            paper(shop, loan, TxType.REDEEM, ok=ok if ok else -1)
    ok = ok_for(shop)
    with pytest.raises(InvalidInput):  # given on another day: asked again
        repo.paper_payment(loan.id, TxType.REDEEM, day=PAPER, today=TODAY + timedelta(days=1),
                           written_total=repo.quote_redeem(loan, PAPER).total, ok=ok)


def test_past_its_1_year_date_on_that_day_it_needs_the_boss_ok_too(shop):
    repo = shop.repo
    old = shop.add_loan(date(2025, 9, 1), 300_000, code="W-2")
    with pytest.raises(PastForfeitDate):
        paper(shop, old, TxType.REDEEM)
    year_ok = repo.allow_past_forfeit_payment(old.id, today=TODAY, reason=s.PAST_YEAR_REASON)
    t = paper(shop, old, TxType.REDEEM, past_year_ok=year_ok).transaction
    assert t.on_paper and t.business_date == PAPER


def test_a_paper_payment_can_be_cancelled_on_the_day_it_was_entered(shop):
    repo = shop.repo
    loan = shop.add_loan(PAWNED, 1_000_000, code="W-1")
    t = paper(shop, loan, TxType.RENEW, months_paid=1).transaction
    found, why = repo.cancellable_payment(loan.id, TODAY)
    assert found.id == t.id and why is None
    assert repo.cancellable_payment(loan.id, TODAY + timedelta(days=1)) == (None, None)  # not the next day
    cancelled = repo.cancel_payment(t.id, today=TODAY, reason="Wrong item number")
    assert cancelled.line_written  # the boss wrote its line by hand: he crosses it out
    assert repo.get_loan(loan.id).current_start_date == PAWNED
    assert repo.paper_payments_on(PAPER) == []


# ============================================================== where it shows


def test_reports_history_and_excel_mark_it_entered_later_from_paper(shop, tmp_path):
    repo = shop.repo
    loan = shop.add_loan(PAWNED, 1_500_000, code="W-1", name="Daw Nu")
    t = paper(shop, loan, TxType.REDEEM).transaction
    line = "Entered later from paper · 21 Oct 2026 · 10:00 AM · the boss's OK: the password on the PC"
    assert s.paper_line(t) == line
    report = day_report(repo, PAPER, PAPER)
    assert [p.transaction.id for p in report.payments] == [t.id] and report.totals.total == t.total_paid  # that day's
    assert day_report(repo, TODAY, TODAY).payments == []
    screen = shop.open_tab(2)
    screen.set_day(PAPER)
    shop.settle()
    row = screen.table.rows[0]
    assert cell_texts(row.cells[0]) == ["Redeem", "From paper"] and cell_texts(row.cells[1]) == ["Daw Nu", line]
    from pawnshop.ui.history import HistoryScreen

    [redeemed] = [e for e in day_events(repo, PAPER) if e.kind is EventKind.REDEEM]
    row = HistoryScreen._row(redeemed, "10:00 AM", PAPER)
    assert cell_texts(row.cells[0]) == ["On paper"] and cell_texts(row.cells[1]) == ["Redeem", "From paper"]
    assert cell_texts(row.cells[3])[-1] == line
    row = HistoryScreen._row(redeemed, "x", None)  # every day, or the loan's history: its day
    assert cell_texts(row.cells[0]) == ["9 Oct 2026 · on paper"]
    entered = [s.change_text(c.what, c.old_value, c.new_value) for e in day_events(repo, TODAY) for c in e.changes]
    assert f"Entered later from paper: Redeem of 9 Oct 2026 · {t.total_paid:,} Ks" in entered  # on the day entered
    assert [e.kind for e in loan_events(repo, loan.id)].count(EventKind.REDEEM) == 1
    path = tmp_path / "day.xlsx"
    export.write_report(path, report, repo.all_loans(), sample=False, now=repo.now())
    sheet = load_workbook(path).active
    [cell] = [c for r in sheet.iter_rows() for c in r if c.value == "Daw Nu"]
    assert sheet.cell(row=cell.row + 1, column=1).value == "From paper"
    assert sheet.cell(row=cell.row + 1, column=2).value == line


def test_a_paper_renewal_in_history_says_its_line_was_written_by_hand(shop):
    loan = shop.add_loan(PAWNED, 1_000_000, code="W-1")
    paper(shop, loan, TxType.RENEW, months_paid=1)
    from pawnshop.ui.history import event_lines

    [renewed] = [e for e in loan_events(shop.repo, loan.id) if e.kind is EventKind.RENEW]
    assert event_lines(renewed, PAPER)[-1].endswith("· line written by hand on the receipt")


# ============================================================== the Counter's page


def open_paper(shop):
    c = shop.counter
    c.paper_button.click()
    shop.settle()
    return c.paper_page


def test_the_counter_enters_a_days_paper_payments_with_the_password(shop):
    repo = shop.repo
    a = shop.add_loan(PAWNED, 1_500_000, code="W-1", name="Daw Nu")
    b = shop.add_loan(PAWNED, 455_000, code="W-2", name="U Mya")
    page = open_paper(shop)
    assert page.isVisible() and not page.form.isEnabled()
    page.day_input.set_value(TODAY + timedelta(days=1))
    page.day_button.click()
    assert page.day_error.text() == "22 Oct 2026 is after today. Check the date on the sheet."
    page.day_input.set_value(PAPER)
    page.day_button.click()
    assert page.day_ask.isVisible()  # no phone added: the password
    page.day_password.setText(PASSWORD)
    page.day_password_button.click()
    assert page.form.isEnabled() and page.day_title.text() == "Taken on paper on 9 Oct 2026"
    assert page.day_by.text() == "The boss's OK: the password on the PC"
    assert page.day_total.text() == "Paper payments for 9 Oct: none yet"
    page.item_input.setText("w-1")
    page.find_button.click()
    assert page.loan_text.text().startswith("Daw Nu · W-1")
    page.kind.buttons[TxType.REDEEM].click()
    total = repo.quote_redeem(a, PAPER).total
    page.written_input.setText(f"{total + 5_000:,}")
    page.save_button.click()
    assert page.error.text() == (f"The sheet says {total + 5_000:,} Ks, but on 9 Oct 2026 the total for W-1 was {total:,} Ks."
                                 " Nothing was saved: check the item number, the date and the amount on the sheet.")
    page.written_input.setText(f"{total:,}")
    page.save_button.click()
    assert page.result.text() == f"Saved: W-1 · Normal · Redeem · {total:,} Ks, on 9 Oct 2026, entered later from paper."
    assert page.item_input.text() == "" and page.kind.current() is None  # ready for the next
    page.item_input.setText("W-2")
    page.find_button.click()
    page.kind.buttons[TxType.RENEW].click()
    assert page.months_row.isVisibleTo(page)
    page.save_button.click()
    assert page.error.text() == "Type the months paid, as written on the sheet."
    page.months_input.setText("1")
    renew_total = repo.quote_renew(b, PAPER, 1).total
    page.written_input.setText(f"{renew_total:,}")
    page.save_button.click()
    assert page.day_total.text() == f"Paper payments for 9 Oct: 2 · total {total + renew_total:,} Ks"
    assert page.entered.count() == 2
    # Left: the day's OK ends; the next time the boss is asked again
    page.back_button.click()
    shop.settle()
    assert shop.counter.stack.currentWidget() is shop.counter.start_page
    page = open_paper(shop)
    assert page.day is None and not page.form.isEnabled()


def test_with_a_phone_the_boss_ok_is_asked_on_it(shop):
    boss = add_app(shop)
    shop.add_loan(PAWNED, 1_500_000, code="W-1")
    page = open_paper(shop)
    page.day_input.set_value(PAPER)
    page.day_button.click()
    request = shop.phones.signin.asking()
    assert request.action == "Enter payments taken on paper on 9 Oct 2026"
    app_approves(shop.phones.signin, boss, request.id)
    page.day_ok.panel.poll()
    shop.settle()
    assert page.form.isEnabled() and page.day_by.text() == "The boss's OK: on Boss's Samsung (Boss OK app)"
    [asked] = [e for e in shop.repo.audit_entries() if e.what == PAPER_DAY]
    assert "on Boss's Samsung (Boss OK app)" in log_cells(asked)[3].text


def test_the_paper_page_fits_the_smallest_window(shop):
    shop.add_loan(PAWNED, 1_500_000, code="W-1")
    page = open_paper(shop)
    page.day_input.set_value(PAPER)
    page.day_button.click()
    page.day_password.setText(PASSWORD)
    page.day_password_button.click()
    page.kind.buttons[TxType.PARTIAL].click()
    shop.settle()
    for widget in (page.save_button, page.find_button, page.change_day_button):
        assert widget.width() >= widget.sizeHint().width(), widget
    assert "Enter payments taken on paper…" not in visible_texts(shop.window)  # the start page is behind it
