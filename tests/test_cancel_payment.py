# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""Spec 3.15 (24 Nov 2026): a redeem, renewal or partial payment of today taken on the wrong
loan is cancelled with the boss's OK. The loan is exactly as it was before; the payment stays,
crossed out, with when and why, in Reports, History and the Excel files, and in no total; the
money goes back; a redeem's item goes back in its box (Boss OK: Put back); a renewal's or
partial payment's receipt job closes, or its written line is crossed out by the boss."""
import json
from dataclasses import replace
from datetime import date, timedelta

import pytest
from helpers import PASSWORD, TODAY, add_app, app_approves
from openpyxl import load_workbook

from pawnshop import closing, export, live_copy
from pawnshop.history import EventKind, loan_events
from pawnshop.live_copy import Mirror
from pawnshop.reports import day_report
from pawnshop.repo import (
    CANCELLED_BEFORE_WRITTEN,
    CANT_CANCEL_LOST,
    PAYMENT_CANCELLED,
    InvalidInput,
    LineState,
    NewLostCase,
    Status,
    Told,
    TxType,
)
from pawnshop.ui import strings as s
from pawnshop.ui.admin import log_cells
from pawnshop.ui.fast_table import cell_texts

PAWNED = date(2026, 9, 10)


def same_loan(a, b):
    """The loan as it was: everything but the moment it was last written."""
    return replace(a, updated_at="") == replace(b, updated_at="")


def redeem(shop, loan, day=TODAY):
    repo = shop.repo
    return repo.redeem(loan.id, today=day, expected_total=repo.quote_redeem(repo.get_loan(loan.id), day).total)


def renew(shop, loan, day=TODAY):
    repo = shop.repo
    return repo.renew(loan.id, today=day, months_paid=1,
                      expected_total=repo.quote_renew(repo.get_loan(loan.id), day, 1).total)


def partial(shop, loan, day=TODAY, paid=100_000):
    repo = shop.repo
    return repo.partial_payment(loan.id, today=day, principal_paid=paid,
                                expected_total=repo.quote_partial(repo.get_loan(loan.id), day, paid).total)


# ============================================================== the records


def test_a_redeem_on_the_wrong_loan_is_cancelled_and_the_loan_is_exactly_as_before(shop):
    repo = shop.repo
    add_app(shop)  # a phone: the item comes out on Items to fetch
    b = shop.add_loan(PAWNED, 1_500_000, code="W-1", name="Daw Nu")
    before = repo.get_loan(b.id)
    done = redeem(shop, b)
    assert repo.get_loan(b.id).status is Status.DONE
    cancelled = repo.cancel_payment(done.transaction.id, today=TODAY, reason="Wrong receipt: she wanted W-2")
    assert same_loan(repo.get_loan(b.id), before)  # Active, the same date and amount, as if nothing happened
    tx = repo.get_transaction(done.transaction.id)
    assert tx.cancelled and tx.cancel_reason == "Wrong receipt: she wanted W-2" and tx.cancelled_at == "2026-10-21 10:00:00"
    assert (cancelled.give_back, cancelled.put_back, cancelled.line_written) == (done.transaction.total_paid, True, False)
    [item] = repo.fetch_items(TODAY)
    assert item.state == "cancelled" and item.done_at is None  # red on the phones: Cancelled · put it back
    [row] = [e for e in repo.audit_entries() if e.what == PAYMENT_CANCELLED]
    assert row.loan_id == b.id and row.reason == "Wrong receipt: she wanted W-2"
    assert [c.text for c in log_cells(row)[2:]] == [
        "Payment cancelled (wrong loan)",
        f"Redeem of {done.transaction.total_paid:,} Ks cancelled: given back to the customer; the item goes back in its box",
        "Wrong receipt: she wanted W-2",
    ]
    again = redeem(shop, b)  # it can be redeemed again later, as any active loan
    assert again.transaction.id != done.transaction.id


def test_a_cancelled_redeem_opens_the_receipt_jobs_it_closed_again(shop):
    repo = shop.repo
    b = shop.add_loan(PAWNED, 455_000, code="W-1")
    renew(shop, b, TODAY - timedelta(days=1))  # yesterday: the receipt went to the boss, not written yet
    [job] = repo.open_jobs_for_loan(b.id)
    done = redeem(shop, b)  # today, with the receipt still with the boss (the screen warns)
    assert repo.open_jobs_for_loan(b.id) == []
    repo.cancel_payment(done.transaction.id, today=TODAY, reason="Wrong loan")
    assert [j.id for j in repo.open_jobs_for_loan(b.id)] == [job.id]
    assert repo.get_write_job(job.id).close_reason is None


