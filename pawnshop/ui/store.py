"""The repository with Qt signals, so every screen updates straight away.

The Counter strip and the Boss screen both listen to `jobs_changed`; it fires
in the same process as soon as a job is created, given back or closed.
"""
from __future__ import annotations

from collections.abc import Callable, Iterable
from datetime import date
from decimal import Decimal
from pathlib import Path

from PySide6.QtCore import QObject, QTimer, Signal

from pawnshop import backup
from pawnshop.repo import ActionResult, Loan, NewLoan, Repo, WriteJob


class Store(QObject):
    jobs_changed = Signal()
    loans_changed = Signal()
    day_changed = Signal()  # the PC clock passed midnight
    restored = Signal()  # every record was replaced from a backup

    def __init__(self, repo: Repo, today: Callable[[], date] = date.today, db_path: Path | None = None):
        """`db_path`: the database file, for backups (None: no automatic backups)."""
        super().__init__()
        self.repo = repo
        self.db_path = db_path
        self._today = today
        self._last_day = today()
        self.day_timer = QTimer(self)  # looks at the PC clock every 30 seconds
        self.day_timer.timeout.connect(self.check_day)
        self.day_timer.start(30_000)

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

    # ---------------------------------------------------------------- admin

    def update_loan(self, loan_id: int, changes: dict[str, object], reason: str) -> int:
        changed = self.repo.update_loan(loan_id, changes, reason)
        self.loans_changed.emit()
        self.jobs_changed.emit()  # the name or code on a receipt card may have changed
        return changed

    def mark_lost_receipt(self, loan_id: int, note: str) -> None:
        self.repo.mark_lost_receipt(loan_id, note)
        self.loans_changed.emit()

    def forfeit_loans(self, loan_ids: Iterable[int]) -> int:
        count = self.repo.forfeit_loans(loan_ids, today=self.today())
        self.loans_changed.emit()
        return count

    def set_go_live_date(self, day: date, reason: str) -> bool:
        """Admin: the first day in the app (spec 10.6). The Counter, Night entry and Reports use it."""
        changed = self.repo.set_go_live_date(day, today=self.today(), reason=reason)
        self.loans_changed.emit()
        return changed

    def set_rates(self, rate_low: Decimal, rate_high: Decimal, threshold: int, reason: str) -> int:
        changed = self.repo.set_rates(rate_low, rate_high, threshold, reason)
        self.loans_changed.emit()  # Night entry's rate chip
        return changed

    # -------------------------------------------------------------- backups

    def auto_backup(self) -> Path | None:
        """A copy in the backups folder (after Night entry is saved, and when the app closes)."""
        if self.db_path is None:
            return None
        return backup.auto_backup(self.repo.conn, self.db_path, self.repo.now())

    def back_up_now(self, folder: Path) -> Path:
        path = backup.back_up_to(self.repo.conn, folder, self.db_path, self.repo.now())
        self.repo.remember("last_backup_at", self.repo.now().isoformat(sep=" ", timespec="seconds"))
        self.repo.remember("last_backup_file", str(path))
        return path

    def restore(self, source: Path, reason: str) -> Path:
        """Copy the current records aside, then replace them with `source`.
        Returns the copy made first. Check the file with backup.check_backup before."""
        kept = self.repo.settings_kept_on_restore()
        before = backup.before_restore_copy(self.repo.conn, self.db_path, self.repo.now())
        backup.restore(self.repo.conn, source)
        self.repo.after_restore(kept, source.name, reason)
        self.restored.emit()
        self.loans_changed.emit()
        self.jobs_changed.emit()
        return before
