# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""Counting the money while serving the next customer (spec 3.12)."""
import sqlite3
from datetime import date, datetime
from decimal import Decimal

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QMessageBox

from helpers import TODAY, fully_visible, visible_texts
from pawnshop import db, reports
from pawnshop.repo import (
    CaseStatus,
    CountStatus,
    InvalidInput,
    ItemType,
    NewLoan,
    NewLostCase,
    NotActive,
    QuoteChanged,
    ReceiptWithBoss,
    ReportedLost,
    Repo,
    Status,
    Told,
    TxType,
    WaitingToBeCounted,
)
from pawnshop.ui.main_window import MIN_HEIGHT

START = date(2026, 9, 10)  # 2 months owed on TODAY, 21 Oct 2026
REDEEM_TOTAL, RENEW_TOTAL = 482_500, 13_500  # 455,000 at 3%: all 2 months and the loan; 1 month's interest
PARTIAL_TOTAL = 82_500  # 2 months' interest and 55,000 of the loan


@pytest.fixture
def repo(tmp_path):
    conn = db.connect(tmp_path / "pawnshop.db")
    yield Repo(conn, now=lambda: datetime(2026, 10, 21, 10, 0))
    conn.close()


def add_loan(repo, code="B-14", amount=455_000, item_type=ItemType.NORMAL, day=START):
    [loan] = repo.add_loans(
        [NewLoan(day, code, "U Kyaw Min", "12 Bogyoke Road", amount, "Gold necklace", item_type)]
    )
    return loan


def send_redeem(repo, loan, today=TODAY, total=REDEEM_TOTAL):
    return repo.send_to_count(loan.id, TxType.REDEEM, today=today, expected_total=total)


def send_renew(repo, loan, months=1, total=RENEW_TOTAL):
    return repo.send_to_count(loan.id, TxType.RENEW, today=TODAY, months_paid=Decimal(months), expected_total=total)


def send_partial(repo, loan, paid=55_000, total=PARTIAL_TOTAL):
    return repo.send_to_count(loan.id, TxType.PARTIAL, today=TODAY, principal_paid=paid, expected_total=total)


# ============================================================== sending


def test_sending_saves_nothing_but_the_job(repo):
    loan = add_loan(repo, item_type=ItemType.SMALL_BOX)
    before = repo.transactions_for_loan(loan.id)
    job = send_redeem(repo, loan)
    assert repo.transactions_for_loan(loan.id) == before
    assert repo.open_write_jobs() == []
    fresh = repo.get_loan(loan.id)
    assert (fresh.status, fresh.current_amount, fresh.current_start_date) == (Status.ACTIVE, 455_000, START)
    # It holds the action, the customer, the item and the exact amount.
    assert (job.type, job.customer_name, job.item_code, job.item_type, job.total) == (
        TxType.REDEEM, "U Kyaw Min", "B-14", ItemType.SMALL_BOX, REDEEM_TOTAL,
    )
    assert (job.job_date, job.job_number, job.status) == (TODAY, 1, CountStatus.WAITING)
    assert repo.waiting_count_jobs() == [job]


def test_count_numbers_run_daily_and_are_separate_from_the_boss_receipts(repo):
    first, second, third = (add_loan(repo, code) for code in ("B-1", "B-2", "B-3"))
    repo.renew(first.id, today=TODAY, months_paid=1, expected_total=RENEW_TOTAL)  # the boss's No. 1
    assert send_redeem(repo, second).job_number == 1
    job = send_redeem(repo, third)
    assert job.job_number == 2
    tomorrow = date(2026, 10, 22)
    assert repo.open_write_jobs()[0].job_number == 1

    # A cancelled job's number is not given again that day; the next day starts at 1.
    repo.cancel_count_job(job.id)
    total = repo.quote_redeem(third, TODAY).total
    assert send_redeem(repo, third, total=total).job_number == 3
    fourth = add_loan(repo, "B-4")
    assert send_redeem(repo, fourth, tomorrow, repo.quote_redeem(fourth, tomorrow).total).job_number == 1


def test_the_amount_must_be_the_one_on_the_screen(repo):
    loan = add_loan(repo)
    with pytest.raises(QuoteChanged):
        send_redeem(repo, loan, total=1)
    assert repo.waiting_count_jobs() == []


