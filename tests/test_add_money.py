# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""Add money on the same item (spec 3.14): more money on a loan, with the interest
now or later; the boss writes the new line and gives the money, and can cancel it
until then. The example: U Mya, 1,000,000 from 1 Oct 2026, 500,000 more on 21 Oct."""
import sqlite3
from datetime import date, datetime, timedelta
from decimal import Decimal as D

import pytest
from openpyxl import load_workbook

from helpers import PASSWORD, TODAY, visible_texts
from pawnshop import backup, calc, db, export, records
from pawnshop.history import EventKind, day_events, loan_events
from pawnshop.lost import candidates, possible_matches
from pawnshop.records import Filters, RecordList, Sort, lent
from pawnshop.reports import day_report
from pawnshop.repo import (
    ADD_MONEY_CANCELLED,
    InvalidInput,
    LineState,
    NewLoan,
    NewLostCase,
    NotActive,
    PaidAhead,
    PastForfeitDate,
    QuoteChanged,
    ReceiptWithBoss,
    ReportedLost,
    Repo,
    Status,
    Told,
    TxType,
    WaitingToBeCounted,
)
from pawnshop.ui import strings as s
from pawnshop.ui.history import event_lines

START = date(2026, 10, 1)
LATER = date(2026, 11, 25)  # when U Mya comes back to redeem
SETTINGS = calc.RateSettings(D("3"), D("2.5"), 2_000_000)


@pytest.fixture
def repo(tmp_path):
    conn = db.connect(tmp_path / "pawnshop.db")
    yield Repo(conn, now=lambda: datetime(2026, 10, 21, 10, 0))
    conn.close()


def add_loan(repo, pawn_date=START, amount=1_000_000, code="B-1", name="U Mya"):
    [loan] = repo.add_loans([NewLoan(pawn_date, code, name, "No. 34, Pyay Road", amount, "Gold chain, 2 kyattha")])
    return loan


def add(repo, loan, now=True, added=500_000, today=TODAY, ok=None):
    loan = repo.get_loan(loan.id)
    total = repo.quote_add_money(loan, today, added, now).total
    return repo.add_money(loan.id, today=today, added=added, pay_now=now, expected_total=total, past_year_ok=ok)


def redeem_total(repo, loan, day=LATER):
    return repo.quote_redeem(repo.get_loan(loan.id), day).total


# ============================================================== the calculation


def test_pay_interest_now_pays_whats_owed_and_the_new_line_is_today():
    quote = calc.quote_add_money(1_000_000, D("3"), START, TODAY, 500_000, True, SETTINGS)
    assert quote.owed.months == 1  # 20 days: the first month in full
    assert (quote.interest.collected, quote.total, quote.money_given) == (30_000, 30_000, 500_000)
    assert (quote.new_amount, quote.new_rate, quote.new_start, quote.rate_changed) == (1_500_000, D("3"), TODAY, False)


def test_pay_later_pays_nothing_and_keeps_the_last_lines_date():
    quote = calc.quote_add_money(1_000_000, D("3"), START, TODAY, 500_000, False, SETTINGS)
    assert (quote.interest, quote.total, quote.money_given) == (None, 0, 500_000)
    assert (quote.new_amount, quote.new_start) == (1_500_000, START)


def test_the_rate_is_picked_again_from_the_new_amount_unless_special():
    crossing = calc.quote_add_money(1_800_000, D("3"), START, TODAY, 500_000, True, SETTINGS)
    assert (crossing.new_rate, crossing.rate_changed) == (D("2.5"), True)
    assert crossing.interest.collected == 54_000  # the interest owed is at the old rate, on the old amount
    special = calc.quote_add_money(500_000, D("2.5"), START, TODAY, 100_000, True, SETTINGS, special=True)
    assert special.new_rate == D("2.5") and not special.rate_changed


def test_no_money_is_added_while_paid_ahead_and_only_whole_kyat_above_nothing():
    with pytest.raises(ValueError, match="paid ahead"):
        calc.quote_add_money(1_000_000, D("3"), TODAY + timedelta(days=5), TODAY, 500_000, True, SETTINGS)
    for bad in (0, -5):
        with pytest.raises(ValueError):
            calc.quote_add_money(1_000_000, D("3"), START, TODAY, bad, True, SETTINGS)
    with pytest.raises(TypeError):
        calc.quote_add_money(1_000_000, D("3"), START, TODAY, 500_000.0, True, SETTINGS)


# ============================================================== the records


def test_pay_interest_now_is_saved_with_its_line_for_the_boss(repo):
    loan = add_loan(repo)
    result = add(repo, loan)
    t = result.transaction
    assert (t.type, t.total_paid, t.interest_collected, t.money_given, t.principal_paid) == (
        TxType.ADD_MONEY, 30_000, 30_000, 500_000, None
    )
    assert (t.months_paid, t.new_amount, t.new_start_date, t.new_rate) == (1, 1_500_000, TODAY, D("3"))
    loan = repo.get_loan(loan.id)
    assert (loan.current_amount, loan.current_rate, loan.current_start_date, loan.forfeit_from_date) == (
        1_500_000, D("3"), TODAY, TODAY
    )
    assert (loan.pawn_date, loan.original_amount) == (START, 1_000_000)  # the first line never changes
    job = result.write_job
    assert (job.type, job.line_date, job.line_amount, job.money_given, job.collected) == (
        TxType.ADD_MONEY, TODAY, 1_500_000, 500_000, 30_000
    )
    assert [(line.line_date, line.amount, line.state) for line in repo.receipt_lines(loan.id)][1:] == [
        (TODAY, 1_500_000, LineState.WAITING)
    ]
    assert [p.transaction.id for p in repo.payments_on(TODAY)] == [t.id]
    assert redeem_total(repo, loan) == 1_500_000 + 67_500  # 1½ months from 21 Oct


def test_pay_later_keeps_the_date_and_the_whole_amount_counts_from_it(repo):
    loan = add_loan(repo)
    result = add(repo, loan, now=False)
    t = result.transaction
    assert (t.total_paid, t.interest_collected, t.months_paid, t.money_given) == (0, None, None, 500_000)
    assert (t.new_amount, t.new_start_date) == (1_500_000, START)
    loan = repo.get_loan(loan.id)
    assert (loan.current_amount, loan.current_start_date, loan.forfeit_from_date) == (1_500_000, START, START)
    assert result.write_job.line_date == START
    assert redeem_total(repo, loan) == 1_500_000 + 90_000  # 2 months from 1 Oct, on all of it


def test_add_money_is_checked_like_a_renewal(repo):
    loan = add_loan(repo)
    with pytest.raises(InvalidInput):
        add(repo, loan, added=0)
    with pytest.raises(QuoteChanged):
        repo.add_money(loan.id, today=TODAY, added=500_000, pay_now=True, expected_total=29_500)
    ahead = add_loan(repo, code="B-2")
    repo.renew(ahead.id, today=TODAY, months_paid=1, expected_total=30_000)  # paid until 1 Nov
    for job in repo.open_write_jobs():
        repo.give_back(job.id)
    with pytest.raises(PaidAhead, match="paid until 2026-11-01"):
        add(repo, ahead)
    with_boss = add_loan(repo, code="B-3")
    add(repo, with_boss)
    with pytest.raises(ReceiptWithBoss):  # the new line waits for the last one
        add(repo, with_boss, now=False)
    lost = add_loan(repo, code="B-4")
    repo.open_lost_case(NewLostCase("U Mya", "Pyay Road", None, Told(), TODAY, lost.id), today=TODAY)
    with pytest.raises(ReportedLost):
        add(repo, lost)
    counting = add_loan(repo, code="B-5")
    repo.send_to_count(counting.id, TxType.REDEEM, today=TODAY, expected_total=redeem_total(repo, counting, TODAY))
    with pytest.raises(WaitingToBeCounted):
        add(repo, counting)
    done = add_loan(repo, code="B-6")
    repo.redeem(done.id, today=TODAY, expected_total=redeem_total(repo, done, TODAY))
    with pytest.raises(NotActive):
        add(repo, done)


def test_past_the_1_year_date_both_choices_need_the_bosss_ok(repo):
    loan = add_loan(repo, date(2025, 9, 10), code="K-07")
    for now in (True, False):
        with pytest.raises(PastForfeitDate):
            add(repo, loan, now=now)
    ok = repo.allow_past_forfeit_payment(loan.id, today=TODAY, reason=s.PAST_YEAR_REASON)
    result = add(repo, loan, now=False, ok=ok)
    assert repo.conn.execute(
        "SELECT past_year_ok FROM transactions WHERE id = ?", (result.transaction.id,)
    ).fetchone()[0] == ok


def test_given_back_writes_the_line(repo):
    loan = add_loan(repo)
    job = add(repo, loan).write_job
    repo.give_back(job.id)
    assert repo.receipt_lines(loan.id)[-1].state is LineState.WRITTEN and repo.open_write_jobs() == []
    with pytest.raises(InvalidInput, match="already given back"):
        repo.cancel_add_money(job.id, s.CANCEL_ADD_REASON)


def test_the_bosss_cancel_removes_it_as_if_it_never_happened(repo):
    loan = add_loan(repo)
    before = repo.get_loan(loan.id)
    result = add(repo, loan)
    cancelled = repo.cancel_add_money(result.write_job.id, s.CANCEL_ADD_REASON)
    assert (cancelled.customer_name, cancelled.item_code, cancelled.money_given, cancelled.interest) == (
        "U Mya", "B-1", 500_000, 30_000
    )
    after = repo.get_loan(loan.id)
    keep = ("current_amount", "current_rate", "current_start_date", "forfeit_from_date", "status")
    assert [getattr(after, field) for field in keep] == [getattr(before, field) for field in keep]
    assert [t.type for t in repo.transactions_for_loan(loan.id)] == [TxType.PAWN]
    assert repo.open_write_jobs() == [] and repo.payments_on(TODAY) == []
    assert len(repo.receipt_lines(loan.id)) == 1
    [entry] = [e for e in repo.audit_entries() if e.what == ADD_MONEY_CANCELLED]
    assert (entry.loan_id, entry.old_value, entry.new_value, entry.reason) == (
        loan.id, "500000", "30000", "Cancelled by the boss before writing the new line"
    )
    assert s.change_text(entry.what, entry.old_value, entry.new_value) == (
        "Add money cancelled: 500,000 Ks · interest 30,000 Ks given back"
    )
    later = repo.cancel_add_money(add(repo, loan, now=False).write_job.id, s.CANCEL_ADD_REASON)
    assert later.interest == 0 and repo.get_loan(loan.id).current_amount == 1_000_000


def test_a_cancelled_receipt_number_is_never_given_again_that_day(repo):
    first = add(repo, add_loan(repo)).write_job
    second = add(repo, add_loan(repo, code="B-2")).write_job
    assert (first.job_number, second.job_number) == (1, 2)
    repo.cancel_add_money(second.id, s.CANCEL_ADD_REASON)  # the day's last number
    third = add(repo, add_loan(repo, code="B-3"), now=False).write_job
    assert third.job_number == 3  # not 2 again, like Count numbers
    renewal = repo.renew(add_loan(repo, code="B-4").id, today=TODAY, months_paid=1, expected_total=30_000).write_job
    assert renewal.job_number == 4
    tomorrow = TODAY + timedelta(days=1)
    assert add(repo, add_loan(repo, code="B-5"), today=tomorrow).write_job.job_number == 1  # a new day starts at 1


def test_cancel_is_only_for_an_add_money_not_changed_since(repo):
    loan = add_loan(repo)
    renewal = repo.renew(loan.id, today=TODAY, months_paid=1, expected_total=30_000).write_job
    with pytest.raises(InvalidInput, match="not an Add money"):
        repo.cancel_add_money(renewal.id, s.CANCEL_ADD_REASON)
    switched = add_loan(repo, code="B-2", amount=500_000)
    job = add(repo, switched, added=100_000).write_job
    repo.set_special_rate(switched.id, True)  # the loan changed after it
    with pytest.raises(InvalidInput, match="changed after"):
        repo.cancel_add_money(job.id, s.CANCEL_ADD_REASON)
    counting = add_loan(repo, code="B-3")
    job = add(repo, counting).write_job
    repo.send_to_count(counting.id, TxType.REDEEM, today=TODAY, expected_total=redeem_total(repo, counting, TODAY))
    with pytest.raises(WaitingToBeCounted):
        repo.cancel_add_money(job.id, s.CANCEL_ADD_REASON)
    redeemed = add_loan(repo, code="B-4")
    job = add(repo, redeemed).write_job
    repo.redeem(redeemed.id, today=TODAY, expected_total=redeem_total(repo, redeemed, TODAY))  # closes the job
    with pytest.raises(InvalidInput):
        repo.cancel_add_money(job.id, s.CANCEL_ADD_REASON)


def test_lost_receipts_find_the_new_line(repo):
    loan = add_loan(repo)
    add(repo, loan, now=False)
    [match] = possible_matches("", "", Told(renew_date=START, new_amount=1_500_000), candidates(repo))
    assert match.loan.id == loan.id and match.later_lines == ((START, 1_500_000),)


# ============================================================== the upgrade, with a copy first


def version_11_database(path):
    """A database as version 11 made it: written by version 1 (a loan, renewed, its receipt
    with the boss) and upgraded step by step, as the shop's own was."""
    conn = sqlite3.connect(path, isolation_level=None)
    conn.row_factory = sqlite3.Row
    db.MIGRATIONS[0](conn)
    conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('schema_version', '1')")
    conn.execute(
        """
        INSERT INTO loans (id, item_code, pawn_date, original_amount, customer_name, address, description,
            current_amount, current_rate, current_start_date, forfeit_from_date, created_at, updated_at)
        VALUES (1, 'B-1', '2026-10-01', 1000000, 'U Mya', 'Pyay Road', 'Gold chain', 1000000, '3',
            '2026-11-01', '2026-11-01', '2026-10-01 20:00:00', '2026-10-21 10:00:00')
        """
    )
    conn.executemany(
        "INSERT INTO transactions (id, loan_id, type, business_date, created_at, months_paid, total_paid, new_amount,"
        " new_start_date) VALUES (?, 1, ?, ?, ?, ?, ?, 1000000, ?)",
        [
            (1, "pawn", "2026-10-01", "2026-10-01 20:00:00", None, None, "2026-10-01"),
            (2, "renew", "2026-10-21", "2026-10-21 10:00:00", "1", 30000, "2026-11-01"),
        ],
    )
    conn.execute(
        "INSERT INTO write_jobs (loan_id, transaction_id, job_date, job_number, line_date, line_amount, created_at)"
        " VALUES (1, 2, '2026-10-21', 1, '2026-11-01', 1000000, '2026-10-21 10:00:00')"
    )
    for step in db.MIGRATIONS[1:11]:
        step(conn)
    conn.execute("UPDATE settings SET value = '11' WHERE key = 'schema_version'")
    conn.close()


