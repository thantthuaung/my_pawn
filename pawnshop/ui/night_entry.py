# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""Night entry (spec 6.4): type in the day's receipts, then save them all together.

The app gives each item its number (spec 3.11): the letter of the pawn date's year
and the next number in that year's series. A number is fixed once its line is in
tonight's list, because it may already be written on the item: only the last line
can be removed, and an earlier one is edited instead, keeping its number.

The date is the app's: today, or yesterday before 6:00 AM, shown greyed and locked
like the next number. For late receipts (from an earlier day, typed in late) the boss
changes it with the password, every time; the lines then added are marked Late, and
the date goes back to today when the list is saved or Night entry locks.

Tab moves through the boxes and Enter adds the loan to tonight's list; the
cursor then goes back to the name.
Save writes the whole list in one database transaction, each loan with a pawn
transaction (Repo.add_loans). Until then the list is kept in a file next to the
database (night_draft), so a crash or a power cut loses nothing: the next start
brings it back. The look follows design/mockup/night_entry.html.
"""
from __future__ import annotations

import logging
import sqlite3
from dataclasses import replace
from datetime import date, time, timedelta
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QIcon, QShowEvent
from PySide6.QtWidgets import QFrame, QGridLayout, QHBoxLayout, QLineEdit, QMessageBox, QVBoxLayout, QWidget

from pawnshop import calc, night_draft
from pawnshop.calc import RateBand
from pawnshop.repo import (
    BeforeGoLive,
    ItemCodeInUse,
    ItemNumberOutOfOrder,
    ItemType,
    NewLoan,
    RepoError,
    item_code,
    series_number,
)
from pawnshop.ui import icons
from pawnshop.ui import strings as s
from pawnshop.ui.boss_check import ASK, OK, PASSWORD, BossOk
from pawnshop.ui.date_picker import DateInput
from pawnshop.ui.fast_table import ChipCell, FastTable, Lines, Row, Text
from pawnshop.ui.lock import password_box, password_problem
from pawnshop.ui.store import Store
from pawnshop.ui.widgets import (
    TONES,
    ButtonRow,
    Card,
    Chip,
    ConfirmPanel,
    MoneyInput,
    Notice,
    SuffixField,
    Switch,
    button,
    field,
    label,
    message,
    page_scroll,
    set_message,
    set_prop,
)

# Tonight's entries table: (width without the cell padding, stretch) per column, like
# the mockup's grid. Stretching columns share the spare room; every row uses the same.
COLUMNS = [(16, 0), (92, 0), (152, 0), (112, 11), (172, 16), (92, 0), (92, 0), (152, 14)]
AMOUNT_COLUMN = 5  # right-aligned
REMOVE_WIDTH = 40
EVENING_ENDS = time(6)  # opened before 6:00 AM, the receipts are from the evening before

log = logging.getLogger("pawnshop")


def remind_year_letter(parent: QWidget, store: Store) -> bool:
    """From 1 January, if the new year has no letter yet, a message box says so (spec 3.11).
    It doesn't wait: the app carries on behind it. True if it showed."""
    year = store.today().year
    if store.repo.year_letter(year) is not None:
        return False
    box = QMessageBox(
        QMessageBox.Icon.Information, s.APP_TITLE, s.SET_YEAR_LETTER.format(year=year),
        QMessageBox.StandardButton.Ok, parent,
    )
    box.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
    box.open()
    return True


