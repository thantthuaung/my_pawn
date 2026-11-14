# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""Night entry (spec 6.4): type in the day's receipts, then save them all together.

The app gives each item its number (spec 3.11): the letter of the pawn date's year
and the next number in that year's series. A number is fixed once its line is in
tonight's list, because it may already be written on the item: only the last line
can be removed, and an earlier one is edited instead, keeping its number.

Tab moves through the boxes and Enter adds the loan to tonight's list; the
cursor then goes back to the name (the date usually stays the same).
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
from pawnshop.ui.date_picker import DateInput
from pawnshop.ui.fast_table import FastTable, Row, Text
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
        self.day_before_edit: date | None = None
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
        self.added_details = label("", "addedDetails", wrap=True)
        row.addWidget(self.added_details, 1, Qt.AlignmentFlag.AlignVCenter)
        self.added.hide()
        return self.added

    def _show_added(self, line: NewLoan) -> None:
        self.added_line = line
        self.added_code.setText(s.item_label(line))
        self.added_details.setText(s.ADDED_DETAILS.format(name=line.customer_name, description=line.description))
        self.added.show()

    # ----------------------------------------------------------------- form

    def _build_form(self) -> QWidget:
        card = self.form_card = Card(s.ADD_LOAN_TITLE)
        card.body.setSpacing(16)
        # Made in Tab order: date, item type, special rate, name, address, amount, description.
        self.date_input = DateInput(self._usual_day(), today=self.store.today)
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
        date_box = field(s.FIELD_DATE, self.date_input)
        self.date_warning = label(s.DATE_NOT_TODAY, "fieldWarning", wrap=True)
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
        self.date_input.submitted.connect(self.add)
        self.date_input.edit.textEdited.connect(self.form_error.hide)
        self.date_input.edit.textChanged.connect(self._check_date)
        self.store.day_changed.connect(self._check_date)
        self.store.item_numbers_changed.connect(self._show_number)
        self.store.restored.connect(self._show_number)
        self.amount_input.value_changed.connect(self._show_rate)
        self.amount_input.textEdited.connect(lambda _: self.large_check.hide())
        self.special_switch.clicked.connect(self._toggle_special)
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
        day = self.date_input.value()
        code = self._next_code(day.year) if day else None
        self.code_input.setText(code or "")
        self.code_warning.setVisible(day is not None and code is None)
        if day is not None and code is None:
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
            "date": self.date_input, "name": self.name_input, "address": self.address_input,
            "amount": self.amount_input, "description": self.description_input,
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
            return None
        if day is None:
            self._form_problem(s.ENTER_DATE, self.date_input)
            return None
        if day > self.store.today():
            self._form_problem(s.DATE_IN_FUTURE.format(today=calc.format_date(self.store.today())), self.date_input)
            return None
        if self._before_go_live(day):
            self._form_problem(s.BEFORE_GO_LIVE_ENTRY, self.date_input)
            return None
        return NewLoan(
            day, "", texts["name"], texts["address"], amount, texts["description"], self.type_row.current(),
            self.special_switch.on,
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
            old = self.entries[self.editing]
            if line.pawn_date.year != old.pawn_date.year:
                text = s.SAME_YEAR_ONLY.format(code=old.item_code, year=old.pawn_date.year)
                self._form_problem(text, self.date_input)
                return
            line = replace(line, item_code=old.item_code)
            self.entries[self.editing] = line
            if self.added_line is not None and self.added_line.item_code == line.item_code:
                self._show_added(line)  # the line it shows was changed
        else:
            code = self._next_code(line.pawn_date.year)
            if code is None:
                self._form_problem(s.SET_YEAR_LETTER.format(year=line.pawn_date.year), self.date_input)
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
        """Empty every box but the date and go back to the name. While a line is being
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
        """Put a line in the form to fix it. It keeps its number."""
        line = self.entries[index]
        if self.editing is None:
            self.day_before_edit = self.date_input.value()
        self.editing = index
        self.form_card.title.setText(s.EDIT_LINE_TITLE.format(code=line.item_code))
        self.add_button.setText(s.SAVE_LINE)
        self.add_button.setIcon(QIcon())
        self.clear_button.setText(s.CANCEL_EDIT)
        self.date_input.set_value(line.pawn_date)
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
        self._show_number()
        self.name_input.setFocus()

    def _stop_editing(self) -> None:
        """The form goes back to adding, with the date it had before."""
        self.editing = None
        self.form_card.title.setText(s.ADD_LOAN_TITLE)
        self.add_button.setText(s.ADD_LOAN)
        self.add_button.setIcon(self.add_icon)
        self.clear_button.setText(s.CLEAR_BOXES)
        if self.day_before_edit is not None:
            self.date_input.set_value(self.day_before_edit)
        self._show_number()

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
                    Text(calc.format_date(entry.pawn_date)),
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
            self.store.add_loans(self.entries, s.SPECIAL_REASON_NIGHT)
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
        body = ""
        try:
            log.info("Automatic backup after Night entry: %s", self.store.auto_backup())
        except (OSError, sqlite3.Error):
            log.error("The automatic backup after Night entry failed", exc_info=True)
            body = s.AUTO_BACKUP_FAILED
        self.notice.set(s.saved_text(count, total), "success", body)
        self.name_input.setFocus()

    def unsaved_count(self) -> int:
        return len(self.entries)

    def showEvent(self, event: QShowEvent) -> None:
        """Opening Night entry: the cursor waits in the name. With nothing in the list, the
        date starts at the usual day again (the app may have been open since an earlier day).
        From 1 January, if the new year has no letter yet, it says so."""
        super().showEvent(event)
        if not event.spontaneous():
            if not self.entries:
                self.date_input.set_value(self._usual_day())
            self._show_number()
            self.name_input.setFocus()
            QTimer.singleShot(0, lambda: remind_year_letter(self, self.store))

    def _usual_day(self) -> date:
        """Today, or yesterday between midnight and 6:00 AM."""
        today = self.store.today()
        return today - timedelta(days=1) if self.store.repo.now().time() < EVENING_ENDS else today