def test_a_job_can_only_be_a_redeem_renew_or_partial(repo):
    loan = add_loan(repo)
    with pytest.raises(InvalidInput):
        repo.send_to_count(loan.id, TxType.FORFEIT, today=TODAY, expected_total=REDEEM_TOTAL)


# ============================================================== counted


def figures(transaction):
    t = transaction
    return (
        t.type, t.business_date, t.months_owed, t.months_paid, t.rate_used, t.interest_exact_x100,
        t.interest_collected, t.rounding_diff_x100, t.principal_paid, t.total_paid, t.new_amount, t.new_start_date,
    )


def loan_figures(loan):
    return (
        loan.current_amount, loan.current_rate, loan.current_start_date, loan.forfeit_from_date, loan.status,
        loan.done_date, loan.has_open_job,
    )


@pytest.mark.parametrize("action", ["redeem", "renew", "partial"])
def test_counted_saves_exactly_what_collect_would_have(repo, action):
    collected, counted = add_loan(repo, "B-1"), add_loan(repo, "B-2")
    if action == "redeem":
        direct = repo.redeem(collected.id, today=TODAY, expected_total=REDEEM_TOTAL)
        job = send_redeem(repo, counted)
    elif action == "renew":
        direct = repo.renew(collected.id, today=TODAY, months_paid=1, expected_total=RENEW_TOTAL)
        job = send_renew(repo, counted)
    else:
        direct = repo.partial_payment(collected.id, today=TODAY, principal_paid=55_000, expected_total=PARTIAL_TOTAL)
        job = send_partial(repo, counted)
    result = repo.count_job_counted(job.id)
    assert figures(result.transaction) == figures(direct.transaction)
    assert loan_figures(repo.get_loan(counted.id)) == loan_figures(repo.get_loan(collected.id))
    closed = repo.get_count_job(job.id)
    assert (closed.status, closed.transaction_id) == (CountStatus.COUNTED, result.transaction.id)
    assert repo.get_loan(counted.id).count_number is None
    assert repo.waiting_count_jobs() == []


@pytest.mark.parametrize("send", [send_renew, send_partial])
def test_the_boss_receipt_job_is_made_when_counted_not_when_sent(repo, send):
    loan = add_loan(repo)
    job = send(repo, loan)
    assert repo.open_write_jobs() == []
    assert not repo.get_loan(loan.id).has_open_job
    assert [line.state for line in repo.receipt_lines(loan.id)] == ["written"]  # no new line yet
    result = repo.count_job_counted(job.id)
    assert repo.open_write_jobs() == [result.write_job]
    assert result.write_job.job_number == 1
    assert repo.receipt_lines(loan.id)[-1].state == "waiting"


def test_counted_after_midnight_is_saved_on_the_day_it_was_sent(repo):
    """On 20 Oct: 1½ months owed. On 21 Oct it would be 2 months, and 7,000 Ks more."""
    loan = add_loan(repo)
    sent_on = date(2026, 10, 20)
    job = send_redeem(repo, loan, sent_on, 475_500)
    result = repo.count_job_counted(job.id)  # whatever the clock says now
    assert result.transaction.business_date == sent_on
    assert result.transaction.total_paid == 475_500
    assert result.transaction.months_paid == Decimal("1.5")
    assert repo.get_loan(loan.id).done_date == sent_on
    assert [p.transaction.total_paid for p in repo.payments_on(sent_on)] == [475_500]
    assert repo.payments_on(TODAY) == []


def test_a_partial_payment_keeps_the_rate_picked_when_it_was_sent(repo):
    loan = add_loan(repo, amount=2_400_000)  # 2.5%
    job = send_partial(repo, loan, 500_000, repo.quote_partial(loan, TODAY, 500_000).total)
    assert job.new_rate == Decimal("3")  # 1,900,000
    repo.set_rates(Decimal("4"), Decimal("2.5"), 2_000_000, "Rates went up")
    repo.count_job_counted(job.id)
    assert repo.get_loan(loan.id).current_rate == Decimal("3")


