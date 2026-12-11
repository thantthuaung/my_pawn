# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""Payments taken on paper while the PC was off, entered later (Boss OK 0.3.0 stage 6, 25 Nov 2026).

On the Counter, behind "Enter payments taken on paper…": the day written on the sheet (the boss's OK
for that day, on his phone or with the password), then each payment from the sheet: its item number,
Redeem, Renew (the months paid) or Partial payment (the loan paid off), and the amount written. The
repo works it out with that day's rules and saves it on that day only if it is the amount written,
marked "Entered later from paper". The day's paper total shows all the time, to check against the
sheet. Paper payments for one loan go in date order.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal, InvalidOperation

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QHideEvent
from PySide6.QtWidgets import QHBoxLayout, QLineEdit, QScrollArea, QVBoxLayout, QWidget

from pawnshop import calc
from pawnshop.repo import (
    NOTE_LONGEST,
    PAPER_TRIES,
    NotAsWritten,
    PaperNeedsOk,
    PaperOutOfOrder,
    PastForfeitDate,
    RepoError,
    Status,
    TxType,
)
from pawnshop.ui import strings as s
from pawnshop.ui.boss_check import ASK, OK, PASSWORD, BossOk
from pawnshop.ui.date_picker import DateInput
from pawnshop.ui.lock import password_problem
from pawnshop.ui.store import Store
from pawnshop.ui.widgets import (
    ButtonRow,
    Card,
    MoneyInput,
    SuffixField,
    button,
    clear_layout,
    field,
    label,
    message,
    password_box,
    set_message,
    tabular,
)


def kinds() -> list[tuple[TxType, str]]:
    """The kinds of payment on the sheet, named as the Counter names them (read when shown: Words, 11 Dec 2026)."""
    return [(TxType.REDEEM, s.MODE_REDEEM), (TxType.RENEW, s.MODE_RENEW), (TxType.PARTIAL, s.MODE_PARTIAL)]


def short_day(day: date) -> str:
    """20 Nov (as on the sheet)."""
    return calc.format_date(day).rsplit(" ", 1)[0]


