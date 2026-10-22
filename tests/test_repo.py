"""Tests for pawnshop/db.py and pawnshop/repo.py.

The money actions use the section 4 scenarios, checked against what is saved.
"""
import sqlite3
from datetime import date, datetime
from decimal import Decimal as D

import pytest

from pawnshop import db
from pawnshop.repo import (
    InvalidInput,
    ItemCodeInUse,
    LineState,
    NewLoan,
    NotActive,
    QuoteChanged,
    ReceiptWithBoss,
    Repo,
    Snapshot,
    Status,
    TxType,
)

TODAY = date(2026, 10, 21)


@pytest.fixture
def repo(tmp_path):
    conn = db.connect(tmp_path / "pawnshop.db")
    yield Repo(conn, now=lambda: datetime(2026, 10, 21, 10, 0))
    conn.close()


def add_loan(repo, pawn_date, amount, code="B-14", name="U Aung Kyaw"):
    [loan] = repo.add_loans(
        [NewLoan(pawn_date, code, name, "No. 12, Bogyoke Road", amount, "Gold necklace, 1 kyattha")]
    )
    return loan


# ============================================== schema and migrations


def test_new_database_has_schema_and_default_settings(repo):
    assert db.schema_version(repo.conn) == db.SCHEMA_VERSION == 3
    settings = repo.rate_settings()
    assert (settings.rate_low, settings.rate_high, settings.threshold) == (D("3"), D("2.5"), 2_000_000)
    assert repo.partial_resets_forfeit()
    assert not repo.is_sample()


def test_reopening_keeps_data_and_does_not_migrate_again(tmp_path):
    path = tmp_path / "pawnshop.db"
    conn = db.connect(path)
    add_loan(Repo(conn), TODAY, 455_000)
    conn.close()

    conn = db.connect(path)
    assert db.schema_version(conn) == db.SCHEMA_VERSION
    assert len(Repo(conn).all_loans()) == 1
    conn.close()


def test_database_from_newer_app_is_refused(tmp_path):
    path = tmp_path / "pawnshop.db"
    conn = db.connect(path)
    conn.execute("UPDATE settings SET value = '99' WHERE key = 'schema_version'")
    conn.close()
    with pytest.raises(db.DatabaseTooNew):
        db.connect(path)


def test_failed_migration_step_changes_nothing(tmp_path, monkeypatch):
    path = tmp_path / "pawnshop.db"
    db.connect(path).close()

    def broken_step(conn):
        conn.execute("CREATE TABLE new_table (id INTEGER)")
        raise RuntimeError("power cut")

    current = db.SCHEMA_VERSION
    monkeypatch.setattr(db, "MIGRATIONS", [*db.MIGRATIONS, broken_step])
    monkeypatch.setattr(db, "SCHEMA_VERSION", current + 1)
    with pytest.raises(RuntimeError):
        db.connect(path)

    conn = sqlite3.connect(path)
    assert db.schema_version(conn) == current
    assert not conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'new_table'").fetchone()
    conn.close()


# ========================================================= night entry


def test_add_loans_saves_loans_with_pawn_transactions(repo):
    small, big = repo.add_loans(
        [
            NewLoan(TODAY, "B-01", "ဦးအောင်ကျော်", "အမှတ် ၁၂၊ ဗိုလ်ချုပ်လမ်း", 455_000, "Gold ring, 4 pe"),
            NewLoan(TODAY, "B-02", "Daw Khin Mar", "No. 45, 32nd Street", 2_400_000, "Gold bangle"),
        ]
    )
    assert small.current_rate == D("3")
    assert big.current_rate == D("2.5")
    assert small.customer_name == "ဦးအောင်ကျော်"  # Burmese round-trips
    assert small.status is Status.ACTIVE
    assert small.current_amount == small.original_amount == 455_000
    assert small.current_start_date == small.forfeit_from_date == TODAY
    assert small.forfeit_date == date(2027, 10, 21)

    [pawn] = repo.transactions_for_loan(small.id)
    assert pawn.type is TxType.PAWN
    assert pawn.business_date == TODAY
    assert (pawn.rate_used, pawn.new_amount, pawn.new_start_date) == (D("3"), 455_000, TODAY)
    assert repo.loans_pawned_on(TODAY) == [small, big]