def test_a_job_is_counted_or_cancelled_once(repo):
    loan = add_loan(repo)
    job = send_redeem(repo, loan)
    repo.count_job_counted(job.id)
    for close in (repo.count_job_counted, repo.cancel_count_job):
        with pytest.raises(InvalidInput):
            close(job.id)
    assert len(repo.payments_on(TODAY)) == 1


def test_redeem_while_the_receipt_is_with_the_boss_closes_its_job_when_counted(repo):
    loan = add_loan(repo)
    job = repo.renew(loan.id, today=TODAY, months_paid=1, expected_total=RENEW_TOTAL).write_job
    fresh = repo.get_loan(loan.id)
    total = repo.quote_redeem(fresh, TODAY).total
    count = send_redeem(repo, fresh, total=total)
    assert repo.open_write_jobs() == [job]  # still with the boss until the money is counted
    result = repo.count_job_counted(count.id)
    assert [closed.id for closed in result.closed_jobs] == [job.id]
    assert repo.open_write_jobs() == []


def test_cancel_saves_nothing_and_the_loan_can_be_paid_again(repo):
    loan = add_loan(repo)
    job = send_redeem(repo, loan)
    assert repo.cancel_count_job(job.id).status is CountStatus.CANCELLED
    assert repo.waiting_count_jobs() == []
    assert repo.get_loan(loan.id).count_number is None
    assert [t.type for t in repo.transactions_for_loan(loan.id)] == [TxType.PAWN]
    repo.redeem(loan.id, today=TODAY, expected_total=REDEEM_TOTAL)
    assert repo.get_loan(loan.id).status is Status.DONE


# ============================================================== while waiting


def test_while_waiting_the_loan_cant_be_paid_or_changed(repo):
    loan = add_loan(repo, "B-1")
    send_renew(repo, add_loan(repo, "B-2"))  # so this one is Count 2
    send_redeem(repo, loan)
    fresh = repo.get_loan(loan.id)
    assert fresh.count_number == 2

    refused = [
        lambda: repo.redeem(loan.id, today=TODAY, expected_total=REDEEM_TOTAL),
        lambda: repo.renew(loan.id, today=TODAY, months_paid=1, expected_total=RENEW_TOTAL),
        lambda: repo.partial_payment(loan.id, today=TODAY, principal_paid=55_000, expected_total=PARTIAL_TOTAL),
        lambda: send_redeem(repo, loan),
        lambda: repo.set_special_rate(loan.id, True),
        lambda: repo.update_loan(loan.id, {"current_amount": 400_000}, "Typed wrong"),
        lambda: repo.open_lost_case(NewLostCase("U Kyaw Min", "Road", None, Told(), TODAY, loan.id), today=TODAY),
    ]
    for action in refused:
        with pytest.raises(WaitingToBeCounted) as caught:
            action()
        assert caught.value.number == 2
    assert repo.get_loan(loan.id) == fresh
    assert [t.type for t in repo.transactions_for_loan(loan.id)] == [TxType.PAWN]
    assert len(repo.lost_cases()) == 0  # nothing of the refused case was kept


def test_while_waiting_it_cant_be_forfeited(repo):
    old = add_loan(repo, "K-1", day=date(2025, 9, 1))
    total = repo.quote_redeem(old, TODAY).total
    ok = repo.allow_past_forfeit_payment(old.id, today=TODAY, reason="Boss allowed a payment past the 1-year date")
    repo.send_to_count(old.id, TxType.REDEEM, today=TODAY, expected_total=total, past_year_ok=ok)
    with pytest.raises(WaitingToBeCounted):
        repo.forfeit_loans([old.id], today=TODAY)
    assert repo.get_loan(old.id).status is Status.ACTIVE


def test_the_database_allows_one_waiting_job_for_a_loan(repo):
    loan = add_loan(repo)
    send_redeem(repo, loan)
    with pytest.raises(sqlite3.IntegrityError):
        repo.conn.execute(
            "INSERT INTO count_jobs (loan_id, job_date, job_number, type, total, customer_name, item_code,"
            " item_type, created_at) VALUES (?, ?, 9, 'redeem', 1, 'A', 'B', 'normal', 'now')",
            (loan.id, TODAY.isoformat()),
        )