def test_a_renewal_or_partial_payment_is_put_back_and_its_receipt_line_too(shop):
    repo = shop.repo
    a = shop.add_loan(PAWNED, 455_000, code="W-1")
    b = shop.add_loan(PAWNED, 800_000, code="W-2")
    before_a, before_b = repo.get_loan(a.id), repo.get_loan(b.id)
    # The boss hadn't written the new line: the receipt job closes, the line is never on the receipt
    renewed = renew(shop, a)
    done = repo.cancel_payment(renewed.transaction.id, today=TODAY, reason="Wrong receipt")
    assert same_loan(repo.get_loan(a.id), before_a) and not done.line_written
    job = repo.get_write_job(renewed.write_job.id)
    assert job.given_back_at is not None and job.close_reason == f"{CANCELLED_BEFORE_WRITTEN}: Wrong receipt"
    assert [line.type for line in repo.receipt_lines(a.id)] == [TxType.PAWN]
    assert repo.later_lines().get(a.id) is None  # Lost receipts' matching leaves it out too
    # He had written it already: he crosses it out
    paid = partial(shop, b)
    repo.give_back(paid.write_job.id)
    assert repo.get_loan(b.id).current_amount == 700_000
    done = repo.cancel_payment(paid.transaction.id, today=TODAY, reason="Wrong receipt")
    assert same_loan(repo.get_loan(b.id), before_b) and done.line_written and done.give_back == paid.transaction.total_paid
    assert [line.state for line in repo.receipt_lines(b.id)] == [LineState.WRITTEN, LineState.CROSSED_OUT]


def test_only_todays_newest_payment_once_never_a_lost_receipts_redeem(shop):
    repo = shop.repo
    a = shop.add_loan(PAWNED, 455_000, code="W-1")
    yesterday = renew(shop, a, TODAY - timedelta(days=1))
    assert repo.cancellable_payment(a.id, TODAY) == (None, None)  # nothing of today
    with pytest.raises(InvalidInput):
        repo.cancel_payment(yesterday.transaction.id, today=TODAY, reason="x")
    b = shop.add_loan(PAWNED, 800_000, code="W-2")
    first = partial(shop, b)
    repo.give_back(first.write_job.id)
    second = partial(shop, b, paid=50_000)
    assert repo.cancellable_payment(b.id, TODAY)[0].id == second.transaction.id
    with pytest.raises(InvalidInput, match="newest"):
        repo.cancel_payment(first.transaction.id, today=TODAY, reason="x")
    repo.cancel_payment(second.transaction.id, today=TODAY, reason="x")
    with pytest.raises(InvalidInput, match="already"):
        repo.cancel_payment(second.transaction.id, today=TODAY, reason="x")
    assert repo.cancellable_payment(b.id, TODAY)[0].id == first.transaction.id  # then the one before it
    with pytest.raises(InvalidInput):  # the next day: too late
        repo.cancel_payment(first.transaction.id, today=TODAY + timedelta(days=1), reason="x")
    # A redeem without the receipt (a lost-receipt case): Admin
    c = shop.add_loan(PAWNED, 300_000, code="W-3")
    case = repo.open_lost_case(NewLostCase("U Aung Kyaw", "Bogyoke Road", None, Told(), TODAY + timedelta(days=7),
                                           c.id, None), today=TODAY)
    lost = repo.redeem_without_receipt(case.id, today=TODAY, proof_checked=True,
                                       expected_total=repo.quote_redeem(repo.get_loan(c.id), TODAY).total)
    assert repo.cancellable_payment(c.id, TODAY) == (None, CANT_CANCEL_LOST) and "Admin" in CANT_CANCEL_LOST
    with pytest.raises(InvalidInput):
        repo.cancel_payment(lost.transaction.id, today=TODAY, reason="x")
    with pytest.raises(InvalidInput):  # a reason is needed
        repo.cancel_payment(first.transaction.id, today=TODAY, reason="  ")


def test_a_counted_redeem_cancels_the_same_way(shop):
    repo = shop.repo
    add_app(shop)
    b = shop.add_loan(PAWNED, 1_500_000, code="W-1")
    before = repo.get_loan(b.id)
    job = repo.send_to_count(b.id, TxType.REDEEM, today=TODAY,
                             expected_total=repo.quote_redeem(repo.get_loan(b.id), TODAY).total)
    counted = repo.count_job_counted(job.id)
    repo.cancel_payment(counted.transaction.id, today=TODAY, reason="Wrong loan")
    assert same_loan(repo.get_loan(b.id), before)
    [item] = repo.fetch_items(TODAY)
    assert item.state == "cancelled"


# ============================================================== Reports, History, Excel, the closing summary