def test_item_code_and_text_are_cleaned(repo):
    loan = add_loan(repo, TODAY, 100_000, code="  b-14 ", name="  U Aung Kyaw ")
    assert loan.item_code == "B-14"
    assert loan.customer_name == "U Aung Kyaw"


@pytest.mark.parametrize(
    "field, value",
    [
        ("item_code", " "),
        ("customer_name", ""),
        ("address", "   "),
        ("description", ""),
        ("original_amount", 0),
        ("original_amount", -5),
        ("original_amount", 455_000.0),
    ],
)
def test_add_loans_rejects_missing_or_bad_fields(repo, field, value):
    values = dict(
        pawn_date=TODAY, item_code="B-01", customer_name="U Aung Kyaw",
        address="No. 12", original_amount=455_000, description="Gold ring",
    )
    values[field] = value
    with pytest.raises(InvalidInput):
        repo.add_loans([NewLoan(**values)])
    assert repo.all_loans() == []


def test_active_item_code_is_blocked_and_nothing_is_saved(repo):
    add_loan(repo, TODAY, 100_000, code="B-14")
    with pytest.raises(ItemCodeInUse):
        repo.add_loans(
            [
                NewLoan(TODAY, "B-20", "Ko Min", "No. 1", 200_000, "Gold ring"),
                NewLoan(TODAY, "b-14", "Ko Aung", "No. 2", 300_000, "Gold chain"),
            ]
        )
    assert [loan.item_code for loan in repo.all_loans()] == ["B-14"]


def test_same_item_code_twice_in_one_batch_is_blocked(repo):
    with pytest.raises(ItemCodeInUse):
        repo.add_loans(
            [
                NewLoan(TODAY, "B-20", "Ko Min", "No. 1", 200_000, "Gold ring"),
                NewLoan(TODAY, "B-20", "Ko Aung", "No. 2", 300_000, "Gold chain"),
            ]
        )
    assert repo.all_loans() == []


def test_item_code_of_done_loan_can_be_reused(repo):
    old = add_loan(repo, date(2026, 9, 10), 455_000, code="B-14")
    repo.redeem(old.id, today=TODAY, expected_total=482_500)
    new = add_loan(repo, TODAY, 100_000, code="B-14")
    assert repo.active_loan_with_item_code("b-14") == new


# ============================================================== finding


def test_find_loans_by_first_line_any_status(repo):
    a = add_loan(repo, date(2026, 9, 10), 500_000, code="B-05", name="U Myint Swe")
    b = add_loan(repo, date(2026, 9, 10), 500_000, code="B-06", name="Daw Ni Ni Win")
    add_loan(repo, date(2026, 9, 10), 600_000, code="B-07")
    add_loan(repo, date(2026, 9, 11), 500_000, code="B-08")
    repo.redeem(b.id, today=TODAY, expected_total=530_000)

    found = repo.find_loans(date(2026, 9, 10), 500_000)
    assert [loan.id for loan in found] == [a.id, b.id]
    assert [loan.status for loan in found] == [Status.ACTIVE, Status.DONE]


def test_search_by_name_address_or_item_code(repo):
    a = add_loan(repo, TODAY, 100_000, code="B-01", name="ဦးအောင်ကျော်")
    b = add_loan(repo, TODAY, 100_000, code="C-50", name="Daw Khin Mar")
    assert repo.search_loans("အောင်") == [a]
    assert repo.search_loans("khin") == [b]
    assert repo.search_loans("c-5") == [b]
    assert repo.search_loans("Bogyoke") == [b, a]  # newest first
    assert repo.search_loans("%") == []
    assert repo.search_loans("  ") == []


# =============================================================== redeem


def test_redeem_scenario_1(repo):
    loan = add_loan(repo, date(2026, 9, 10), 455_000)
    result = repo.redeem(loan.id, today=TODAY, expected_total=482_500)

    loan = repo.get_loan(loan.id)
    assert loan.status is Status.DONE
    assert loan.done_date == TODAY
    assert result.write_job is None
    assert repo.open_write_jobs() == []

    tx = result.transaction
    assert tx.type is TxType.REDEEM
    assert tx.business_date == TODAY
    assert (tx.months_owed, tx.months_paid, tx.rate_used) == (2, 2, D("3"))
    assert tx.interest_exact_x100 == 2_730_000
    assert tx.interest_exact == D("27300")
    assert tx.interest_collected == 27_500
    assert tx.rounding_diff_x100 == 20_000
    assert (tx.principal_paid, tx.total_paid) == (455_000, 482_500)