def test_what_collect_refuses_can_t_be_sent_either(repo):
    closed = add_loan(repo, "B-1")
    repo.redeem(closed.id, today=TODAY, expected_total=REDEEM_TOTAL)
    with pytest.raises(NotActive):
        send_redeem(repo, closed)

    lost = add_loan(repo, "B-2")
    repo.open_lost_case(NewLostCase("U Kyaw Min", "Road", None, Told(), TODAY, lost.id), today=TODAY)
    with pytest.raises(ReportedLost):
        send_redeem(repo, lost)

    with_boss = add_loan(repo, "B-3")
    repo.renew(with_boss.id, today=TODAY, months_paid=1, expected_total=RENEW_TOTAL)
    fresh = repo.get_loan(with_boss.id)
    with pytest.raises(ReceiptWithBoss):
        send_partial(repo, fresh, 55_000, repo.quote_partial(fresh, TODAY, 55_000).total)
    assert repo.waiting_count_jobs() == []


def test_only_counted_payments_are_in_the_day_report(repo):
    loan = add_loan(repo)
    job = send_redeem(repo, loan)
    report = reports.day_report(repo, TODAY, TODAY)
    assert report.totals.total == 0 and report.payments == []
    repo.count_job_counted(job.id)
    report = reports.day_report(repo, TODAY, TODAY)
    assert report.totals.total == REDEEM_TOTAL and len(report.payments) == 1


def test_a_cancelled_job_is_never_in_the_day_report(repo):
    job = send_redeem(repo, add_loan(repo))
    repo.cancel_count_job(job.id)
    assert reports.day_report(repo, TODAY, TODAY).payments == []


def test_waiting_jobs_are_still_there_after_a_restart(tmp_path):
    path = tmp_path / "pawnshop.db"
    conn = db.connect(path)
    repo = Repo(conn)
    job = send_redeem(repo, add_loan(repo))
    conn.close()
    conn = db.connect(path)
    assert Repo(conn).waiting_count_jobs() == [job]
    conn.close()


def test_a_database_from_before_this_version_is_upgraded(tmp_path):
    path = tmp_path / "pawnshop.db"
    conn = db.connect(path)
    repo = Repo(conn)
    add_loan(repo)
    db.drop_copy_triggers(conn)  # the phones' copy (migration 18) goes with its table
    for statement in (
        "DROP TABLE count_jobs", "DROP INDEX idx_loans_special", "ALTER TABLE loans DROP COLUMN special_rate",
        "DROP INDEX idx_loans_code_order", "DROP INDEX idx_transactions_code_order",
        "ALTER TABLE transactions DROP COLUMN snap_special_rate", "ALTER TABLE lost_cases DROP COLUMN item_note",
        "DROP INDEX uq_transactions_past_year_ok", "ALTER TABLE transactions DROP COLUMN past_year_ok",
        "DROP INDEX idx_transactions_lent", "ALTER TABLE transactions DROP COLUMN money_given",
        "ALTER TABLE transactions DROP COLUMN new_rate", "ALTER TABLE transactions DROP COLUMN undo",
        "DROP TABLE cancelled_receipt_numbers", "DROP TABLE fetch_items",
        "DROP TABLE closing_summary_phones", "DROP TABLE closing_summaries", "DROP TABLE copy_changes", "DROP TABLE copy_phones",
        "ALTER TABLE transactions DROP COLUMN paper_entered_at", "ALTER TABLE transactions DROP COLUMN paper_ok",
        "ALTER TABLE transactions DROP COLUMN paper_ok_by",
        "ALTER TABLE transactions DROP COLUMN cancelled_at", "ALTER TABLE transactions DROP COLUMN cancel_reason",
        "UPDATE settings SET value = '6' WHERE key = 'schema_version'",
    ):
        conn.execute(statement)
    conn.close()

    conn = db.connect(path)
    repo = Repo(conn)
    assert db.schema_version(conn) == db.SCHEMA_VERSION
    [loan] = repo.all_loans()
    assert (loan.item_code, loan.special_rate, loan.count_number) == ("B-14", False, None)
    assert send_redeem(repo, loan).job_number == 1
    conn.close()


# ============================================================== the Counter


def send_on_screen(shop, loan, mode="redeem"):
    c = shop.find(loan)
    c.mode_control.buttons[mode].click()
    shop.settle()
    if mode == "partial":
        QTest.keyClicks(c.payoff_input, "55000")
        shop.settle()
    c.send_button.click()
    shop.settle()
    return c