def test_reports_history_and_excel_keep_it_crossed_out_and_in_no_total(shop, tmp_path):
    repo = shop.repo
    a = shop.add_loan(PAWNED, 455_000, code="W-1", name="Daw Nu")
    b = shop.add_loan(PAWNED, 1_500_000, code="W-2", name="Daw Nu")
    wrong = redeem(shop, b)
    repo.cancel_payment(wrong.transaction.id, today=TODAY, reason="Wrong receipt")
    right = redeem(shop, a)
    report = day_report(repo, TODAY, TODAY)
    assert [p.transaction.id for p in report.payments] == [wrong.transaction.id, right.transaction.id]  # never hidden
    assert report.totals.total == right.transaction.total_paid and report.totals.count == 1
    assert report.count(TxType.REDEEM) == 1
    figures = closing.figures(repo, TODAY)  # the closing summary follows Reports
    assert (figures.collected, figures.items_out) == (right.transaction.total_paid, 1)
    # Reports on screen
    screen = shop.open_tab(2)
    screen.set_day(TODAY)
    shop.settle()
    rows = screen.table.rows
    struck = [cell_texts(c) for c in rows[0].cells]
    assert struck[0] == ["Redeem", "Cancelled"] and struck[1] == ["Daw Nu", "Cancelled at 10:00 AM · Wrong receipt"]
    assert all(getattr(c, "role", "cellStruck") in ("cellStruck", "cellNone", "cellDots")
               for c in rows[0].cells[2:] if hasattr(c, "role"))
    assert cell_texts(rows[-1].cells[-1]) == [f"{right.transaction.total_paid:,}"]  # the totals row: the one that stands
    # History: the redeem crossed out, with when and why; the cancel itself as a change
    events = loan_events(repo, b.id)
    [redeemed] = [e for e in events if e.kind is EventKind.REDEEM]
    assert redeemed.transaction.cancelled
    assert any(e.kind is EventKind.ADMIN and any(c.what == PAYMENT_CANCELLED for c in e.changes) for e in events)
    from pawnshop.ui.history import HistoryScreen

    row = HistoryScreen._row(redeemed, "10:00 AM", TODAY)
    assert cell_texts(row.cells[1]) == ["Redeem", "Cancelled"]
    assert cell_texts(row.cells[3])[-1] == "Cancelled at 10:00 AM · Wrong receipt"
    assert row.cells[4].role == "cellStruck"
    # Excel: crossed out, and when and why under it
    path = tmp_path / "day.xlsx"
    export.write_report(path, report, repo.all_loans(), sample=False, now=repo.now())
    sheet = load_workbook(path).active
    [cell] = [c for r in sheet.iter_rows() for c in r if c.value == "Daw Nu" and c.font.strike]
    note = sheet.cell(row=cell.row + 1, column=2).value
    assert note == "Cancelled at 10:00 AM · Wrong receipt"


def test_the_phones_see_the_item_go_back_and_their_copies_follow(shop):
    app = add_app(shop)  # the boss's approval phone: Items to fetch, Today
    backup = add_app(shop, "Shop phone", kind="backup")  # the shop's backup phone: the copy
    repo = shop.repo
    b = shop.add_loan(PAWNED, 1_500_000, code="W-1")
    mirror = Mirror.from_full(backup.call("GET", "/app/copy/full?reason=first", raw=True)[1])
    done = redeem(shop, b)
    repo.cancel_payment(done.transaction.id, today=TODAY, reason="Wrong loan")
    [line] = [x for x in app.call("GET", "/app/items")[1]["items"] if x["code"] == "W-1"]
    assert line["state"] == "cancelled"  # Boss OK: Cancelled · put it back, with Put back
    while True:
        status, answer = backup.call("GET", f"/app/copy/changes?after={mirror.change}&generation={mirror.generation}")
        assert mirror.apply(answer)
        if answer["to"] == answer["latest"]:
            break
    assert mirror.fingerprint() == live_copy.fingerprint(repo.conn)
    assert mirror.conn.execute("SELECT cancelled_at FROM transactions WHERE id = ?",
                               (done.transaction.id,)).fetchone()[0] is not None
    today = app.call("GET", "/app/today")[1]
    assert today["collected"] in ("", "0")  # the Today page follows Reports


# ============================================================== the Counter