def test_a_version_11_database_is_upgraded_after_a_copy_is_saved(tmp_path):
    path = tmp_path / "pawnshop.db"
    version_11_database(path)
    conn = db.connect(path, now=lambda: datetime(2026, 11, 17, 9, 30, 5))
    try:
        assert db.schema_version(conn) == db.SCHEMA_VERSION == 21
        [copy] = (tmp_path / "backups").iterdir()
        assert copy.name == "pawnshop_before_upgrade_v11_2026-11-17_093005.db"
        old = sqlite3.connect(copy)
        assert old.execute("SELECT value FROM settings WHERE key = 'schema_version'").fetchone()[0] == "11"
        assert old.execute("SELECT COUNT(*) FROM transactions").fetchone()[0] == 2
        old.close()
        repo = Repo(conn)
        [pawn, renewal] = repo.transactions_for_loan(1)
        assert (pawn.type, renewal.type, renewal.id) == (TxType.PAWN, TxType.RENEW, 2)
        [job] = repo.open_write_jobs()
        assert job.transaction_id == 2 and job.type is TxType.RENEW  # still points at its payment
        assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        indexes = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE tbl_name = 'transactions'")}
        assert {"idx_transactions_lent", "idx_transactions_code_order", "uq_transactions_past_year_ok"} <= indexes
        repo.give_back(job.id)
        later = date(2026, 11, 5)  # after the month paid ahead
        assert add(repo, repo.get_loan(1), today=later).transaction.type is TxType.ADD_MONEY  # the new type is allowed
    finally:
        conn.close()
    db.connect(path).close()  # already up to date: no second copy
    assert len(list((tmp_path / "backups").iterdir())) == 1