def test_the_item_number_shows_as_soon_as_the_loan_is_picked(shop):
    """11 Dec 2026 (Thant): the item number shows on the Counter as soon as the customer's loan is
    picked, in every action, and in the boss's OK asked on the screen, as his phone has it (from
    24 Nov to 11 Dec it showed only once the money was collected). Then "Fetch the item", big."""
    from helpers import add_app

    app = add_app(shop)
    [loan] = shop.repo.add_loans(
        [NewLoan(START, "W-1", "U Kyaw Min", "12 Bogyoke Road", 455_000, "Necklace", ItemType.SMALL_BOX)]
    )
    [old] = shop.repo.add_loans(  # past its 1-year date: the boss's OK is asked first
        [NewLoan(date(2025, 9, 1), "W-2", "Daw Mya", "Pyay Road", 300_000, "Ring", ItemType.NORMAL)]
    )
    c = shop.find(loan)
    for mode in ("redeem", "renew", "partial", "add_money"):
        c.mode_control.buttons[mode].click()
        shop.settle()
        assert c.item_band.isVisible() and fully_visible(shop.window, c.item_code), mode
        assert (c.item_caption.text(), c.item_code.text()) == ("Item", "W-1 · ဘူး"), mode
        assert "appears" not in c.next_text.text(), mode  # no sentence says it comes later (12 Dec 2026)
    c.mode_control.buttons["redeem"].click()
    shop.settle()
    assert c.next_text.text() == "Take the receipt back. The loan is marked Done, then fetch the item."
    c.special_switch.click()  # the special rate: the boss's OK
    shop.settle()
    assert "W-1" in shop.phones.signin.asking().action  # his phone has it, as before
    assert any("W-1" in text and "U Kyaw Min" in text for text in visible_texts(c.special_ok.panel))  # the PC too
    shop.phones.signin.cancel_all()
    c = shop.find(old)
    assert c.item_band.isVisible() and c.item_code.text() == "W-2 · ပုံမှန်"
    c.past_year.allow_button.click()
    shop.settle()
    assert "W-2" in shop.phones.signin.asking().action
    assert any("W-2" in text for text in visible_texts(c.past_year.boss_ok.panel))
    shop.phones.signin.cancel_all()
    c = shop.find(loan)
    shop.collect()  # the money is collected: "Fetch the item", big, as before
    assert c.result_big.text() == "W-1 · ဘူး" and fully_visible(shop.window, c.result_big)
    c.next_customer()
    c = shop.find(loan)  # done: the closed loan shows its item
    assert c.item_band.isVisible() and c.item_code.text() == "W-1 · ဘူး" and c.item_caption.text() == "Item"
    assert app


def test_money_to_count_shows_the_item_number_from_send_to_count(shop):
    """11 Dec 2026 (Thant): the Money to count card shows the item number from Send to count (from
    24 Nov to 11 Dec only after Counted ✓); the boss's approval phone has it then too, as before."""
    from helpers import add_app

    app = add_app(shop)
    [loan] = shop.repo.add_loans(
        [NewLoan(START, "W-1", "U Kyaw Min", "12 Bogyoke Road", 455_000, "Necklace", ItemType.SMALL_BOX)]
    )
    c = shop.find(loan)
    c.mode_control.buttons["redeem"].click()
    c.send_button.click()
    shop.settle()
    [card] = c.count_strip.cards
    assert card.code is not None and card.code.text() == "W-1 · ဘူး" and fully_visible(shop.window, card.code)
    status, items = app.call("GET", "/app/items")
    assert [line["code"] for line in items["items"]] == ["W-1"]  # his phone: at once, to fetch while counting
    card.counted_button.click()
    shop.settle()
    [card] = c.count_strip.cards
    assert card.result == "Saved. Loan marked Done."


