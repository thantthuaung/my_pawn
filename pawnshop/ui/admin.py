# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""Admin (spec 6.6): edit a loan, forfeit items, rates, go-live date, item numbers,
password, backup and restore, the shop's name, and the change log. Behind the one password (lock.py).

Every change goes through the repository, which writes the change log in the
same database transaction. The look follows design/mockup/admin.html; the
Password section is not in the mockup and is built the same way.
"""
from __future__ import annotations

import logging
import sqlite3
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path

from PySide6.QtCore import QRegularExpression, Qt, Signal
from PySide6.QtGui import QRegularExpressionValidator, QShowEvent
from PySide6.QtWidgets import (
    QButtonGroup,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLineEdit,
    QPushButton,
    QPlainTextEdit,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from pawnshop import backup, calc, live_copy, security
from pawnshop.phone.signin import SigninError, Waiting
from pawnshop.repo import (
    ADD_MONEY_CANCELLED,
    PAYMENT_CANCELLED,
    APP_SIZE_FIT,
    APP_SIZES,
    COPY_LOG,
    FETCH_LOG,
    LATE_ENTRY,
    NOTE_LONGEST,
    PAPER_DAY,
    PAPER_MISMATCH,
    PAPER_PAYMENT,
    PAPER_RETRY,
    PAST_FORFEIT_PAYMENT,
    PHONE_LOG,
    SUMMARY_LOG,
    WORDS_BURMESE,
    AuditEntry,
    ItemCodeInUse,
    ItemNumberNotGiven,
    ItemType,
    LetterInUse,
    LetterTaken,
    Loan,
    NextNumberUsed,
    RepoError,
    Status,
    Transaction,
    TxType,
    item_code,
    series_number,
)
from pawnshop.ui import app_size, icons
from pawnshop.ui import screens
from pawnshop.ui import strings as s
from pawnshop.ui.admin_phones import PhonesSection
from pawnshop.ui.admin_restore import NewerOnPhoneBox, PhoneRestorePanel, older_text
from pawnshop.ui.counter import loan_chips
from pawnshop.ui.date_picker import DateInput
from pawnshop.ui.fast_table import FastTable, Row, Text
from pawnshop.ui.lock import new_password_problem, password_box
from pawnshop.ui.store import Store
from pawnshop.ui.widgets import (
    ACCENT,
    SECONDARY,
    Batches,
    ButtonRow,
    Card,
    Chip,
    ClickableCard,
    ConfirmPanel,
    MoneyInput,
    RichButton,
    SuffixField,
    Switch,
    Tile,
    button,
    clear_layout,
    field,
    label,
    message,
    page_scroll,
    set_message,
    set_prop,
    tab_after,
    tabular,
)

log = logging.getLogger("pawnshop")

MAX_MATCHES = 8  # loan cards shown for a search
LOG_PAGE = 100  # change-log rows shown at a time
LOG_COLUMNS = [(190, 0), (120, 11), (112, 0), (160, 15), (160, 15)]  # When: "10 May 2026 · 12:00 AM" fits (180)
AMOUNT_FIELDS, RATE_FIELDS = s.AMOUNT_FIELDS, s.RATE_FIELDS
DATE_FIELDS = s.DATE_FIELDS - {"go_live_date"}  # the loan's own dates


def _text_box(placeholder: str = "") -> QLineEdit:
    box = QLineEdit()
    box.setPlaceholderText(placeholder)
    return box


def _note_box(placeholder: str, lines: int) -> QPlainTextEdit:
    box = QPlainTextEdit()
    box.setPlaceholderText(placeholder)
    box.setTabChangesFocus(True)
    box.setFixedHeight(28 + 24 * lines)
    return box


def _rate_box() -> QLineEdit:
    box = QLineEdit()
    box.setValidator(QRegularExpressionValidator(QRegularExpression(r"\d{0,2}(\.\d{0,2})?")))
    box.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    tabular(box)
    return box


def _rate_value(text: str) -> Decimal | None:
    try:
        rate = Decimal(text.strip())
    except InvalidOperation:
        return None
    return rate if rate.is_finite() and rate > 0 else None


def _rate_text(rate: Decimal) -> str:
    return f"{rate.normalize():f}"


def breakable(path: object) -> str:
    """A file path that can wrap onto the next line after each folder name
    (a path has no spaces, so a long one would otherwise make the card too wide)."""
    return str(path).replace("/", "/\u200b").replace("\\", "\\\u200b")


def _column(width: int = 560) -> tuple[QHBoxLayout, QVBoxLayout]:
    """A column of fixed width at the left of a card: (line to add to the card,
    column to fill). Not a maximum width: with one, Qt plans wrapped text as if
    it were full width, and squashes the boxes around it."""
    holder = QWidget()
    holder.setFixedWidth(width)
    column = QVBoxLayout(holder)
    column.setContentsMargins(0, 0, 0, 0)
    column.setSpacing(16)
    line = QHBoxLayout()
    line.addWidget(holder)
    line.addStretch()
    return line, column


def _messages(*widgets: QWidget) -> None:
    for widget in widgets:
        widget.hide()


# ------------------------------------------------------------ change log


def log_value(what: str, value: str | None) -> str:
    """A change-log value as people read it: 10 Sep 2026, 455,000, 3%, Active, Yes."""
    text = s.change_value(what, value)
    return breakable(text) if what == "backup_folder" else text


def log_cells(entry: AuditEntry) -> list[Text]:
    if entry.loan_id is not None:
        loan = s.loan_label(s.item_label_en(entry), entry.customer_name)  # the change log stays English
    elif entry.what in RATE_FIELDS | AMOUNT_FIELDS:
        loan = s.LOG_ALL_NEW_LOANS
    else:
        loan = s.LOG_SETTINGS
    if entry.what == "password":
        change = s.LOG_HIDDEN
    elif entry.what == LATE_ENTRY:
        change = s.late_entry_text(entry.old_value, entry.new_value)
    elif entry.what == PAST_FORFEIT_PAYMENT:
        change = s.PAST_YEAR_LOG.format(date=s.change_value("pawn_date", entry.old_value))
    elif entry.what == PAYMENT_CANCELLED:
        change = s.cancel_log_text(entry.old_value, entry.new_value)
    elif entry.what == ADD_MONEY_CANCELLED:
        change = s.add_cancel_text(entry.old_value, entry.new_value)
    elif entry.what in (PAPER_DAY, PAPER_PAYMENT, PAPER_MISMATCH, PAPER_RETRY):  # stage 6: payments taken on paper
        change = s.paper_log_text(entry.what, entry.old_value, entry.new_value)
    elif entry.what == PHONE_LOG:
        change = s.phone_log_text(entry.old_value, entry.new_value)
    elif entry.what == FETCH_LOG:
        change = s.fetch_log_text(entry.old_value, entry.new_value)
    elif entry.what == SUMMARY_LOG:
        change = s.closing_log_text(entry.old_value, entry.new_value)
    elif entry.what == COPY_LOG:
        change = s.copy_log_text(entry.old_value, entry.new_value)
    else:
        change = f"{log_value(entry.what, entry.old_value)} → {log_value(entry.what, entry.new_value)}"
    what = s.PHONE_LOG_WHAT.get(entry.old_value, entry.what) if entry.what == PHONE_LOG else entry.what
    return [
        Text(s.log_time(entry.at), "cellSoft"),
        Text(loan, "cellName"),
        Text(s.LOG_WHAT.get(what, what)),
        Text(change),
        Text(entry.reason or "–", "cellSoft"),
    ]


# ------------------------------------------------------------ pieces


class MenuButton(RichButton):
    """A left-menu item: its name, a short line under it, and an optional count."""

    def __init__(self, title: str, detail: str):
        super().__init__("menu")
        self.setCheckable(True)
        self.inside.setContentsMargins(14, 10, 14, 10)
        self.inside.setSpacing(8)
        texts = QWidget()
        lines = QVBoxLayout(texts)
        lines.setContentsMargins(0, 0, 0, 0)
        lines.setSpacing(2)
        self.title = label(title, "menuTitle")
        self.detail = label(detail, "menuDetail")
        lines.addWidget(self.title)
        lines.addWidget(self.detail)
        self.add(texts, 1)
        self.badge = self.add(label("", "menuBadge"))
        self.badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.badge.hide()
        self.toggled.connect(self._toggled)

    def _toggled(self, on: bool) -> None:
        for widget in (self.title, self.detail):
            set_prop(widget, "on", on)

    def set_badge(self, n: int) -> None:
        self.badge.setText(str(n))
        self.badge.setVisible(n > 0)


class LoanSearch(QWidget):
    """Search by name, address or item code, then click the loan (Edit a loan)."""

    chosen = Signal(object)  # the Loan

    def __init__(self, store: Store):
        super().__init__()
        self.store = store
        self.loan_id: int | None = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        self.input = _text_box(s.SEARCH_PLACEHOLDER)
        box = field(s.SEARCH_LOANS, self.input)
        layout.addLayout(box)
        self.hint = label("", "secondary", wrap=True)
        self.hint.hide()
        layout.addWidget(self.hint)
        self.cards_layout = QVBoxLayout()
        self.cards_layout.setSpacing(8)
        layout.addLayout(self.cards_layout)
        self.cards: list[ClickableCard] = []
        self.input.textEdited.connect(self.search)

    def search(self) -> None:
        clear_layout(self.cards_layout)
        self.cards = []
        text = self.input.text().strip()
        loans = self.store.repo.search_loans(text) if text else []
        for loan in loans[:MAX_MATCHES]:
            card = self._card(loan)
            self.cards.append(card)
            self.cards_layout.addWidget(card)
        tab_after(self.input, self.cards)
        if not text:
            self.hint.hide()
        elif not loans:
            self.hint.setText(s.NO_LOAN_MATCHES)
        elif len(loans) > MAX_MATCHES:
            self.hint.setText(s.MORE_MATCHES.format(shown=MAX_MATCHES, total=len(loans)))
        elif len(loans) > 1:
            self.hint.setText(s.PICK_A_LOAN)
        self.hint.setVisible(bool(text) and len(loans) != 1)
        if len(loans) == 1 and loans[0].id != self.loan_id:
            self.pick(loans[0])  # one match: chosen straight away
        else:
            self._mark()

    def _card(self, loan: Loan) -> ClickableCard:
        card = ClickableCard("loanCard")
        card.loan_id = loan.id
        layout = QHBoxLayout(card)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(12)
        texts = QVBoxLayout()
        texts.setSpacing(2)
        texts.addWidget(label(s.NAME_AND_BOX.format(name=loan.customer_name, code=s.item_label(loan)), "itemTitle", wrap=True))
        detail = s.MATCH_DETAIL.format(
            address=loan.address, date=calc.format_date(loan.pawn_date), amount=calc.format_ks(loan.original_amount)
        )
        texts.addWidget(tabular(label(detail, "itemDetail", wrap=True)))
        layout.addLayout(texts, 1)
        for text, kind in loan_chips(loan, self.store.today()):
            layout.addWidget(Chip(text, kind), 0, Qt.AlignmentFlag.AlignVCenter)
        card.clicked.connect(lambda loan_id=loan.id: self.pick(self.store.repo.get_loan(loan_id)))
        return card

    def pick(self, loan: Loan) -> None:
        self.loan_id = loan.id
        self._mark()
        self.chosen.emit(loan)

    def _mark(self) -> None:
        for card in self.cards:
            set_prop(card, "selected", card.loan_id == self.loan_id)

    def refresh(self) -> None:
        """Search again (after a save), keeping the chosen loan."""
        if self.input.text().strip():
            self.search()


# ------------------------------------------------------------ sections


class EditSection(QWidget):
    """Edit any field of a loan. Changed boxes get a dark border; a reason is needed to save."""

    def __init__(self, store: Store):
        super().__init__()
        self.store = store
        self.loan: Loan | None = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(20)
        search_card = Card(s.EDIT_TITLE)
        self.search = LoanSearch(store)
        search_card.body.addWidget(self.search)
        layout.addWidget(search_card)
        self.form = self._build_form()
        self.form.hide()
        layout.addWidget(self.form)
        self.notes = self._build_notes()  # a payment's note, corrected (11 Dec 2026)
        self.notes.hide()
        layout.addWidget(self.notes)
        self.search.chosen.connect(self.show_loan)
        self.note_payment: Transaction | None = None

    def _build_notes(self) -> Card:
        """The loan's payments, each with its note and Change note: staff can't change a note
        once saved; the boss corrects it here, with why, in the change log."""
        card = Card(s.EDIT_NOTES_TITLE, s.EDIT_NOTES_HINT)
        self.note_rows = QVBoxLayout()
        self.note_rows.setSpacing(6)
        card.body.addLayout(self.note_rows)
        self.note_editor = QFrame()
        editor = QVBoxLayout(self.note_editor)
        editor.setContentsMargins(0, 8, 0, 0)
        editor.setSpacing(10)
        self.note_for = label("", "secondaryStrong", wrap=True)
        editor.addWidget(self.note_for)
        self.note_input = QLineEdit()
        self.note_input.setMaxLength(NOTE_LONGEST)
        self.note_input.setProperty("scrollsText", True)
        self.note_input.setPlaceholderText(s.PAYMENT_NOTE_PLACEHOLDER)
        editor.addLayout(field(s.PAYMENT_NOTE_FIELD, self.note_input))
        self.note_reason = _note_box(s.REASON_PLACEHOLDER, 2)
        editor.addLayout(field(s.REASON_LABEL, self.note_reason))
        self.note_error = message("", "danger")
        editor.addWidget(self.note_error)
        buttons = QHBoxLayout()
        buttons.addStretch()
        self.note_cancel = button(s.CANCEL)
        self.note_save = button(s.SAVE_NOTE, "primary")
        buttons.addWidget(self.note_cancel)
        buttons.addWidget(self.note_save)
        editor.addLayout(buttons)
        card.body.addWidget(self.note_editor)
        self.note_saved = message("", "success")
        card.body.addWidget(self.note_saved)
        self.note_cancel.clicked.connect(self._close_note)
        self.note_save.clicked.connect(self._save_note)
        return card

    def _show_notes(self) -> None:
        clear_layout(self.note_rows)
        self.note_buttons: dict[int, QPushButton] = {}
        payments = [t for t in self.store.repo.transactions_for_loan(self.loan.id)
                    if t.type in (TxType.REDEEM, TxType.RENEW, TxType.PARTIAL, TxType.ADD_MONEY)]
        for t in payments:
            row = QHBoxLayout()
            row.setSpacing(12)
            row.addWidget(label(s.payment_note_row(t), "itemDetail", wrap=True), 1)
            change = button(s.CHANGE_NOTE, "link")
            change.clicked.connect(lambda _=False, t=t: self._open_note(t))
            row.addWidget(change, 0, Qt.AlignmentFlag.AlignVCenter)
            self.note_buttons[t.id] = change
            self.note_rows.addLayout(row)
        if not payments:
            self.note_rows.addWidget(label(s.EDIT_NO_PAYMENTS, "secondary", wrap=True))
        self.note_editor.hide()
        self.notes.show()

    def _open_note(self, t: Transaction) -> None:
        self.note_payment = t
        self.note_for.setText(s.payment_note_row(t))
        self.note_input.setText(t.note or "")
        self.note_reason.clear()
        _messages(self.note_error, self.note_saved)
        self.note_editor.show()
        self.note_input.setFocus()

    def _close_note(self) -> None:
        self.note_payment = None
        self.note_editor.hide()

    def _save_note(self) -> None:
        reason = self.note_reason.toPlainText().strip()
        if not reason:
            set_message(self.note_error, s.TYPE_REASON, "danger")
            self.note_reason.setFocus()
            return
        try:
            changed = self.store.set_payment_note(self.note_payment.id, self.note_input.text(), reason)
        except RepoError as error:
            set_message(self.note_error, s.SAVE_FAILED.format(reason=error), "danger")
            return
        self._show_notes()
        set_message(self.note_saved, s.EDIT_SAVED if changed else s.NOTHING_CHANGED, "success" if changed else "info")

    def _build_form(self) -> Card:
        card = Card()
        card.body.setSpacing(18)
        f = s.EDIT_FIELDS
        self.code_input = _text_box()
        self.name_input = _text_box()
        self.address_input = _text_box()
        self.description_input = _text_box()
        self.type_row = ButtonRow("segment")
        self.type_row.set_options([(kind, s.ITEM_TYPE_NAMES[kind]) for kind in ItemType], ItemType.NORMAL)
        self.status_row = ButtonRow("segment")
        self.status_row.set_options([(st, s.STATUS_NAMES[st]) for st in Status], Status.ACTIVE)  # on screen: Burmese Forfeited
        self.pawn_date_input = DateInput(None, today=self.store.today)
        self.original_input = MoneyInput()
        self.original_box = SuffixField(self.original_input, s.KS)
        self.done_date_input = DateInput(None, today=self.store.today)
        self.done_date_input.edit.setPlaceholderText(s.DONE_DATE_EMPTY)
        self.current_input = MoneyInput()
        self.current_box = SuffixField(self.current_input, s.KS)
        self.rate_input = _rate_box()
        self.rate_box = SuffixField(self.rate_input, "%")
        self.start_input = DateInput(None, today=self.store.today)
        self.forfeit_from_input = DateInput(None, today=self.store.today)

        self.rate_hint = label("", "fieldHint", wrap=True)
        self.forfeit_hint = label("", "fieldHint", wrap=True)
        grid = QGridLayout()
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(14)
        top = Qt.AlignmentFlag.AlignTop
        grid.addLayout(field(f["item_code"], self.code_input), 0, 0, top)
        grid.addLayout(field(f["customer_name"], self.name_input), 0, 1, top)
        grid.addLayout(field(f["address"], self.address_input), 0, 2, top)
        grid.addLayout(field(f["description"], self.description_input), 1, 0, top)
        grid.addLayout(field(f["item_type"], self.type_row), 1, 1, top)
        grid.addLayout(field(f["status"], self.status_row), 1, 2, top)
        grid.addLayout(field(f["pawn_date"], self.pawn_date_input), 2, 0, top)
        grid.addLayout(field(f["original_amount"], self.original_box), 2, 1, top)
        grid.addLayout(field(f["done_date"], self.done_date_input), 2, 2, top)
        grid.addWidget(label(s.FIRST_LINE_HINT, "fieldHint", wrap=True), 3, 0, 1, 2)
        grid.addLayout(field(f["current_amount"], self.current_box), 4, 0, top)
        rate = field(f["current_rate"], self.rate_box)
        rate.addWidget(self.rate_hint)
        grid.addLayout(rate, 4, 1, top)
        grid.addLayout(field(f["current_start_date"], self.start_input), 4, 2, top)
        forfeit_from = field(f["forfeit_from_date"], self.forfeit_from_input)
        forfeit_from.addWidget(self.forfeit_hint)
        grid.addLayout(forfeit_from, 5, 0, top)
        for column in range(3):
            grid.setColumnStretch(column, 1)
        card.body.addLayout(grid)

        self.reason_input = _note_box(s.REASON_PLACEHOLDER, 2)
        card.body.addLayout(field(s.REASON_LABEL, self.reason_input))
        self.error = message("", "danger")
        self.saved = message("", "success")
        _messages(self.error, self.saved)
        card.body.addWidget(self.error)
        card.body.addWidget(self.saved)
        buttons = QHBoxLayout()
        buttons.setSpacing(12)
        self.save_button = button(s.SAVE_CHANGES, "primary")
        self.undo_button = button(s.UNDO_EDITS)
        for widget in (self.save_button, self.undo_button):
            widget.setProperty("variant", "tall")
            buttons.addWidget(widget)
        buttons.addStretch()
        card.body.addLayout(buttons)

        # (key, read the box, the widget that shows "changed")
        self.fields = [
            ("item_code", lambda: self.code_input.text().strip().upper(), self.code_input),
            ("customer_name", lambda: self.name_input.text().strip(), self.name_input),
            ("address", lambda: self.address_input.text().strip(), self.address_input),
            ("description", lambda: self.description_input.text().strip(), self.description_input),
            ("item_type", self.type_row.current, self.type_row),
            ("status", self.status_row.current, self.status_row),
            ("pawn_date", lambda: self._date(self.pawn_date_input), self.pawn_date_input),
            ("original_amount", self.original_input.value, self.original_box),
            ("done_date", lambda: self._date(self.done_date_input), self.done_date_input),
            ("current_amount", self.current_input.value, self.current_box),
            ("current_rate", lambda: _rate_value(self.rate_input.text()), self.rate_box),
            ("current_start_date", lambda: self._date(self.start_input), self.start_input),
            ("forfeit_from_date", lambda: self._date(self.forfeit_from_input), self.forfeit_from_input),
        ]
        self.current_input.textEdited.connect(self._amount_edited)  # first: the rate follows the amount
        for box in (self.code_input, self.name_input, self.address_input, self.description_input,
                    self.rate_input, self.original_input, self.current_input):
            box.textEdited.connect(self._edited)
        for box in (self.pawn_date_input, self.done_date_input, self.start_input, self.forfeit_from_input):
            box.edit.textChanged.connect(self._edited)
        self.type_row.changed.connect(self._edited)
        self.status_row.changed.connect(self._edited)
        self.code_input.textEdited.connect(self._capitals)
        self.reason_input.textChanged.connect(self.error.hide)
        self.save_button.clicked.connect(self.save)
        self.undo_button.clicked.connect(self.undo)
        return card

    @staticmethod
    def _date(box: DateInput) -> date | None | str:
        """The date, None for an empty box, or "invalid" for text that is not a date."""
        if not box.edit.text().strip():
            return None
        return box.value() or "invalid"

    def _amount_edited(self) -> None:
        """A new current amount: the rate is filled in from the rate settings, and
        the boss can still change it before saving. The saved amount brings back
        the saved rate (it may come from older settings)."""
        amount = self.current_input.value()
        if not amount or self.loan is None:
            return
        if amount == self.loan.current_amount:
            rate = self.loan.current_rate
        else:
            rate = calc.loan_rate(amount, self.store.repo.rate_settings(), self.loan.special_rate)
        self.rate_input.setText(_rate_text(rate))

    def _capitals(self, text: str) -> None:
        if text != text.upper():
            position = self.code_input.cursorPosition()
            self.code_input.setText(text.upper())
            self.code_input.setCursorPosition(position)

    def _original(self, key: str) -> object:
        return getattr(self.loan, key)

    def show_loan(self, loan: Loan) -> None:
        self.loan = loan
        self.undo()
        _messages(self.saved, self.note_saved)
        self.form.show()
        self._show_notes()

    def undo(self) -> None:
        """Put back what is saved."""
        loan = self.loan
        self.code_input.setText(loan.item_code)
        self.name_input.setText(loan.customer_name)
        self.address_input.setText(loan.address)
        self.description_input.setText(loan.description)
        self.type_row.set_current(loan.item_type)
        self.status_row.set_current(loan.status)
        self.pawn_date_input.set_value(loan.pawn_date)
        self.original_input.set_value(loan.original_amount)
        if loan.done_date:
            self.done_date_input.set_value(loan.done_date)
        else:
            self.done_date_input.clear()
        self.current_input.set_value(loan.current_amount)
        self.rate_input.setText(_rate_text(loan.current_rate))
        self.start_input.set_value(loan.current_start_date)
        self.forfeit_from_input.set_value(loan.forfeit_from_date)
        self.reason_input.clear()
        _messages(self.error, self.saved)
        self._edited()

    def changes(self) -> dict[str, object]:
        """Every box whose value differs from what is saved (values as read from the boxes)."""
        return {key: read() for key, read, _ in self.fields if read() != self._original(key)}

    def _edited(self, *_: object) -> None:
        if self.loan is None:
            return
        changed = self.changes()
        for key, _, widget in self.fields:
            if isinstance(widget, (SuffixField, DateInput)):
                widget.set_changed(key in changed)
            else:
                set_prop(widget, "changed", key in changed)
        amount = self.current_input.value()
        if amount:
            settings = self.store.repo.rate_settings()
            rate = calc.format_rate(calc.loan_rate(amount, settings, self.loan.special_rate))
            template = s.RATE_HINT_SPECIAL if self.loan.special_rate else s.RATE_HINT
            self.rate_hint.setText(template.format(rate=rate, amount=calc.format_ks(amount)))
        self.rate_hint.setVisible(bool(amount))
        start = self._date(self.forfeit_from_input)
        if isinstance(start, date):
            self.forfeit_hint.setText(
                s.FORFEIT_DATE_HINT.format(
                    date=calc.format_date(calc.forfeit_date(start)),
                    from_day=calc.format_date(calc.can_forfeit_from(start)),
                )
            )
        self.forfeit_hint.setVisible(isinstance(start, date))
        _messages(self.error, self.saved)

    def _problem(self, changes: dict[str, object]) -> str | None:
        f = s.EDIT_FIELDS
        for key in ("item_code", "customer_name", "address", "description"):
            if key in changes and not changes[key]:
                return s.FIELD_NEEDED.format(field=f[key])
        for key in ("original_amount", "current_amount"):
            if key in changes and not changes[key]:
                return s.AMOUNT_NEEDED.format(field=f[key])
        if "current_rate" in changes and changes["current_rate"] is None:
            return s.RATE_NEEDED
        for key in DATE_FIELDS:
            value = changes.get(key, "ok")
            if value == "invalid" or (value is None and key != "done_date"):
                return s.DATE_NEEDED.format(field=f[key])
        go_live = self.store.repo.go_live_date()
        if "pawn_date" in changes and go_live and changes["pawn_date"] < go_live:
            return s.BEFORE_GO_LIVE_ENTRY
        status = self.status_row.current()
        done_date = self._date(self.done_date_input)
        if status is Status.DONE and done_date is None:
            return s.DONE_NEEDS_DATE
        if status is Status.ACTIVE and done_date is not None:
            return s.ACTIVE_HAS_NO_DONE_DATE
        return None

    def save(self) -> None:
        changes = self.changes()
        reason = self.reason_input.toPlainText().strip()
        if not changes:
            set_message(self.error, s.NOTHING_CHANGED, "danger")
            return
        problem = self._problem(changes)
        if problem:
            set_message(self.error, problem, "danger")
            return
        if not reason:
            set_message(self.error, s.TYPE_REASON, "danger")
            self.reason_input.setFocus()
            return
        try:
            count = self.store.update_loan(self.loan.id, changes, reason)
        except ItemCodeInUse as error:
            set_message(self.error, s.CODE_TAKEN.format(code=error.item_code), "danger")
            return
        except ItemNumberNotGiven as error:
            set_message(self.error, s.CODE_NOT_GIVEN.format(code=error.item_code, next_code=error.next_code), "danger")
            return
        except RepoError as error:
            set_message(self.error, s.SAVE_FAILED.format(reason=error), "danger")
            return
        self.loan = self.store.repo.get_loan(self.loan.id)
        self.undo()
        set_message(self.saved, s.EDIT_SAVED if count == 1 else s.EDIT_SAVED_MANY.format(n=count), "success")
        self.search.refresh()

    def refresh(self) -> None:
        """Another screen may have changed the loan: show what is saved, unless edits are open."""
        if self.loan is not None and not self.changes():
            self.loan = self.store.repo.get_loan(self.loan.id)
            saved_visible = self.saved.isVisible()
            self.undo()
            self.saved.setVisible(saved_visible)


class CheckRow(RichButton):
    """A loan with a tick box; the whole row can be clicked (Forfeit items)."""

    def __init__(self, loan: Loan, detail: str):
        super().__init__("checkRow")
        self.loan_id = loan.id
        self.setCheckable(True)
        self.inside.setContentsMargins(16, 14, 16, 14)
        self.inside.setSpacing(14)
        self.box = self.add(label())
        texts = QWidget()
        lines = QVBoxLayout(texts)
        lines.setContentsMargins(0, 0, 0, 0)
        lines.setSpacing(2)
        lines.addWidget(label(s.NAME_AND_BOX.format(name=loan.customer_name, code=s.item_label(loan)), "itemTitle", wrap=True))
        lines.addWidget(tabular(label(detail, "itemDetail", wrap=True)))
        self.add(texts, 1)
        self.add(Chip(s.PAST_DATE, "danger"))
        self.toggled.connect(self._show_tick)
        self._show_tick(False)

    def _show_tick(self, on: bool) -> None:
        self.box.setPixmap(icons.pixmap("box_ticked" if on else "box", ACCENT if on else SECONDARY, 24))


class ForfeitSection(QWidget):
    """Loans past their 1-year date, with tick boxes, then one button to forfeit them."""

    count_changed = Signal(int)

    def __init__(self, store: Store):
        super().__init__()
        self.store = store
        self.tab_anchor: QWidget | None = None  # the Tab key comes to the rows from here (the menu)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        card = Card(s.FORFEIT_TITLE, s.FORFEIT_HINT)
        card.body.setSpacing(16)
        self.rows_layout = QVBoxLayout()
        self.rows_layout.setSpacing(10)
        card.body.addLayout(self.rows_layout)
        self.rows: list[CheckRow] = []
        self.batches: Batches | None = None  # the rows, a batch at a time (use_scroll)
        self.empty = label(s.NOTHING_TO_FORFEIT, "listEmpty", wrap=True)
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        card.body.addWidget(self.empty)
        self.done = message("", "success")
        self.error = message("", "danger")
        _messages(self.done, self.error)
        card.body.addWidget(self.done)
        card.body.addWidget(self.error)
        self.forfeit_button = button("", "primary")
        self.forfeit_button.setProperty("variant", "tall")
        card.body.addWidget(self.forfeit_button, 0, Qt.AlignmentFlag.AlignLeft)
        self.confirm = ConfirmPanel(s.YES_FORFEIT, s.GO_BACK)
        line, column = _column()
        column.addWidget(self.confirm)
        card.body.addLayout(line)
        layout.addWidget(card)
        self.forfeit_button.clicked.connect(self._ask)
        self.confirm.confirmed.connect(self.forfeit)
        self.confirm.cancelled.connect(lambda: self.forfeit_button.setFocus())

    def use_scroll(self, area: QScrollArea) -> None:
        """The page's scroll area: a long list makes its rows a batch at a time as it is scrolled."""
        self.batches = Batches(area, self._row, lambda row, _: self.rows_layout.addWidget(row))
        self.batches.added.connect(self._tab_order)

    def refresh(self) -> None:
        clear_layout(self.rows_layout)
        loans = self.store.repo.loans_past_forfeit(self.store.today())
        self.rows = []
        if self.batches is None:
            for loan in loans:
                self.rows_layout.addWidget(self._row(loan))
        else:
            self.batches.reset(loans)
        self.empty.setVisible(not loans)
        self._tab_order()
        self.confirm.hide()
        self._ticked()
        self.count_changed.emit(len(loans))

    def _row(self, loan: Loan) -> CheckRow:
        days = (self.store.today() - loan.forfeit_date).days  # at least 1: forfeiting starts the day after
        detail = s.FORFEIT_DETAIL.format(
            amount=calc.format_ks(loan.current_amount), date=calc.format_date(loan.forfeit_date),
            ago=f"{days} {'day' if days == 1 else 'days'} ago",
        )
        row = CheckRow(loan, detail)  # unticked: the boss ticks each item to forfeit
        row.toggled.connect(self._ticked)
        self.rows.append(row)
        return row

    def _tab_order(self) -> None:
        if self.tab_anchor is not None:
            tab_after(self.tab_anchor, [*self.rows, self.forfeit_button, self.confirm.no_button, self.confirm.yes_button])

    def ticked(self) -> list[int]:
        return [row.loan_id for row in self.rows if row.isChecked()]

    def _ticked(self) -> None:
        n = len(self.ticked())
        self.forfeit_button.setText(s.forfeit_button(n))
        self.forfeit_button.setEnabled(n > 0)
        self.forfeit_button.setVisible(bool(self.rows))
        self.confirm.hide()

    def _ask(self) -> None:
        _messages(self.done, self.error)
        self.confirm.ask(s.forfeit_question(len(self.ticked())))

    def forfeit(self) -> None:
        try:
            count = self.store.forfeit_loans(self.ticked())
        except RepoError as error:
            set_message(self.error, s.SAVE_FAILED.format(reason=error), "danger")
            return
        self.refresh()
        set_message(self.done, s.forfeit_done(count), "success")


