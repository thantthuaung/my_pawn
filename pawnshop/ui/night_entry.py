# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""Night entry (spec 6.4): type in the day's receipts, then save them all together.

Tab moves through the boxes and Enter adds the loan to tonight's list; the
cursor then goes back to the item code (the date usually stays the same).
Save writes the whole list in one database transaction, each loan with a pawn
transaction (Repo.add_loans). Until then the list is kept in a file next to the
database (night_draft), so a crash or a power cut loses nothing: the next start
brings it back. Unlocked for now: the password comes in phase 6.
The look follows design/mockup/night_entry.html.
"""
from __future__ import annotations

import logging
import sqlite3
from datetime import date, time, timedelta
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QShowEvent
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QLineEdit, QVBoxLayout, QWidget

from pawnshop import calc, night_draft
from pawnshop.calc import RateBand
from pawnshop.repo import BeforeGoLive, ItemCodeInUse, NewLoan, RepoError
from pawnshop.ui import icons
from pawnshop.ui import strings as s
from pawnshop.ui.date_picker import DateInput
from pawnshop.ui.store import Store
from pawnshop.ui.widgets import (
    TEXT_2,
    Card,
    Chip,
    MoneyInput,
    Notice,
    SuffixField,
    Table,
    button,
    field,
    label,
    message,
    page_scroll,
    set_message,
)

# Tonight's entries table: (width without the cell padding, stretch) per column, like
# the mockup's grid. Stretching columns share the spare room; every row uses the same.
COLUMNS = [(16, 0), (92, 0), (68, 0), (112, 11), (172, 16), (92, 0), (36, 0), (152, 14)]
AMOUNT_COLUMN = 5  # right-aligned
REMOVE_WIDTH = 40
EVENING_ENDS = time(6)  # opened before 6:00 AM, the receipts are from the evening before

log = logging.getLogger("pawnshop")


class NightEntryScreen(QWidget):
    def __init__(self, store: Store, draft_path: Path):
        """`draft_path`: the file that keeps tonight's list until it is saved."""
        super().__init__()
        self.store = store
        self.draft_path = draft_path
        self.entries: list[NewLoan] = []
        self.restored = False  # the list was brought back from last time

        content = QWidget()
        page = QVBoxLayout(content)
        page.setContentsMargins(32, 24, 32, 24)
        page.setSpacing(20)
        heading = QVBoxLayout()
        heading.setSpacing(4)
        heading.addWidget(label(s.NIGHT_TITLE, "pageTitle"))
        heading.addWidget(label(s.NIGHT_HINT, "pageHint", wrap=True))
        page.addLayout(heading)
        self.notice = Notice("success")  # saved, or brought back from last time
        page.addWidget(self.notice)
        page.addWidget(self._build_form())
        page.addWidget(self._build_list())
        page.addStretch()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(page_scroll(content))  # the page scrolls on a short window
        self._restore()
        self._refresh_list()

    # ----------------------------------------------------------------- form

    def _build_form(self) -> QWidget:
        card = Card(s.ADD_LOAN_TITLE)
        card.body.setSpacing(16)
        # Made in Tab order: date, item code, name, address, amount, description.
        self.date_input = DateInput(self._usual_day(), today=self.store.today)
        self.code_input = self._line(s.PLACEHOLDER_CODE)
        self.name_input = self._line(s.PLACEHOLDER_NAME)
        self.address_input = self._line(s.PLACEHOLDER_ADDRESS)
        self.amount_input = MoneyInput()
        self.amount_input.setPlaceholderText(s.PLACEHOLDER_AMOUNT)
        self.description_input = self._line(s.PLACEHOLDER_DESCRIPTION)

        grid = QGridLayout()
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(14)
        date_box = field(s.FIELD_DATE, self.date_input)
        self.date_warning = label(s.DATE_NOT_TODAY, "fieldWarning", wrap=True)
        self.date_warning.hide()
        date_box.addWidget(self.date_warning)
        code_box = field(s.FIELD_CODE, self.code_input)
        self.code_warning = label("", "fieldWarning", wrap=True)
        self.code_warning.hide()
        code_box.addWidget(self.code_warning)
        amount_box = field(s.FIELD_AMOUNT, SuffixField(self.amount_input, s.KS))
        self.rate_chip = Chip()
        amount_box.addWidget(self.rate_chip, 0, Qt.AlignmentFlag.AlignLeft)
        top = Qt.AlignmentFlag.AlignTop
        grid.addLayout(date_box, 0, 0, top)
        grid.addLayout(code_box, 0, 1, top)
        grid.addLayout(field(s.FIELD_NAME, self.name_input), 0, 2, top)
        grid.addLayout(field(s.FIELD_ADDRESS, self.address_input), 0, 3, top)
        grid.addLayout(amount_box, 1, 0, top)
        grid.addLayout(field(s.FIELD_DESCRIPTION, self.description_input), 1, 1, top)
        for column in range(4):
            grid.setColumnStretch(column, 1)
        card.body.addLayout(grid)

        self.form_error = message("", "danger")
        self.form_error.hide()
        card.body.addWidget(self.form_error)
        buttons = QHBoxLayout()
        buttons.setSpacing(12)
        self.add_button = button(s.ADD_LOAN, "primary", icon="plus", icon_size=20)
        self.clear_button = button(s.CLEAR_BOXES)
        for widget in (self.add_button, self.clear_button):
            widget.setProperty("variant", "tall")
            buttons.addWidget(widget)
        buttons.addStretch()
        card.body.addLayout(buttons)

        for box in (self.code_input, self.name_input, self.address_input, self.amount_input, self.description_input):
            box.returnPressed.connect(self.add)
            box.textEdited.connect(self.form_error.hide)
        self.date_input.submitted.connect(self.add)
        self.date_input.edit.textEdited.connect(self.form_error.hide)
        self.date_input.edit.textChanged.connect(self._check_date)
        self.store.day_changed.connect(self._check_date)
        self.code_input.textEdited.connect(self._code_edited)
        self.amount_input.value_changed.connect(self._show_rate)
        self.add_button.clicked.connect(self.add)
        self.clear_button.clicked.connect(self.clear_boxes)
        self._show_rate()
        return card

    @staticmethod
    def _line(placeholder: str) -> QLineEdit:
        box = QLineEdit()
        box.setPlaceholderText(placeholder)
        return box

    def _check_date(self) -> None:
        """Not today or yesterday: a warning, not a block (receipts are usually from today,
        or from last night when typed in after midnight). Before the go-live date: Add
        refuses it, and it says so here at once."""
        day, today = self.date_input.value(), self.store.today()
        before = self._before_go_live(day)
        self.date_warning.setText(s.BEFORE_GO_LIVE_ENTRY if before else s.DATE_NOT_TODAY)
        self.date_warning.setVisible(before or (day is not None and day not in (today, today - timedelta(days=1))))

    def _before_go_live(self, day: date | None) -> bool:
        """A receipt from before the app started stays in the paper book (spec 10.6)."""
        go_live = self.store.repo.go_live_date()
        return day is not None and go_live is not None and day < go_live

    def _code_edited(self, text: str) -> None:
        """Box codes in capitals as they are typed, and a warning at once if one is taken."""
        if text != text.upper():
            position = self.code_input.cursorPosition()
            self.code_input.setText(text.upper())
            self.code_input.setCursorPosition(position)
        problem = self._code_problem(self.code_input.text().strip())
        self.code_warning.setText(problem[0] if problem else "")
        self.code_warning.setVisible(bool(problem))

    def _code_problem(self, code: str) -> tuple[str, str] | None:
        """(warning under the box, message when adding), or None if the code is free.

        Codes of done and forfeited loans may be used again: boxes get reused."""
        if not code:
            return None
        if any(entry.item_code == code for entry in self.entries):
            return s.CODE_IN_LIST.format(code=code), s.CODE_IN_LIST_ERROR.format(code=code)
        if self.store.repo.active_loan_with_item_code(code):
            return s.CODE_IN_USE.format(code=code), s.CODE_IN_USE_ERROR.format(code=code)
        return None

    def _rate_text(self, amount: int) -> str:
        """3% · 2,000,000 or less"""
        settings = self.store.repo.rate_settings()
        low = calc.rate_band(amount, settings) is RateBand.LOW
        band = (s.RATE_BAND_LOW_TEXT if low else s.RATE_BAND_HIGH_TEXT).format(threshold=calc.format_ks(settings.threshold))
        return s.RATE_CHIP.format(rate=calc.format_rate(calc.pick_rate(amount, settings)), band=band)

    def _show_rate(self) -> None:
        amount = self.amount_input.value()
        if amount:
            self.rate_chip.set(self._rate_text(amount), "info")
        else:
            self.rate_chip.set(s.RATE_FROM_AMOUNT, "neutral")
        self.form_error.hide()

    def add(self) -> None:
        """Check the boxes and add the loan to tonight's list (not in the database yet)."""
        self.notice.hide()
        texts = {
            "code": self.code_input.text().strip(),
            "name": self.name_input.text().strip(),
            "address": self.address_input.text().strip(),
            "description": self.description_input.text().strip(),
        }
        boxes = {
            "date": self.date_input, "code": self.code_input, "name": self.name_input,
            "address": self.address_input, "amount": self.amount_input,
            "description": self.description_input,
        }
        day, amount = self.date_input.value(), self.amount_input.value()
        missing = [
            key for key in boxes
            if (key == "date" and not self.date_input.edit.text().strip())
            or (key == "amount" and not amount)
            or (key in texts and not texts[key])
        ]
        if missing:
            needed = ", ".join(s.NEEDED[key] for key in missing)
            self._form_problem(s.STILL_NEEDED.format(fields=needed), boxes[missing[0]])
            return
        if day is None:
            self._form_problem(s.ENTER_DATE, self.date_input)
            return
        if day > self.store.today():
            self._form_problem(s.DATE_IN_FUTURE.format(today=calc.format_date(self.store.today())), self.date_input)
            return
        if self._before_go_live(day):
            self._form_problem(s.BEFORE_GO_LIVE_ENTRY, self.date_input)
            return
        problem = self._code_problem(texts["code"])
        if problem:
            self._form_problem(problem[1], self.code_input)
            return
        self.entries.append(
            NewLoan(day, texts["code"], texts["name"], texts["address"], amount, texts["description"])
        )
        self._list_changed()
        self.clear_boxes()

    def _form_problem(self, text: str, box: QWidget) -> None:
        set_message(self.form_error, text, "danger")
        box.setFocus()

    def clear_boxes(self) -> None:
        """Empty every box but the date, and go back to the item code."""
        for box in (self.code_input, self.name_input, self.address_input, self.description_input):
            box.clear()
        self.amount_input.set_value(None)
        self.code_warning.hide()
        self.form_error.hide()
        self.code_input.setFocus()

    # ----------------------------------------------------------------- list

    def _build_list(self) -> QWidget:
        card = Card()
        card.body.setSpacing(16)
        header = QHBoxLayout()
        header.setSpacing(12)
        heading = QVBoxLayout()
        heading.setSpacing(2)
        heading.addWidget(label(s.TONIGHT_TITLE, "h2"))
        self.count_text = label("", "secondary")
        heading.addWidget(self.count_text)
        header.addLayout(heading, 1)
        self.save_button = button("", "primary")
        self.save_button.setProperty("variant", "tall")
        header.addWidget(self.save_button, 0, Qt.AlignmentFlag.AlignVCenter)
        card.body.addLayout(header)
        self.list_error = message("", "danger")
        self.list_error.hide()
        card.body.addWidget(self.list_error)

        columns = [(heading, width, stretch) for heading, (width, stretch) in zip(s.COLUMNS, COLUMNS)]
        self.table = Table(columns, right=[AMOUNT_COLUMN], end_width=REMOVE_WIDTH)
        self.rows = self.table.rows
        card.body.addWidget(self.table)
        self.list_empty = label(s.TONIGHT_EMPTY, "listEmpty")
        self.list_empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        card.body.addWidget(self.list_empty)
        self.save_button.clicked.connect(self.save)
        return card

    def _refresh_list(self) -> None:
        self.table.clear()
        settings = self.store.repo.rate_settings()
        for number, entry in enumerate(self.entries, 1):
            remove = button("", "iconButton")
            remove.setIcon(icons.icon("x", TEXT_2, 18))
            name = s.REMOVE_ENTRY.format(code=entry.item_code, name=entry.customer_name)
            remove.setToolTip(name)
            remove.setAccessibleName(name)
            remove.clicked.connect(lambda _=False, index=number - 1: self.remove(index))
            cells = [
                (str(number), "cellMuted"),
                (calc.format_date(entry.pawn_date), "cell"),
                (entry.item_code, "cellCode"),
                (entry.customer_name, "cellName"),
                (entry.address, "cellSoft"),
                (calc.format_ks(entry.original_amount), "cellAmount"),
                (calc.format_rate(calc.pick_rate(entry.original_amount, settings)), "cell"),
                (entry.description, "cellSoft"),
            ]
            self.table.add_row(cells, end=remove)
        count, total = len(self.entries), sum(entry.original_amount for entry in self.entries)
        self.count_text.setText(s.tonight_count(count, total))
        self.save_button.setText(s.save_label(count))
        self.save_button.setEnabled(bool(count))
        self.table.setVisible(bool(count))
        self.list_empty.setVisible(not count)

    def remove(self, index: int) -> None:
        del self.entries[index]
        self.list_error.hide()
        self._list_changed()
        self.code_input.setFocus()

    def _list_changed(self) -> None:
        self._refresh_list()
        self._keep_draft()

    def _keep_draft(self) -> None:
        """Write the list to its file straight away (an empty list deletes the file)."""
        try:
            night_draft.save(self.draft_path, self.entries, self.store.today())
        except OSError as error:
            log.error("Could not keep the Night entry list in %s", self.draft_path, exc_info=True)
            set_message(self.list_error, s.DRAFT_NOT_KEPT.format(reason=error.strerror or error), "danger")

    def _restore(self) -> None:
        """Bring back a list left unsaved last time (the app closed, crashed or lost power)."""
        try:
            draft = night_draft.load(self.draft_path)
        except night_draft.DraftUnreadable as error:
            log.error("Could not read the Night entry list", exc_info=True)
            self.notice.set(s.DRAFT_UNREADABLE.format(path=error.kept_at), "danger")
            return
        if draft is None or not draft.entries:
            return
        self.entries = list(draft.entries)
        self.restored = True
        log.info("Restored %d unsaved Night entry loans from %s", len(self.entries), self.draft_path)
        self.notice.set(
            s.restored_text(len(self.entries), draft.day, self.store.today()), "info", s.RESTORED_BODY
        )

    def save(self) -> None:
        """Save tonight's list: all the loans or, if anything is wrong, none of them."""
        if not self.entries:
            return
        count, total = len(self.entries), sum(entry.original_amount for entry in self.entries)
        try:
            self.store.add_loans(self.entries)
        except ItemCodeInUse as error:
            set_message(self.list_error, s.SAVE_CODE_IN_USE.format(code=error.item_code), "danger")
            return
        except BeforeGoLive as error:  # e.g. a list restored from before the go-live date was set
            text = s.SAVE_BEFORE_GO_LIVE.format(code=error.item_code, date=calc.format_date(error.go_live))
            set_message(self.list_error, text, "danger")
            return
        except RepoError as error:
            set_message(self.list_error, s.SAVE_FAILED.format(reason=error), "danger")
            return
        self.entries = []
        self.list_error.hide()
        self._list_changed()  # deletes the file
        body = ""
        try:
            log.info("Automatic backup after Night entry: %s", self.store.auto_backup())
        except (OSError, sqlite3.Error):
            log.error("The automatic backup after Night entry failed", exc_info=True)
            body = s.AUTO_BACKUP_FAILED
        self.notice.set(s.saved_text(count, total), "success", body)
        self.code_input.setFocus()

    def unsaved_count(self) -> int:
        return len(self.entries)

    def showEvent(self, event: QShowEvent) -> None:
        """Opening Night entry: the cursor waits in the item code. With nothing in the list,
        the date starts at the usual day again (the app may have been open since an earlier day)."""
        super().showEvent(event)
        if not event.spontaneous():
            if not self.entries:
                self.date_input.set_value(self._usual_day())
            self.code_input.setFocus()

    def _usual_day(self) -> date:
        """Today, or yesterday between midnight and 6:00 AM."""
        today = self.store.today()
        return today - timedelta(days=1) if self.store.repo.now().time() < EVENING_ENDS else today