def test_without_the_copy_nothing_is_upgraded(tmp_path, monkeypatch):
    path = tmp_path / "pawnshop.db"
    version_11_database(path)

    def no_room(*args):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(backup, "before_upgrade_copy", no_room)
    with pytest.raises(db.NoCopyBeforeUpgrade, match="No space left"):
        db.connect(path)
    conn = sqlite3.connect(path)
    assert conn.execute("SELECT value FROM settings WHERE key = 'schema_version'").fetchone()[0] == "11"
    conn.close()


def test_a_new_database_needs_no_copy(tmp_path):
    db.connect(tmp_path / "pawnshop.db").close()
    assert not (tmp_path / "backups").exists()


# ============================================================== the Counter


def pick(shop, loan):
    c = shop.find(loan)
    c.mode_control.buttons["add_money"].click()
    shop.settle()
    return c


def test_staff_type_the_amount_and_choose_how_the_interest_is_paid(shop):
    loan = shop.add_loan(START, 1_000_000, code="B-1", name="U Mya")
    c = pick(shop, loan)
    assert c.r_added.isVisible() and c.r_pay_when.isVisible() and not c.send_button.isVisible()
    assert c.pay_when.current() is None  # neither, every time
    assert c.next_text.text() == "Type how much more the customer takes." and not c.main_button.isEnabled()
    c.added_input.set_value(500_000)
    shop.settle()
    assert c.next_text.text() == "Choose how the interest is paid." and not c.main_button.isEnabled()

    c.pay_when.buttons["now"].click()
    shop.settle()
    assert c.r_interest.value.text() == "30,000 Ks" and c.r_exact.isVisible()
    assert c.r_new_amount.value.text() == "1,500,000 Ks at 3%"
    assert c.r_new_line.value.text() == "21 Oct 2026 · 1,500,000"
    assert c.total_value.text() == "30,000" and c.total_give.text() == "The boss gives U Mya 500,000 Ks"
    assert c.total_give.isVisible()
    assert c.main_button.text() == "Collect 30,000 Ks interest" and c.main_button.isEnabled()
    assert c.boss_note.title.text() == "The boss writes the new line and gives the customer the money, not you."

    c.pay_when.buttons["later"].click()
    shop.settle()
    assert c.r_interest.value.text() == "Nothing now" and not c.r_exact.isVisible()
    assert c.r_new_line.value.text() == "1 Oct 2026 · 1,500,000"
    assert c.r_new_line.detail.text() == "The last line's date: all 1,500,000 Ks counts from 1 Oct 2026."
    assert (c.total_value.text(), c.total_chip.text()) == ("0", "Nothing to collect now")
    assert c.main_button.text() == "Save: additional 500,000 Ks"  # "add" until 11 Dec 2026
    c.main_button.click()
    assert c.confirm.question.text() == "Add 500,000 Ks to U Mya's loan?"
    assert c.confirm.detail.text() == (
        "The loan becomes 1,500,000 Ks at 3%. The boss gives 500,000 Ks when he writes 1 Oct 2026 · 1,500,000."
    )
    assert c.confirm.yes_button.text() == "Yes, save it"
    c._send_to_count()  # never for Add money
    assert shop.repo.waiting_count_jobs() == []
    c.confirm.no_button.click()
    assert not c.send_button.isVisible()
    c.mode_control.buttons["redeem"].click()
    assert c.send_button.isVisible()
    c = pick(shop, loan)  # the next customer: nothing typed or chosen
    assert c.pay_when.current() is None and not c.added_input.value()