class RatesSection(QWidget):
    """The two rates and the amount where the rate changes. New loans only."""

    def __init__(self, store: Store):
        super().__init__()
        self.store = store
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        card = Card(s.RATES_TITLE, s.RATES_HINT)
        card.body.setSpacing(16)
        self.low_input, self.high_input = _rate_box(), _rate_box()
        self.threshold_input = MoneyInput()
        self.low_label, self.high_label = label("", "rateBand"), label("", "rateBand")
        line, column = _column()
        rows = QVBoxLayout()
        rows.setSpacing(10)
        for caption, box, width in (
            (self.low_label, SuffixField(self.low_input, "%"), 150),
            (self.high_label, SuffixField(self.high_input, "%"), 150),
            (label(s.THRESHOLD_LABEL, "rateBand"), SuffixField(self.threshold_input, s.KS), 230),
        ):
            row = QFrame()
            row.setObjectName("rateRow")
            inside = QHBoxLayout(row)
            inside.setContentsMargins(16, 12, 16, 12)
            inside.addWidget(caption, 1)
            box.setFixedWidth(width)
            inside.addWidget(box)
            rows.addWidget(row)
        column.addLayout(rows)
        column.addWidget(message(s.RATES_NOTE, "warning"))
        rounding = QFrame()
        rounding.setObjectName("rateRow")
        inside = QVBoxLayout(rounding)
        inside.setContentsMargins(16, 14, 16, 14)
        inside.setSpacing(6)
        inside.addWidget(label(s.ROUNDING_TITLE, "itemTitle"))
        inside.addWidget(label(s.ROUNDING_TEXT, "itemDetail", wrap=True))
        column.addWidget(rounding)
        self.error = message("", "danger")
        self.saved = message("", "success")
        _messages(self.error, self.saved)
        column.addWidget(self.error)
        column.addWidget(self.saved)
        card.body.addLayout(line)
        self.save_button = button(s.SAVE_RATES, "primary")
        self.save_button.setProperty("variant", "tall")
        card.body.addWidget(self.save_button, 0, Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(card)
        for box in (self.low_input, self.high_input, self.threshold_input):
            box.textEdited.connect(self._edited)
            box.returnPressed.connect(self.save)
        self.save_button.clicked.connect(self.save)

    def refresh(self) -> None:
        settings = self.store.repo.rate_settings()
        self.low_input.setText(_rate_text(settings.rate_low))
        self.high_input.setText(_rate_text(settings.rate_high))
        self.threshold_input.set_value(settings.threshold)
        _messages(self.error, self.saved)
        self._edited()

    def _edited(self) -> None:
        amount = calc.format_ks(self.threshold_input.value() or 0)
        self.low_label.setText(s.RATE_LOW_BAND.format(threshold=amount))
        self.high_label.setText(s.RATE_HIGH_BAND.format(threshold=amount))
        _messages(self.error, self.saved)

    def save(self) -> None:
        low, high = _rate_value(self.low_input.text()), _rate_value(self.high_input.text())
        threshold = self.threshold_input.value()
        if low is None or high is None:
            set_message(self.error, s.RATE_NOT_NUMBER, "danger")
            return
        if not threshold:
            set_message(self.error, s.THRESHOLD_NOT_AMOUNT, "danger")
            return
        try:
            changed = self.store.set_rates(low, high, threshold, s.RATES_REASON)
        except RepoError as error:
            set_message(self.error, s.SAVE_FAILED.format(reason=error), "danger")
            return
        set_message(self.saved, s.RATES_SAVED if changed else s.NOTHING_CHANGED, "success" if changed else "info")


class GoLiveSection(QWidget):
    """The first day the shop used the app (spec 10.6). Set on that day; logged."""

    def __init__(self, store: Store):
        super().__init__()
        self.store = store
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        card = Card(s.GO_LIVE_TITLE, s.GO_LIVE_HINT)
        card.body.setSpacing(16)
        line, column = _column(420)
        column.setSpacing(14)
        self.now = message("", "info")
        column.addWidget(self.now)
        self.date_input = DateInput(None, today=self.store.today)
        column.addLayout(field(s.GO_LIVE_FIELD, self.date_input))
        self.error = message("", "danger")
        self.saved = message("", "success")
        _messages(self.error, self.saved)
        column.addWidget(self.error)
        column.addWidget(self.saved)
        card.body.addLayout(line)
        self.save_button = button(s.SAVE_GO_LIVE, "primary")
        self.save_button.setProperty("variant", "tall")
        card.body.addWidget(self.save_button, 0, Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(card)
        self.date_input.edit.textEdited.connect(lambda _: _messages(self.error, self.saved))
        self.date_input.submitted.connect(self.save)
        self.save_button.clicked.connect(self.save)

    def refresh(self) -> None:
        go_live = self.store.repo.go_live_date()
        if go_live:
            set_message(self.now, s.GO_LIVE_NOW.format(date=calc.format_date(go_live)), "info")
        else:
            set_message(self.now, s.GO_LIVE_NOT_SET, "warning")
        self.date_input.set_value(go_live or self.store.today())
        _messages(self.error, self.saved)

    def save(self) -> None:
        day, today = self.date_input.value(), self.store.today()
        earliest = self.store.repo.earliest_pawn_date()
        if day is None:
            problem = s.ENTER_DATE
        elif day > today:
            problem = s.GO_LIVE_FUTURE.format(today=calc.format_date(today))
        elif earliest is not None and day > earliest:
            problem = s.GO_LIVE_AFTER_LOANS.format(date=calc.format_date(earliest))
        else:
            problem = None
        if problem:
            set_message(self.error, problem, "danger")
            self.date_input.setFocus()
            return
        try:
            changed = self.store.set_go_live_date(day, s.GO_LIVE_REASON)
        except RepoError as error:
            set_message(self.error, s.SAVE_FAILED.format(reason=error), "danger")
            return
        self.refresh()
        set_message(self.saved, s.GO_LIVE_SAVED if changed else s.NOTHING_CHANGED, "success" if changed else "info")


class NumbersSection(QWidget):
    """Item numbers (spec 3.11): each year's letter, and the next number for this year,
    so at go-live the app carries on from the paper book. Both go in the change log."""

    def __init__(self, store: Store):
        super().__init__()
        self.store = store
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(20)

        letters = Card(s.LETTERS_TITLE, s.LETTERS_HINT)
        letters.body.setSpacing(16)
        self.table = FastTable([(heading, width, 0) for heading, width in zip(s.LETTERS_COLUMNS, (72, 72, 140))])
        line, column = _column(420)
        column.addWidget(self.table)
        letters.body.addLayout(line)
        form = QHBoxLayout()
        form.setSpacing(16)
        self.year_input = _text_box()
        self.year_input.setValidator(QRegularExpressionValidator(QRegularExpression(r"\d{0,4}")))
        self.year_input.setFixedWidth(110)
        self.letter_input = _text_box()
        self.letter_input.setMaxLength(1)
        self.letter_input.setFixedWidth(90)
        form.addLayout(field(s.LETTER_YEAR, self.year_input))
        form.addLayout(field(s.LETTER_FIELD, self.letter_input))
        self.letter_button = button(s.SAVE_LETTER, "primary")
        self.letter_button.setProperty("variant", "tall")
        form.addWidget(self.letter_button, 0, Qt.AlignmentFlag.AlignBottom)
        form.addStretch()
        letters.body.addLayout(form)
        self.letter_error = message("", "danger")
        self.letter_saved = message("", "success")
        letters.body.addWidget(self.letter_error)
        letters.body.addWidget(self.letter_saved)
        layout.addWidget(letters)

        self.next_card = Card(s.NEXT_TITLE.format(year=""), s.NEXT_HINT.format(letter="W"))
        self.next_card.body.setSpacing(16)
        self.next_note = label("", "secondary", wrap=True)
        self.next_card.body.addWidget(self.next_note)
        self.next_form = QWidget()
        form = QHBoxLayout(self.next_form)
        form.setContentsMargins(0, 0, 0, 0)
        form.setSpacing(16)
        self.next_input = _text_box()
        self.next_input.setValidator(QRegularExpressionValidator(QRegularExpression(r"\d{0,7}")))
        self.next_input.setFixedWidth(160)
        tabular(self.next_input)
        form.addLayout(field(s.NEXT_FIELD, self.next_input))
        self.next_button = button(s.SAVE_NEXT, "primary")
        self.next_button.setProperty("variant", "tall")
        form.addWidget(self.next_button, 0, Qt.AlignmentFlag.AlignBottom)
        form.addStretch()
        self.next_card.body.addWidget(self.next_form)
        self.next_error = message("", "danger")
        self.next_saved = message("", "success")
        self.next_card.body.addWidget(self.next_error)
        self.next_card.body.addWidget(self.next_saved)
        layout.addWidget(self.next_card)
        _messages(self.letter_error, self.letter_saved, self.next_error, self.next_saved)

        self.letter_input.textEdited.connect(self._letter_edited)
        self.year_input.textEdited.connect(lambda: _messages(self.letter_error, self.letter_saved))
        self.next_input.textEdited.connect(lambda: _messages(self.next_error, self.next_saved))
        self.letter_input.returnPressed.connect(self.save_letter)
        self.letter_button.clicked.connect(self.save_letter)
        self.next_input.returnPressed.connect(self.save_next)
        self.next_button.clicked.connect(self.save_next)

    def _letter_edited(self, text: str) -> None:
        if text != text.upper():
            self.letter_input.setText(text.upper())
        _messages(self.letter_error, self.letter_saved)

    def refresh(self) -> None:
        repo = self.store.repo
        series = repo.item_series()
        self.table.set_rows([
            Row([Text(str(one.year), "cellStrong"), Text(one.letter, "cellCode"),
                 Text(item_code(one.letter, repo.next_item_number(one.year)))])
            for one in series
        ])
        this_year = self.store.today().year
        letter = repo.year_letter(this_year)
        if not self.year_input.text():  # the year most likely to need a letter next
            self.year_input.setText(str(this_year if letter is None else this_year + 1))
        self.next_card.title.setText(s.NEXT_TITLE.format(year=this_year))
        self.next_card.subtitle.setText(s.NEXT_HINT.format(letter=letter or "W"))
        self.next_form.setVisible(letter is not None)
        if letter is None:
            self.next_note.setText(s.NEXT_NO_LETTER.format(year=this_year))
            return
        note = s.NEXT_NOW.format(code=item_code(letter, repo.next_item_number(this_year)))
        highest = repo.highest_item_number(this_year)
        if highest:
            note += " " + s.NEXT_LAST.format(code=item_code(letter, highest))
        self.next_note.setText(note)

    def _lines_waiting(self, letter: str) -> bool:
        """Tonight's list has numbers in this series: they may already be on the items."""
        return any(series_number(line.item_code, letter) is not None for line in self.store.night_lines())

    def save_letter(self) -> None:
        _messages(self.letter_error, self.letter_saved)
        year_text, letter = self.year_input.text().strip(), self.letter_input.text().strip()
        year = int(year_text) if year_text else 0
        if not 2000 <= year <= 2100:
            set_message(self.letter_error, s.LETTER_YEAR_BAD, "danger")
            self.year_input.setFocus()
            return
        if not letter.isascii() or not letter.isalpha():
            set_message(self.letter_error, s.LETTER_BAD, "danger")
            self.letter_input.setFocus()
            return
        old = self.store.repo.year_letter(year)
        if old is not None and self._lines_waiting(old):
            set_message(self.letter_error, s.LIST_HAS_NUMBERS.format(letter=old), "danger")
            return
        try:
            self.store.set_year_letter(year, letter, s.NUMBERS_REASON)
        except LetterTaken as error:
            set_message(self.letter_error, s.LETTER_TAKEN.format(letter=error.letter, year=error.year), "danger")
            return
        except LetterInUse as error:
            set_message(self.letter_error, s.LETTER_IN_USE.format(letter=error.letter, year=error.year), "danger")
            return
        except RepoError as error:
            set_message(self.letter_error, s.SAVE_FAILED.format(reason=error), "danger")
            return
        self.letter_input.clear()
        self.year_input.clear()
        self.refresh()
        set_message(self.letter_saved, s.LETTER_SAVED, "success")

    def save_next(self) -> None:
        _messages(self.next_error, self.next_saved)
        text = self.next_input.text().strip()
        number = int(text) if text else 0
        if number < 1:
            set_message(self.next_error, s.NEXT_BAD, "danger")
            self.next_input.setFocus()
            return
        year = self.store.today().year
        letter = self.store.repo.year_letter(year)
        if self._lines_waiting(letter):
            set_message(self.next_error, s.LIST_HAS_NUMBERS.format(letter=letter), "danger")
            return
        try:
            self.store.set_next_item_number(year, number, s.NUMBERS_REASON)
        except NextNumberUsed as error:
            set_message(self.next_error, s.NEXT_USED.format(code=error.item_code, lowest=error.lowest), "danger")
            return
        except RepoError as error:
            set_message(self.next_error, s.SAVE_FAILED.format(reason=error), "danger")
            return
        self.next_input.clear()
        self.refresh()
        set_message(self.next_saved, s.NEXT_SAVED, "success")


class ShopSection(QWidget):
    """The shop's name, shown in About as "Licensed to". Logged."""

    def __init__(self, store: Store):
        super().__init__()
        self.store = store
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        card = Card(s.SHOP_TITLE, s.SHOP_HINT)
        card.body.setSpacing(16)
        line, column = _column(420)
        column.setSpacing(14)
        self.name_input = _text_box()
        column.addLayout(field(s.SHOP_FIELD, self.name_input))
        self.error = message("", "danger")
        self.saved = message("", "success")
        _messages(self.error, self.saved)
        column.addWidget(self.error)
        column.addWidget(self.saved)
        card.body.addLayout(line)
        self.save_button = button(s.SAVE_SHOP, "primary")
        self.save_button.setProperty("variant", "tall")
        card.body.addWidget(self.save_button, 0, Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(card)
        self.name_input.textEdited.connect(lambda _: _messages(self.error, self.saved))
        self.name_input.returnPressed.connect(self.save)
        self.save_button.clicked.connect(self.save)

    def refresh(self) -> None:
        self.name_input.setText(self.store.repo.shop_name() or "")
        _messages(self.error, self.saved)

    def save(self) -> None:
        if not self.name_input.text().strip():
            set_message(self.error, s.SHOP_EMPTY, "danger")
            self.name_input.setFocus()
            return
        try:
            changed = self.store.set_shop_name(self.name_input.text(), s.SHOP_REASON)
        except RepoError as error:
            set_message(self.error, s.SAVE_FAILED.format(reason=error), "danger")
            return
        self.refresh()
        set_message(self.saved, s.SHOP_SAVED if changed else s.NOTHING_CHANGED, "success" if changed else "info")


class PasswordSection(QWidget):
    """Change the password. Once the boss has a phone (spec 6.12), he changes it on the phone
    page; the form here is behind "Type the password here instead", and its wrong tries
    are limited and logged as on the phone."""

    def __init__(self, store: Store):
        super().__init__()
        self.store = store
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        card = Card(s.PASSWORD_TITLE, s.PASSWORD_HINT)
        card.body.setSpacing(16)
        self.phone_note = label(s.PASSWORD_ON_PHONE, "secondary", wrap=True)
        card.body.addWidget(self.phone_note)
        self.instead_button = button(s.PASSWORD_INSTEAD, "link")
        card.body.addWidget(self.instead_button, 0, Qt.AlignmentFlag.AlignLeft)
        line, inside = _column(420)
        self.form = line.itemAt(0).widget()
        inside.setSpacing(14)
        self.current_input, self.new_input, self.repeat_input = password_box(), password_box(), password_box()
        for caption, box in ((s.CURRENT_PASSWORD, self.current_input), (s.NEW_PASSWORD, self.new_input),
                             (s.REPEAT_PASSWORD, self.repeat_input)):
            inside.addLayout(field(caption, box))
            box.returnPressed.connect(self.change)
            box.textEdited.connect(self._edited)
        self.error = message("", "danger")
        self.saved = message("", "success")
        _messages(self.error, self.saved)
        inside.addWidget(self.error)
        inside.addWidget(self.saved)
        card.body.addLayout(line)
        self.change_button = button(s.CHANGE_PASSWORD, "primary")
        self.change_button.setProperty("variant", "tall")
        card.body.addWidget(self.change_button, 0, Qt.AlignmentFlag.AlignLeft)
        card.body.addWidget(label(s.FORGOTTEN_PASSWORD, "secondary", wrap=True))
        layout.addWidget(card)
        self.change_button.clicked.connect(self.change)
        self.instead_button.clicked.connect(self._show_form)

    def _edited(self) -> None:
        _messages(self.error, self.saved)

    def refresh(self) -> None:
        for box in (self.current_input, self.new_input, self.repeat_input):
            box.clear()
        _messages(self.error, self.saved)
        phone = self.store.has_phones()
        self.phone_note.setVisible(phone)
        self.instead_button.setVisible(phone)
        self.form.setVisible(not phone)
        self.change_button.setVisible(not phone)

    def _show_form(self) -> None:
        """The backup, for when no phone works: typed on the PC."""
        self.instead_button.hide()
        self.form.show()
        self.change_button.show()
        self.current_input.setFocus()

    def change(self) -> None:
        phones = self.store.has_phones()
        if phones:  # 5 wrong tries, then a minute; every wrong try in the change log
            try:
                self.store.phones.signin.check_password(self.current_input.text(), "PC", s.ACTION_CHANGE_PASSWORD)
                right = True
            except SigninError as error:
                problem, right = (str(error) if isinstance(error, Waiting) else s.CURRENT_PASSWORD_WRONG), False
        else:
            stored = self.store.repo.password()
            right = stored is not None and security.check_password(self.current_input.text(), *stored)
            problem = s.CURRENT_PASSWORD_WRONG
        if not right:
            set_message(self.error, problem, "danger")
            self.current_input.selectAll()
            self.current_input.setFocus()
            return
        problem = new_password_problem(self.new_input.text(), self.repeat_input.text())
        if problem:
            set_message(self.error, problem, "danger")
            self.new_input.setFocus()
            return
        reason = s.PASSWORD_CHANGED_ON_PC_REASON if phones else s.PASSWORD_CHANGED_REASON
        self.store.repo.set_password(*security.hash_password(self.new_input.text()), reason)
        self.refresh()
        set_message(self.saved, s.PASSWORD_CHANGED, "success")


class BackupSection(QWidget):
    """Back up now (to a folder such as a USB drive), the automatic backups, and restore."""

    def __init__(self, store: Store):
        super().__init__()
        self.store = store
        self.restore_file: Path | None = None
        self.restore_info: backup.BackupInfo | None = None
        self.file_newest = ""
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        card = Card(s.BACKUP_TITLE, s.BACKUP_HINT)
        card.body.setSpacing(16)
        tiles = QGridLayout()
        tiles.setSpacing(12)
        self.last_tile = Tile(s.LAST_BACKUP)
        self.auto_tile = Tile(s.LAST_AUTO_BACKUP)
        self.folder_tile = Tile(s.BACKUP_FOLDER)
        for column, tile in enumerate((self.last_tile, self.auto_tile, self.folder_tile)):
            tiles.addWidget(tile, 0, column)
            tiles.setColumnStretch(column, 1)
        card.body.addLayout(tiles)
        self.database_text = label("", "secondary", wrap=True)
        self.database_text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        card.body.addWidget(self.database_text)
        self.result = message("", "success")
        self.result.hide()
        card.body.addWidget(self.result)
        buttons = QHBoxLayout()
        buttons.setSpacing(12)
        self.backup_button = button(s.BACK_UP_NOW, "primary")
        self.folder_button = button(s.CHANGE_FOLDER)
        for widget in (self.backup_button, self.folder_button):
            widget.setProperty("variant", "tall")
            buttons.addWidget(widget)
        buttons.addStretch()
        card.body.addLayout(buttons)

        danger = QFrame()
        danger.setObjectName("dangerBox")
        inside = QHBoxLayout(danger)
        inside.setContentsMargins(18, 18, 18, 18)
        inside.setSpacing(12)
        texts = QVBoxLayout()
        texts.setSpacing(2)
        texts.addWidget(label(s.RESTORE_TITLE, "dangerTitle"))
        texts.addWidget(label(s.RESTORE_HINT, "dangerText", wrap=True))
        inside.addLayout(texts, 1)
        self.restore_button = button(s.CHOOSE_BACKUP_FILE, "dangerOutline")
        self.restore_button.setProperty("variant", "large")
        inside.addWidget(self.restore_button, 0, Qt.AlignmentFlag.AlignVCenter)
        card.body.addSpacing(8)
        card.body.addWidget(danger)
        self.newer = NewerOnPhoneBox()  # Boss OK 0.3.0: a phone has newer records than the file
        card.body.addWidget(self.newer)
        self.older = message("", "danger")  # the file is older than this PC's records: what goes (24 Nov 2026)
        self.older.hide()
        card.body.addWidget(self.older)
        self.confirm = ConfirmPanel(s.YES_RESTORE, s.GO_BACK)
        self.confirm.setObjectName("dangerConfirm")
        self.confirm.yes_button.setProperty("kind", "danger")
        card.body.addWidget(self.confirm)

        # Boss OK 0.3.0: a new or repaired PC, from the copy on the boss's phone
        self.phone_box = QFrame()
        self.phone_box.setObjectName("dangerBox")
        inside = QHBoxLayout(self.phone_box)
        inside.setContentsMargins(18, 18, 18, 18)
        inside.setSpacing(12)
        texts = QVBoxLayout()
        texts.setSpacing(2)
        texts.addWidget(label(s.RESTORE_PHONE_TITLE, "dangerTitle"))
        texts.addWidget(label(s.RESTORE_PHONE_HINT, "dangerText", wrap=True))
        inside.addLayout(texts, 1)
        self.phone_button = button(s.RESTORE_FROM_PHONE, "dangerOutline")
        self.phone_button.setProperty("variant", "large")
        inside.addWidget(self.phone_button, 0, Qt.AlignmentFlag.AlignVCenter)
        card.body.addWidget(self.phone_box)
        self.phone_panel = PhoneRestorePanel(store)
        card.body.addWidget(self.phone_panel)
        self.phone_box.setVisible(store.phones is not None)
        layout.addWidget(card)

        self.backup_button.clicked.connect(self.back_up_now)
        self.folder_button.clicked.connect(self.change_folder)
        self.restore_button.clicked.connect(self.choose_restore)
        self.confirm.confirmed.connect(self.restore)
        self.confirm.cancelled.connect(self.older.hide)
        self.phone_button.clicked.connect(self.restore_from_phone)
        self.phone_panel.finished.connect(self._phone_finished)
        self.newer.from_phone.connect(self.restore_from_phone)
        self.newer.anyway.connect(self._ask_restore)

    def folder(self) -> Path | None:
        folder = self.store.repo.get_setting("backup_folder")
        return Path(folder) if folder else None

    def refresh(self) -> None:
        repo = self.store.repo
        last_at, last_file = repo.get_setting("last_backup_at"), repo.get_setting("last_backup_file")
        # 24 Nov 2026: amber when the USB backup the boss takes home is more than a day old, or none yet
        old = last_at is None or repo.now() - datetime.fromisoformat(last_at) > timedelta(days=1)
        detail = (s.USB_NEVER if last_at is None else s.USB_OLD) if old else breakable(last_file or "")
        self.last_tile.set(s.log_time(last_at) if last_at else s.NEVER, detail)
        set_prop(self.last_tile, "warn", old)
        db_path = self.store.db_path
        last_auto = backup.last_auto_backup(db_path) if db_path else None
        auto_detail = s.AUTO_BACKUP_DETAIL.format(n=backup.AUTO_KEEP, folder=breakable(backup.auto_folder(db_path))) if db_path else ""
        when = s.log_time(last_auto[0].isoformat(sep=" ")) if last_auto else s.NEVER
        self.auto_tile.set(when, auto_detail)
        folder = self.folder()
        self.folder_tile.set(breakable(folder) if folder else s.NO_FOLDER)
        self.database_text.setText(s.DATABASE_FILE.format(path=breakable(db_path)) if db_path else "")
        self.confirm.hide()
        self.newer.hide()
        self.older.hide()

    def _say(self, text: str, kind: str) -> None:
        set_message(self.result, text, kind)

    def change_folder(self) -> bool:
        start = str(self.folder() or Path.home())
        chosen = QFileDialog.getExistingDirectory(self, s.CHOOSE_BACKUP_FOLDER, start)
        if not chosen:
            return False
        self.store.repo.set_setting("backup_folder", str(Path(chosen)), s.FOLDER_REASON)
        self.refresh()
        return True

    def back_up_now(self) -> None:
        if self.folder() is None and not self.change_folder():
            return
        folder = self.folder()
        if not folder.is_dir():
            self._say(s.BACKUP_FOLDER_MISSING.format(folder=folder), "danger")
            return
        try:
            path = self.store.back_up_now(folder)
        except (OSError, sqlite3.Error) as error:
            log.error("Backup to %s failed", folder, exc_info=True)
            self._say(s.BACKUP_FAILED.format(reason=getattr(error, "strerror", None) or error), "danger")
            return
        log.info("Backed up to %s", path)
        self.refresh()
        self._say(s.BACKED_UP.format(path=breakable(path)), "success")

    def choose_restore(self) -> None:
        self.result.hide()
        start = self.folder() if self.folder() and self.folder().is_dir() else backup.auto_folder(self.store.db_path)
        chosen, _ = QFileDialog.getOpenFileName(self, s.RESTORE_TITLE, str(start), s.BACKUP_FILE_TYPE)
        if not chosen:
            return
        path = Path(chosen)
        try:
            if path.resolve() == self.store.db_path.resolve():
                raise backup.BadBackup(backup.BadBackup.NOT_PAWNSHOP, "the database in use")
            info = backup.check_backup(path, into_sample=self.store.repo.is_sample())
        except backup.BadBackup as error:
            self._say(s.BAD_BACKUP[error.kind], "danger")
            return
        self.restore_file = path
        self.restore_info = info
        self.confirm.hide()
        self.older.hide()
        ahead, file_newest = self._phones_ahead(path)
        self.file_newest = file_newest
        if ahead and self.store.phones is not None:  # Boss OK 0.3.0: never wipe newer records from the phones
            today = self.store.today()
            self.newer.ask(s.newer_on_phones_text([(a.phone, a.newest) for a in ahead], today),
                           s.NEWER_ON_PHONE_DETAIL.format(when=s.when_text(file_newest, today) if file_newest else s.NEVER))
            return
        self._ask_restore()

    def _phones_ahead(self, path: Path) -> tuple[list, str]:
        """The phones with newer records than this backup file, and the file's newest time."""
        try:
            conn = backup._open_read_only(path)
        except sqlite3.Error:
            return [], ""
        try:
            return live_copy.phones_ahead(self.store.repo.conn, conn), live_copy.newest(conn)
        except sqlite3.Error:
            log.error("The phones' copies could not be compared with %s", path, exc_info=True)
            return [], ""
        finally:
            conn.close()

    def _ask_restore(self) -> None:
        info, path = self.restore_info, self.restore_file
        set_message(self.older, older_text(self.store.repo.conn, self.file_newest, s.RESTORE_OLDER_FILE), "danger")
        when = s.log_time(info.newest_change) if info.newest_change else s.NEVER
        self.confirm.ask(
            s.RESTORE_QUESTION.format(file=path.name),
            s.RESTORE_DETAIL.format(loans=s.loans_count(info.loans), when=when),
        )

    def restore_from_phone(self) -> None:
        """Boss OK 0.3.0: the QR code the boss's phone scans to send its copy."""
        self.result.hide()
        self.confirm.hide()
        self.newer.hide()
        self.older.hide()
        self.phone_panel.begin()

    def _phone_finished(self, text: str, kind: str) -> None:
        self.refresh()
        if text:
            self._say(text, kind)

    def hideEvent(self, event) -> None:  # noqa: N802 - Qt's name
        """Left (another section, tab, or Lock): the phone's QR code goes; nothing is restored."""
        super().hideEvent(event)
        if not event.spontaneous() and self.phone_panel.isVisible():
            self.phone_panel.cancel()

    def restore(self) -> None:
        try:
            copy = self.store.restore(self.restore_file, s.RESTORE_REASON)
        except (OSError, sqlite3.Error, RepoError) as error:
            log.error("Restore from %s failed", self.restore_file, exc_info=True)
            self._say(s.RESTORE_FAILED.format(reason=error), "danger")
            return
        log.info("Restored from %s; the records from before are in %s", self.restore_file, copy)
        self.refresh()
        self._say(s.RESTORED.format(file=self.restore_file.name, copy=breakable(copy)), "success")


class LargeSection(QWidget):
    """The amount above which Night entry asks "Is it right?" before adding a loan (spec 6.4)."""

    def __init__(self, store: Store):
        super().__init__()
        self.store = store
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        card = Card(s.LARGE_TITLE, s.LARGE_HINT)
        card.body.setSpacing(16)
        line, column = _column(420)
        column.setSpacing(14)
        self.amount_input = MoneyInput()
        column.addLayout(field(s.LARGE_FIELD, SuffixField(self.amount_input, s.KS)))
        self.error = message("", "danger")
        self.saved = message("", "success")
        _messages(self.error, self.saved)
        column.addWidget(self.error)
        column.addWidget(self.saved)
        card.body.addLayout(line)
        self.save_button = button(s.LARGE_SAVE, "primary")
        self.save_button.setProperty("variant", "tall")
        card.body.addWidget(self.save_button, 0, Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(card)
        self.amount_input.textEdited.connect(lambda _: _messages(self.error, self.saved))
        self.amount_input.returnPressed.connect(self.save)
        self.save_button.clicked.connect(self.save)

    def refresh(self) -> None:
        self.amount_input.set_value(self.store.repo.large_amount())
        _messages(self.error, self.saved)

    def save(self) -> None:
        amount = self.amount_input.value()
        if not amount:
            set_message(self.error, s.LARGE_NOT_AMOUNT, "danger")
            self.amount_input.setFocus()
            return
        try:
            changed = self.store.set_large_amount(amount, s.LARGE_REASON)
        except RepoError as error:
            set_message(self.error, s.SAVE_FAILED.format(reason=error), "danger")
            return
        self.refresh()
        set_message(self.saved, s.LARGE_SAVED if changed else s.NOTHING_CHANGED, "success" if changed else "info")


class ScreensSection(QWidget):
    """Which screen shows the Boss screen and which the Customer screen (spec 6.10), and
    how large the main window is drawn (6.11)."""

    def __init__(self, store: Store):
        super().__init__()
        self.store = store
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        card = Card(s.SCREENS_TITLE, s.SCREENS_HINT)
        card.body.setSpacing(16)
        self.note = label("", "secondary", wrap=True)
        card.body.addWidget(self.note)
        self.boss_row = ButtonRow("month")
        self.customer_row = ButtonRow("month")
        card.body.addLayout(field(s.SCREENS_BOSS, self.boss_row))
        card.body.addLayout(field(s.SCREENS_CUSTOMER, self.customer_row))
        self.size_row = ButtonRow("month")
        self.size_row.set_options([(choice, s.APP_SIZE_NAMES[choice]) for choice in APP_SIZES], APP_SIZE_FIT)
        size = field(s.APP_SIZE_FIELD, self.size_row)
        size.addWidget(label(s.APP_SIZE_HINT.format(width=app_size.MIN_WIDTH, height=app_size.MIN_HEIGHT), "secondary", wrap=True))
        self.size_looks = label("", "secondary", wrap=True)  # what each size looks like on this screen
        size.addWidget(self.size_looks)
        self.size_now = message("", "info")
        size.addWidget(self.size_now)
        card.body.addLayout(size)
        # Words (11 Dec 2026): the shop's Burmese words, or English everywhere, from the next start
        self.words_row = ButtonRow("month")
        self.words_row.set_options(list(s.WORDS_NAMES.items()), WORDS_BURMESE)
        words = field(s.WORDS_FIELD, self.words_row)
        words.addWidget(label(s.WORDS_HINT, "secondary", wrap=True))
        self.words_now = message("", "info")
        words.addWidget(self.words_now)
        card.body.addLayout(words)
        layout.addWidget(card)
        self.boss_row.changed.connect(lambda key: self._picked(key, self.customer_row.current(), True))
        self.customer_row.changed.connect(lambda key: self._picked(self.boss_row.current(), key, False))
        self.size_row.changed.connect(self._size_picked)
        self.words_row.changed.connect(self._words_picked)

    def _size_picked(self, choice: str) -> None:
        """The app starts again at the new size, once nothing is open (11 Dec 2026): the main window
        asks first. Until then, and if not, the choice in use stays chosen."""
        main = self.window()
        if choice != self.store.repo.app_size() and hasattr(main, "change_size"):
            main.change_size(choice)
        self._show_size()

    def _words_picked(self, choice: str) -> None:
        self.store.set_words(choice)
        self._show_words()

    def _show_words(self) -> None:
        saved = self.store.repo.words()
        self.words_row.set_current(saved)
        set_message(self.words_now, s.words_now(s.words_shown, saved), "info")

    def _show_size(self) -> None:
        saved, now = self.store.repo.app_size(), app_size.in_use
        self.size_row.set_current(saved)
        set_message(self.size_now, s.app_size_now(now.percent, now.room, saved, now.choice), "info")
        looks = now.own is not None and now.room is not None
        self.size_looks.setText(s.app_size_looks(now.own, app_size.fit_percent(*now.room)) if looks else "")
        self.size_looks.setVisible(looks)

    def refresh(self) -> None:
        self._show_size()
        self._show_words()
        others = screens.other_screens()
        self.note.setText(s.SCREENS_ONE if not others else s.SCREENS_TWO if len(others) == 1 else "")
        self.note.setVisible(len(others) < 2)
        options = [(screens.NORMAL, s.SCREEN_NORMAL_WINDOW)] + [
            (
                screens.screen_key(screen, others),
                s.screen_label(number, screen.name(), screen.size().width(), screen.size().height()),
            )
            for number, screen in enumerate(others, 2)  # the main screen is Screen 1
        ]
        now = screens.targets(self.store.repo)
        self.boss_row.set_options(options, screens.key_or_normal(now.boss, others))
        self.customer_row.set_options(options, screens.key_or_normal(now.customer, others))

    def _picked(self, boss_key: str, customer_key: str, boss_moved: bool) -> None:
        """Two windows can't share a screen: the other one takes the place this one left."""
        now = screens.targets(self.store.repo)
        others = screens.other_screens()
        if boss_key == customer_key != screens.NORMAL:
            if boss_moved:
                customer_key = screens.key_or_normal(now.boss, others)
            else:
                boss_key = screens.key_or_normal(now.customer, others)
        self.store.set_screens(boss_key, customer_key)
        self.refresh()
        row, key = (self.boss_row, boss_key) if boss_moved else (self.customer_row, customer_key)
        row.buttons[key].setFocus()  # the buttons were made again: the keyboard stays on the choice


class LogSection(QWidget):
    """The change log, newest first, read-only. "Boss's OKs only": how each of the boss's
    requests ended (spec 6.12)."""

    def __init__(self, store: Store):
        super().__init__()
        self.store = store
        self.shown = LOG_PAGE
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        card = Card(s.LOG_TITLE, s.LOG_HINT)
        card.body.setSpacing(16)
        filters = QHBoxLayout()
        filters.setSpacing(12)
        self.oks_switch = Switch(s.LOG_BOSS_OKS)
        filters.addWidget(self.oks_switch)
        self.oks_hint = label(s.LOG_BOSS_OKS_HINT, "secondary")
        filters.addWidget(self.oks_hint, 1)
        card.body.addLayout(filters)
        self.oks_switch.clicked.connect(self._toggle_oks)
        columns = [(heading, width, stretch) for heading, (width, stretch) in zip(s.LOG_COLUMNS, LOG_COLUMNS)]
        self.table = FastTable(columns)
        card.body.addWidget(self.table)
        self.empty = label(s.LOG_EMPTY, "listEmpty")
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        card.body.addWidget(self.empty)
        more = QHBoxLayout()
        self.count_text = label("", "secondary")
        more.addWidget(self.count_text, 1)
        self.more_button = button(s.SHOW_MORE)
        more.addWidget(self.more_button)
        card.body.addLayout(more)
        layout.addWidget(card)
        self.more_button.clicked.connect(self.show_more)

    def _toggle_oks(self) -> None:
        self.oks_switch.set_on(not self.oks_switch.on)
        self.shown = LOG_PAGE
        self.refresh()

    def refresh(self) -> None:
        oks = self.oks_switch.on
        entries = self.store.repo.audit_entries(boss_oks_only=oks)
        self.table.set_rows([Row(log_cells(entry), data=entry) for entry in entries[: self.shown]])
        self.table.setVisible(bool(entries))
        self.empty.setText(s.LOG_NO_BOSS_OKS if oks else s.LOG_EMPTY)
        self.empty.setVisible(not entries)
        more = len(entries) > self.shown
        self.count_text.setText(s.LOG_SHOWING.format(shown=self.shown, total=f"{len(entries):,}"))
        self.count_text.setVisible(more)
        self.more_button.setVisible(more)

    def show_more(self) -> None:
        self.shown += LOG_PAGE
        self.refresh()


# ------------------------------------------------------------ the screen


class AdminScreen(QWidget):
    def __init__(self, store: Store):
        super().__init__()
        self.store = store
        content = QWidget()
        page = QVBoxLayout(content)
        page.setContentsMargins(32, 24, 32, 48)
        page.setSpacing(20)
        heading = QVBoxLayout()
        heading.setSpacing(4)
        heading.addWidget(label(s.ADMIN_TITLE, "pageTitle"))
        heading.addWidget(label(s.ADMIN_HINT, "pageHint", wrap=True))
        page.addLayout(heading)

        body = QHBoxLayout()
        body.setSpacing(24)
        menu = QFrame()
        menu.setObjectName("card")
        menu.setFixedWidth(240)
        menu_layout = QVBoxLayout(menu)
        menu_layout.setContentsMargins(8, 8, 8, 8)
        menu_layout.setSpacing(4)
        self.menu: dict[str, MenuButton] = {}
        # One choice at a time: Tab stops on the chosen item, the arrow keys move up and down.
        self.menu_group = QButtonGroup(self)
        self.menu_group.setExclusive(True)
        for key, (title, detail) in s.ADMIN_SECTIONS.items():
            if key == "phones" and store.phones is None:
                continue  # no phone sign-in here (some tests): the password on the PC only
            item = MenuButton(title, detail)
            item.clicked.connect(lambda _=False, key=key: self.show_section(key))
            self.menu_group.addButton(item)
            menu_layout.addWidget(item)
            self.menu[key] = item
        body.addWidget(menu, 0, Qt.AlignmentFlag.AlignTop)

        self.edit = EditSection(store)
        self.forfeit = ForfeitSection(store)
        self.rates = RatesSection(store)
        self.go_live = GoLiveSection(store)
        self.numbers = NumbersSection(store)
        self.password = PasswordSection(store)
        self.backup = BackupSection(store)
        self.large = LargeSection(store)
        self.shop = ShopSection(store)
        self.screens = ScreensSection(store)
        self.change_log = LogSection(store)
        self.phones = PhonesSection(store) if store.phones is not None else None
        sections = {
            "edit": self.edit, "forfeit": self.forfeit, "rates": self.rates, "golive": self.go_live,
            "numbers": self.numbers, "password": self.password, "phones": self.phones, "backup": self.backup,
            "large": self.large, "shop": self.shop, "screens": self.screens, "log": self.change_log,
        }
        self.sections: dict[str, QWidget] = {key: section for key, section in sections.items() if section is not None}
        # Only the chosen section is shown; hidden ones take no room, so the page
        # is only as tall as the section on screen.
        sections = QVBoxLayout()
        sections.setSpacing(0)
        for section in self.sections.values():
            section.hide()
            sections.addWidget(section)
        sections.addStretch()
        body.addLayout(sections, 1)
        page.addLayout(body)
        page.addStretch()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.scroll = page_scroll(content)
        outer.addWidget(self.scroll)
        self.forfeit.use_scroll(self.scroll)

        self.forfeit.tab_anchor = list(self.menu.values())[-1]
        self.forfeit.count_changed.connect(self.menu["forfeit"].set_badge)
        store.loans_changed.connect(self._data_changed)
        store.day_changed.connect(self._data_changed)
        store.item_numbers_changed.connect(self._data_changed)
        self.current = ""
        self.show_section("edit")

    def what_is_open(self) -> list[str]:
        """What starting the app again would lose (Screens → App size, 11 Dec 2026)."""
        found = []
        if self.edit.loan is not None and self.edit.changes():
            found.append(s.OPEN_ADMIN_EDIT)
        if self.phones is not None and not self.phones.add_box.isHidden():
            found.append(s.OPEN_ADMIN_PHONE)
        return found

    def show_section(self, key: str) -> None:
        self.current = key
        for name, section in self.sections.items():
            section.setVisible(name == key)
            self.menu[name].setChecked(name == key)
            self.menu[name].setFocusPolicy(Qt.FocusPolicy.StrongFocus if name == key else Qt.FocusPolicy.ClickFocus)
        self.refresh()
        self.scroll.verticalScrollBar().setValue(0)

    def refresh(self) -> None:
        """The section on screen, and the count of items to forfeit."""
        self.forfeit.refresh()
        if self.current != "forfeit":
            self.sections[self.current].refresh()

    def _data_changed(self) -> None:
        if self.isVisible():
            self.refresh()
        else:  # the menu's count, without making the rows until Admin is opened
            self.forfeit.count_changed.emit(len(self.store.repo.loans_past_forfeit(self.store.today())))

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        if not event.spontaneous():
            self.refresh()
