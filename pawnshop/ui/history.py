# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""History: a day-by-day diary of everything that happened, a search of every
day, and one loan's whole story; and the Table view of every loan and payment
(records.py). Behind the password, like Reports.

Read-only: nothing here can change or delete a record. The events come from
pawnshop.history and the Excel file from pawnshop.export.
"""
from __future__ import annotations

import logging
from datetime import date, datetime
from html import escape
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QShowEvent
from PySide6.QtWidgets import QFileDialog, QHBoxLayout, QLineEdit, QStackedWidget, QVBoxLayout, QWidget

from pawnshop import calc, export
from pawnshop.history import (
    DAY_KINDS,
    SEARCH_LIMIT,
    Event,
    EventKind,
    day_events,
    filter_events,
    loan_events,
    search_all_days,
)
from pawnshop.repo import NotFound, Status
from pawnshop.ui import strings as s
from pawnshop.ui.counter import loan_chips
from pawnshop.ui.date_picker import CalendarPopup
from pawnshop.ui.fast_table import ChipCell, FastTable, Lines, Rich, Row, Text
from pawnshop.ui.records import RecordsView
from pawnshop.ui.reports import LINK_STYLE, default_export_folder
from pawnshop.ui.store import Store
from pawnshop.ui.widgets import ButtonRow, Card, Chip, Notice, button, clear_layout, keyboard_links, label, page_scroll, set_prop

# (width without the cell padding, stretch), like Reports' table.
DAY_WIDTHS = [(76, 0), (140, 0), (250, 10), (320, 14), (100, 0)]  # the time: "12:00 AM" fits (71)
LOAN_WIDTHS = [(190, 0), (140, 0), (220, 8), (320, 14), (100, 0)]
COLLECTED_COLUMN = 4
DAY, LOAN, TABLE = 0, 1, 2  # the pages
KIND_CHIPS = {
    EventKind.PAWN: "info",
    EventKind.NIGHT_ENTRY: "info",
    EventKind.REDEEM: "active",
    EventKind.RENEW: "renew",
    EventKind.PARTIAL: "partial",
    EventKind.ADD_MONEY: "add",
    EventKind.GIVEN_BACK: "success",
    EventKind.FORFEIT: "danger",
    EventKind.ADMIN: "neutral",
    EventKind.LOST: "warning",
}
MONEY_KINDS = {EventKind.REDEEM, EventKind.RENEW, EventKind.PARTIAL, EventKind.ADD_MONEY}

log = logging.getLogger("pawnshop")


NOTED = (EventKind.REDEEM, EventKind.RENEW, EventKind.PARTIAL, EventKind.ADD_MONEY)  # payments: a note of staff's


def event_lines(event: Event, day: date | None) -> list[str]:
    """What happened, in a few short lines (plain text), with staff's note on a payment last
    (11 Dec 2026). `day`: the day shown, for "Receipt No. 2 from 20 Oct" (None: every day)."""
    lines = _what_happened(event, day)
    t = event.transaction
    if event.kind in NOTED and t is not None and t.note:
        lines = [*lines, s.NOTE_LINE.format(note=t.note)]
    return lines


def _what_happened(event: Event, day: date | None) -> list[str]:
    t = event.transaction
    kind = event.kind
    if kind is EventKind.REDEEM:
        lines = [s.interest_text(t), s.HISTORY_LOAN_DONE.format(amount=calc.format_ks(t.principal_paid or 0))]
        return lines + ([s.HISTORY_NO_RECEIPT.format(number=event.case.number)] if event.case else [])
    if kind is EventKind.RENEW and event.receipt is None:  # taken on paper: the boss wrote its line by hand
        return [s.interest_text(t), s.HISTORY_NEW_DATE_PAPER.format(date=calc.format_date(t.new_start_date))]
    if kind is EventKind.PARTIAL and event.receipt is None:
        return [
            s.interest_text(t),
            s.HISTORY_PARTIAL_PAPER.format(paid=calc.format_ks(t.principal_paid or 0), amount=calc.format_ks(t.new_amount),
                                           date=calc.format_date(t.new_start_date)),
        ]
    if kind is EventKind.RENEW:
        return [
            s.interest_text(t),
            s.HISTORY_NEW_DATE.format(date=calc.format_date(t.new_start_date), n=event.receipt.number),
        ]
    if kind is EventKind.PARTIAL:
        return [
            s.interest_text(t),
            s.HISTORY_PARTIAL.format(
                paid=calc.format_ks(t.principal_paid or 0), amount=calc.format_ks(t.new_amount),
                date=calc.format_date(t.new_start_date), n=event.receipt.number,
            ),
        ]
    if kind is EventKind.ADD_MONEY:
        return s.add_money_lines(t, event.receipt.number if event.receipt else None)
    if kind is EventKind.GIVEN_BACK:
        receipt_day = s.receipt_day(event.receipt.day, day or event.at.date())
        line = calc.paper_line(t.new_start_date, t.new_amount)
        return [s.HISTORY_GIVEN_BACK.format(n=event.receipt.number, day=receipt_day, line=line)]
    if kind is EventKind.PAWN:
        return [s.HISTORY_PAWNED.format(amount=calc.format_ks(event.lent), rate=calc.format_rate(t.rate_used))]
    if kind is EventKind.FORFEIT:
        return [event.reason or ""]
    if kind is EventKind.ADMIN:
        lines = [s.change_text(c.what, c.old_value, c.new_value) for c in event.changes]
        reason = s.history_reason(lines, event.reason)
        return lines + ([reason] if reason else [])
    if kind is EventKind.LOST:
        return [s.lost_event_text(event, s.IdNumber.FULL)]  # History is behind the password
    return [s.HISTORY_SAVED.format(loans=s.loans_count(len(event.loans)), amount=calc.format_ks(event.lent))]


class HistoryScreen(QWidget):
    def __init__(self, store: Store):
        super().__init__()
        self.store = store
        self.day = store.today()
        self.following_today = True  # moves to the new day at midnight, unless a day was picked
        self.kind: EventKind | None = None
        self.events: list[Event] = []
        self.shown: list[Event] = []  # after the filter and the search
        self.loan_id: int | None = None  # the loan whose history is open
        self.exported_path: Path | None = None
        self.all_days = False  # the search looks across every day
        self.more = False  # All days found more than SEARCH_LIMIT events
        self.search_timer = QTimer(self)  # All days searches once typing pauses
        self.search_timer.setSingleShot(True)
        self.search_timer.setInterval(250)

        self.back_page = DAY  # where the loan's Back button goes
        self.back_row: tuple[FastTable, int, Event, str | None] | None = None  # the diary row it came from
        self.pages = QStackedWidget()
        self.pages.addWidget(page_scroll(self._build_day_page()))
        self.pages.addWidget(page_scroll(self._build_loan_page()))
        self.records = RecordsView(store)  # scrolls inside its table, not as a page
        self.pages.addWidget(self.records)
        for switch in (self.view_switch, self.records.view_switch):
            switch.set_options([(False, s.DIARY), (True, s.TABLE)], False)
            switch.changed.connect(self.show_table)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(self.pages)

        self.calendar = CalendarPopup(self)
        self.calendar.chosen.connect(self.set_day)
        self.change_button.clicked.connect(self.change_date)
        self.export_button.clicked.connect(self.export)
        self.filters.changed.connect(self._filter_changed)
        self.scope.changed.connect(self._scope_changed)
        self.search_input.textChanged.connect(self._search_edited)
        self.search_timer.timeout.connect(self.refresh)
        self.back_button.clicked.connect(self.back_to_day)
        self.records.open_loan.connect(lambda loan_id: self.open_loan(loan_id, TABLE))
        store.loans_changed.connect(self._data_changed)
        store.jobs_changed.connect(self._data_changed)
        store.lost_changed.connect(self._data_changed)
        store.day_changed.connect(self._day_changed)
        self.refresh()

    # ----------------------------------------------------------------- layout

    def _build_day_page(self) -> QWidget:
        content = QWidget()
        page = QVBoxLayout(content)
        page.setContentsMargins(32, 24, 32, 48)
        page.setSpacing(20)
        header = QHBoxLayout()
        header.setSpacing(10)
        heading = QVBoxLayout()
        heading.setSpacing(4)
        title = QHBoxLayout()
        title.setSpacing(16)
        title.addWidget(label(s.HISTORY_TITLE, "pageTitle"))
        self.view_switch = ButtonRow("segment")  # Diary | Table
        title.addWidget(self.view_switch, 0, Qt.AlignmentFlag.AlignVCenter)
        title.addStretch()
        heading.addLayout(title)
        self.date_text = label("", "pageHint")
        heading.addWidget(self.date_text)
        header.addLayout(heading, 1)
        self.scope = ButtonRow("segment")  # One day | All days, next to the date
        self.scope.set_options([(False, s.ONE_DAY), (True, s.ALL_DAYS)], False)
        header.addWidget(self.scope, 0, Qt.AlignmentFlag.AlignBottom)
        self.change_button = button(s.CHANGE_DATE, icon="calendar")
        self.export_button = button(s.EXPORT_EXCEL, "primary", icon="download")
        for widget in (self.change_button, self.export_button):
            widget.setProperty("variant", "large")
            header.addWidget(widget, 0, Qt.AlignmentFlag.AlignBottom)
        page.addLayout(header)

        self.notice = Notice("success")  # after Export to Excel
        self.notice.body.setTextFormat(Qt.TextFormat.RichText)
        keyboard_links(self.notice.body)
        self.notice.body.linkActivated.connect(self._open_export)
        page.addWidget(self.notice)

        card = Card()
        card.body.setSpacing(16)
        top = QHBoxLayout()
        top.setSpacing(12)
        self.day_title = label("", "h2")
        top.addWidget(self.day_title)
        top.addStretch()
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText(s.HISTORY_SEARCH)
        self.search_input.setClearButtonEnabled(True)
        self.search_input.setFixedWidth(320)
        top.addWidget(self.search_input)
        card.body.addLayout(top)
        self.filters = ButtonRow("segment")
        filters = QHBoxLayout()
        filters.addWidget(self.filters)
        filters.addStretch()
        card.body.addLayout(filters)
        card.body.addWidget(label(s.HISTORY_AS_THEN, "secondary", wrap=True))
        self.table = FastTable(_columns(s.HISTORY_DAY_COLUMNS, DAY_WIDTHS), right=[COLLECTED_COLUMN])
        card.body.addWidget(self.table)
        # All days: the same rows, with the date as well as the time.
        self.search_table = FastTable(_columns(s.HISTORY_LOAN_COLUMNS, LOAN_WIDTHS), right=[COLLECTED_COLUMN])
        card.body.addWidget(self.search_table)
        for table in (self.table, self.search_table):
            table.clicked.connect(lambda index, table=table: self._row_clicked(table, index))
            table.link.connect(lambda href, table=table: self._link_clicked(table, href))
        self.more_note = label("", "secondary", wrap=True)
        card.body.addWidget(self.more_note)
        self.empty = label("", "listEmpty")
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        card.body.addWidget(self.empty)
        page.addWidget(card)
        page.addStretch()
        return content

    def _build_loan_page(self) -> QWidget:
        content = QWidget()
        page = QVBoxLayout(content)
        page.setContentsMargins(32, 24, 32, 48)
        page.setSpacing(20)
        self.back_button = button("", icon="chevron_left")
        back = QHBoxLayout()
        back.addWidget(self.back_button)
        back.addStretch()
        page.addLayout(back)
        header = QHBoxLayout()
        header.setSpacing(12)
        heading = QVBoxLayout()
        heading.setSpacing(4)
        self.loan_title = label("", "pageTitle", wrap=True)
        heading.addWidget(self.loan_title)
        self.loan_detail = label("", "pageHint", wrap=True)
        heading.addWidget(self.loan_detail)
        header.addLayout(heading, 1)
        self.loan_chips = QHBoxLayout()
        self.loan_chips.setSpacing(6)
        header.addLayout(self.loan_chips)
        page.addLayout(header)
        card = Card(s.HISTORY_TITLE, f"{s.LOAN_HISTORY_HINT} {s.HISTORY_NAMES_AS_THEN}")
        self.loan_table = FastTable(_columns(s.HISTORY_LOAN_COLUMNS, LOAN_WIDTHS), right=[COLLECTED_COLUMN])
        card.body.addWidget(self.loan_table)
        page.addWidget(card)
        page.addStretch()
        return content

    # ------------------------------------------------------------- the day

    def refresh(self) -> None:
        """Read everything again (the day or the search of every day, and the open loan's history)."""
        today, text = self.store.today(), self.search_input.text()
        self.search_timer.stop()
        if self.all_days:
            self.events, self.more = search_all_days(self.store.repo, text) if text.strip() else ([], False)
            self.date_text.setText(s.HISTORY_EVERY_DAY)
            self.day_title.setText(s.HISTORY_SEARCH_ALL)
        else:
            self.events, self.more = day_events(self.store.repo, self.day), False
            self.date_text.setText(s.long_date(self.day))
            self.day_title.setText(s.HISTORY_TODAY if self.day == today else s.HISTORY_ON.format(date=calc.format_date(self.day)))
        self.export_button.setEnabled(not self.all_days or bool(self.events))
        options = [(None, s.event_filter_label(None, len(self.events)))] + [
            (kind, s.event_filter_label(kind, sum(e.kind is kind for e in self.events))) for kind in DAY_KINDS
        ]
        self.filters.set_options(options, self.kind)
        for widget in self.filters.buttons.values():
            set_prop(widget, "variant", "small")
        self._show_events()
        if self.loan_id is not None:
            try:
                self._show_loan()
            except NotFound:  # not in the records restored from a backup
                self.loan_id = None
                self.pages.setCurrentIndex(self.back_page)

    def _show_events(self) -> None:
        """The events after the type buttons and the search: one day's, or every day's newest first."""
        text = self.search_input.text()
        table, other = (self.search_table, self.table) if self.all_days else (self.table, self.search_table)
        other.clear()
        other.hide()
        self.shown = filter_events(self.events, self.kind, text)
        if self.all_days:
            table.set_rows([self._row(event, s.moment_text(event.at), None) for event in self.shown])
        else:
            table.set_rows([self._row(event, s.clock_time(event.at), self.day) for event in self.shown])
        if self.all_days:
            self.empty.setText(s.NOTHING_FOUND if text.strip() else s.SEARCH_ALL_EMPTY)
        else:
            self.empty.setText(s.NO_EVENTS_MATCH if self.kind is not None or text.strip() else s.NO_EVENTS)
        table.setVisible(bool(self.shown))
        self.empty.setVisible(not self.shown)
        self.more_note.setText(s.SEARCH_MORE.format(n=SEARCH_LIMIT))
        self.more_note.setVisible(self.more)

    def _search_edited(self) -> None:
        if self.all_days:
            self.search_timer.start()  # reads every day: once typing pauses
        else:
            self._show_events()

    @classmethod
    def _row(cls, event: Event, when: str, day: date | None, opens_loan: bool = True) -> Row:
        """One event's row: when, the type, the customer, what happened, and the money."""
        collected = event.transaction.total_paid if event.kind in MONEY_KINDS else None
        collected = collected or None if event.kind is EventKind.ADD_MONEY else collected  # paid later: –
        cancelled = event.kind in MONEY_KINDS and event.transaction.cancelled  # spec 3.15: crossed out, never hidden
        money = Text(calc.format_ks(collected) if collected is not None else "–",
                     "cellStruck" if cancelled else "cellStrong" if collected else "cellNone")
        kind = ChipCell(s.EVENT_NAMES[event.kind], KIND_CHIPS[event.kind])
        paper = event.kind in MONEY_KINDS and event.transaction.on_paper  # stage 6: taken on paper, entered later
        if paper:
            when = s.paper_when(event.transaction, day is not None)
        chips = (kind,) + ((ChipCell(s.CANCELLED_CHIP, "danger"),) if cancelled else ()) + (
            (ChipCell(s.PAPER_CHIP, "warning"),) if paper else ())
        return Row(
            [
                Text(when, "cellSoft"),
                Lines(chips) if len(chips) > 1 else kind,
                cls._customer_cell(event),
                cls._what_cell(event, day),
                money,
            ],
            data=event,
            clickable=opens_loan and event.loan_id is not None,
        )

    @staticmethod
    def _customer_cell(event: Event) -> Lines:
        """The name, then the item code and first line, as they were then."""
        if event.kind is EventKind.NIGHT_ENTRY:
            return Lines((Text(s.loans_count(len(event.loans)), "cellName"),))
        if event.kind is EventKind.LOST and event.snapshot is None:  # no loan yet: who reported it
            return Lines((Text(event.case.customer_name, "cellName"),
                          Text(s.HISTORY_CASE_NO_LOAN.format(number=event.case.number), "small")))
        if event.snapshot is None:
            return Lines((Text(s.HISTORY_SETTINGS, "cellSoft"),))
        return Lines((Text(event.snapshot.customer_name, "cellName"), Text(s.first_line_text(event.snapshot), "small")))

    @staticmethod
    def _what_cell(event: Event, day: date | None) -> Text | Rich | Lines:
        """What happened, a line each. A Night entry save lists its loans, each a link to its history."""
        lines = event_lines(event, day)
        paper = (Text(s.paper_line(event.transaction), "small"),) if (
            event.kind in MONEY_KINDS and event.transaction.on_paper) else ()
        if event.kind in MONEY_KINDS and event.transaction.cancelled:
            t = event.transaction
            return Lines(tuple(Text(line, "cellStruck") for line in lines)
                         + (Text(s.cancelled_line(t.cancelled_at, t.cancel_reason), "small"),) + paper)
        if paper:
            return Lines(tuple(Text(line) for line in lines) + paper)
        if event.kind is not EventKind.NIGHT_ENTRY:
            return Text("\n".join(lines))
        html = [escape(line) for line in lines]
        for loan in event.loans:
            name = escape(s.NAME_AND_BOX.format(name=loan.snapshot.customer_name, code=s.item_label(loan.snapshot)))
            html.append(f'<a href="{loan.loan_id}" style="{LINK_STYLE}">{name}</a> · {calc.format_ks(loan.lent)}')
        return Rich("<br>".join(html))

    def _row_clicked(self, table: FastTable, index: int) -> None:
        event = table.rows[index].data
        self.open_loan(event.loan_id, DAY, (table, index, event, None))

    def _link_clicked(self, table: FastTable, href: str) -> None:
        """A loan in a Night entry save."""
        index = table.row_of_link(href)
        self.open_loan(int(href), DAY, (table, index, table.rows[index].data, href) if index is not None else None)

    # ------------------------------------------------------------ one loan

    def open_loan(
        self, loan_id: int, came_from: int = DAY, row: tuple[FastTable, int, Event, str | None] | None = None,
    ) -> None:
        """A row clicked in the diary or the table: that loan's whole history, on every day.
        `came_from` is where Back goes, the diary (DAY) or the table (TABLE), said by what
        opened it rather than by the page showing: a second signal from one double-click
        (Qt's tables also send "activated") came once the loan was showing, and so went
        back to the diary. `row`: the diary's table and row (and link) it was opened from,
        chosen again on the way back."""
        self.loan_id = loan_id
        self.back_page = came_from
        self.back_row = row
        if self.back_page == TABLE:
            self.back_button.setText(s.BACK_TO_TABLE)
        elif self.all_days:
            self.back_button.setText(s.BACK_TO_SEARCH)
        else:
            self.back_button.setText(s.BACK_TO_DAY.format(date=calc.format_date(self.day)))
        self._show_loan()
        self.pages.setCurrentIndex(LOAN)
        self.back_button.setFocus()

    def _show_loan(self) -> None:
        loan = self.store.repo.get_loan(self.loan_id)
        self.loan_title.setText(s.NAME_AND_BOX.format(name=loan.customer_name, code=s.item_label(loan)))
        line = calc.paper_line(loan.pawn_date, loan.original_amount)
        detail = s.HISTORY_LOAN_DETAIL.format(line=line, address=loan.address)
        if loan.status is Status.ACTIVE:
            detail += s.HISTORY_LOAN_NOW.format(amount=calc.format_ks(loan.current_amount))
        self.loan_detail.setText(detail)
        clear_layout(self.loan_chips)
        for text, kind in loan_chips(loan, self.store.today()):
            self.loan_chips.addWidget(Chip(text, kind, "medium"), 0, Qt.AlignmentFlag.AlignTop)
        self.loan_table.set_rows(
            [self._row(event, s.moment_text(event.at), None, opens_loan=False) for event in loan_events(self.store.repo, self.loan_id)]
        )

    def back_to_day(self) -> None:
        """Back from a loan's history to where it was opened, as it was: the table (its list,
        filters, order, scroll and chosen row are kept while the loan shows), or the diary,
        with the row it came from chosen (unless the diary was read again meanwhile)."""
        self.loan_id = None
        self.pages.setCurrentIndex(self.back_page)
        if self.back_page == TABLE:
            self.records.table.setFocus()
            return
        table, index, event, link = self.back_row or (None, 0, None, None)
        if table is not None and table.isVisible() and index < len(table.rows) and table.rows[index].data is event:
            table.set_current(index, link)
            table.setFocus()
        else:
            self.search_input.setFocus()

    def show_table(self, table: bool) -> None:
        """Diary | Table."""
        for switch in (self.view_switch, self.records.view_switch):
            switch.set_current(table)
        self.loan_id = None
        self.back_page = TABLE if table else DAY
        self.pages.setCurrentIndex(self.back_page)
        if table:
            self.records.refresh()
            self.records.table.setFocus()
        else:
            self.refresh()

    # ----------------------------------------------------------------- actions

    def change_date(self) -> None:
        self.calendar.open_at(self.day, self.store.today())
        self.calendar.show_under(self.change_button)

    def set_day(self, day: date) -> None:
        """Change date: that day (and back to One day, if All days was on)."""
        self.day = day
        self.following_today = day == self.store.today()
        self.all_days = False
        self.scope.set_current(False)
        self.notice.hide()
        self.refresh()

    def _scope_changed(self, all_days: bool) -> None:
        self.all_days = all_days
        self.notice.hide()
        self.refresh()
        self.search_input.setFocus()

    def _filter_changed(self, kind: EventKind | None) -> None:
        self.kind = kind
        self._show_events()

    def _data_changed(self) -> None:
        """Saved elsewhere (e.g. a receipt given back on the Boss screen): the diary again.
        The table keeps its place; it is read again whenever it is opened."""
        if self.isVisible() and self.pages.currentIndex() != TABLE:
            self.refresh()

    def _day_changed(self) -> None:
        if self.following_today:
            self.day = self.store.today()
        self.refresh()

    def export(self) -> None:
        """Ask where to save, then write to Excel the whole day (whatever the type buttons
        and the search), or with All days on, everything the search found."""
        sample = self.store.repo.is_sample()
        if self.all_days:
            name = s.history_search_file_name(self.store.today(), sample)
        else:
            name = s.history_file_name(self.day, sample)
        suggested = default_export_folder(self.store.repo) / name
        chosen, _ = QFileDialog.getSaveFileName(self, s.EXPORT_TITLE, str(suggested), s.EXPORT_FILE_TYPE)
        if not chosen:
            return
        path = Path(chosen)
        if path.suffix.lower() != ".xlsx":
            path = path.with_name(path.name + ".xlsx")
        self.refresh()  # the latest events
        try:
            export.write_history(
                path, None if self.all_days else self.day, self.events,
                sample=sample, now=datetime.now(), search=self.search_input.text().strip(),
            )
        except OSError as error:
            log.error("Could not export the history to %s", path, exc_info=True)
            self.notice.set(s.EXPORT_FAILED, "danger", s.EXPORT_FAILED_BODY.format(reason=error.strerror or error))
            return
        log.info("Exported the history for %s to %s", self.day, path)
        self.store.repo.remember("export_folder", str(path.parent))
        self.exported_path = path
        link = f'<a href="open" style="{LINK_STYLE}">{escape(s.OPEN_FILE)}</a>'
        self.notice.set(s.EXPORTED, "success", f"{escape(str(path))} · {link}")

    def _open_export(self, href: str) -> None:
        if href == "open" and self.exported_path:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.exported_path)))

    def showEvent(self, event: QShowEvent) -> None:
        """Opening History: everything as it is now."""
        super().showEvent(event)
        if not event.spontaneous():
            self.refresh()
            if self.pages.currentIndex() == TABLE:
                self.records.refresh()


def _columns(headings: tuple[str, ...], widths: list[tuple[int, int]]) -> list[tuple[str, int, int]]:
    return [(heading, width, stretch) for heading, (width, stretch) in zip(headings, widths)]
