# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""Tests for scripts/seed_sample_data.py: it must never touch the real database."""
from datetime import date, timedelta
from decimal import Decimal

import pytest

from pawnshop import calc, db, security
from pawnshop.repo import CaseStatus, Repo, Status, TxType
from scripts import seed_sample_data as seed_script

TODAY = date(2026, 10, 21)


def test_seed_builds_what_the_demo_shows(tmp_path):
    """The sample for the boss's demo (DEMO.md, spec 8)."""
    conn = db.connect(tmp_path / "sample.db")
    repo = Repo(conn)
    repo.mark_as_sample()
    seed_script.seed(repo, TODAY)

    loans = repo.all_loans()
    assert len(loans) > 20
    assert all(not loan.customer_name.isascii() and not loan.address.isascii() for loan in loans)  # Burmese
    assert {loan.status for loan in loans} == {Status.ACTIVE, Status.DONE}
    assert any(loan.current_start_date > TODAY for loan in loans)  # paid ahead
    assert len(repo.loans_past_forfeit(TODAY)) == 2 and len(repo.loans_forfeit_soon(TODAY)) == 2
    assert any(loan.current_rate == Decimal("2.5") for loan in loans)  # above the threshold
    assert not any(loan.special_rate for loan in loans)  # the boss turns one on in the demo
    assert len(repo.find_loans(TODAY - timedelta(days=15), 500_000)) == 3  # "Pick the customer"

    [case] = repo.lost_cases()  # one, its loan found, the customer due back today
    assert case.status is CaseStatus.FOUND and case.due(TODAY) and repo.get_loan(case.loan_id).reported_lost

    jobs = repo.open_write_jobs()  # receipts waiting for the boss
    assert len(jobs) == 3 and jobs[0].job_date < TODAY  # one left over from yesterday
    assert [job.money_given for job in jobs if job.type is TxType.ADD_MONEY] == [500_000]  # he gives it
    redeemed = [p for p in repo.payments_on(TODAY) if p.transaction.type == "redeem"]
    assert len(redeemed) == 2
    assert {p.transaction.type for p in repo.payments_on(TODAY)} == {"redeem", "renew", "add_money"}
    assert repo.loans_pawned_on(TODAY) == []  # the demo's Night entry adds tonight's

    # The demo's loans: each found by the same day last month and its own amount, free to use.
    day = seed_script.demo_day(TODAY)
    assert day == date(2026, 9, 21)
    for what, amount in seed_script.DEMO.items():
        [loan] = repo.find_loans(day, amount)
        assert loan.status is Status.ACTIVE and not loan.reported_lost and loan.count_number is None, what
        assert not repo.open_jobs_for_loan(loan.id), what

    assert repo.audit_entries() == []  # the change log starts empty
    assert not repo.has_phones()
    assert repo.is_sample()
    conn.close()


def test_seed_refuses_the_real_database(tmp_path):
    real = tmp_path / "pawnshop.db"
    with pytest.raises(seed_script.UnsafeTarget):
        seed_script.check_target(real, real)
    with pytest.raises(seed_script.UnsafeTarget):
        seed_script.check_target(tmp_path / "PAWNSHOP.DB", real)


def test_seed_refuses_a_database_that_is_not_a_sample(tmp_path):
    other = tmp_path / "copy_of_real.db"
    db.connect(other).close()
    size = other.stat().st_size
    assert seed_script.main(["--db", str(other)]) == 1
    assert other.stat().st_size == size


def test_seed_main_can_be_run_again(tmp_path, capsys):
    target = tmp_path / "sample.db"
    assert seed_script.main(["--db", str(target)]) == 0
    assert seed_script.main(["--db", str(target)]) == 0
    conn = db.connect(target)
    repo = Repo(conn)
    assert repo.is_sample() and len(repo.all_loans()) > 20
    assert security.check_password("1234", *repo.password()) and repo.shop_name() == "Sample Pawn Shop"
    assert repo.audit_entries() == []  # the password and the shop name too: no row
    conn.close()
    out = capsys.readouterr().out
    assert "Creating the sample database" in out and "1 lost-receipt case." in out
    day = calc.format_date(seed_script.demo_day(date.today()))
    assert f"the Counter finds these loans by the date {day} and the amount:" in out
    assert "  455,000 Ks: renew" in out and "  800,000 Ks: special rate" in out