def test_redeem_while_paid_ahead_collects_loan_only(repo):
    loan = add_loan(repo, date(2026, 9, 10), 455_000)
    repo.renew(loan.id, today=TODAY, months_paid=2, expected_total=27_500)  # start 10 Nov
    result = repo.redeem(loan.id, today=date(2026, 11, 1), expected_total=455_000)
    assert result.transaction.interest_collected == 0
    assert result.transaction.months_owed == 0


def test_wrong_expected_total_changes_nothing(repo):
    loan = add_loan(repo, date(2026, 9, 10), 455_000)
    with pytest.raises(QuoteChanged):
        repo.redeem(loan.id, today=TODAY, expected_total=480_000)
    assert repo.get_loan(loan.id).status is Status.ACTIVE
    assert [tx.type for tx in repo.transactions_for_loan(loan.id)] == [TxType.PAWN]


def test_done_loan_cannot_be_collected_again(repo):
    loan = add_loan(repo, date(2026, 9, 10), 455_000)
    repo.redeem(loan.id, today=TODAY, expected_total=482_500)
    with pytest.raises(NotActive):
        repo.redeem(loan.id, today=TODAY, expected_total=482_500)
    with pytest.raises(NotActive):
        repo.renew(loan.id, today=TODAY, months_paid=2, expected_total=27_500)
    with pytest.raises(NotActive):
        repo.partial_payment(loan.id, today=TODAY, principal_paid=100_000, expected_total=127_500)


# ================================================================ renew


def test_renew_all_scenario_2(repo):
    loan = add_loan(repo, date(2026, 9, 10), 455_000)
    result = repo.renew(loan.id, today=TODAY, months_paid=2, expected_total=27_500)

    loan = repo.get_loan(loan.id)
    assert loan.status is Status.ACTIVE
    assert loan.current_amount == 455_000
    assert loan.current_rate == D("3")
    assert loan.current_start_date == date(2026, 11, 10)
    assert loan.forfeit_from_date == date(2026, 11, 10)
    assert loan.forfeit_date == date(2027, 11, 10)
    assert loan.has_open_job

    tx = result.transaction
    assert (tx.months_owed, tx.months_paid) == (2, 2)
    assert (tx.interest_collected, tx.rounding_diff_x100) == (27_500, 20_000)
    assert (tx.principal_paid, tx.total_paid) == (0, 27_500)
    assert (tx.new_amount, tx.new_start_date) == (455_000, date(2026, 11, 10))

    job = result.write_job
    assert (job.job_date, job.job_number) == (TODAY, 1)
    assert (job.line_date, job.line_amount) == (date(2026, 11, 10), 455_000)
    assert job.given_back_at is None


def test_renew_one_month_scenario_3(repo):
    loan = add_loan(repo, date(2026, 9, 10), 455_000)
    result = repo.renew(loan.id, today=TODAY, months_paid=1, expected_total=13_500)
    tx = result.transaction
    assert (tx.months_owed, tx.months_paid) == (2, 1)
    assert tx.interest_exact_x100 == 1_365_000
    assert tx.rounding_diff_x100 == -15_000
    assert repo.get_loan(loan.id).current_start_date == date(2026, 10, 10)


def test_renew_with_half_month_scenario_4(repo):
    today = date(2026, 11, 5)
    loan = add_loan(repo, date(2026, 10, 1), 300_000)
    result = repo.renew(loan.id, today=today, months_paid=D("1.5"), expected_total=13_500)
    assert result.transaction.months_paid == D("1.5")
    assert repo.get_loan(loan.id).current_start_date == today
    assert result.write_job.line_date == today


def test_renew_refused_while_paid_ahead(repo):
    loan = add_loan(repo, date(2026, 9, 10), 455_000)
    job = repo.renew(loan.id, today=TODAY, months_paid=2, expected_total=27_500).write_job
    repo.give_back(job.id)
    with pytest.raises(InvalidInput):
        repo.renew(loan.id, today=date(2026, 11, 1), months_paid=1, expected_total=13_500)