def test_pay_interest_now_on_screen_then_the_bosss_card(shop):
    loan = shop.add_loan(START, 1_000_000, code="B-1", name="U Mya")
    c = pick(shop, loan)
    c.added_input.set_value(500_000)
    c.pay_when.buttons["now"].click()
    c.main_button.click()
    assert c.confirm.question.text() == "Collect 30,000 Ks interest from U Mya?"
    assert c.confirm.yes_button.text() == "ငွေသိမ်းပြီး။"  # Yes, money collected
    shop.collect()
    texts = visible_texts(c.result_page)
    assert "Saved. Money added on the same item." in texts and "Collected 30,000 Ks interest from U Mya." in texts
    assert c.result_give.text() == "The boss gives U Mya 500,000 Ks when he writes the new line."
    assert c.result_big.text() == "No. 1 in the list" and c.result_line.text() == "21 Oct 2026 · 1,500,000"
    assert any(text.startswith("Don't write on the receipt.") for text in texts)
    assert shop.repo.get_loan(loan.id).current_amount == 1_500_000

    [card] = shop.boss.cards
    assert card.line.text() == "21 Oct 2026 · 1,500,000" and card.give.text() == "Give 500,000 Ks"
    c.next_customer()
    c.strip.expand()
    shop.settle()
    [job_card] = c.strip.cards
    assert job_card.give.text() == "· gives 500,000 Ks" and job_card.cancel_button.text().strip() == "Cancel"
    job_card.given_back_button.click()
    assert job_card.confirm.question.text() == (
        "Does the paper now end with 21 Oct 2026 · 1,500,000, and did the customer get the 500,000 Ks?"
    )
    job_card.confirm.yes_button.click()
    shop.settle()
    assert shop.repo.open_write_jobs() == []
    c = shop.find(loan)
    assert "Add money · 500,000 more" in visible_texts(c.receipt_layout.parentWidget())