def test_send_to_count_sits_next_to_collect_and_clears_for_the_next_customer(shop):
    loan = shop.add_loan(START, 455_000, code="B-14", name="U Kyaw Min")
    c = shop.find(loan)
    assert c.send_button.text() == "Send to count"
    assert c.send_button.y() == c.main_button.y()
    assert c.send_button.x() > c.main_button.x()
    c.send_button.click()
    shop.settle()
    assert c.stack.currentWidget() is c.start_page  # cleared
    assert c.loan is None and c.result_cards == []
    assert c.date_input.value() is None and not c.amount_input.text()
    assert shop.repo.transactions_for_loan(loan.id)[-1].type is TxType.PAWN  # saved nothing
    [card] = c.count_strip.cards
    shown = visible_texts(card)
    assert "Count 1" in shown and "U Kyaw Min" in shown and "ရွေး" in shown
    assert "482,500 Ks" in shown and "B-14 · ပုံမှန်" in shown  # the item number from Send to count (11 Dec 2026)


def test_send_needs_an_amount_for_a_partial_payment_and_a_receipt_back(shop):
    loan = shop.add_loan(START, 455_000)
    c = shop.find(loan)
    c.mode_control.buttons["partial"].click()
    shop.settle()
    assert not c.send_button.isEnabled()
    QTest.keyClicks(c.payoff_input, "55000")
    shop.settle()
    assert c.send_button.isEnabled()

    with_boss = shop.add_loan(START, 455_000, code="B-15", name="Daw Hnin Wai")
    shop.repo.renew(with_boss.id, today=TODAY, months_paid=1, expected_total=RENEW_TOTAL)
    c = shop.find(with_boss)
    assert c.send_button.isVisible()  # a Redeem can go, with the warning
    c.mode_control.buttons["renew"].click()
    shop.settle()
    assert not c.send_button.isVisible()


def test_send_goes_away_while_collect_asks_its_question(shop):
    c = shop.find(shop.add_loan(START, 455_000))
    c.main_button.click()
    shop.settle()
    assert not c.send_button.isVisible()
    c.confirm.no_button.click()
    shop.settle()
    assert c.send_button.isVisible()


def test_collect_still_works_with_a_job_waiting(shop):
    first = shop.add_loan(START, 455_000, code="B-1")
    second = shop.add_loan(START, 455_000, code="B-2", name="Daw Hnin Wai")
    send_on_screen(shop, first)
    shop.find(second)
    shop.collect()
    assert shop.repo.get_loan(second.id).status is Status.DONE
    assert shop.repo.get_loan(first.id).status is Status.ACTIVE
    assert len(shop.counter.count_strip.cards) == 1


def test_the_strip_shows_only_while_something_is_in_it(shop):
    strip = shop.counter.count_strip
    assert not strip.isVisible()
    shop.window.resize(1366, 1100)
    shop.settle()
    assert not strip.isVisible()
    send_on_screen(shop, shop.add_loan(START, 455_000))
    assert strip.isVisible()
    assert strip.title.text() == "Money to count" and strip.count.text() == "1"


def test_search_says_it_is_waiting_and_collect_is_gone(shop):
    first = shop.add_loan(START, 455_000, code="B-1")
    second = shop.add_loan(START, 455_000, code="B-2", name="Daw Hnin Wai")
    send_on_screen(shop, first)
    send_on_screen(shop, second)
    c = shop.find(second)
    chip = "Waiting to be counted: Count 2"
    assert chip in visible_texts(c.result_cards[1])
    assert chip in visible_texts(c.summary_card)
    assert c.waiting_notice.isVisible() and fully_visible(shop.window, c.waiting_notice)
    assert c.waiting_notice.title.text() == chip
    assert not c.total_box.isVisible() and not c.collect_card.isVisible()
    assert not c.main_button.isVisible() and not c.send_button.isVisible()
    assert c.item_band.isVisible()  # the item number as soon as the loan is picked (11 Dec 2026; hidden 24 Nov to 11 Dec)
    assert not c.special_switch.isEnabled()


def test_a_waiting_loan_is_freed_on_screen_when_cancelled(shop):
    loan = shop.add_loan(START, 455_000)
    send_on_screen(shop, loan)
    c = shop.find(loan)
    assert not c.total_box.isVisible()
    c.count_strip.cards[0].cancel_button.click()
    shop.settle()
    assert c.total_box.isVisible() and not c.waiting_notice.isVisible()
    assert c.total_value.text() == "482,500"
    assert c.special_switch.isEnabled()