def test_renew_month_not_offered_is_refused(repo):
    loan = add_loan(repo, date(2026, 9, 10), 455_000)
    with pytest.raises(InvalidInput):
        repo.renew(loan.id, today=TODAY, months_paid=3, expected_total=41_000)
    assert repo.open_write_jobs() == []


# ====================================================== partial payment


def test_partial_payment_scenario_5(repo):
    loan = add_loan(repo, date(2026, 9, 25), 215_000)
    result = repo.partial_payment(loan.id, today=TODAY, principal_paid=100_000, expected_total=106_500)

    loan = repo.get_loan(loan.id)
    assert (loan.current_amount, loan.current_rate) == (115_000, D("3"))
    assert loan.current_start_date == loan.forfeit_from_date == TODAY
    assert loan.original_amount == 215_000  # the first line never changes

    tx = result.transaction
    assert (tx.months_owed, tx.months_paid, tx.rate_used) == (1, 1, D("3"))
    assert (tx.interest_exact_x100, tx.interest_collected) == (645_000, 6_500)
    assert (tx.principal_paid, tx.total_paid, tx.new_amount) == (100_000, 106_500, 115_000)
    assert (result.write_job.line_date, result.write_job.line_amount) == (TODAY, 115_000)


def test_partial_payment_crossing_threshold_scenario_6(repo):
    loan = add_loan(repo, date(2026, 10, 1), 2_400_000)
    assert loan.current_rate == D("2.5")
    repo.partial_payment(loan.id, today=TODAY, principal_paid=500_000, expected_total=560_000)
    loan = repo.get_loan(loan.id)
    assert (loan.current_amount, loan.current_rate) == (1_900_000, D("3"))


def test_partial_without_forfeit_reset_keeps_the_forfeit_clock(repo):
    repo.set_setting("partial_resets_forfeit", "0")
    loan = add_loan(repo, date(2026, 9, 25), 215_000)
    result = repo.partial_payment(loan.id, today=TODAY, principal_paid=100_000, expected_total=106_500)
    repo.give_back(result.write_job.id)
    loan = repo.get_loan(loan.id)
    assert loan.current_start_date == TODAY
    assert loan.forfeit_from_date == date(2026, 9, 25)
    assert loan.forfeit_date == date(2027, 9, 25)

    # A renewal always moves the forfeit clock.
    repo.renew(loan.id, today=date(2026, 11, 21), months_paid=1, expected_total=3_500)
    assert repo.get_loan(loan.id).forfeit_from_date == date(2026, 11, 21)


def test_partial_while_paid_ahead_keeps_start_date(repo):
    loan = add_loan(repo, date(2026, 9, 10), 455_000)
    job = repo.renew(loan.id, today=TODAY, months_paid=2, expected_total=27_500).write_job
    repo.give_back(job.id)
    result = repo.partial_payment(
        loan.id, today=date(2026, 11, 1), principal_paid=100_000, expected_total=100_000
    )
    assert repo.get_loan(loan.id).current_start_date == date(2026, 11, 10)
    assert result.write_job.line_date == date(2026, 11, 10)


def test_partial_uses_rates_in_force_that_day(repo):
    loan = add_loan(repo, date(2026, 9, 25), 215_000)
    repo.set_rates(D("4"), D("2.5"), 2_000_000, reason="New rates")
    # Interest owed is still at the loan's 3%; the new amount gets 4%.
    repo.partial_payment(loan.id, today=TODAY, principal_paid=100_000, expected_total=106_500)
    assert repo.get_loan(loan.id).current_rate == D("4")


@pytest.mark.parametrize("paid", [0, 215_000, 300_000])
def test_partial_with_bad_amount_is_refused(repo, paid):
    loan = add_loan(repo, date(2026, 9, 25), 215_000)
    with pytest.raises(InvalidInput):
        repo.partial_payment(loan.id, today=TODAY, principal_paid=paid, expected_total=6_500 + paid)


def test_money_action_is_all_or_nothing(repo, monkeypatch):
    loan = add_loan(repo, date(2026, 9, 10), 455_000)

    def broken(*args):
        raise RuntimeError("disk full")

    monkeypatch.setattr(repo, "_insert_write_job", broken)
    with pytest.raises(RuntimeError):
        repo.renew(loan.id, today=TODAY, months_paid=2, expected_total=27_500)

    assert repo.get_loan(loan.id).current_start_date == date(2026, 9, 10)
    assert [tx.type for tx in repo.transactions_for_loan(loan.id)] == [TxType.PAWN]