def test_the_boss_cancels_with_the_password_and_the_interest_goes_back(shop):
    loan = shop.add_loan(START, 1_000_000, code="B-1", name="U Mya")
    c = pick(shop, loan)
    c.added_input.set_value(500_000)
    c.pay_when.buttons["now"].click()
    c.main_button.click()
    shop.collect()
    c.next_customer()
    c.strip.expand()
    shop.settle()
    [card] = c.strip.cards
    card.cancel_button.click()
    assert card.cancel_ask.isVisible() and card.cancel_error.text() == "The boss's password cancels this Add money."
    card.cancel_yes.click()
    assert card.cancel_error.text() == "Type the password to cancel it."
    card.cancel_password.setText("wrong")
    card.cancel_yes.click()
    assert card.cancel_error.text() == "That is not the password. Try again."
    assert len(shop.repo.open_write_jobs()) == 1
    card.cancel_no.click()  # Keep it
    assert card.cancel_ask.isHidden() and card.given_back_button.isVisible()
    card.cancel_button.click()
    card.cancel_password.setText(PASSWORD)
    card.cancel_password.returnPressed.emit()
    shop.settle()
    assert shop.repo.open_write_jobs() == [] and shop.boss.cards == []
    [result] = c.strip.cards  # stays, saying what to do, until OK
    assert result.result_text.text() == (
        "Add money cancelled for U Mya (B-1 · Normal): the loan is back as it was. Nothing was given. "
        "Give the 30,000 Ks interest back to U Mya."
    )
    assert c.strip.is_full() and c.strip.count.text() == "0"
    result.ok_button.click()
    shop.settle()
    assert c.strip.cards == []
    loan = shop.repo.get_loan(loan.id)
    assert (loan.current_amount, loan.current_start_date) == (1_000_000, START)
    history = shop.open_tab(4)
    assert any(text.startswith("Add money cancelled: 500,000 Ks") for text in visible_texts(history.table))


