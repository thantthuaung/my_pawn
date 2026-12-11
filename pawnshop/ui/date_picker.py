# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""The date box: type a date the way it is written (10 Sep 2026, 10/9/2026,
10-9-26, 10 Sep), or pick it from the calendar that opens from the button on
its right (or with Alt+Down)."""
from __future__ import annotations

import re
from collections.abc import Callable
from datetime import date, timedelta

from PySide6.QtCore import QEvent, QObject, QPoint, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QKeyEvent, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from pawnshop import calc
from pawnshop.ui import drawing, icons
from pawnshop.ui import strings as s
from pawnshop.ui.widgets import TEXT, TEXT_2, SuffixField, label, set_prop, tabular

# English month names, for reading typed dates (10 Sep, 10 Sept, 10 September).
MONTH_NAMES = (
    "january", "february", "march", "april", "may", "june",
    "july", "august", "september", "october", "november", "december",
)


def parse_date(text: str, today: date) -> date | None:
    """Read a typed date, day first: 10 Sep 2026, 10 September 2026, 10/9/2026,
    10-09-26, 10.9.2026, 10 9 2026, or year first 2026-09-10.

    Without a year (10 Sep), it is the latest such day that is not after today,
    because a pawn date is never in the future. None if it is not a real date.
    """
    parts = re.findall(r"\d+|[^\W\d_]+", text.lower())
    if len(parts) == 3 and len(parts[0]) == 4 and parts[1].isdigit():
        parts = [parts[2], parts[1], parts[0]]  # 2026-09-10
    if len(parts) not in (2, 3) or not parts[0].isdigit():
        return None
    day = int(parts[0])
    if parts[1].isdigit():
        month = int(parts[1])
    else:
        found = [n for n, name in enumerate(MONTH_NAMES, 1) if len(parts[1]) >= 3 and name.startswith(parts[1])]
        if len(found) != 1:
            return None
        month = found[0]
    if len(parts) == 3:
        if not parts[2].isdigit() or len(parts[2]) not in (2, 4):
            return None
        year = int(parts[2]) + (2000 if len(parts[2]) == 2 else 0)
        if not 1900 <= year <= 2100:
            return None
    else:
        year = today.year
    try:
        result = date(year, month, day)
        if len(parts) == 2 and result > today:
            result = date(year - 1, month, day)
    except ValueError:
        return None
    return result


def _mark(button: QPushButton, name: str, value: bool) -> None:
    """Set a style property, redrawing only when it changes (42 day buttons)."""
    if button.property(name) != value:
        set_prop(button, name, value)


class CalendarPopup(QFrame):
    """The calendar under the date box, in three views:

    - days: one month; ‹ › for the month before and after. Click the month name
      for the months view, or the year for the years view.
    - months: the 12 months of a year; ‹ › for the year. Click the year for the years view.
    - years: 12 years, ending at this year; ‹ › for 12 more. Future years are
      greyed out (a pawn date is never in the future). Picking a year goes back
      to the view it was opened from.

    Keys in the days view: arrows move the day, Page Up / Page Down the month,
    Enter picks. Esc goes back a view, or closes."""

    chosen = Signal(object)  # the date picked

    BACKGROUND, BORDER, RADIUS = "#FFFFFF", "#C9D0DA", 14
    DAYS, MONTHS, YEARS = "days", "months", "years"

    def __init__(self, parent: QWidget):
        super().__init__(parent, Qt.WindowType.Popup)
        self.setObjectName("calendar")
        # A see-through window with the white card painted on it (paintEvent), for
        # the rounded corners. Qt does not draw stylesheet backgrounds on windows.
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.today = date.today()
        self.selected = self.today
        self.month = self.today.replace(day=1)  # the month on screen
        self.view = self.DAYS
        self.years_from = self.DAYS  # the view the years view goes back to
        self.last_year = self.today.year  # the last of the 12 years on screen
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(10)

        header = QHBoxLayout()
        header.setSpacing(4)
        self.back_button = self._nav_button("chevron_left", s.CALENDAR_BACK)
        self.month_title = self._title_button()  # October ▾
        self.year_title = self._title_button()  # 2026 ▾
        self.range_title = label("", "calRange")  # 2015 – 2026
        self.forward_button = self._nav_button("chevron_right", s.CALENDAR_FORWARD)
        header.addWidget(self.back_button)
        header.addStretch()
        for widget in (self.month_title, self.year_title, self.range_title):
            header.addWidget(widget)
        header.addStretch()
        header.addWidget(self.forward_button)
        layout.addLayout(header)

        self.pages = QStackedWidget()
        self.days_page = QWidget()
        days = QGridLayout(self.days_page)
        days.setContentsMargins(0, 0, 0, 0)
        days.setHorizontalSpacing(4)
        days.setVerticalSpacing(2)
        for column, name in enumerate(s.WEEKDAYS_SHORT):  # the week starts on Sunday
            weekday = label(name, "calWeekday")
            weekday.setAlignment(Qt.AlignmentFlag.AlignCenter)
            days.addWidget(weekday, 0, column)
        self.day_buttons: list[QPushButton] = []
        self.day_dates: list[date] = []
        for cell in range(42):  # always 6 weeks, so the size never jumps
            button = self._cell_button("calDay")
            button.clicked.connect(lambda _=False, cell=cell: self.choose(self.day_dates[cell]))
            days.addWidget(button, 1 + cell // 7, cell % 7)
            self.day_buttons.append(button)
        self.pages.addWidget(self.days_page)

        self.months_page, self.month_buttons = self._grid_page(s.MONTHS_SHORT, self._pick_month)
        self.years_page, self.year_buttons = self._grid_page([""] * 12, self._pick_year)
        layout.addWidget(self.pages)

        footer = QHBoxLayout()
        self.today_button = QPushButton(s.CALENDAR_TODAY)
        self.today_button.setProperty("kind", "calToday")
        self.today_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.today_button.setCursor(Qt.CursorShape.PointingHandCursor)
        footer.addWidget(self.today_button)
        footer.addStretch()
        layout.addLayout(footer)

        self.back_button.clicked.connect(lambda: self._step(-1))
        self.forward_button.clicked.connect(lambda: self._step(1))
        self.month_title.clicked.connect(lambda: self._show(self.MONTHS))
        self.year_title.clicked.connect(self._open_years)
        self.today_button.clicked.connect(lambda: self.choose(self.today))

    def _nav_button(self, icon_name: str, tip: str) -> QPushButton:
        button = QPushButton()
        button.setProperty("kind", "calNav")
        icon = icons.icon(icon_name, TEXT, 20)
        icon.addPixmap(icons.pixmap(icon_name, "#C9D0DA", 20), QIcon.Mode.Disabled)  # › with no future years
        button.setIcon(icon)
        button.setIconSize(QSize(20, 20))
        button.setToolTip(tip)
        button.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # the keys work on the calendar itself
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        return button

    @staticmethod
    def _title_button() -> QPushButton:
        button = QPushButton()
        button.setProperty("kind", "calTitle")
        button.setIcon(icons.icon("chevron_down", TEXT_2, 16))
        button.setIconSize(QSize(16, 16))
        button.setLayoutDirection(Qt.LayoutDirection.RightToLeft)  # the arrow after the text
        button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        tabular(button)
        return button

    @staticmethod
    def _cell_button(kind: str) -> QPushButton:
        button = QPushButton()
        button.setProperty("kind", kind)
        button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        tabular(button)
        return button

    def _grid_page(self, texts: list[str], pick: Callable[[int], None]) -> tuple[QWidget, list[QPushButton]]:
        """A page of 12 buttons, 3 across (months or years). `pick` gets the button's place, 0–11."""
        page = QWidget()
        grid = QGridLayout(page)
        grid.setContentsMargins(0, 8, 0, 8)
        grid.setSpacing(8)
        buttons = []
        for index, text in enumerate(texts):
            button = self._cell_button("calCell")
            button.setText(text)
            button.clicked.connect(lambda _=False, index=index: pick(index))
            grid.addWidget(button, index // 3, index % 3)
            buttons.append(button)
        self.pages.addWidget(page)
        return page, buttons

    @drawing.safely()
    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(QColor(self.BORDER), 1))
        painter.setBrush(QColor(self.BACKGROUND))
        painter.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), self.RADIUS, self.RADIUS)
        painter.end()

    # -------------------------------------------------------------- showing

    def open_at(self, selected: date, today: date) -> None:
        """Get ready to show `selected` (the box's date) in the days view."""
        self.today, self.selected = today, selected
        self.month = selected.replace(day=1)
        self._show(self.DAYS)

    def show_under(self, widget: QWidget) -> None:
        """Show the calendar under `widget`, or above it if there is no room on the screen."""
        self.adjustSize()
        place = widget.mapToGlobal(QPoint(0, widget.height() + 6))
        screen = widget.screen().availableGeometry()
        if place.y() + self.height() > screen.bottom():
            place = widget.mapToGlobal(QPoint(0, -self.height() - 6))
        place.setX(max(screen.left(), min(place.x(), screen.right() - self.width())))
        self.move(place)
        self.show()
        self.setFocus()

    def _show(self, view: str) -> None:
        self.view = view
        pages = {self.DAYS: self.days_page, self.MONTHS: self.months_page, self.YEARS: self.years_page}
        self.pages.setCurrentWidget(pages[view])
        self.refresh()

    def _open_years(self) -> None:
        self.years_from = self.view
        if self.month.year > self.today.year - 12:
            self.last_year = self.today.year  # 12 years ending at this year
        else:
            self.last_year = self.month.year + 6  # an older year: show it in the middle
        self._show(self.YEARS)

    def refresh(self) -> None:
        self.month_title.setVisible(self.view == self.DAYS)
        self.year_title.setVisible(self.view != self.YEARS)
        self.range_title.setVisible(self.view == self.YEARS)
        self.forward_button.setEnabled(self.view != self.YEARS or self.last_year < self.today.year)
        self.month_title.setText(s.MONTHS_LONG[self.month.month - 1])
        self.year_title.setText(str(self.month.year))
        if self.view == self.YEARS:
            first = self.last_year - 11
            self.range_title.setText(s.CALENDAR_YEARS.format(first=first, last=self.last_year))
            for year, button in zip(range(first, self.last_year + 1), self.year_buttons):
                button.setText(str(year))
                button.setEnabled(year <= self.today.year)
                _mark(button, "selected", year == self.month.year)
                _mark(button, "today", year == self.today.year)
        elif self.view == self.MONTHS:
            for number, button in enumerate(self.month_buttons, 1):
                _mark(button, "selected", number == self.month.month)
                _mark(button, "today", (self.month.year, number) == (self.today.year, self.today.month))
        else:
            first = self.month - timedelta(days=(self.month.weekday() + 1) % 7)  # the Sunday before
            self.day_dates = [first + timedelta(days=n) for n in range(42)]
            for button, day in zip(self.day_buttons, self.day_dates):
                button.setText(str(day.day))
                _mark(button, "other", day.month != self.month.month)
                _mark(button, "today", day == self.today)
                _mark(button, "selected", day == self.selected)

    def _step(self, direction: int) -> None:
        """‹ or ›: a month (days view), a year (months view) or 12 years (years view)."""
        if self.view == self.YEARS:
            self.last_year += 12 * direction
        else:
            self.month = calc.add_months(self.month, direction * (12 if self.view == self.MONTHS else 1))
        self.refresh()

    def _pick_month(self, index: int) -> None:
        self.month = self.month.replace(month=index + 1)
        self._show(self.DAYS)

    def _pick_year(self, index: int) -> None:
        self.month = self.month.replace(year=self.last_year - 11 + index)
        self._show(self.years_from)

    def choose(self, day: date) -> None:
        self.close()
        self.chosen.emit(day)

    # ---------------------------------------------------------------- keys

    def keyPressEvent(self, event: QKeyEvent) -> None:
        key = event.key()
        if key == Qt.Key.Key_Escape:
            if self.view == self.YEARS:
                self._show(self.years_from)
            elif self.view == self.MONTHS:
                self._show(self.DAYS)
            else:
                self.close()
            return
        if self.view != self.DAYS:
            return
        moves = {Qt.Key.Key_Left: -1, Qt.Key.Key_Right: 1, Qt.Key.Key_Up: -7, Qt.Key.Key_Down: 7}
        if key in moves:
            self.selected += timedelta(days=moves[key])
        elif key in (Qt.Key.Key_PageUp, Qt.Key.Key_PageDown):
            self.selected = calc.add_months(self.selected, -1 if key == Qt.Key.Key_PageUp else 1)
        elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.choose(self.selected)
            return
        else:
            super().keyPressEvent(event)
            return
        self.month = self.selected.replace(day=1)
        self.refresh()