@pytest.mark.parametrize(
    "mode, saved, chip", [
        ("redeem", "Saved. Loan marked Done.", "ရွေး"),
        ("renew", "Saved. Put the receipt in the boss's tray: No. 1", "တိုးရှင်း"),
        ("partial", "Saved. Put the receipt in the boss's tray: No. 1", "ရင်းသွင်း"),
    ],
)
def test_counted_saves_and_the_card_says_what_happened(shop, mode, saved, chip):
    loan = shop.add_loan(START, 455_000)
    c = send_on_screen(shop, loan, mode)
    assert shop.repo.open_write_jobs() == [] and c.strip.cards == []
    [card] = c.count_strip.cards
    assert chip in visible_texts(card)
    card.counted_button.click()
    shop.settle()
    assert shop.repo.transactions_for_loan(loan.id)[-1].type == mode
    [card] = c.count_strip.cards
    assert saved in visible_texts(card)
    assert card.tab_widgets() == []
    assert c.count_strip.count.text() == "0"
    if mode != "redeem":  # made now, not when it was sent
        assert len(c.strip.cards) == 1 and len(shop.boss.cards) == 1
    c.count_strip.forget(card.job.id)  # the moment is over
    shop.settle()
    assert c.count_strip.cards == [] and not c.count_strip.isVisible()


def test_cancel_saves_nothing_and_says_so(shop):
    loan = shop.add_loan(START, 455_000)
    c = send_on_screen(shop, loan, "renew")
    c.count_strip.cards[0].cancel_button.click()
    shop.settle()
    assert "Cancelled. Nothing was saved." in visible_texts(c.count_strip.cards[0])
    assert [t.type for t in shop.repo.transactions_for_loan(loan.id)] == [TxType.PAWN]
    assert shop.repo.open_write_jobs() == []


def test_a_double_click_cant_press_the_next_card(shop):
    """The first press saves. The card stays in its place with no buttons, so the second
    press lands on nothing, and the other cards haven't moved under the mouse."""
    first = shop.add_loan(START, 455_000, code="B-1")
    second = shop.add_loan(START, 455_000, code="B-2", name="Daw Hnin Wai")
    send_on_screen(shop, first)
    c = send_on_screen(shop, second)
    strip = c.count_strip
    pressed = strip.cards[0].counted_button
    other_x = strip.cards[1].x()
    spot = pressed.mapToGlobal(pressed.rect().center())
    QTest.mouseClick(pressed, Qt.MouseButton.LeftButton)
    shop.settle()
    assert strip.cards[1].x() == other_x
    under = shop.qapp.widgetAt(spot)
    if under is not None:
        QTest.mouseDClick(under, Qt.MouseButton.LeftButton, pos=QPoint(1, 1))
    shop.settle()
    assert shop.repo.get_loan(first.id).status is Status.DONE
    assert shop.repo.get_loan(second.id).status is Status.ACTIVE
    assert len(shop.repo.waiting_count_jobs()) == 1


def test_a_mouse_click_on_the_card_leaves_the_cursor_where_it_was(shop):
    c = send_on_screen(shop, shop.add_loan(START, 455_000))
    shop.window.activateWindow()
    c.amount_input.setFocus()
    shop.settle()
    QTest.mouseClick(c.count_strip.cards[0].counted_button, Qt.MouseButton.LeftButton)
    shop.settle()
    assert shop.window.focusWidget() is c.amount_input


def test_jobs_from_an_earlier_day_show_their_date_and_are_saved_on_it(shop):
    loan = shop.add_loan(START, 455_000)
    c = send_on_screen(shop, loan)
    shop.set_today(date(2026, 10, 22))
    shop.settle()
    [card] = c.count_strip.cards
    assert any("21 Oct 2026" in text for text in visible_texts(card))
    assert "482,500 Ks" in visible_texts(card)  # the figures are fixed
    card.counted_button.click()
    shop.settle()
    [transaction] = [t for t in shop.repo.transactions_for_loan(loan.id) if t.type is TxType.REDEEM]
    assert (transaction.business_date, transaction.total_paid) == (TODAY, REDEEM_TOTAL)