def test_add_money_waits_while_paid_ahead_or_while_the_receipt_is_with_the_boss(shop):
    ahead = shop.add_loan(START, 1_000_000, code="B-1", name="U Mya")
    shop.repo.renew(ahead.id, today=TODAY, months_paid=1, expected_total=30_000)
    c = pick(shop, ahead)
    assert c.collect_message.title.text() == "Receipt No. 1 is still with the boss. Press Given back first."
    shop.repo.give_back(shop.repo.open_write_jobs()[0].id)
    c = pick(shop, ahead)
    assert c.collect_message.title.text() == "Paid until 1 Nov 2026. No money can be added before then."
    assert c.total_box.isHidden()


def test_past_the_1_year_date_the_boss_allows_either_choice(shop):
    loan = shop.add_loan(date(2025, 9, 10), 455_000, code="K-07", name="U Mya")
    c = pick(shop, loan)
    c.added_input.set_value(100_000)
    c.pay_when.buttons["later"].click()
    shop.settle()
    assert c.past_year.isVisible() and not c.main_button.isEnabled()
    c.past_year.allow_button.click()
    c.past_year.password.setText(PASSWORD)
    c.past_year.yes_button.click()
    assert c.main_button.isEnabled()
    c.main_button.click()
    c.confirm.yes_button.click()
    shop.settle()
    assert shop.repo.get_loan(loan.id).current_amount == 555_000