def test_exact_interest_with_three_decimals_is_saved_to_the_hundredth(repo):
    # 2,000,001 × 2.5% = 50,000.025 (spec section 5)
    loan = add_loan(repo, date(2026, 10, 1), 2_000_001)
    result = repo.redeem(loan.id, today=TODAY, expected_total=2_050_001)
    tx = result.transaction
    assert tx.interest_exact_x100 == 5_000_003
    assert tx.rounding_diff_x100 == -3
    assert tx.interest_exact_x100 + tx.rounding_diff_x100 == tx.interest_collected * 100


# =========================================================== write jobs


def test_job_numbers_run_per_day_and_are_never_reused(repo):
    a = add_loan(repo, date(2026, 9, 10), 455_000, code="B-01")
    b = add_loan(repo, date(2026, 9, 10), 455_000, code="B-02")
    c = add_loan(repo, date(2026, 9, 10), 455_000, code="B-03")
    d = add_loan(repo, date(2026, 9, 10), 455_000, code="B-04")

    first = repo.renew(a.id, today=TODAY, months_paid=1, expected_total=13_500).write_job
    repo.give_back(first.id)
    second = repo.renew(b.id, today=TODAY, months_paid=1, expected_total=13_500).write_job
    third = repo.renew(c.id, today=TODAY, months_paid=1, expected_total=13_500).write_job
    next_day = repo.renew(d.id, today=date(2026, 10, 22), months_paid=1, expected_total=13_500).write_job

    assert [first.job_number, second.job_number, third.job_number] == [1, 2, 3]
    assert (next_day.job_date, next_day.job_number) == (date(2026, 10, 22), 1)


def test_open_jobs_list_oldest_first_with_card_details(repo):
    a = add_loan(repo, date(2026, 9, 10), 455_000, code="B-01", name="ဦးအောင်ကျော်")
    b = add_loan(repo, date(2026, 9, 25), 215_000, code="B-02", name="Daw Khin Mar")
    repo.partial_payment(b.id, today=date(2026, 10, 22), principal_paid=100_000, expected_total=106_500)
    repo.renew(a.id, today=TODAY, months_paid=2, expected_total=27_500)

    yesterday_job, today_job = repo.open_write_jobs()
    assert (yesterday_job.job_date, yesterday_job.job_number) == (TODAY, 1)
    assert yesterday_job.customer_name == "ဦးအောင်ကျော်"
    assert yesterday_job.item_code == "B-01"
    assert yesterday_job.type is TxType.RENEW
    assert (yesterday_job.first_line_date, yesterday_job.first_line_amount) == (date(2026, 9, 10), 455_000)
    assert (yesterday_job.line_date, yesterday_job.line_amount) == (date(2026, 11, 10), 455_000)
    assert today_job.type is TxType.PARTIAL
    assert today_job.job_date == date(2026, 10, 22)


def test_give_back_closes_the_job(repo):
    loan = add_loan(repo, date(2026, 9, 10), 455_000)
    job = repo.renew(loan.id, today=TODAY, months_paid=2, expected_total=27_500).write_job

    closed = repo.give_back(job.id)
    assert closed.given_back_at == "2026-10-21 10:00:00"
    assert repo.open_write_jobs() == []
    assert not repo.get_loan(loan.id).has_open_job
    with pytest.raises(InvalidInput):
        repo.give_back(job.id)


def test_receipt_lines(repo):
    loan = add_loan(repo, date(2026, 9, 10), 455_000)
    renew_job = repo.renew(loan.id, today=TODAY, months_paid=1, expected_total=13_500).write_job
    repo.give_back(renew_job.id)
    # Start is now 10 Oct, so 1 month is owed again: 13,500 + 55,000.
    repo.partial_payment(loan.id, today=TODAY, principal_paid=55_000, expected_total=68_500)

    lines = repo.receipt_lines(loan.id)
    assert [(line.type, line.line_date, line.amount, line.state) for line in lines] == [
        (TxType.PAWN, date(2026, 9, 10), 455_000, LineState.WRITTEN),
        (TxType.RENEW, date(2026, 10, 10), 455_000, LineState.WRITTEN),
        (TxType.PARTIAL, TODAY, 400_000, LineState.WAITING),
    ]


