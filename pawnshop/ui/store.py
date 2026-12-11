# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""The repository with Qt signals, so every screen updates straight away.

The Counter strip and the Boss screen both listen to `jobs_changed`; it fires
in the same process as soon as a job is created, given back or closed.
"""
from __future__ import annotations

import logging
import sqlite3
from collections.abc import Callable, Iterable
from datetime import date, time
from decimal import Decimal
from pathlib import Path

from PySide6.QtCore import QObject, QTimer, Signal

from pawnshop import backup, closing
from pawnshop.repo import (
    APP_SIZE,
    WORDS,
    BOSS_SCREEN_ON,
    CUSTOMER_SCREEN_ON,
    ActionResult,
    CancelledAddMoney,
    CancelledPayment,
    CaseStatus,
    ClosingSummary,
    CountJob,
    Loan,
    LostCase,
    NewLoan,
    NewLostCase,
    Repo,
    TxType,
    WriteJob,
)
from pawnshop.ui.phone_service import PhoneService

log = logging.getLogger("pawnshop")


class Store(QObject):
    jobs_changed = Signal()
    loans_changed = Signal()
    lost_changed = Signal()  # a lost-receipt case was opened or moved on
    day_changed = Signal()  # the PC clock passed midnight
    restored = Signal()  # every record was replaced from a backup
    item_numbers_changed = Signal()  # Admin set a year's letter or the next number
    counts_changed = Signal()  # a payment was sent to be counted, counted or cancelled
    shop_name_changed = Signal()  # Admin set the shop name (the empty Customer screen shows it)
    screens_changed = Signal()  # Admin picked which screen shows the Boss and Customer screens

    def __init__(
        self, repo: Repo, today: Callable[[], date] = date.today, db_path: Path | None = None,
        phones: PhoneService | None = None,
    ):
        """`db_path`: the database file, for backups (None: no automatic backups).
        `phones`: the boss's phones (spec 6.12); None: the password on the PC only."""
        super().__init__()
        self.repo = repo
        self.db_path = db_path
        self.phones = phones
        self.night_lines: Callable[[], list[NewLoan]] = list  # tonight's unsaved list (Night entry sets this)
        self._today = today
        self._last_day = today()
        self.day_timer = QTimer(self)  # looks at the PC clock every 30 seconds (the day; closing time)
        self.day_timer.timeout.connect(self.check_day)
        self.day_timer.start(30_000)

    def today(self) -> date:
        return self._today()

    def has_phones(self) -> bool:
        """The boss has added a phone: his OK is asked on it (spec 6.12). Until then, the
        password is typed on the PC, as before."""
        return self.phones is not None and self.phones.has_approval_phones()  # the backup phone approves nothing

    def backup_phone_warning(self) -> str:
        """"Backup phone away since 2:14 PM": the shop's backup phone away 30 minutes in shop hours."""
        if self.phones is None:
            return ""
        try:
            return self.phones.backup_warning()
        except Exception:  # noqa: BLE001 - a warning never stops the app
            log.error("The backup phone's state could not be read", exc_info=True)
            return ""

    def set_clock(self, today: Callable[[], date]) -> None:
        """For tests."""
        self._today = today
        self.check_day()

    def check_day(self) -> None:
        day = self.today()
        if day != self._last_day:
            self._last_day = day
            self.day_changed.emit()
        self.check_closing()

    def check_closing(self, *, app_closing: bool = False) -> ClosingSummary | None:
        """Boss OK's closing summary (spec 6.12, 0.2.4): made at closing time (looked at every
        30 seconds), or as the app closes before it (`app_closing`), while a phone is added; the
        phone link sends it to each phone. Gives it if one was made."""
        try:
            summary = closing.make_if_due(self.repo, self.repo.now(), self.today(), app_closing=app_closing)
        except sqlite3.Error:
            log.error("The closing summary could not be made", exc_info=True)
            return None
        if summary is not None:
            log.info("Closing summary made for %s (%s)", summary.business_date, summary.why)
            if self.phones is not None:
                self.phones.signin.wake()  # the phones waiting are told at once
        return summary

    def set_closing_time(self, at: time, reason: str) -> bool:
        """Admin → Boss's phones → Closing summary: logged; a time already past today makes
        the summary at once (if none was made today)."""
        changed = self.repo.set_closing_time(at, reason)
        if changed:
            self.check_closing()
        return changed

    # ------------------------------------------------------------ actions

    def add_loans(
        self, new_loans: list[NewLoan], night_reason: str | None = None, late_reason: str | None = None,
    ) -> list[Loan]:
        """Night entry: save tonight's loans together (one database transaction)."""
        loans = self.repo.add_loans(new_loans, night_reason, late_reason)
        self.loans_changed.emit()
        return loans

    def redeem(self, loan_id: int, *, expected_total: int, past_year_ok: int | None = None,
               note: str | None = None) -> ActionResult:
        result = self.repo.redeem(
            loan_id, today=self.today(), expected_total=expected_total, past_year_ok=past_year_ok, note=note
        )
        self.loans_changed.emit()
        if result.closed_jobs:
            self.jobs_changed.emit()
        return result

    def renew(
        self, loan_id: int, *, months_paid: Decimal, expected_total: int, past_year_ok: int | None = None,
        note: str | None = None,
    ) -> ActionResult:
        result = self.repo.renew(
            loan_id, today=self.today(), months_paid=months_paid, expected_total=expected_total,
            past_year_ok=past_year_ok, note=note,
        )
        self.loans_changed.emit()
        self.jobs_changed.emit()
        return result

    def partial_payment(
        self, loan_id: int, *, principal_paid: int, expected_total: int, past_year_ok: int | None = None,
        note: str | None = None,
    ) -> ActionResult:
        result = self.repo.partial_payment(
            loan_id, today=self.today(), principal_paid=principal_paid, expected_total=expected_total,
            past_year_ok=past_year_ok, note=note,
        )
        self.loans_changed.emit()
        self.jobs_changed.emit()
        return result

    def give_back(self, job_id: int) -> WriteJob:
        job = self.repo.give_back(job_id)
        self.jobs_changed.emit()
        self.loans_changed.emit()
        return job

    # ------------------------------------------------- money to count (spec 3.12)

    def add_money(
        self, loan_id: int, *, added: int, pay_now: bool, expected_total: int, past_year_ok: int | None = None,
        note: str | None = None,
    ) -> ActionResult:
        result = self.repo.add_money(
            loan_id, today=self.today(), added=added, pay_now=pay_now, expected_total=expected_total,
            past_year_ok=past_year_ok, note=note,
        )
        self.loans_changed.emit()
        self.jobs_changed.emit()
        return result

    def cancel_add_money(self, job_id: int, reason: str) -> CancelledAddMoney:
        cancelled = self.repo.cancel_add_money(job_id, reason)
        self.loans_changed.emit()
        self.jobs_changed.emit()
        return cancelled

    def cancel_payment(self, transaction_id: int, reason: str) -> CancelledPayment:
        """A payment of today on the wrong loan (spec 3.15; the screen asked the boss first)."""
        cancelled = self.repo.cancel_payment(transaction_id, today=self.today(), reason=reason)
        self.loans_changed.emit()
        self.jobs_changed.emit()
        return cancelled

    def send_to_count(
        self,
        loan_id: int,
        action: TxType,
        *,
        expected_total: int,
        months_paid: Decimal | None = None,
        principal_paid: int | None = None,
        past_year_ok: int | None = None,
        note: str | None = None,
    ) -> CountJob:
        job = self.repo.send_to_count(
            loan_id, action, today=self.today(), expected_total=expected_total,
            months_paid=months_paid, principal_paid=principal_paid, past_year_ok=past_year_ok, note=note,
        )
        self.counts_changed.emit()
        self.loans_changed.emit()  # its chip
        return job

    def set_payment_note(self, transaction_id: int, note: str | None, reason: str) -> bool:
        """Admin: a payment's note corrected, in the change log (11 Dec 2026)."""
        changed = self.repo.set_payment_note(transaction_id, note, reason)
        self.loans_changed.emit()
        self.jobs_changed.emit()  # a receipt for the boss shows the note
        return changed

    def count_job_counted(self, job_id: int) -> ActionResult:
        result = self.repo.count_job_counted(job_id)
        self.counts_changed.emit()
        self.loans_changed.emit()
        if result.write_job or result.closed_jobs:
            self.jobs_changed.emit()
        return result

    def cancel_count_job(self, job_id: int) -> CountJob:
        job = self.repo.cancel_count_job(job_id)
        self.counts_changed.emit()
        self.loans_changed.emit()
        return job

    # --------------------------------------------------- special rate (spec 3.13)

    def set_special_rate(self, loan_id: int, on: bool, reason: str) -> bool:
        changed = self.repo.set_special_rate(loan_id, on, reason)
        self.loans_changed.emit()
        return changed

    # ---------------------------------------------------------------- admin

    def update_loan(self, loan_id: int, changes: dict[str, object], reason: str) -> int:
        changed = self.repo.update_loan(loan_id, changes, reason)
        self.loans_changed.emit()
        self.jobs_changed.emit()  # the name or code on a receipt card may have changed
        return changed

    def forfeit_loans(self, loan_ids: Iterable[int]) -> int:
        count = self.repo.forfeit_loans(loan_ids, today=self.today())
        self.loans_changed.emit()
        return count

    def set_shop_name(self, name: str, reason: str) -> bool:
        """Admin: the shop this copy is licensed to (About, and the empty Customer screen)."""
        changed = self.repo.set_shop_name(name, reason)
        self.shop_name_changed.emit()
        return changed

    def set_screens(self, boss_key: str, customer_key: str) -> None:
        """Admin: which screen shows the Boss screen and which the Customer screen (ui/screens.py)."""
        self.repo.remember(BOSS_SCREEN_ON, boss_key)
        self.repo.remember(CUSTOMER_SCREEN_ON, customer_key)
        self.screens_changed.emit()

    def set_app_size(self, choice: str) -> None:
        """Admin: how large the main window is drawn, from the next start (ui/app_size.py)."""
        self.repo.remember(APP_SIZE, choice)

    def set_words(self, choice: str) -> None:
        """Admin: the shop's Burmese words or English everywhere, from the next start (strings.use_words)."""
        self.repo.remember(WORDS, choice)

    def set_go_live_date(self, day: date, reason: str) -> bool:
        """Admin: the first day in the app (spec 10.6). The Counter, Night entry and Reports use it."""
        changed = self.repo.set_go_live_date(day, today=self.today(), reason=reason)
        self.loans_changed.emit()
        return changed

    def set_year_letter(self, year: int, letter: str, reason: str) -> bool:
        """Admin: a year's letter for the item numbers (spec 3.11)."""
        changed = self.repo.set_year_letter(year, letter, reason)
        self.item_numbers_changed.emit()
        return changed

    def set_next_item_number(self, year: int, number: int, reason: str) -> bool:
        """Admin: the next item number, to carry on from the paper book (spec 3.11)."""
        changed = self.repo.set_next_item_number(year, number, reason)
        self.item_numbers_changed.emit()
        return changed

    def set_large_amount(self, amount: int, reason: str) -> bool:
        """Admin: the amount above which Night entry asks first (spec 6.4)."""
        return self.repo.set_large_amount(amount, reason)

    def set_rates(self, rate_low: Decimal, rate_high: Decimal, threshold: int, reason: str) -> int:
        changed = self.repo.set_rates(rate_low, rate_high, threshold, reason)
        self.loans_changed.emit()  # Night entry's rate chip
        return changed

    # -------------------------------------------------------- lost receipts
    # A case that links, frees or closes a loan changes it too (its chip, the
    # Counter's block), so those send loans_changed as well.

    def open_lost_case(self, new: NewLostCase) -> LostCase:
        case = self.repo.open_lost_case(new, today=self.today())
        self._lost_changed(loan=case.loan_id is not None)
        return case

    def link_lost_case(self, case_id: int, loan_id: int) -> LostCase:
        case = self.repo.link_lost_case(case_id, loan_id)
        self._lost_changed(loan=True)
        return case

    def add_lost_visit(self, case_id: int, note: str, come_back_on: date) -> LostCase:
        case = self.repo.add_lost_visit(case_id, note, come_back_on, today=self.today())
        self._lost_changed(loan=False)
        return case

    def edit_lost_case(self, case_id: int, changes: dict[str, object]) -> LostCase:
        case = self.repo.edit_lost_case(case_id, changes, today=self.today())
        self._lost_changed(loan=False)
        return case

    def redeem_without_receipt(
        self, case_id: int, *, expected_total: int, proof_checked: bool, note: str | None = None,
    ) -> ActionResult:
        result = self.repo.redeem_without_receipt(
            case_id, today=self.today(), expected_total=expected_total, proof_checked=proof_checked, note=note,
        )
        self._lost_changed(loan=True)
        if result.closed_jobs:
            self.jobs_changed.emit()
        return result

    def close_lost_case(self, case_id: int, outcome: CaseStatus, note: str | None = None) -> LostCase:
        case = self.repo.close_lost_case(case_id, outcome, note)
        self._lost_changed(loan=case.loan_id is not None)
        return case

    def allow_paper_day(self, day: date, by: str) -> int:
        """The boss's OK to enter `day`'s payments taken on paper (stage 6): the change log."""
        return self.repo.allow_paper_day(day, today=self.today(), by=by)

    def paper_payment(self, loan_id: int, tx_type: TxType, **kwargs) -> ActionResult:
        """A payment taken on paper while the PC was off, entered later (stage 6)."""
        result = self.repo.paper_payment(loan_id, tx_type, today=self.today(), **kwargs)
        self.loans_changed.emit()
        if result.closed_jobs:
            self.jobs_changed.emit()
        return result

    def allow_past_forfeit_payment(self, loan_id: int, reason: str) -> int:
        """The boss's OK for one payment past the 1-year date (spec 6.2): the change log.
        Gives the OK, which that payment carries."""
        return self.repo.allow_past_forfeit_payment(loan_id, today=self.today(), reason=reason)

    def _lost_changed(self, loan: bool) -> None:
        self.lost_changed.emit()
        if loan:
            self.loans_changed.emit()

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

    def restore(self, source: Path, reason: str, label: str | None = None, what: str = "restore") -> Path:
        """Copy the current records aside, then replace them with `source`.
        Returns the copy made first. Check the file with backup.check_backup before.
        `label`, `what`: how the change log names it (a phone's copy: "restore_phone", Boss OK 0.3.0)."""
        kept = self.repo.settings_kept_on_restore()
        series = self.repo.item_series()
        before = backup.before_restore_copy(self.repo.conn, self.db_path, self.repo.now())
        backup.restore(self.repo.conn, source)
        self.repo.after_restore(kept, label or source.name, reason, series, what)
        if self.phones is not None:
            self.phones.reload()  # a new laptop takes the backup's phones (Repo.after_restore)
        self.restored.emit()
        self.item_numbers_changed.emit()
        self.loans_changed.emit()
        self.jobs_changed.emit()
        self.counts_changed.emit()
        self.shop_name_changed.emit()
        self.lost_changed.emit()
        return before