class PaperPage(QWidget):
    back = Signal()  # Back to the Counter

    def __init__(self, store: Store):
        super().__init__()
        self.store = store
        self.day: date | None = None  # the day the boss said yes to
        self.ok_id: int | None = None  # ... his OK (the change-log row)
        self.loan = None
        self.year_ok: int | None = None  # the boss's OK for this loan past its 1-year date
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(16)

        # ---- the day on the sheet, and the boss's OK for it
        self.day_card = Card(s.PAPER_TITLE, s.PAPER_HINT)
        self.day_input = DateInput(None, today=store.today)
        self.day_button = button(s.PAPER_USE_DAY, "primary")
        row = QHBoxLayout()
        row.setSpacing(12)
        row.addLayout(field(s.PAPER_DAY_CAPTION, self.day_input))
        row.addWidget(self.day_button, 0, Qt.AlignmentFlag.AlignBottom)
        row.addStretch()
        self.day_choose = QWidget()
        self.day_choose.setLayout(row)
        row.setContentsMargins(0, 0, 0, 0)
        self.day_card.body.addWidget(self.day_choose)
        self.day_ask = QWidget()  # no phone added: the password here
        ask = QHBoxLayout(self.day_ask)
        ask.setContentsMargins(0, 0, 0, 0)
        ask.setSpacing(8)
        self.day_password = password_box()
        self.day_password.setPlaceholderText(s.PASSWORD)
        self.day_password.setMaximumWidth(320)
        self.day_password_button = button(s.PASSWORD_INSTEAD_OK, "primary")
        ask.addWidget(self.day_password)
        ask.addWidget(self.day_password_button)
        ask.addStretch()
        self.day_ask.hide()
        self.day_card.body.addWidget(self.day_ask)
        self.day_ok = BossOk(store, self.use_day)
        self.day_card.body.addWidget(self.day_ok.panel)
        self.day_set = QWidget()
        chosen = QHBoxLayout(self.day_set)
        chosen.setContentsMargins(0, 0, 0, 0)
        chosen.setSpacing(12)
        texts = QVBoxLayout()
        texts.setSpacing(2)
        self.day_title = label("", "h2")
        self.day_by = label("", "secondary")
        self.day_total = tabular(label("", "h3"))  # the day's paper total, always in view, to check against the sheet
        texts.addWidget(self.day_title)
        texts.addWidget(self.day_by)
        texts.addSpacing(6)
        texts.addWidget(self.day_total)
        chosen.addLayout(texts, 1)
        self.change_day_button = button(s.PAPER_CHANGE_DAY)
        chosen.addWidget(self.change_day_button, 0, Qt.AlignmentFlag.AlignTop)
        self.day_set.hide()
        self.day_card.body.addWidget(self.day_set)
        self.day_error = message("", "danger")
        self.day_error.hide()
        self.day_card.body.addWidget(self.day_error)
        layout.addWidget(self.day_card)

        # ---- one payment from the sheet
        self.form = Card()
        self.form.body.setSpacing(14)
        self.item_input = QLineEdit()
        self.item_input.setPlaceholderText("W-12")
        self.item_input.setMaximumWidth(220)
        self.find_button = button(s.PAPER_FIND)
        row = QHBoxLayout()
        row.setSpacing(12)
        row.addLayout(field(s.PAPER_ITEM_CAPTION, self.item_input))
        row.addWidget(self.find_button, 0, Qt.AlignmentFlag.AlignBottom)
        row.addStretch()
        self.form.body.addLayout(row)
        self.loan_text = label("", "itemTitle", wrap=True)
        self.loan_text.hide()
        self.form.body.addWidget(self.loan_text)
        self.kind = ButtonRow("segment")
        self.kind.set_options(kinds(), None)  # as written on the sheet: chosen every time
        self.form.body.addLayout(field(s.PAPER_KIND_CAPTION, self.kind))
        self.months_input = QLineEdit()
        self.months_input.setMaximumWidth(160)
        self.months_row = QWidget()
        months = QVBoxLayout(self.months_row)
        months.setContentsMargins(0, 0, 0, 0)
        months.addLayout(field(s.PAPER_MONTHS_CAPTION, self.months_input))
        self.months_row.hide()
        self.form.body.addWidget(self.months_row)
        self.paid_off_input = MoneyInput()
        self.paid_off_row = QWidget()
        paid_off = QVBoxLayout(self.paid_off_row)
        paid_off.setContentsMargins(0, 0, 0, 0)
        paid_off.addLayout(field(s.PAPER_PAID_OFF_CAPTION, SuffixField(self.paid_off_input, s.KS)))
        self.paid_off_row.setMaximumWidth(320)
        self.paid_off_row.hide()
        self.form.body.addWidget(self.paid_off_row)
        self.written_input = MoneyInput()
        written = QWidget()
        written.setMaximumWidth(320)
        inside = QVBoxLayout(written)
        inside.setContentsMargins(0, 0, 0, 0)
        inside.addLayout(field(s.PAPER_WRITTEN_CAPTION, SuffixField(self.written_input, s.KS)))
        self.form.body.addWidget(written)
        self.note_input = QLineEdit()  # staff's note, as at the Counter (11 Dec 2026)
        self.note_input.setMaxLength(NOTE_LONGEST)
        self.note_input.setProperty("scrollsText", True)
        self.note_input.setPlaceholderText(s.PAYMENT_NOTE_PLACEHOLDER)
        self.form.body.addLayout(field(s.PAYMENT_NOTE_FIELD, self.note_input))
        self.year_note = message("", "warning")  # past its 1-year date that day: the boss's OK
        self.year_note.hide()
        self.form.body.addWidget(self.year_note)
        self.allow_button = button(s.PAPER_ALLOW)
        self.allow_button.hide()
        self.form.body.addWidget(self.allow_button, 0, Qt.AlignmentFlag.AlignLeft)
        self.year_ask = QWidget()
        ask = QHBoxLayout(self.year_ask)
        ask.setContentsMargins(0, 0, 0, 0)
        ask.setSpacing(8)
        self.year_password = password_box()
        self.year_password.setPlaceholderText(s.PASSWORD)
        self.year_password.setMaximumWidth(320)
        self.year_password_button = button(s.PASSWORD_INSTEAD_OK, "primary")
        ask.addWidget(self.year_password)
        ask.addWidget(self.year_password_button)
        ask.addStretch()
        self.year_ask.hide()
        self.form.body.addWidget(self.year_ask)
        self.year_boss = BossOk(store, self.allow_past_year)
        self.form.body.addWidget(self.year_boss.panel)
        # 25 Nov 2026: after PAPER_TRIES didn't match, each try needs the boss's OK (his phone shows the difference)
        self.retry_note = message("", "warning")
        self.retry_note.hide()
        self.form.body.addWidget(self.retry_note)
        self.retry_button = button(s.PAPER_ASK_BOSS)
        self.retry_button.hide()
        self.form.body.addWidget(self.retry_button, 0, Qt.AlignmentFlag.AlignLeft)
        self.retry_ask = QWidget()
        ask = QHBoxLayout(self.retry_ask)
        ask.setContentsMargins(0, 0, 0, 0)
        ask.setSpacing(8)
        self.retry_password = password_box()
        self.retry_password.setPlaceholderText(s.PASSWORD)
        self.retry_password.setMaximumWidth(320)
        self.retry_password_button = button(s.PASSWORD_INSTEAD_OK, "primary")
        ask.addWidget(self.retry_password)
        ask.addWidget(self.retry_password_button)
        ask.addStretch()
        self.retry_ask.hide()
        self.form.body.addWidget(self.retry_ask)
        self.retry_boss = BossOk(store, self.ask_retry)
        self.form.body.addWidget(self.retry_boss.panel)
        self.rates_note = message("", "info")  # a partial payment: the rates of that day
        self.rates_note.hide()
        self.form.body.addWidget(self.rates_note)
        self.save_button = button(s.PAPER_SAVE, "primary")
        self.form.body.addWidget(self.save_button, 0, Qt.AlignmentFlag.AlignLeft)
        self.error = message("", "danger")
        self.error.hide()
        self.form.body.addWidget(self.error)
        self.result = message("", "success")
        self.result.hide()
        self.form.body.addWidget(self.result)
        layout.addWidget(self.form)

        # ---- the day's paper payments entered so far, each, to check against the sheet
        self.total_card = Card(s.PAPER_ENTERED)
        self.entered = QVBoxLayout()
        self.entered.setSpacing(4)
        self.total_card.body.addLayout(self.entered)
        layout.addWidget(self.total_card)
        self.back_button = button(s.PAPER_BACK)
        layout.addWidget(self.back_button, 0, Qt.AlignmentFlag.AlignLeft)
        layout.addStretch()

        self.day_button.clicked.connect(self.use_day)
        self.day_input.submitted.connect(self.use_day)
        self.day_password_button.clicked.connect(self._day_password)
        self.day_password.returnPressed.connect(self._day_password)
        self.change_day_button.clicked.connect(self.change_day)
        self.find_button.clicked.connect(self.find)
        self.item_input.returnPressed.connect(self.find)
        self.kind.changed.connect(self._kind_chosen)
        self.allow_button.clicked.connect(self.allow_past_year)
        self.year_password_button.clicked.connect(self._year_password)
        self.year_password.returnPressed.connect(self._year_password)
        self.retry_button.clicked.connect(self.ask_retry)
        self.retry_password_button.clicked.connect(self._retry_password)
        self.retry_password.returnPressed.connect(self._retry_password)
        self.save_button.clicked.connect(self.save)
        self.back_button.clicked.connect(self.back.emit)
        self.start()

    def _say(self, widget, text: str, kind: str) -> None:
        """A message, scrolled into view (at the smallest window Save is near the bottom)."""
        set_message(widget, text, kind)
        area = self.parentWidget()
        while area is not None and not isinstance(area, QScrollArea):
            area = area.parentWidget()
        if area is not None:
            QTimer.singleShot(0, lambda: area.ensureWidgetVisible(widget, 0, 40))

    # ------------------------------------------------------------ the day

    def start(self) -> None:
        """Opened (or left): no day yet; the boss's OK is asked for each day."""
        self.day = self.ok_id = None
        self.day_input.clear()
        self.day_choose.show()
        self.day_set.hide()
        self.day_ask.hide()
        self.day_error.hide()
        self.day_ok.close()
        self._clear_payment()
        self.result.hide()
        self.form.setEnabled(False)
        self.total_card.hide()

    def use_day(self) -> None:
        day = self.day_input.value()
        if day is None:
            set_message(self.day_error, s.PAPER_NO_DAY, "danger")
            return
        if day > self.store.today():
            set_message(self.day_error, s.PAPER_FUTURE.format(date=calc.format_date(day)), "danger")
            return
        self.day_error.hide()
        how = self.day_ok.check(s.ACTION_PAPER_DAY.format(date=calc.format_date(day)))
        if how == OK:
            self._set_day(day, self.day_ok.who())
        elif how == PASSWORD:
            self.day_ask.show()
            self.day_password.setFocus()

    def _day_password(self) -> None:
        problem = password_problem(self.store, self.day_password.text(), s.PAPER_DAY_NEEDS_PASSWORD)
        self.day_password.clear()
        if problem:
            set_message(self.day_error, problem, "danger")
            self.day_password.setFocus()
            return
        self.day_ask.hide()
        self._set_day(self.day_input.value(), s.ok_by("password on the PC", ""))

    def _set_day(self, day: date | None, by: str) -> None:
        if day is None:
            return
        self.ok_id = self.store.allow_paper_day(day, by)
        self.day = day
        self.day_title.setText(s.PAPER_DAY_TITLE.format(date=calc.format_date(day)))
        self.day_by.setText(s.PAPER_DAY_OK_BY.format(by=by))
        self.day_choose.hide()
        self.day_set.show()
        self.form.setEnabled(True)
        self._show_day()
        self.item_input.setFocus()

    def change_day(self) -> None:
        self.start()
        self.day_input.setFocus()

    def _show_day(self) -> None:
        """The day's paper payments so far, and their total."""
        payments = self.store.repo.paper_payments_on(self.day) if self.day else []
        total = sum(t.total_paid or 0 for t in payments)
        when = short_day(self.day) if self.day else ""
        self.day_total.setText(s.PAPER_DAY_TOTAL.format(date=when, n=len(payments), total=calc.format_ks(total))
                               if payments else s.PAPER_DAY_NONE.format(date=when))
        clear_layout(self.entered)
        self.total_card.setVisible(bool(payments))
        for t in payments:
            self.entered.addWidget(tabular(label(s.PAPER_ROW.format(
                code=s.item_label(t.snapshot), name=t.snapshot.customer_name, kind=s.TYPE_NAMES[t.type],
                total=calc.format_ks(t.total_paid or 0)), "secondary")))

    # ------------------------------------------------------------ one payment

    def _clear_payment(self) -> None:
        self.loan = None
        self.year_ok = None
        for box in (self.item_input, self.months_input):
            box.clear()
        self.paid_off_input.clear()
        self.written_input.clear()
        self.note_input.clear()
        self.kind.set_options(kinds(), None)
        self.months_row.hide()
        self.paid_off_row.hide()
        self.loan_text.hide()
        self.error.hide()
        self._hide_year()

    def _hide_year(self) -> None:
        self.year_note.hide()
        self.allow_button.hide()
        self.year_ask.hide()
        self.year_boss.close()
        self.retry_note.hide()
        self.retry_button.hide()
        self.retry_ask.hide()
        self.retry_boss.close()

    def find(self) -> None:
        self.result.hide()
        self.error.hide()
        self._hide_year()
        self.year_ok = None
        code = self.item_input.text().strip()
        if not code:
            self._say(self.error, s.PAPER_NO_ITEM, "danger")
            return
        self.loan = self.store.repo.loan_by_item_code(code)
        if self.loan is None:
            self.loan_text.hide()
            self._say(self.error, s.PAPER_NOT_FOUND.format(code=code.upper()), "danger")
            return
        loan = self.loan
        self.item_input.setText(loan.item_code)
        self.loan_text.setText(s.PAPER_LOAN.format(name=loan.customer_name, code=s.item_label(loan),
                                                   line=calc.paper_line(loan.pawn_date, loan.original_amount),
                                                   status=s.STATUS_NAMES[loan.status]))
        self.loan_text.show()
        if loan.status is not Status.ACTIVE:
            self._say(self.error, s.PAPER_NOT_ACTIVE.format(code=loan.item_code,  # a sentence: English
                                                              status=s.ENGLISH.STATUS_NAMES[loan.status]), "danger")

    def _kind_chosen(self, kind: object) -> None:
        self.months_row.setVisible(kind == TxType.RENEW)
        self.paid_off_row.setVisible(kind == TxType.PARTIAL)
        self.rates_note.hide()
        if kind == TxType.PARTIAL and self.day is not None:  # 25 Nov 2026: the new rate from that day's rates
            _, changed, known = self.store.repo.rate_settings_on(self.day)
            if changed is not None:
                text = s.PAPER_RATES_FROM_LOG if known else s.PAPER_RATES_UNKNOWN
                set_message(self.rates_note, text.format(changed=calc.format_date(changed),
                                                         date=calc.format_date(self.day)),
                            "info" if known else "warning")

    def _months(self) -> Decimal | None:
        try:
            months = Decimal(self.months_input.text().strip())
        except InvalidOperation:
            return None
        return months if months > 0 else None

    def save(self) -> None:
        self.result.hide()
        if self.day is None or self.ok_id is None:
            return
        if self.loan is None or self.item_input.text().strip().upper() != self.loan.item_code.upper():
            self.find()
            if self.loan is None:
                return
        kind = self.kind.current()
        problem = None
        if kind is None:
            problem = s.PAPER_PICK_KIND
        elif kind == TxType.RENEW and self._months() is None:
            problem = s.PAPER_NO_MONTHS
        elif kind == TxType.PARTIAL and not self.paid_off_input.value():
            problem = s.PAPER_NO_PAID_OFF
        elif not self.written_input.value():
            problem = s.PAPER_NO_WRITTEN
        if problem:
            self._say(self.error, problem, "danger")
            return
        loan, written = self.loan, self.written_input.value()
        try:
            result = self.store.paper_payment(
                loan.id, kind, day=self.day, written_total=written, ok=self.ok_id,
                months_paid=self._months() if kind == TxType.RENEW else None,
                principal_paid=self.paid_off_input.value() if kind == TxType.PARTIAL else None,
                past_year_ok=self.year_ok, note=self.note_input.text(),
            )
        except NotAsWritten as error:  # never the right total
            text = s.PAPER_NOT_AS_WRITTEN.format(code=error.item_code, date=short_day(error.day))
            if error.tries >= PAPER_TRIES:
                text += s.PAPER_TRIES_OVER.format(n=error.tries)
            self._say(self.error, text, "danger")
            return
        except PaperNeedsOk as error:
            self.error.hide()
            self._say(self.retry_note, s.PAPER_NEEDS_OK.format(n=error.tries, code=error.item_code), "warning")
            self.retry_button.show()
            return
        except PaperOutOfOrder as error:
            self._say(self.error, s.PAPER_OUT_OF_ORDER.format(
                code=error.item_code, newest=calc.format_date(error.newest), date=calc.format_date(error.day)), "danger")
            return
        except PastForfeitDate:
            self.error.hide()
            self._say(self.year_note, s.PAPER_PAST_YEAR.format(
                code=loan.item_code, date=calc.format_date(self.day),
                since=calc.format_date(loan.forfeitable_from)), "warning")
            self.allow_button.show()
            return
        except RepoError as error:
            self._say(self.error, s.PAPER_FAILED.format(reason=error), "danger")
            return
        t = result.transaction
        self._clear_payment()
        self._say(self.result, s.PAPER_SAVED.format(
            code=s.item_label_en(t.snapshot), kind=s.ENGLISH.TYPE_NAMES[t.type], total=calc.format_ks(t.total_paid or 0),
            date=calc.format_date(t.business_date)), "success")
        self._show_day()
        self.item_input.setFocus()

    # ------------------------------------------------------------ past its 1-year date that day

    def allow_past_year(self) -> None:
        loan = self.loan
        if loan is None:
            return
        self.allow_button.hide()
        how = self.year_boss.check(s.ACTION_PAST_YEAR.format(loan=s.loan_label(loan.item_code, loan.customer_name)),
                                   loan.id)
        if how == OK:
            self._year_allowed()
        elif how == PASSWORD:
            self.year_ask.show()
            self.year_password.setFocus()
        elif how != ASK:
            self.allow_button.show()

    def _year_password(self) -> None:
        problem = password_problem(self.store, self.year_password.text(), s.PAST_YEAR_NEEDS_PASSWORD)
        self.year_password.clear()
        if problem:
            self._say(self.error, problem, "danger")
            return
        self._year_allowed()

    def _year_allowed(self) -> None:
        self.year_ok = self.store.allow_past_forfeit_payment(self.loan.id, s.PAST_YEAR_REASON)
        self._hide_year()
        self.save()

    # ------------------------------------------------------------ another try, after PAPER_TRIES didn't match

    def ask_retry(self) -> None:
        """The boss's OK for one more try: his phone shows him the difference (the PC's screen doesn't)."""
        loan, kind = self.loan, self.kind.current()
        if loan is None or kind is None or self.day is None:
            return
        self.retry_button.hide()
        tries = self.store.repo.paper_mismatches(loan.id, self.store.today())
        try:
            total = calc.format_ks(self.store.repo.paper_total(
                loan.id, kind, self.day, months_paid=self._months() if kind == TxType.RENEW else None,
                principal_paid=self.paid_off_input.value() if kind == TxType.PARTIAL else None))
        except RepoError:
            total = "–"
        action = s.ACTION_PAPER_RETRY.format(code=loan.item_code, kind=s.ENGLISH.TYPE_NAMES[kind], date=short_day(self.day),
                                             typed=calc.format_ks(self.written_input.value() or 0), total=total, n=tries)
        how = self.retry_boss.check(action, loan.id, s.ACTION_PAPER_RETRY_SHOWN.format(code=loan.item_code, n=tries))
        if how == OK:
            self._retry_allowed(self.retry_boss.who())
        elif how == PASSWORD:
            self.retry_ask.show()
            self.retry_password.setFocus()

    def _retry_password(self) -> None:
        problem = password_problem(self.store, self.retry_password.text(), s.PAPER_RETRY_NEEDS_PASSWORD)
        self.retry_password.clear()
        if problem:
            self._say(self.error, problem, "danger")
            return
        self._retry_allowed(s.ok_by("password on the PC", ""))

    def _retry_allowed(self, by: str) -> None:
        self.store.repo.allow_paper_retry(self.loan.id, day=self.day, today=self.store.today(), by=by)
        self._hide_year()
        self.save()  # the one more try

    def hideEvent(self, event: QHideEvent) -> None:
        """Left (another tab, Lock, Back): the day's OK ends; the next time, the boss is asked again."""
        super().hideEvent(event)
        if not event.spontaneous():
            self.start()
