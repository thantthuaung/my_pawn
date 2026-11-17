# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""Tests for scripts/seed_sample_data.py: it must never touch the real database."""
from datetime import date
from decimal import Decimal

import pytest

from pawnshop import db
from pawnshop.repo import CaseStatus, Repo, Status, TxType
from scripts import seed_sample_data as seed_script

TODAY = date(2026, 10, 21)


def test_seed_builds_every_screen_state(tmp_path):
    conn = db.connect(tmp_path / "sample.db")
    repo = Repo(conn)
    repo.mark_as_sample()
    seed_script.seed(repo, TODAY)

    loans = repo.all_loans()
    assert {loan.status for loan in loans} == {Status.ACTIVE, Status.DONE, Status.FORFEITED}
    assert any(loan.current_start_date > TODAY for loan in loans)  # paid ahead
    # Every state but the two only older versions made: marked in Admin, and proof recorded on screen.
    assert {case.status for case in repo.lost_cases()} == set(CaseStatus) - {CaseStatus.MARKED, CaseStatus.PROOF}
    assert len(repo.lost_cases_due(TODAY)) == 2  # like the mockup's badge
    assert any(loan.reported_lost for loan in loans) and any(loan.redeemed_without_receipt for loan in loans)
    assert any(loan.current_rate == Decimal("2.5") for loan in loans)
    assert [loan.current_rate for loan in loans if loan.special_rate] == [Decimal("2.5")]  # under the threshold

    jobs = repo.open_write_jobs()
    assert len(jobs) == 4
    assert jobs[0].job_date < TODAY  # one left over from yesterday
    assert [job.money_given for job in jobs if job.type is TxType.ADD_MONEY] == [300_000]  # the boss gives it
    added = [t for loan in loans for t in repo.transactions_for_loan(loan.id) if t.type is TxType.ADD_MONEY]
    assert sorted(t.total_paid for t in added) == [0, 30_000]  # one paid later, one paid now

    first_line = repo.find_loans(date(2026, 10, 6), 500_000)
    assert len(first_line) == 3

    assert repo.loans_past_forfeit(TODAY)
    assert repo.loans_forfeit_soon(TODAY)
    assert {p.transaction.type for p in repo.payments_on(TODAY)} == {"redeem", "renew", "partial", "add_money"}
    assert len(repo.loans_pawned_on(TODAY)) == 2
    assert repo.audit_entries()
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
    assert Repo(conn).is_sample()
    assert len(Repo(conn).all_loans()) > 20
    conn.close()
    assert "Creating the sample database" in capsys.readouterr().out