# ============================== receipt still with the boss (spec 3.9)


def test_renew_and_partial_blocked_while_receipt_with_boss(repo):
    loan = add_loan(repo, date(2026, 9, 10), 455_000)
    job = repo.renew(loan.id, today=TODAY, months_paid=1, expected_total=13_500).write_job
    assert [j.id for j in repo.open_jobs_for_loan(loan.id)] == [job.id]

    with pytest.raises(ReceiptWithBoss) as blocked:
        repo.renew(loan.id, today=TODAY, months_paid=1, expected_total=13_500)
    assert blocked.value.job.job_number == 1
    with pytest.raises(ReceiptWithBoss):
        repo.partial_payment(loan.id, today=TODAY, principal_paid=55_000, expected_total=68_500)
    assert len(repo.transactions_for_loan(loan.id)) == 2  # pawn and the first renew only

    repo.give_back(job.id)
    repo.renew(loan.id, today=TODAY, months_paid=1, expected_total=13_500)  # allowed now


def test_redeem_while_receipt_with_boss_closes_the_job(repo):
    loan = add_loan(repo, date(2026, 9, 10), 455_000)
    other = add_loan(repo, date(2026, 9, 10), 455_000, code="B-15")
    job = repo.renew(loan.id, today=TODAY, months_paid=1, expected_total=13_500).write_job
    other_job = repo.renew(other.id, today=TODAY, months_paid=1, expected_total=13_500).write_job

    # Start is now 10 Oct, so 1 month is owed: 455,000 + 13,500.
    result = repo.redeem(loan.id, today=TODAY, expected_total=468_500)

    [closed] = result.closed_jobs
    assert closed.id == job.id
    assert closed.given_back_at is not None
    assert "redeemed" in closed.close_reason
    assert [j.id for j in repo.open_write_jobs()] == [other_job.id]  # only this loan's job closed
    assert not repo.get_loan(loan.id).has_open_job
    assert repo.receipt_lines(loan.id)[-1].state is LineState.NOT_WRITTEN


def test_redeem_without_open_job_closes_nothing(repo):
    loan = add_loan(repo, date(2026, 9, 10), 455_000)
    assert repo.redeem(loan.id, today=TODAY, expected_total=482_500).closed_jobs == ()


def test_normal_give_back_has_no_close_reason(repo):
    loan = add_loan(repo, date(2026, 9, 10), 455_000)
    job = repo.renew(loan.id, today=TODAY, months_paid=1, expected_total=13_500).write_job
    assert repo.give_back(job.id).close_reason is None


def old_database(path, version):
    """A database made by an older app: the first `version` steps, with one loan
    (B-14) pawned and renewed, written the way that app wrote them."""
    conn = sqlite3.connect(path, isolation_level=None)
    for step in db.MIGRATIONS[:version]:
        step(conn)
    conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('schema_version', ?)", (str(version),))
    conn.execute(
        """
        INSERT INTO loans (id, item_code, pawn_date, original_amount, customer_name, address,
            description, current_amount, current_rate, current_start_date, forfeit_from_date,
            created_at, updated_at)
        VALUES (1, 'B-14', '2026-09-10', 455000, 'U Aung Kyaw', 'No. 12, Bogyoke Road',
            'Gold ring', 455000, '3', '2026-10-10', '2026-10-10', '2026-09-10 20:00:00', '2026-10-10 10:00:00')
        """
    )
    conn.executemany(
        "INSERT INTO transactions (loan_id, type, business_date, created_at, new_amount, new_start_date)"
        " VALUES (1, ?, ?, ?, 455000, ?)",
        [
            ("pawn", "2026-09-10", "2026-09-10 20:00:00", "2026-09-10"),
            ("renew", "2026-10-10", "2026-10-10 10:00:00", "2026-10-10"),
        ],
    )
    return conn


def test_version_1_database_is_upgraded_and_keeps_its_data(tmp_path):
    path = tmp_path / "pawnshop.db"
    old_database(path, 1).close()

    conn = db.connect(path)
    assert db.schema_version(conn) == db.SCHEMA_VERSION
    columns = [row["name"] for row in conn.execute("PRAGMA table_info(write_jobs)")]
    assert "close_reason" in columns
    assert len(Repo(conn).all_loans()) == 1
    conn.close()