def test_the_counter_cancels_todays_redeem_with_the_password_when_no_phone_is_added(shop):
    b = shop.add_loan(PAWNED, 1_500_000, code="W-1", name="Daw Nu")
    done = redeem(shop, b)
    total = f"{done.transaction.total_paid:,}"
    c = shop.find(b)
    box = c.cancel_box
    assert box.isVisible() and box.today_line.text() == f"Redeemed today at 10:00 AM · {total} Ks"
    assert box.open_button.text() == "Cancel this redeem…"
    box.open_button.click()
    assert box.question.text() == "Cancel the redeem of W-1 · Normal?"
    assert box.password_holder.isVisible()  # no phone added: the password
    box.yes_button.click()
    assert box.error.text() == "Say why it is cancelled."
    box.reason.setText("Wrong receipt: she wanted her other loan")
    box.password.setText("wrong")
    box.yes_button.click()
    assert box.error.text() == "That is not the password. Try again."
    assert shop.repo.get_loan(b.id).status is Status.DONE
    box.password.setText(PASSWORD)
    box.yes_button.click()
    shop.settle()
    assert shop.repo.get_loan(b.id).status is Status.ACTIVE
    assert c.cancelled_note.isVisible() and c.cancelled_note.title.text() == "The redeem of W-1 · Normal is cancelled."
    text = c.cancelled_note.body.text()
    assert f"Give back {total} Ks, or use it for the customer's other loan. Give receipt W-1 · Normal back" in text
    assert "Item W-1 · Normal goes back in its box." in text
    cleared_for_the_next_customer(shop, c)


def test_the_counter_asks_the_boss_on_his_phone_once_one_is_added(shop):
    app = add_app(shop)
    b = shop.add_loan(PAWNED, 455_000, code="W-1")
    renewed = renew(shop, b)
    shop.repo.give_back(renewed.write_job.id)  # he wrote the line already
    c = shop.find(b)
    box = c.cancel_box
    assert box.today_line.text().startswith("Renewed today at 10:00 AM")
    box.open_button.click()
    assert not box.password_holder.isVisible()
    box.reason.setText("Wrong receipt")
    box.yes_button.click()
    request = shop.phones.signin.asking()
    assert request.action == f"Cancel a renewal · W-1 · Normal · {renewed.transaction.total_paid:,} Ks · Wrong receipt"
    assert shop.repo.get_transaction(renewed.transaction.id).cancelled is False
    app_approves(shop.phones.signin, app, request.id)
    box.boss_ok.panel.poll()
    shop.settle()
    assert shop.repo.get_transaction(renewed.transaction.id).cancelled
    assert "The boss crosses out the new line on receipt W-1 · Normal" in c.cancelled_note.body.text()
    cleared_for_the_next_customer(shop, c)


def cleared_for_the_next_customer(shop, c):
    """After a cancel: only the green box with what to do now; the rest cleared as Next customer
    does, so the loan (Active again) isn't left open, ready to be collected again by mistake."""
    assert c.loan is None and c.stack.currentWidget() is c.start_page
    assert c.result_cards == [] and c.date_input.value() is None
    assert c.cancelled_note.isVisible()
    c.next_customer()
    assert not c.cancelled_note.isVisible()


def test_a_cancelled_partial_payment_clears_the_counter_too(shop):
    b = shop.add_loan(PAWNED, 800_000, code="W-1")
    partial(shop, b)
    c = shop.find(b)
    box = c.cancel_box
    assert box.today_line.text().startswith("Partial payment today at 10:00 AM")
    box.open_button.click()
    box.reason.setText("Wrong receipt")
    box.password.setText(PASSWORD)
    box.yes_button.click()
    shop.settle()
    assert shop.repo.get_loan(b.id).current_amount == 800_000
    assert c.cancelled_note.title.text() == "The partial payment on W-1 · Normal is cancelled."
    cleared_for_the_next_customer(shop, c)


def test_the_counter_says_why_a_payment_cant_be_cancelled(shop):
    repo = shop.repo
    c_loan = shop.add_loan(PAWNED, 300_000, code="W-1")
    case = repo.open_lost_case(NewLostCase("U Aung Kyaw", "Bogyoke Road", None, Told(), TODAY + timedelta(days=7),
                                           c_loan.id, None), today=TODAY)
    repo.redeem_without_receipt(case.id, today=TODAY, proof_checked=True,
                                expected_total=repo.quote_redeem(repo.get_loan(c_loan.id), TODAY).total)
    c = shop.find(c_loan)
    assert not c.cancel_box.open_button.isVisible()
    assert c.cancel_box.why_not.text().startswith("Today's payment can't be cancelled here: it was redeemed without the receipt")


def test_the_change_log_text_survives_odd_values():
    assert s.cancel_log_text("renew", json.dumps({"total": 45000, "line_written": True})) == (
        "Renew of 45,000 Ks cancelled: given back to the customer; the boss crosses out its line on the receipt")
    assert s.cancel_log_text(None, "not json").startswith(" of 0 Ks cancelled")