def test_a_very_large_new_amount_is_asked_about_first(shop):
    shop.repo.set_large_amount(5_000_000, "Test")
    loan = shop.add_loan(START, 4_000_000, code="B-1", name="U Mya")
    c = pick(shop, loan)
    c.added_input.set_value(2_000_000)
    c.pay_when.buttons["later"].click()
    shop.settle()
    assert c.collect_message.title.text() == "The new amount, 6,000,000 Ks, is more than 5,000,000 Ks. Check it is right."
    assert c.r_new_amount.value.text() == "6,000,000 Ks at 2.5%"
    c.main_button.click()
    assert shop.window.focusWidget() is c.confirm.no_button  # Go back first, as Night entry asks
    c.added_input.set_value(500_000)
    shop.settle()
    assert c.collect_message.isHidden()


# ============================================================== Reports, History and Excel


def a_day_with_add_money(repo):
    now = add_loan(repo, code="B-1")
    later = add_loan(repo, code="B-2", name="Daw Hla")
    redeemed = add_loan(repo, date(2026, 9, 10), 455_000, code="B-3", name="Ko Ko")
    add(repo, now)
    add(repo, later, now=False, added=200_000)
    repo.redeem(redeemed.id, today=TODAY, expected_total=482_500)
    return now, later


def test_reports_show_the_money_given_out_and_the_net_cash(shop, tmp_path):
    a_day_with_add_money(shop.repo)
    report = day_report(shop.repo, TODAY, TODAY)
    totals = report.totals
    assert (totals.total, totals.money_given, totals.net_cash, totals.interest) == (512_500, 700_000, -187_500, 57_500)
    assert report.count(TxType.ADD_MONEY) == 2
    reports = shop.open_tab(2)
    assert reports.given_tile.value.text().startswith("700,000") and reports.given_tile.isVisible()
    assert reports.net_cash_value.text() == "-187,500 Ks"
    assert reports.net_cash_text.text() == "Total collected 512,500 Ks − money given out 700,000 Ks"
    assert reports.filters.buttons[TxType.ADD_MONEY].text() == "ထပ်ယူ (2)"
    rows = reports.table.rows
    assert rows[0].cells[0].text == "ထပ်ယူ" and [cell.text for cell in rows[0].cells[6:]] == ["500,000", "30,000"]
    assert [cell.text for cell in rows[1].cells[6:]] == ["200,000", "0"]
    assert [cell.text for cell in rows[2].cells[6:]] == ["–", "482,500"]
    assert [cell.text for cell in rows[-1].cells[6:]] == ["700,000", "512,500"]  # the totals row, for everyone

    path = tmp_path / "report.xlsx"
    export.write_report(path, report, shop.repo.all_loans(), sample=False, now=datetime(2026, 10, 21, 21, 0))
    sheet = load_workbook(path)["Counter report"]
    values = [[cell.value for cell in row] for row in sheet.iter_rows()]
    assert ["Money given out", 700_000, "Add money · 2"] in [row[:3] for row in values]
    assert ["Net cash", -187_500, "Total collected 512,500 Ks − money given out 700,000 Ks"] in [row[:3] for row in values]
    header = next(row for row in values if row[0] == "Type")
    assert header[6:9] == ["Loan paid", "Given out", "Total"]
    first = next(row for row in values if row[0] == "Add money")
    assert first[1:9] == ["U Mya", "B-1 · Normal", 30_000, 30_000, 0, None, 500_000, 30_000]