def test_upgrade_fills_in_each_transactions_snapshot_from_before_later_edits(tmp_path):
    path = tmp_path / "pawnshop.db"
    conn = old_database(path, 2)
    # Admin edits after the pawn, before the renewal: the name and the first line's amount.
    conn.executemany(
        "INSERT INTO audit_log (at, loan_id, what, old_value, new_value, reason) VALUES (?, 1, ?, ?, ?, 'Typo')",
        [
            ("2026-09-20 09:00:00", "customer_name", "U Aung Kyaw", "U Aung Kyaw Win"),
            ("2026-09-20 09:00:00", "original_amount", "450000", "455000"),
            ("2026-10-15 09:00:00", "address", "No. 12, Bogyoke Road", "No. 7, 45th Street"),
        ],
    )
    conn.execute(
        "UPDATE loans SET customer_name = 'U Aung Kyaw Win', address = 'No. 7, 45th Street' WHERE id = 1"
    )
    conn.close()

    conn = db.connect(path)
    pawn, renew = Repo(conn).transactions_for_loan(1)
    assert pawn.snapshot == Snapshot("U Aung Kyaw", "No. 12, Bogyoke Road", "B-14", date(2026, 9, 10), 450_000)
    assert renew.snapshot == Snapshot("U Aung Kyaw Win", "No. 12, Bogyoke Road", "B-14", date(2026, 9, 10), 455_000)
    conn.close()


def test_transactions_keep_their_snapshot_when_admin_edits_the_loan(repo):
    loan = add_loan(repo, date(2026, 9, 10), 455_000)
    repo.renew(loan.id, today=TODAY, months_paid=1, expected_total=13_500)
    repo.update_loan(
        loan.id, {"customer_name": "U Aung Kyaw Win", "item_code": "C-01", "original_amount": 450_000}, "Typo"
    )
    pawn, renew = repo.transactions_for_loan(loan.id)
    assert pawn.snapshot == renew.snapshot == Snapshot(
        "U Aung Kyaw", "No. 12, Bogyoke Road", "B-14", date(2026, 9, 10), 455_000
    )
    redeem = repo.redeem(loan.id, today=TODAY, expected_total=repo.quote_redeem(repo.get_loan(loan.id), TODAY).total)
    assert redeem.transaction.snapshot == Snapshot(
        "U Aung Kyaw Win", "No. 12, Bogyoke Road", "C-01", date(2026, 9, 10), 450_000
    )


# ================================================================ admin


def test_update_loan_logs_each_changed_field(repo):
    loan = add_loan(repo, TODAY, 455_000)
    changed = repo.update_loan(
        loan.id,
        {"customer_name": "U Aung Kyaw Win", "address": "No. 7, 45th Street", "description": loan.description},
        reason="Typing mistake at night entry",
    )
    assert changed == 2
    entries = repo.audit_entries()
    assert [(e.what, e.old_value, e.new_value) for e in entries] == [
        ("address", "No. 12, Bogyoke Road", "No. 7, 45th Street"),
        ("customer_name", "U Aung Kyaw", "U Aung Kyaw Win"),
    ]
    assert {e.reason for e in entries} == {"Typing mistake at night entry"}
    assert entries[0].item_code == "B-14"


def test_update_loan_needs_a_reason(repo):
    loan = add_loan(repo, TODAY, 455_000)
    with pytest.raises(InvalidInput):
        repo.update_loan(loan.id, {"customer_name": "Someone else"}, reason="  ")
    assert repo.get_loan(loan.id).customer_name == "U Aung Kyaw"


def test_update_loan_cannot_take_an_active_item_code(repo):
    add_loan(repo, TODAY, 100_000, code="B-01")
    other = add_loan(repo, TODAY, 100_000, code="B-02")
    with pytest.raises(ItemCodeInUse):
        repo.update_loan(other.id, {"item_code": "B-01"}, reason="Moved box")


def test_change_log_cannot_be_edited_or_deleted(repo):
    loan = add_loan(repo, TODAY, 455_000)
    repo.update_loan(loan.id, {"address": "No. 7"}, reason="Moved")
    with pytest.raises(sqlite3.IntegrityError):
        repo.conn.execute("UPDATE audit_log SET reason = 'hidden'")
    with pytest.raises(sqlite3.IntegrityError):
        repo.conn.execute("DELETE FROM audit_log")