def test_the_same_loan_can_t_be_opened_as_a_lost_case_while_counted(shop):
    loan = shop.add_loan(START, 455_000)
    send_on_screen(shop, loan)
    with pytest.raises(WaitingToBeCounted):
        shop.store.link_lost_case(
            shop.store.open_lost_case(NewLostCase("U Mya", "Road", None, Told(), TODAY)).id, loan.id
        )
    assert shop.repo.lost_cases()[0].status is CaseStatus.SEARCHING


# ---------------------------------------------------- fitting on a small screen


@pytest.mark.parametrize("height, jobs, cards", [(728, 3, 2), (MIN_HEIGHT, 2, 2), (MIN_HEIGHT, 3, 1)])
def test_with_jobs_waiting_the_next_customer_still_fits_on_a_1366x768_screen(shop, height, jobs, cards):
    """With two customers on one first line, a third job's scroll bar is what doesn't fit at
    the very smallest window: the second card then scrolls in its list. All the rest stays."""
    for n, name in enumerate(["U Kyaw Min", "Daw Hnin Wai", "Ko Zaw Lin"][:jobs]):
        send_on_screen(shop, shop.add_loan(START, 455_000, code=f"B-{n}", name=name))
    next_customers = [shop.add_loan(START, 300_000, code=f"C-{n}", name=f"Next {n}") for n in range(2)]
    shop.window.resize(1366, height)
    shop.settle()
    c = shop.find(next_customers[0])
    strip = c.count_strip
    on_screen = [
        c.date_input, c.amount_input, c.search_button, c.total_value, c.main_button, c.send_button,
        *c.result_cards[:cards],
        strip.cards[0].counted_button, strip.cards[0].cancel_button, strip.cards[1].counted_button,
    ]
    assert all(fully_visible(shop.window, widget) for widget in on_screen)
    assert strip.more.text() == ("+1 more →" if jobs == 3 else "")  # 2 fit at 1366 wide


@pytest.mark.parametrize("amount", [455_000, 12_500_000, 125_000_000])
def test_every_word_on_the_buttons_and_the_card_shows(shop, amount):
    """Long totals at the smallest window: nothing is cut off."""
    shop.repo.set_next_item_number(2026, 1234, "Carrying on from the paper book")
    [loan] = shop.repo.add_loans(
        [NewLoan(START, "W-1234", "U Kyaw Min", "12 Bogyoke Road", amount, "Necklace", ItemType.SMALL_BOX)]
    )
    c = shop.find(loan)
    for mode in ("redeem", "renew"):
        c.mode_control.buttons[mode].click()
        shop.settle()
        for widget in (c.main_button, c.send_button, c.total_value):
            assert widget.width() >= widget.sizeHint().width(), (mode, widget)
        assert fully_visible(shop.window, c.total_value)
    c.mode_control.buttons["redeem"].click()
    c.send_button.click()
    shop.settle()
    [card] = c.count_strip.cards
    for widget in (card.amount, card.counted_button):
        assert widget.width() >= widget.sizeHint().width(), widget


# ---------------------------------------------------- closing


def test_closing_with_money_to_count_asks_first(shop, monkeypatch):
    loan = shop.add_loan(START, 455_000)
    send_on_screen(shop, loan)
    shop.window.tab_bar.setCurrentIndex(5)
    asked = []

    def answer(button):
        def question(parent, title, text, buttons, default):
            asked.append(text)
            return button
        return question

    monkeypatch.setattr(QMessageBox, "question", answer(QMessageBox.StandardButton.No))
    assert not shop.window.close()  # stays open
    assert asked == [
        "1 payment is still waiting in Money to count, and it is not saved until someone presses Counted. "
        "Close the app anyway? The list comes back next time."
    ]
    assert shop.window.tab_bar.currentIndex() == 0  # showing the list
    monkeypatch.setattr(QMessageBox, "question", answer(QMessageBox.StandardButton.Yes))
    assert shop.window.close()
    assert len(shop.repo.waiting_count_jobs()) == 1  # still waiting for next time


def test_closing_with_nothing_waiting_doesnt_ask(shop, monkeypatch):
    loan = shop.add_loan(START, 455_000)
    send_on_screen(shop, loan)
    shop.counter.count_strip.cards[0].counted_button.click()
    shop.settle()

    def question(*_):
        raise AssertionError("it asked")

    monkeypatch.setattr(QMessageBox, "question", question)
    assert shop.window.close()
