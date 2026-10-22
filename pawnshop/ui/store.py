"""The repository with Qt signals, so every screen updates straight away.

The Counter strip and the Boss screen both listen to `jobs_changed`; it fires
in the same process as soon as a job is created, given back or closed.
"""
from __future__ import annotations

from collections.abc import Callable
from datetime import date
from decimal import Decimal

from PySide6.QtCore import QObject, QTimer, Signal

from pawnshop.repo import ActionResult, Loan, NewLoan, Repo, WriteJob


class Store(QObject):
    jobs_changed = Signal()
    loans_changed = Signal()
    day_changed = Signal()  # the PC clock passed midnight

    def __init__(self, repo: Repo, today: Callable[[], date] = date.today):
        super().__init__()
        self.repo = repo
        self._today = today
        self._last_day = today()
        self._timer = QTimer(self)
        self._timer.timeout.connect(self.check_day)
        self._timer.start(30_000)

    def today(self) -> date:
        return self._today()

    def set_clock(self, today: Callable[[], date]) -> None:
        """For tests."""
        self._today = today
        self.check_day()

    def check_day(self) -> None:
        day = self.today()
        if day != self._last_day:
            self._last_day = day
            self.day_changed.emit()

    # ------------------------------------------------------------ actions

    def add_loans(self, new_loans: list[NewLoan]) -> list[Loan]:
        """Night entry: save tonight's loans together (one database transaction)."""
        loans = self.repo.add_loans(new_loans)
        self.loans_changed.emit()
        return loans

    def redeem(self, loan_id: int, *, expected_total: int) -> ActionResult:
        result = self.repo.redeem(loan_id, today=self.today(), expected_total=expected_total)
        self.loans_changed.emit()
        if result.closed_jobs:
            self.jobs_changed.emit()
        return result

    def renew(self, loan_id: int, *, months_paid: Decimal, expected_total: int) -> ActionResult:
        result = self.repo.renew(
            loan_id, today=self.today(), months_paid=months_paid, expected_total=expected_total
        )
        self.loans_changed.emit()
        self.jobs_changed.emit()
        return result

    def partial_payment(
        self, loan_id: int, *, principal_paid: int, expected_total: int
    ) -> ActionResult:
        result = self.repo.partial_payment(
            loan_id, today=self.today(), principal_paid=principal_paid, expected_total=expected_total
        )
        self.loans_changed.emit()
        self.jobs_changed.emit()
        return result

    def give_back(self, job_id: int) -> WriteJob:
        job = self.repo.give_back(job_id)
        self.jobs_changed.emit()
        self.loans_changed.emit()
        return job