def test_mark_lost_receipt(repo):
    loan = add_loan(repo, TODAY, 455_000)
    with pytest.raises(InvalidInput):
        repo.mark_lost_receipt(loan.id, "")
    repo.mark_lost_receipt(loan.id, "Checked NRC against the paper book")
    loan = repo.get_loan(loan.id)
    assert loan.lost_receipt
    assert loan.lost_receipt_note == "Checked NRC against the paper book"
    [entry] = repo.audit_entries()
    assert (entry.what, entry.old_value, entry.new_value) == ("lost_receipt", "0", "1")


def test_forfeit_only_from_the_day_after_the_forfeit_date(repo):
    loan = add_loan(repo, date(2025, 10, 21), 455_000)  # forfeit date 21 Oct 2026: today
    assert loan.forfeitable_from == date(2026, 10, 22)
    assert repo.loans_past_forfeit(TODAY) == []
    assert repo.loans_forfeit_soon(TODAY) == [loan]  # from tomorrow
    with pytest.raises(InvalidInput, match="cannot be forfeited until 2026-10-22"):
        repo.forfeit_loans([loan.id], today=TODAY)

    day_after = date(2026, 10, 22)
    assert repo.loans_past_forfeit(day_after) == [loan]
    assert repo.loans_forfeit_soon(day_after) == []
    assert repo.forfeit_loans([loan.id], today=day_after) == 1
    loan = repo.get_loan(loan.id)
    assert loan.status is Status.FORFEITED
    assert repo.transactions_for_loan(loan.id)[-1].type is TxType.FORFEIT
    assert repo.audit_entries()[0].new_value == "forfeited"


def test_forfeit_soon_window(repo):
    """The next 30 days: loans that can be forfeited from tomorrow to 30 days from now."""
    soon = add_loan(repo, date(2025, 11, 19), 100_000, code="B-01")  # forfeit 19 Nov, from 20 Nov: 30 days
    add_loan(repo, date(2025, 11, 20), 100_000, code="B-02")  # forfeit 20 Nov, from 21 Nov: 31 days
    add_loan(repo, date(2025, 10, 20), 100_000, code="B-03")  # forfeit yesterday: already past
    assert repo.loans_forfeit_soon(TODAY) == [soon]
    assert [loan.item_code for loan in repo.loans_past_forfeit(TODAY)] == ["B-03"]


def test_set_rates_logs_and_affects_new_loans_only(repo):
    old = add_loan(repo, TODAY, 1_500_000, code="B-01")
    changed = repo.set_rates(D("3.5"), D("2"), 1_000_000, reason="Owner's new rates")
    assert changed == 3
    assert repo.get_loan(old.id).current_rate == D("3")
    new = add_loan(repo, TODAY, 1_500_000, code="B-02")
    assert new.current_rate == D("2")
    assert {e.what for e in repo.audit_entries()} == {"rate_low", "rate_high", "rate_threshold"}


@pytest.mark.parametrize("key", ["password_hash", "password_salt", "schema_version", "sample_data"])
def test_protected_settings_cannot_be_set_directly(repo, key):
    with pytest.raises(InvalidInput):
        repo.set_setting(key, "x")


# ============================================================== reports


def test_payments_on_a_day(repo):
    a = add_loan(repo, date(2026, 9, 10), 455_000, code="B-01")
    b = add_loan(repo, date(2026, 9, 10), 455_000, code="B-02")
    c = add_loan(repo, date(2026, 9, 25), 215_000, code="B-03")
    d = add_loan(repo, date(2026, 9, 10), 455_000, code="B-04")
    repo.redeem(a.id, today=TODAY, expected_total=482_500)
    repo.renew(b.id, today=TODAY, months_paid=2, expected_total=27_500)
    repo.partial_payment(c.id, today=TODAY, principal_paid=100_000, expected_total=106_500)
    repo.renew(d.id, today=date(2026, 10, 22), months_paid=2, expected_total=27_500)

    payments = repo.payments_on(TODAY)
    assert [(p.transaction.type, p.item_code, p.transaction.total_paid) for p in payments] == [
        (TxType.REDEEM, "B-01", 482_500),
        (TxType.RENEW, "B-02", 27_500),
        (TxType.PARTIAL, "B-03", 106_500),
    ]