def test_history_shows_each_add_money_with_its_line(shop, tmp_path):
    now, later = a_day_with_add_money(shop.repo)
    events = [e for e in day_events(shop.repo, TODAY) if e.kind is EventKind.ADD_MONEY]
    assert [e.loan_id for e in events] == [now.id, later.id]
    assert event_lines(events[0], TODAY) == [
        "1 month · interest 30,000 → 30,000 (no rounding)",
        "The boss gives 500,000 Ks · now 1,500,000 at 3% from 21 Oct 2026",
        "Receipt No. 1 to the boss",
    ]
    assert event_lines(events[1], TODAY) == [
        "Interest paid later, from 1 Oct 2026",
        "The boss gives 200,000 Ks · now 1,200,000 at 3% from 1 Oct 2026",
        "Receipt No. 2 to the boss",
    ]
    assert [e.kind for e in loan_events(shop.repo, now.id)] == [EventKind.PAWN, EventKind.ADD_MONEY]
    history = shop.open_tab(4)
    assert history.filters.buttons[EventKind.ADD_MONEY].text() == "ထပ်ယူ (2)"
    history.filters.buttons[EventKind.ADD_MONEY].click()
    assert [row.cells[4].text for row in history.table.rows] == ["30,000", "–"]

    path = tmp_path / "history.xlsx"
    export.write_history(path, TODAY, day_events(shop.repo, TODAY), sample=False, now=datetime(2026, 10, 21, 21, 0))
    rows = [row for row in load_workbook(path).active.iter_rows(values_only=True) if row[1] == "Add money"]
    lent_column = s.XL_HISTORY_COLUMNS.index("Lent")
    assert [(row[12], row[lent_column], row[lent_column + 1]) for row in rows] == [
        (30_000, 500_000, 1_500_000), (0, 200_000, 1_200_000)
    ]


def test_historys_table_lists_the_money_given_as_lent(shop):
    now, _ = a_day_with_add_money(shop.repo)
    [payment] = [t for t in shop.repo.transactions_for_loan(now.id) if t.type is TxType.ADD_MONEY]
    assert lent(payment) == 500_000
    lent_column = [column.key for column in records.PAYMENT_COLUMNS].index("lent")
    rows = records.page(shop.repo, RecordList.PAYMENTS, Filters(choice=TxType.ADD_MONEY), Sort(lent_column, True))
    assert [lent(row.record) for row in rows] == [500_000, 200_000]  # largest first