class NightEntryScreen(QWidget):
    def __init__(self, store: Store, draft_path: Path):
        """`draft_path`: the file that keeps tonight's list until it is saved."""
        super().__init__()
        self.store = store
        self.draft_path = draft_path
        self.entries: list[NewLoan] = []
        self.restored = False  # the list was brought back from last time
        self.editing: int | None = None  # the line in the form, if one is being edited
        self.day = self._usual_day()  # the date of the next line
        self.late = False  # the boss changed it, for late receipts
        self.added_line: NewLoan | None = None  # the line the "Write on the item" box shows
        store.night_lines = lambda: self.entries  # Admin won't change numbers while these wait

        content = QWidget()
        page = QVBoxLayout(content)
        # A little closer than other pages, so the box of what to write, the form and Save fit at 1366 × 768.
        page.setContentsMargins(32, 16, 32, 16)
        page.setSpacing(14)
        heading = QVBoxLayout()
        heading.setSpacing(4)
        heading.addWidget(label(s.NIGHT_TITLE, "pageTitle"))
        heading.addWidget(label(s.NIGHT_HINT, "pageHint", wrap=True))
        page.addLayout(heading)
        self.notice = Notice("success")  # saved, or brought back from last time
        page.addWidget(self.notice)
        page.addWidget(self._build_added())
        page.addWidget(self._build_form())
        page.addWidget(self._build_list())
        page.addStretch()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(page_scroll(content))  # the page scrolls on a short window
        self._restore()
        self._refresh_list()
        self._show_number()

    # --------------------------------------------------- "Write on the item"

    def _build_added(self) -> QWidget:
        """The line just added: its number to write on the item, in its own box above
        the form, so it isn't mixed up with the next number inside the form."""
        self.added = QFrame()
        self.added.setObjectName("addedBox")
        row = QHBoxLayout(self.added)
        row.setContentsMargins(16, 6, 16, 6)
        row.setSpacing(12)
        row.addWidget(icons.icon_label("check", TONES["success"], 26), 0, Qt.AlignmentFlag.AlignVCenter)
        row.addWidget(label(s.WRITE_ON_ITEM, "addedCaption"), 0, Qt.AlignmentFlag.AlignVCenter)
        self.added_code = label("", "writeCode")
        row.addWidget(self.added_code, 0, Qt.AlignmentFlag.AlignVCenter)
        # The item's type beside its number, smaller: the number is what is written (11 Dec 2026:
        # in Burmese, at the number's size, it made the box too tall for 1366 × 690).
        self.added_type = label("", "writeType")
        row.addWidget(self.added_type, 0, Qt.AlignmentFlag.AlignVCenter)
        self.added_details = label("", "addedDetails", wrap=True)
        row.addWidget(self.added_details, 1, Qt.AlignmentFlag.AlignVCenter)
        self.added.hide()
        return self.added

    def _show_added(self, line: NewLoan) -> None:
        self.added_line = line
        self.added_code.setText(line.item_code)
        self.added_type.setText(s.ITEM_TYPE_NAMES[line.item_type])
        self.added_details.setText(s.ADDED_DETAILS.format(name=line.customer_name, description=line.description))
        self.added.show()

    # ----------------------------------------------------------------- form

    def _build_form(self) -> QWidget:
        card = self.form_card = Card()
        card.body.setSpacing(16)
        # The title, with the orange note beside it while the boss's date is in use: in the
        # same row, so the form, the list and Save still fit at 1366 × 768.
        header = QHBoxLayout()
        header.setSpacing(16)
        card.title = label(s.ADD_LOAN_TITLE, "h2")
        header.addWidget(card.title, 0, Qt.AlignmentFlag.AlignVCenter)
        header.addStretch()
        header.addWidget(self._build_late_note(), 0, Qt.AlignmentFlag.AlignVCenter)
        card.body.addLayout(header)
        card.body.addWidget(self._build_date_ask())
        card.body.addWidget(self.date_ok.panel)  # once the boss has a phone: asked on it first
        # Made in Tab order: Change date, item type, special rate, name, address, amount, description.
        self.date_box = QLineEdit()  # the date, filled in by the app: nothing can be typed in it
        self.date_box.setObjectName("lockedDate")
        self.date_box.setReadOnly(True)
        self.date_box.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.change_date_button = button(s.CHANGE_DATE, icon="calendar")
        self.change_date_button.setProperty("variant", "compact")
        self.code_input = self._line("")  # shows the number; nothing can be typed in it
        self.code_input.setObjectName("itemNumber")
        self.code_input.setReadOnly(True)
        self.code_input.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.type_row = ButtonRow("segment")
        self.type_row.set_options([(kind, s.ITEM_TYPE_NAMES[kind]) for kind in ItemType], ItemType.NORMAL)
        self.special_switch = Switch(s.SPECIAL_RATE)
        self.name_input = self._line(s.PLACEHOLDER_NAME)
        self.address_input = self._line(s.PLACEHOLDER_ADDRESS)
        self.amount_input = MoneyInput()
        self.amount_input.setPlaceholderText(s.PLACEHOLDER_AMOUNT)
        self.description_input = self._line(s.PLACEHOLDER_DESCRIPTION)

        grid = QGridLayout()
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(14)
        date_row = QWidget()
        row = QHBoxLayout(date_row)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        row.addWidget(self.date_box, 1)
        row.addWidget(self.change_date_button)
        date_box = field(s.FIELD_DATE, date_row)
        self.date_warning = label(s.BEFORE_GO_LIVE_ENTRY, "fieldWarning", wrap=True)
        self.date_warning.hide()
        date_box.addWidget(self.date_warning)
        code_box = field(s.FIELD_CODE, self.code_input)
        self.code_caption = code_box.itemAt(0).widget()
        self.code_warning = label("", "fieldWarning", wrap=True)
        self.code_warning.hide()
        code_box.addWidget(self.code_warning)
        amount_box = field(s.FIELD_AMOUNT, SuffixField(self.amount_input, s.KS))
        self.rate_chip = Chip()
        amount_box.addWidget(self.rate_chip, 0, Qt.AlignmentFlag.AlignLeft)
        top = Qt.AlignmentFlag.AlignTop
        grid.addLayout(date_box, 0, 0, top)
        grid.addLayout(code_box, 0, 1, top)
        grid.addLayout(field(s.ITEM_TYPE, self.type_row), 0, 2, top)
        special = QWidget()  # as tall as the buttons beside it, with the switch in the middle
        special.setFixedHeight(self.type_row.sizeHint().height())
        special_row = QHBoxLayout(special)
        special_row.setContentsMargins(0, 0, 0, 0)
        special_row.addWidget(self.special_switch)
        special_row.addStretch()
        grid.addWidget(special, 0, 3, Qt.AlignmentFlag.AlignBottom)
        grid.addLayout(field(s.FIELD_NAME, self.name_input), 1, 0, top)
        grid.addLayout(field(s.FIELD_ADDRESS, self.address_input), 1, 1, top)
        grid.addLayout(amount_box, 1, 2, top)
        grid.addLayout(field(s.FIELD_DESCRIPTION, self.description_input), 1, 3, top)
        for column in range(4):
            grid.setColumnStretch(column, 1)
        card.body.addLayout(grid)

        self.form_error = message("", "danger")
        self.form_error.hide()
        card.body.addWidget(self.form_error)
        # A very large amount: "Is it right?" before the line is added (spec 6.4).
        self.large_check = ConfirmPanel(s.LARGE_YES, s.LARGE_NO)
        card.body.addWidget(self.large_check)
        self.large_check.confirmed.connect(self._add_anyway)
        self.large_check.cancelled.connect(self._back_to_amount)
        buttons = QHBoxLayout()
        buttons.setSpacing(12)
        self.add_button = button(s.ADD_LOAN, "primary", icon="plus", icon_size=20)
        self.clear_button = button(s.CLEAR_BOXES)
        for widget in (self.add_button, self.clear_button):
            widget.setProperty("variant", "tall")
            buttons.addWidget(widget)
        self.add_icon = self.add_button.icon()
        buttons.addStretch()
        card.body.addLayout(buttons)

        for box in (self.name_input, self.address_input, self.amount_input, self.description_input):
            box.returnPressed.connect(self.add)
            box.textEdited.connect(self.form_error.hide)
        self.change_date_button.clicked.connect(self.ask_late_date)
        self.store.day_changed.connect(self._check_date)
        self.store.item_numbers_changed.connect(self._show_number)
        self.store.restored.connect(self._show_number)
        self.amount_input.value_changed.connect(self._show_rate)
        self.amount_input.textEdited.connect(lambda _: self.large_check.hide())
        self.special_switch.clicked.connect(self._toggle_special)
        self.add_button.clicked.connect(self.add)
        self.clear_button.clicked.connect(self.clear_boxes)
        self._show_rate()
        self._show_date()
        return card

    # -------------------------------------------------------- the date (spec 6.4)

    def _build_late_note(self) -> QWidget:
        """While the boss's date is in use: in orange, with Back to today."""
        self.late_note = Notice("warning", icon="calendar", size="small")
        self.late_note.layout().setContentsMargins(12, 0, 0, 0)  # as tall as its button: no taller than the title row
        self.late_note.layout().setSpacing(10)
        self.late_note.title.setWordWrap(False)  # one line: there is room beside the title, and it stays slim
        self.back_to_today_button = button(s.BACK_TO_TODAY)
        self.back_to_today_button.setProperty("variant", "slim")
        self.late_note.layout().addWidget(self.back_to_today_button, 0, Qt.AlignmentFlag.AlignVCenter)
        self.back_to_today_button.clicked.connect(self._back_to_today_pressed)
        return self.late_note

    def _build_date_ask(self) -> QWidget:
        """Change date: the boss's password, in place, every time, and the late receipts' date."""
        self.date_ask = QWidget()
        ask = QVBoxLayout(self.date_ask)
        ask.setContentsMargins(0, 0, 0, 0)
        ask.setSpacing(8)
        self.late_title = label(s.LATE_ASK_TITLE, "fieldLabel", wrap=True)
        ask.addWidget(self.late_title)
        row = QHBoxLayout()
        row.setSpacing(12)
        self.late_password = password_box()
        self.late_date_input = DateInput(None, today=self.store.today)
        self.late_password_field = QWidget()
        password_layout = field(s.PASSWORD, self.late_password)
        password_layout.setContentsMargins(0, 0, 0, 0)
        self.late_password_field.setLayout(password_layout)
        row.addWidget(self.late_password_field, 1)
        row.addLayout(field(s.LATE_DATE_FIELD, self.late_date_input), 1)
        self.late_cancel_button = button(s.CANCEL)
        self.late_use_button = button(s.USE_DATE, "primary")
        row.addWidget(self.late_cancel_button, 0, Qt.AlignmentFlag.AlignBottom)
        row.addWidget(self.late_use_button, 0, Qt.AlignmentFlag.AlignBottom)
        ask.addLayout(row)
        self.late_error = message("", "danger")
        self.late_error.hide()
        ask.addWidget(self.late_error)
        self.date_ask.hide()
        # Once a phone is added (spec 6.12): the boss approves on it first, then the date.
        self.date_ok = BossOk(self.store, self.ask_late_date, self._late_date_cancelled,
                              password_widgets=[self.late_password_field])
        self.date_approved = False
        self.late_password.returnPressed.connect(self._password_entered)
        self.late_date_input.submitted.connect(self.use_late_date)
        self.late_date_input.picked.connect(self.late_use_button.setFocus)
        self.late_cancel_button.clicked.connect(self._late_date_cancelled)
        self.late_use_button.clicked.connect(self.use_late_date)
        for box in (self.late_password, self.late_date_input.edit):
            box.textEdited.connect(self.late_error.hide)
        return self.date_ask

    def shown_day(self) -> date:
        """The date in the box: the line being edited keeps its own."""
        return self.entries[self.editing].pawn_date if self.editing is not None else self.day

    def _show_date(self) -> None:
        late = self.late if self.editing is None else self.entries[self.editing].late_entry_day is not None
        self.date_box.setText(calc.format_date(self.shown_day()))
        set_prop(self.date_box, "late", late)
        self.late_note.set(s.LATE_NOTE.format(date=calc.format_date(self.day)) if self.late else "", "warning")
        self.change_date_button.setEnabled(self.editing is None)  # an edited line keeps its date
        self._check_date()

    def ask_late_date(self) -> None:
        """Change date: the password (every time) and the date of the late receipts. Once
        the boss has a phone: his OK on it first, then the date."""
        self.late_password.clear()
        self.late_date_input.clear()
        self.late_error.hide()
        how = self.date_ok.check(s.ACTION_NIGHT_DATE)
        if how == ASK:
            self.date_ask.hide()
            return
        self.date_approved = how == OK
        self.late_password_field.setVisible(how == PASSWORD)
        self.late_title.setText(s.LATE_ASK_APPROVED if self.date_approved else s.LATE_ASK_TITLE)
        self.date_ask.show()
        (self.late_password if how == PASSWORD else self.late_date_input.edit).setFocus()

    def _close_date_ask(self) -> None:
        self.late_password.clear()
        self.late_date_input.clear()
        self.late_error.hide()
        self.date_ask.hide()
        self.date_approved = False
        self.date_ok.close()

    def _late_date_cancelled(self) -> None:
        self.change_date_button.setFocus()  # first: hiding what has the focus scrolls the page to the next box
        self._close_date_ask()

    def _password_entered(self) -> None:
        """Enter in the password box: on to the date, or use it if it is typed already."""
        if self.late_date_input.edit.text().strip():
            self.use_late_date()
        else:
            self.late_date_input.start_typing()

    def _late_problem(self, text: str, box: QWidget) -> None:
        set_message(self.late_error, text, "danger")
        box.setFocus()

    def use_late_date(self) -> None:
        """The right password and a date the rules allow (not after today or tonight's date,
        not before the go-live date): the next lines get it, marked Late. Tonight's own date
        is just Back to today."""
        problem = None if self.date_approved else password_problem(
            self.store, self.late_password.text(), s.LATE_NEEDS_PASSWORD)
        if problem:
            self.late_password.clear()
            self._late_problem(problem, self.late_password)
            return
        day, today = self.late_date_input.value(), self.store.today()
        if day is None:
            self._late_problem(s.ENTER_DATE, self.late_date_input.edit)
            return
        usual = self._usual_day()
        if day > today:
            self._late_problem(s.DATE_IN_FUTURE.format(today=calc.format_date(today)), self.late_date_input.edit)
            return
        if day > usual:  # only before 6:00 AM, when tonight's date is yesterday's
            self._late_problem(s.LATE_AFTER_TONIGHT.format(date=calc.format_date(usual)), self.late_date_input.edit)
            return
        if self._before_go_live(day):
            self._late_problem(s.BEFORE_GO_LIVE_ENTRY, self.late_date_input.edit)
            return
        self.name_input.setFocus()  # first: hiding what has the focus scrolls the page to the next box
        self._close_date_ask()
        self.late, self.day = day != usual, day
        log.info("Night entry date changed by the boss to %s", day)
        self._show_date()

    def back_to_today(self) -> None:
        """The app's date again: Back to today, after Save, and whenever Night entry locks."""
        self.late = False
        self.day = self._usual_day()
        self._close_date_ask()
        self._show_date()

    def _back_to_today_pressed(self) -> None:
        self.back_to_today()
        self.name_input.setFocus()

    @staticmethod
    def _line(placeholder: str) -> QLineEdit:
        box = QLineEdit()
        box.setPlaceholderText(placeholder)
        return box

    def _check_date(self) -> None:
        """Before the go-live date: Add refuses it, and it says so here at once."""
        self.date_warning.setVisible(self._before_go_live(self.shown_day()))
        self._show_number()

    def _before_go_live(self, day: date | None) -> bool:
        """A receipt from before the app started stays in the paper book (spec 10.6)."""
        go_live = self.store.repo.go_live_date()
        return day is not None and go_live is not None and day < go_live

    def _next_code(self, year: int) -> str | None:
        """The next number for `year`, after the ones in tonight's list (they count as
        given, though the database only moves on when the list is saved). None: the
        year has no letter yet."""
        repo = self.store.repo
        letter = repo.year_letter(year)
        if letter is None:
            return None
        numbers = (series_number(entry.item_code, letter) for entry in self.entries)
        last = max((number for number in numbers if number is not None), default=0)
        return item_code(letter, repo.next_item_number(year, after=last))

    def _show_number(self) -> None:
        """The number box: the line being edited, or the next number for the date's year."""
        editing = self.editing is not None
        self.code_caption.setText(s.FIELD_CODE_EDITING if editing else s.FIELD_CODE)
        set_prop(self.code_input, "editing", editing)
        if editing:
            self.code_input.setText(self.entries[self.editing].item_code)
            self.code_warning.hide()
            return
        day = self.shown_day()
        code = self._next_code(day.year)
        self.code_input.setText(code or "")
        self.code_warning.setVisible(code is None)
        if code is None:
            self.code_warning.setText(s.SET_YEAR_LETTER.format(year=day.year))

    def _toggle_special(self) -> None:
        self.special_switch.set_on(not self.special_switch.on)
        self._show_rate()

    def _rate_text(self, amount: int) -> str:
        """3% · 2,000,000 or less"""
        settings = self.store.repo.rate_settings()
        low = calc.rate_band(amount, settings) is RateBand.LOW
        band = (s.RATE_BAND_LOW_TEXT if low else s.RATE_BAND_HIGH_TEXT).format(threshold=calc.format_ks(settings.threshold))
        return s.RATE_CHIP.format(rate=calc.format_rate(calc.pick_rate(amount, settings)), band=band)

    def _show_rate(self) -> None:
        amount = self.amount_input.value()
        if self.special_switch.on:
            rate = calc.format_rate(calc.special_rate(self.store.repo.rate_settings()))
            self.rate_chip.set(s.RATE_CHIP.format(rate=rate, band=s.RATE_BAND_SPECIAL), "renew")
        elif amount:
            self.rate_chip.set(self._rate_text(amount), "info")
        else:
            self.rate_chip.set(s.RATE_FROM_AMOUNT, "neutral")
        self.form_error.hide()

    def _read_form(self) -> NewLoan | None:
        """The boxes as a line, with the number still to be given; or None after showing what's wrong."""
        texts = {
            "name": self.name_input.text().strip(),
            "address": self.address_input.text().strip(),
            "description": self.description_input.text().strip(),
        }
        boxes = {
            "name": self.name_input, "address": self.address_input, "amount": self.amount_input,
            "description": self.description_input,
        }
        day, amount = self.shown_day(), self.amount_input.value()
        missing = [key for key in boxes if (key == "amount" and not amount) or (key in texts and not texts[key])]
        if missing:
            needed = ", ".join(s.NEEDED[key] for key in missing)
            self._form_problem(s.STILL_NEEDED.format(fields=needed), boxes[missing[0]])
            return None
        if day > self.store.today():  # e.g. the clock was put back
            self._form_problem(s.DATE_IN_FUTURE.format(today=calc.format_date(self.store.today())), self.change_date_button)
            return None
        if self._before_go_live(day):
            self._form_problem(s.BEFORE_GO_LIVE_ENTRY, self.change_date_button)
            return None
        return NewLoan(
            day, "", texts["name"], texts["address"], amount, texts["description"], self.type_row.current(),
            self.special_switch.on, self._usual_day() if self.late else None,
        )

    def add(self) -> None:
        """Add the line to tonight's list with the next number (not in the database yet),
        or, when a line is being edited, put it back with its number. A very large amount
        is checked first."""
        self.notice.hide()
        line = self._read_form()
        if line is None:
            return
        if self._too_large(line):
            self._ask_large(line.original_amount)
            return
        self._put(line)

    def _too_large(self, line: NewLoan) -> bool:
        """Above the limit, and new: an edited line whose amount didn't change was checked."""
        if line.original_amount <= self.store.repo.large_amount():
            return False
        return self.editing is None or self.entries[self.editing].original_amount != line.original_amount

    def _ask_large(self, amount: int) -> None:
        limit = calc.format_ks(self.store.repo.large_amount())
        self.large_check.ask(
            s.LARGE_QUESTION.format(amount=calc.format_ks(amount)), s.LARGE_DETAIL.format(limit=limit)
        )
        self.large_check.no_button.setFocus()  # Enter twice can't add it by mistake

    def _add_anyway(self) -> None:
        """Yes, it's right."""
        line = self._read_form()
        if line is not None:
            self._put(line)

    def _back_to_amount(self) -> None:
        """No: the amount box, with the amount selected to type over."""
        self.amount_input.setFocus()
        self.amount_input.selectAll()

    def _put(self, line: NewLoan) -> None:
        if self.editing is not None:
            old = self.entries[self.editing]  # its number and date stay, and whether it is late
            line = replace(line, item_code=old.item_code, late_entry_day=old.late_entry_day)
            self.entries[self.editing] = line
            if self.added_line is not None and self.added_line.item_code == line.item_code:
                self._show_added(line)  # the line it shows was changed
        else:
            code = self._next_code(line.pawn_date.year)
            if code is None:
                self._form_problem(s.SET_YEAR_LETTER.format(year=line.pawn_date.year), self.change_date_button)
                return
            line = replace(line, item_code=code)
            self.entries.append(line)
            self._show_added(line)
        self.list_error.hide()
        self._list_changed()
        self.clear_boxes()

    def _form_problem(self, text: str, box: QWidget) -> None:
        set_message(self.form_error, text, "danger")
        box.setFocus()

    def clear_boxes(self) -> None:
        """Empty every box and go back to the name (the date stays). While a line is being
        edited this is Cancel: the line stays as it was."""
        if self.editing is not None:
            self._stop_editing()
        for box in (self.name_input, self.address_input, self.description_input):
            box.clear()
        self.special_switch.set_on(False)
        self.amount_input.set_value(None)
        self.type_row.set_current(ItemType.NORMAL)
        self.form_error.hide()
        self.large_check.hide()
        self.name_input.setFocus()

    def edit(self, index: int) -> None:
        """Put a line in the form to fix it. It keeps its number and its date."""
        line = self.entries[index]
        self._close_date_ask()
        self.editing = index
        self.form_card.title.setText(s.EDIT_LINE_TITLE.format(code=line.item_code))
        self.add_button.setText(s.SAVE_LINE)
        self.add_button.setIcon(QIcon())
        self.clear_button.setText(s.CANCEL_EDIT)
        self.name_input.setText(line.customer_name)
        self.address_input.setText(line.address)
        self.amount_input.set_value(line.original_amount)
        self.description_input.setText(line.description)
        self.type_row.set_current(line.item_type)
        self.special_switch.set_on(line.special_rate)
        self._show_rate()
        self.form_error.hide()
        self.list_error.hide()
        self.large_check.hide()
        self._show_date()
        self.name_input.setFocus()

    def _stop_editing(self) -> None:
        """The form goes back to adding, with the date it had before."""
        self.editing = None
        self.form_card.title.setText(s.ADD_LOAN_TITLE)
        self.add_button.setText(s.ADD_LOAN)
        self.add_button.setIcon(self.add_icon)
        self.clear_button.setText(s.CLEAR_BOXES)
        self._show_date()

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
        self.list_hint = label(s.TONIGHT_HINT, "secondary", wrap=True)
        heading.addWidget(self.list_hint)
        header.addLayout(heading, 1)
        self.save_button = button("", "primary")
        self.save_button.setProperty("variant", "tall")
        header.addWidget(self.save_button, 0, Qt.AlignmentFlag.AlignVCenter)
        card.body.addLayout(header)
        self.list_error = message("", "danger")
        self.list_error.hide()
        card.body.addWidget(self.list_error)

        columns = [(heading, width, stretch) for heading, (width, stretch) in zip(s.COLUMNS, COLUMNS)]
        self.table = FastTable(columns, right=[AMOUNT_COLUMN], end_width=REMOVE_WIDTH)
        self.table.end_clicked.connect(self.remove)  # the last row's ×
        self.table.clicked.connect(self.edit)
        self.table.open_keys = (Qt.Key.Key_F2,)  # Enter does nothing on this list
        card.body.addWidget(self.table)
        self.list_empty = label(s.TONIGHT_EMPTY, "listEmpty")
        self.list_empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        card.body.addWidget(self.list_empty)
        self.save_button.clicked.connect(self.save)
        return card

    def _refresh_list(self) -> None:
        settings = self.store.repo.rate_settings()
        count = len(self.entries)
        self.table.set_rows([
            Row(
                [
                    Text(str(number), "cellMuted"),
                    self._date_cell(entry),
                    Text(s.item_label(entry), "cellCode"),
                    Text(entry.customer_name, "cellName"),
                    Text(entry.address, "cellSoft"),
                    Text(calc.format_ks(entry.original_amount), "cellAmount"),
                    Text(self._line_rate(entry, settings)),
                    Text(entry.description, "cellSoft"),
                ],
                data=entry,
                clickable=True,
                highlight=number == count,  # the newest line
                # Only the last line can go, so no number is ever left out (the × button's name).
                end_tip=s.REMOVE_ENTRY.format(code=entry.item_code, name=entry.customer_name) if number == count else "",
            )
            for number, entry in enumerate(self.entries, 1)
        ])
        total = sum(entry.original_amount for entry in self.entries)
        self.count_text.setText(s.tonight_count(count, total))
        self.save_button.setText(s.save_label(count))
        self.save_button.setEnabled(bool(count))
        self.table.setVisible(bool(count))
        self.list_hint.setVisible(bool(count))
        self.list_empty.setVisible(not count)

    @staticmethod
    def _date_cell(entry: NewLoan) -> Text | Lines:
        """The date; a late receipt's with "Late" under it."""
        day = Text(calc.format_date(entry.pawn_date))
        return Lines((day, ChipCell(s.LATE, "warning"))) if entry.late_entry_day else day

    @staticmethod
    def _line_rate(entry: NewLoan, settings: calc.RateSettings) -> str:
        """3% / Special 2.5%"""
        rate = calc.format_rate(calc.loan_rate(entry.original_amount, settings, entry.special_rate))
        return s.CHIP_SPECIAL.format(rate=rate) if entry.special_rate else rate

    def remove(self, index: int) -> None:
        """Only the last line can be removed: its number is given to the next line."""
        if index != len(self.entries) - 1:
            return
        if self.editing == index:
            self._stop_editing()
        removed = self.entries.pop(index)
        if self.added_line is not None and self.added_line.item_code == removed.item_code:
            self.added_line = None  # its number goes to the next loan: not one to write any more
            self.added.hide()
        self.list_error.hide()
        self._list_changed()
        self.name_input.setFocus()

    def _list_changed(self) -> None:
        self._refresh_list()
        self._keep_draft()
        self._show_number()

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
            s.restored_text(len(self.entries), draft.day, self.store.today()), "info", s.restored_body(len(self.entries))
        )

    def save(self) -> None:
        """Save tonight's list: all the loans or, if anything is wrong, none of them."""
        if not self.entries:
            return
        if self.editing is not None:
            code = self.entries[self.editing].item_code
            set_message(self.list_error, s.FINISH_EDITING.format(code=code), "danger")
            return
        count, total = len(self.entries), sum(entry.original_amount for entry in self.entries)
        try:
            self.store.add_loans(self.entries, s.SPECIAL_REASON_NIGHT, s.LATE_REASON)
        except ItemCodeInUse as error:
            set_message(self.list_error, s.SAVE_CODE_IN_USE.format(code=error.item_code), "danger")
            return
        except ItemNumberOutOfOrder as error:
            text = s.SAVE_NUMBER_ORDER.format(code=error.item_code, expected=error.expected)
            set_message(self.list_error, text, "danger")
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
        self.back_to_today()  # the late receipts are in
        body = ""
        try:
            log.info("Automatic backup after Night entry: %s", self.store.auto_backup())
        except (OSError, sqlite3.Error):
            log.error("The automatic backup after Night entry failed", exc_info=True)
            body = s.AUTO_BACKUP_FAILED
        self.notice.set(s.saved_text(count, total), "success", body)
        self.name_input.setFocus()

    def what_is_open(self) -> list[str]:
        """What starting the app again would lose (Admin → Screens → App size, 11 Dec 2026)."""
        found = [s.open_night_unsaved(self.unsaved_count())] if self.unsaved_count() else []
        boxes = (self.name_input, self.address_input, self.amount_input, self.description_input)
        if self.editing is not None or any(box.text().strip() for box in boxes):
            found.append(s.OPEN_NIGHT_TYPING)
        return found

    def unsaved_count(self) -> int:
        return len(self.entries)

    def showEvent(self, event: QShowEvent) -> None:
        """Opening Night entry: the cursor waits in the name. With nothing in the list, the
        date starts at the usual day again (the app may have been open since an earlier day;
        the boss's date never lasts that long: it goes when Night entry locks).
        From 1 January, if the new year has no letter yet, it says so."""
        super().showEvent(event)
        if not event.spontaneous():
            if not self.entries and not self.late:
                self.day = self._usual_day()
            self._show_date()
            self.name_input.setFocus()
            QTimer.singleShot(0, lambda: remind_year_letter(self, self.store))

    def _usual_day(self) -> date:
        """Today, or yesterday between midnight and 6:00 AM."""
        today = self.store.today()
        return today - timedelta(days=1) if self.store.repo.now().time() < EVENING_ENDS else today