class DateInput(SuffixField):
    """The date box. Enter sends `submitted`; picking a day in the calendar sends `picked`."""

    submitted = Signal()
    picked = Signal()

    def __init__(self, value: date | None, today: Callable[[], date] = date.today):
        """`value`: the date to start with, or None for an empty box showing the "10 Sep 2026" hint."""
        self.edit = QLineEdit()
        self.edit.setPlaceholderText(s.DATE_PLACEHOLDER)
        tabular(self.edit)
        self.calendar_button = QToolButton()
        self.calendar_button.setIcon(icons.icon("calendar", TEXT_2, 20))
        self.calendar_button.setIconSize(QSize(20, 20))
        self.calendar_button.setToolTip(s.CALENDAR_OPEN)
        self.calendar_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.calendar_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # Alt+Down opens it from the box
        self.calendar_button.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)
        super().__init__(self.edit, self.calendar_button)
        self.setFocusProxy(self.edit)
        self.setMinimumWidth(196)  # "30 May 2026" in full, next to the calendar button
        self._today = today
        self._popup: CalendarPopup | None = None
        self.calendar_button.clicked.connect(self.open_calendar)
        self.edit.editingFinished.connect(self._tidy)
        self.edit.returnPressed.connect(self.submitted.emit)
        if value is not None:
            self.set_value(value)

    @property
    def popup(self) -> CalendarPopup:
        """The calendar, made the first time it is needed (a screen has many date boxes)."""
        if self._popup is None:
            self._popup = CalendarPopup(self)
            self._popup.chosen.connect(self._chosen)
        return self._popup

    def start_typing(self) -> None:
        """Put the cursor in the box; anything already in it is selected, so typing replaces it."""
        self.edit.setFocus()
        self.edit.selectAll()

    def clear(self) -> None:
        """An empty box, showing the "10 Sep 2026" hint."""
        self.edit.clear()
        set_prop(self, "invalid", False)

    def value(self) -> date | None:
        """The date in the box, or None if what is typed is not a date."""
        return parse_date(self.edit.text(), self._today())

    def set_value(self, value: date) -> None:
        self.edit.setText(calc.format_date(value))
        set_prop(self, "invalid", False)

    def _tidy(self) -> None:
        """After typing: show the date as 10 Sep 2026, or mark the box if it is not a date."""
        day = self.value()
        if day is not None:
            if self.edit.text() != calc.format_date(day):  # setText would also clear a selection
                self.set_value(day)
            set_prop(self, "invalid", False)
        else:
            set_prop(self, "invalid", bool(self.edit.text().strip()))

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is self.edit and event.type() == QEvent.Type.KeyPress:
            key, mods = event.key(), event.modifiers()
            if key == Qt.Key.Key_F4 or (key == Qt.Key.Key_Down and mods & Qt.KeyboardModifier.AltModifier):
                self.open_calendar()
                return True
            if key in (Qt.Key.Key_Up, Qt.Key.Key_Down) and self.value() is not None:
                self.set_value(self.value() + timedelta(days=1 if key == Qt.Key.Key_Up else -1))
                return True
        return super().eventFilter(watched, event)

    def open_calendar(self) -> None:
        today = self._today()
        self.popup.open_at(self.value() or today, today)
        self.popup.show_under(self)

    def _chosen(self, day: date) -> None:
        self.set_value(day)
        self.edit.setFocus()
        self.picked.emit()
