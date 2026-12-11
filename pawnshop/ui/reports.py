# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""Reports (spec 6.5): one day, from top to bottom: the Counter report (its tiles and
the payments), the Entry report (the loans with that pawn date), and the forfeit
lists, with Export to Excel.

Anyone can open it. Some figures are hidden until the boss shows them: their titles
stay, with dots for the numbers and an eye. An eye asks for the password, then every
hidden figure shows until Reports is left, Lock is pressed, or 5 minutes pass. Export
to Excel asks for it too: the file has every figure.

The figures come from pawnshop.reports and the Excel file from pawnshop.export.
The look follows design/mockup/reports.html.
"""
from __future__ import annotations

import logging
from datetime import date, datetime
from html import escape
from pathlib import Path

from PySide6.QtCore import QStandardPaths, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QShowEvent
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from pawnshop import calc, export
from pawnshop.repo import Entry, ItemType, Loan, Payment, Repo, TxType
from pawnshop.reports import PAYMENT_TYPES, DayReport, day_report, totals
from pawnshop.ui import strings as s
from pawnshop.ui.date_picker import CalendarPopup
from pawnshop.ui.fast_table import ChipCell, FastTable, Lines, Row, Text
from pawnshop.ui.boss_check import OK, PASSWORD, BossOk
from pawnshop.ui.lock import password_box, password_problem
from pawnshop.ui.store import Store
from pawnshop.ui.widgets import (
    Batches,
    ButtonRow,
    Card,
    Chip,
    Notice,
    button,
    clear_layout,
    keyboard_links,
    label,
    message,
    page_scroll,
    rich,
    set_message,
    set_prop,
    tabular,
)

# Payments table, like the mockup's grid: (width without the cell padding, stretch).
PAYMENT_WIDTHS = [(122, 8), (132, 10), (156, 0), (92, 0), (82, 0), (102, 0), (102, 0), (102, 0)]
MONEY_COLUMNS = [3, 4, 5, 6, 7]  # right-aligned; Given out (6) shows to everyone, for the cash drawer
HIDDEN_COLUMNS = (3, 4, 5)  # Interest, Rounding and Loan paid: dots until the boss shows them
# The Entry report's table: item number · type, customer, amount, rate, description.
ENTRY_WIDTHS = [(172, 0), (150, 10), (110, 0), (110, 0), (180, 14)]
ENTRY_MONEY_COLUMNS = [2]
TYPE_CHIPS = {  # every payment type (11 Dec 2026), though Reports lists no pawn or forfeit as a payment
    TxType.PAWN: "info", TxType.REDEEM: "active", TxType.RENEW: "renew", TxType.PARTIAL: "partial",
    TxType.ADD_MONEY: "add", TxType.FORFEIT: "danger",
}
LINK_STYLE = "color: #1B4AA8; font-weight: 600;"
SHOWN_FOR_MS = 5 * 60 * 1000  # the hidden figures show for 5 minutes at most
DOTS_STYLE = "color: #9AA3B2;"
SHOWING, EXPORTING = "show", "export"  # what the password is asked for

log = logging.getLogger("pawnshop")


def _link(href: str, text: str) -> str:
    return f'<a href="{href}" style="{LINK_STYLE}">{escape(text)}</a>'


def default_export_folder(repo: Repo) -> Path:
    """Where the last export went (kept in the settings), or the Documents folder.
    A folder that is gone, e.g. a USB drive that is not plugged in, is skipped."""
    last = repo.get_setting("export_folder")
    if last and Path(last).is_dir():
        return Path(last)
    return Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DocumentsLocation))


def eye_button() -> QPushButton:
    """The eye on a hidden part: every hidden figure shows, after the boss's password."""
    eye = button("", icon="eye")
    eye.setText("")  # only its icon
    eye.setProperty("variant", "eye")
    eye.setToolTip(s.SHOW_FIGURES)
    eye.setAccessibleName(s.SHOW_FIGURES)
    policy = eye.sizePolicy()
    policy.setRetainSizeWhenHidden(True)  # nothing moves when it goes
    eye.setSizePolicy(policy)
    return eye


def _cancelled_cells(payment: Payment, hidden: bool) -> list:
    """A payment cancelled on the wrong loan (spec 3.15): kept, crossed out, never hidden."""
    t = payment.transaction
    struck = "cellStruck"
    figures = [
        Text(calc.format_ks(t.interest_collected or 0), struck),
        Text(s.signed_ks(t.rounding_diff or 0), struck),
        Text(calc.format_ks(t.principal_paid) if t.principal_paid else "–", struck),
    ]
    return [
        Lines((ChipCell(s.TYPE_NAMES[t.type], TYPE_CHIPS[t.type]), ChipCell(s.CANCELLED_CHIP, "danger"))),
        Lines((Text(payment.customer_name, struck), Text(s.cancelled_line(t.cancelled_at, t.cancel_reason), "small"),
               *([Text(s.NOTE_LINE.format(note=t.note), "small")] if t.note else []))),
        Text(s.item_label(payment), struck),
        *([_dots()] * len(figures) if hidden else figures),
        Text("–", "cellNone"),
        Text(calc.format_ks(t.total_paid or 0), struck),
    ]


def _dots() -> Text:
    """A hidden figure in a table."""
    return Text(s.HIDDEN_CELL, "cellDots")


def caption_row(caption: str, eye: QPushButton | None) -> QHBoxLayout:
    row = QHBoxLayout()
    row.setSpacing(8)
    row.addWidget(label(caption, "statCaption"), 1, Qt.AlignmentFlag.AlignVCenter)
    if eye is not None:
        row.addWidget(eye, 0, Qt.AlignmentFlag.AlignTop)
    return row


class StatTile(QFrame):
    """A white tile with a caption, a big figure (an amount in Ks, or a count) and a line
    under it. `hideable`: hidden until the boss shows it, with dots and an eye."""

    def __init__(self, caption: str, hideable: bool = False):
        super().__init__()
        self.setObjectName("statTile")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(4)
        self.eye = eye_button() if hideable else None
        layout.addLayout(caption_row(caption, self.eye))
        self.value = tabular(rich("", "statValue", wrap=False))
        layout.addWidget(self.value)
        self.detail = label("", "statDetail", wrap=True)
        layout.addWidget(self.detail)
        layout.addStretch()
        self._shown = ""
        self._html, self._detail = "", ""
        self.hidden = False

    def set(self, amount: int, detail: str) -> None:
        """An amount in Ks."""
        self._show(calc.format_ks(amount), s.KS, detail)

    def set_count(self, n: int, detail: str) -> None:
        self._show(f"{n:,}", "", detail)

    def _show(self, figure: str, unit: str, detail: str) -> None:
        self._shown = f"{figure} {unit}".strip()
        small = f' <span style="font-size: 16px; font-weight: 600; color: #3B4453;">{unit}</span>' if unit else ""
        self._html, self._detail = f"{escape(figure)}{small}", detail
        self._render()

    def set_hidden(self, hidden: bool) -> None:
        self.hidden = hidden
        if self.eye is not None:
            self.eye.setVisible(hidden)
        self._render()

    def _render(self) -> None:
        """The figure, or dots while it is hidden (the numbers are not on screen at all)."""
        if self.hidden:
            self.value.setText(f'<span style="{DOTS_STYLE}">{s.HIDDEN_FIGURE}</span>')
            self.detail.setText(s.HIDDEN_DETAIL)
        else:
            self.value.setText(self._html)
            self.detail.setText(self._detail)

    def text(self) -> str:
        """61,000 Ks · From 4 payments · rounding −130 Ks (its figures, shown or not)"""
        return f"{self._shown} · {self._detail}"


class TypesTile(QFrame):
    """How many new loans of each item type: Normal 2, Small box 1, Package 0. Hidden until
    the boss shows it, with dots and an eye."""

    def __init__(self):
        super().__init__()
        self.setObjectName("statTile")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(6)
        self.eye = eye_button()
        layout.addLayout(caption_row(s.TILE_ITEM_TYPES, self.eye))
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(2)
        self.counts: dict[ItemType, object] = {}
        for row, item_type in enumerate(ItemType):
            grid.addWidget(label(s.ITEM_TYPE_NAMES[item_type], "typeName"), row, 0)
            count = tabular(label("", "typeCount"))
            count.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            grid.addWidget(count, row, 1)
            self.counts[item_type] = count
        grid.setColumnStretch(0, 1)
        layout.addLayout(grid)
        layout.addStretch()
        self.numbers: dict[ItemType, int] = {item_type: 0 for item_type in ItemType}
        self.hidden = False

    def set(self, counts: dict[ItemType, int]) -> None:
        self.numbers = dict(counts)
        self._render()

    def set_hidden(self, hidden: bool) -> None:
        self.hidden = hidden
        self.eye.setVisible(hidden)
        self._render()

    def _render(self) -> None:
        for item_type, n in self.numbers.items():
            self.counts[item_type].setText(s.HIDDEN_COUNT if self.hidden else f"{n:,}")
            set_prop(self.counts[item_type], "dots", self.hidden)

    def text(self) -> str:
        """Normal 2 · Small box 1 · Package 0 (its figures, shown or not)"""
        return " · ".join(f"{s.ITEM_TYPE_NAMES[t]} {self.numbers[t]:,}" for t in ItemType)


class ReportsScreen(QWidget):
    open_admin = Signal()  # "Mark them in Admin"
    figures_changed = Signal()  # the hidden figures were shown, or hidden again

    def __init__(self, store: Store):
        super().__init__()
        self.store = store
        self.day = store.today()
        self.following_today = True  # moves to the new day at midnight, unless a day was picked
        self.filter: TxType | None = None
        self.entry_filter: ItemType | None = None
        self.report: DayReport | None = None
        self.figures_shown = False  # the boss typed the password: every hidden figure shows
        self.asking: str | None = None  # what the password is asked for: SHOWING or EXPORTING
        self._scrolled_to = 0  # where the page was when the password was asked
        self.hide_timer = QTimer(self)
        self.hide_timer.setSingleShot(True)
        self.hide_timer.setInterval(SHOWN_FOR_MS)

        content = QWidget()
        page = QVBoxLayout(content)
        page.setContentsMargins(32, 24, 32, 48)
        page.setSpacing(16)
        page.addLayout(self._build_header())
        page.addWidget(self._build_ask())
        self.notice = Notice("success")  # after Export to Excel
        self.notice.body.setTextFormat(Qt.TextFormat.RichText)
        keyboard_links(self.notice.body)
        self.notice.body.linkActivated.connect(self._open_export)
        page.addWidget(self.notice)
        self.shown_note = Notice("info", icon="eye", size="small")  # while every figure is showing
        self.shown_note.set(s.FIGURES_SHOWN, "info")
        page.addWidget(self.shown_note)
        self.app_only_note = label("", "secondary", wrap=True)  # not the paper book (spec 10.6)
        page.addWidget(self.app_only_note)

        page.addSpacing(8)
        page.addWidget(label(s.COUNTER_REPORT, "sectionTitle"))
        page.addLayout(self._build_tiles())
        page.addWidget(self._build_payments())

        page.addSpacing(8)
        page.addWidget(label(s.ENTRY_REPORT, "sectionTitle"))
        page.addLayout(self._build_entry_tiles())
        page.addWidget(self._build_entries())

        page.addSpacing(8)
        page.addWidget(label(s.FORFEITS_SECTION, "sectionTitle"))
        self.forfeit_note = label("", "secondary", wrap=True)
        page.addWidget(self.forfeit_note)
        lists = QHBoxLayout()
        lists.setSpacing(20)
        self.soon_card, self.soon_list = self._list_card(s.FORFEIT_SOON_TITLE, s.FORFEIT_SOON_HINT)
        self.past_card, self.past_list = self._list_card(
            s.PAST_FORFEIT_TITLE, f"{escape(s.PAST_FORFEIT_HINT)} {_link('admin', s.MARK_IN_ADMIN)}"
        )
        self.past_card.subtitle.setTextFormat(Qt.TextFormat.RichText)
        keyboard_links(self.past_card.subtitle)
        self.past_card.subtitle.linkActivated.connect(lambda _: self.open_admin.emit())
        for card in (self.soon_card, self.past_card):
            lists.addWidget(card, 1, Qt.AlignmentFlag.AlignTop)
        page.addLayout(lists)
        page.addStretch()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.scroll = scroll = page_scroll(content)
        outer.addWidget(scroll)
        # The two lists make their loans a batch at a time as the page is scrolled.
        self.soon_batches = Batches(scroll, lambda loan: self._loan_item(loan, soon=True),
                                    lambda item, _: self.soon_list.addWidget(item))
        self.past_batches = Batches(scroll, lambda loan: self._loan_item(loan, soon=False),
                                    lambda item, _: self.past_list.addWidget(item))

        self.calendar = CalendarPopup(self)
        self.calendar.chosen.connect(self.set_day)
        self.change_button.clicked.connect(self.change_date)
        self.export_button.clicked.connect(self.export)
        self.filters.changed.connect(self._filter_changed)
        self.entry_filters.changed.connect(self._entry_filter_changed)
        for eye in self.eyes():
            eye.clicked.connect(lambda: self.ask_password(SHOWING))
        self.hide_timer.timeout.connect(self.hide_figures)
        store.loans_changed.connect(self._data_changed)
        store.jobs_changed.connect(self._data_changed)
        store.day_changed.connect(self._day_changed)
        self.refresh()

    # ----------------------------------------------------------------- layout

    def _build_header(self) -> QHBoxLayout:
        header = QHBoxLayout()
        header.setSpacing(10)
        heading = QVBoxLayout()
        heading.setSpacing(4)
        heading.addWidget(label(s.REPORTS_TITLE, "pageTitle"))
        self.date_text = label("", "pageHint")
        heading.addWidget(self.date_text)
        header.addLayout(heading, 1)
        self.change_button = button(s.CHANGE_DATE, icon="calendar")
        self.export_button = button(s.EXPORT_EXCEL, "primary", icon="download")
        for widget in (self.change_button, self.export_button):
            widget.setProperty("variant", "large")  # 48px, like the mockup
            header.addWidget(widget, 0, Qt.AlignmentFlag.AlignBottom)
        return header

    def _build_ask(self) -> QWidget:
        """The boss's password, in place at the top: for an eye, or for Export to Excel."""
        self.ask = Card()
        self.ask.body.setSpacing(10)
        self.ask_title = label("", "fieldLabel", wrap=True)
        self.ask.body.addWidget(self.ask_title)
        self.ask_row = QWidget()
        row = QHBoxLayout(self.ask_row)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(10)
        self.ask_password_box = password_box()
        row.addWidget(self.ask_password_box, 1)
        self.ask_cancel_button = button(s.CANCEL)
        self.ask_yes_button = button("", "primary")
        row.addWidget(self.ask_cancel_button)
        row.addWidget(self.ask_yes_button)
        self.ask.body.addWidget(self.ask_row)
        self.ask_error = message("", "danger")
        self.ask_error.hide()
        self.ask.body.addWidget(self.ask_error)
        # Once the boss has a phone (spec 6.12): asked on it, here, in place of the password.
        self.boss_ok = BossOk(self.store, lambda: self.ask_password(self.asking), self._ask_cancelled,
                              password_widgets=[self.ask_title, self.ask_row])
        self.ask.body.addWidget(self.boss_ok.panel)
        self.ask.hide()
        self.ask_cancel_button.clicked.connect(self._ask_cancelled)
        self.ask_yes_button.clicked.connect(self._password_entered)
        self.ask_password_box.returnPressed.connect(self._password_entered)
        self.ask_password_box.textEdited.connect(self.ask_error.hide)
        return self.ask

    def _build_tiles(self) -> QGridLayout:
        grid = QGridLayout()
        grid.setSpacing(14)
        self.interest_tile = StatTile(s.TILE_INTEREST, hideable=True)
        self.loan_tile = StatTile(s.TILE_LOAN, hideable=True)
        self.total_tile = StatTile(s.TILE_TOTAL)
        self.given_tile = StatTile(s.TILE_GIVEN)  # Add money, for the cash drawer: everyone sees it
        tiles = (self.interest_tile, self.loan_tile, self.total_tile, self.given_tile)
        for column, tile in enumerate(tiles):
            grid.addWidget(tile, 0, column)
            grid.setColumnStretch(column, 1)
        # Net cash: Total collected − Money given out, for everyone (spec 6.5).
        self.net_cash = QFrame()
        self.net_cash.setObjectName("netCash")
        row = QHBoxLayout(self.net_cash)
        row.setContentsMargins(18, 12, 18, 12)
        row.setSpacing(12)
        row.addWidget(label(s.NET_CASH, "netCashCaption"))
        self.net_cash_value = tabular(label("", "netCashValue"))
        row.addWidget(self.net_cash_value)
        self.net_cash_text = tabular(label("", "secondary", wrap=True))
        row.addWidget(self.net_cash_text, 1)
        grid.addWidget(self.net_cash, 1, 0, 1, len(tiles))
        return grid

    def _build_entry_tiles(self) -> QGridLayout:
        grid = QGridLayout()
        grid.setSpacing(14)
        self.entry_count_tile = StatTile(s.TILE_NEW_LOAN_COUNT, hideable=True)
        self.lent_tile = StatTile(s.TILE_MONEY_LENT)
        self.types_tile = TypesTile()
        self.special_tile = StatTile(s.TILE_SPECIAL, hideable=True)
        for column, tile in enumerate((self.entry_count_tile, self.lent_tile, self.types_tile, self.special_tile)):
            grid.addWidget(tile, 0, column)
            grid.setColumnStretch(column, 1)
        return grid

    def _build_payments(self) -> Card:
        card = Card()
        card.body.setSpacing(16)
        header = QHBoxLayout()
        header.setSpacing(12)
        self.payments_title = label("", "h2")
        header.addWidget(self.payments_title)
        header.addStretch()
        self.filters = ButtonRow("segment")
        header.addWidget(self.filters)
        self.payments_eye = eye_button()  # the Interest, Rounding and Loan paid columns
        header.addWidget(self.payments_eye, 0, Qt.AlignmentFlag.AlignVCenter)
        card.body.addLayout(header)
        columns = [(heading, width, stretch) for heading, (width, stretch) in zip(s.PAYMENT_COLUMNS, PAYMENT_WIDTHS)]
        self.table = FastTable(columns, right=MONEY_COLUMNS)
        card.body.addWidget(self.table)
        self.payments_empty = label("", "listEmpty")
        self.payments_empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        card.body.addWidget(self.payments_empty)
        return card

    def _build_entries(self) -> Card:
        card = Card()
        card.body.setSpacing(16)
        header = QHBoxLayout()
        header.setSpacing(12)
        self.entries_title = label("", "h2")
        header.addWidget(self.entries_title)
        header.addStretch()
        self.entry_filters = ButtonRow("segment")
        header.addWidget(self.entry_filters)
        card.body.addLayout(header)
        columns = [(heading, width, stretch) for heading, (width, stretch) in zip(s.ENTRY_COLUMNS, ENTRY_WIDTHS)]
        self.entry_table = FastTable(columns, right=ENTRY_MONEY_COLUMNS)
        card.body.addWidget(self.entry_table)
        self.entries_empty = label("", "listEmpty")
        self.entries_empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        card.body.addWidget(self.entries_empty)
        return card

    @staticmethod
    def _list_card(title: str, hint: str) -> tuple[Card, QVBoxLayout]:
        """A forfeit list: its title stays; its loans are hidden until the boss shows them, with an
        eye (11 Dec 2026: staff shouldn't see which items now belong to the shop)."""
        card = Card(title, hint)
        card.hidden_row = QWidget()
        row = QHBoxLayout(card.hidden_row)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(12)
        row.addWidget(label(s.FORFEITS_HIDDEN, "secondary", wrap=True), 1)
        card.eye = eye_button()
        row.addWidget(card.eye, 0, Qt.AlignmentFlag.AlignVCenter)
        card.body.addWidget(card.hidden_row)
        items = QVBoxLayout()
        items.setSpacing(10)
        card.body.addLayout(items)
        return card, items

    # ------------------------------------------------------------- the figures

    def refresh(self) -> None:
        today = self.store.today()
        self.report = report = day_report(self.store.repo, self.day, today)
        self.date_text.setText(s.long_date(self.day))
        self.app_only_note.setText(s.app_only_note(report.go_live))

        totals = report.totals
        self.interest_tile.set(totals.interest, s.interest_detail(totals.count, totals.rounding))
        self.loan_tile.set(
            totals.loan_paid, s.loan_detail(report.count(TxType.REDEEM), report.count(TxType.PARTIAL))
        )
        self.total_tile.set(totals.total, s.TILE_TOTAL_DETAIL)
        self.given_tile.set(totals.money_given, s.TILE_GIVEN_DETAIL.format(n=report.count(TxType.ADD_MONEY)))
        self.net_cash_value.setText(s.AMOUNT_KS.format(amount=calc.format_ks(totals.net_cash)))
        self.net_cash_text.setText(s.NET_CASH_TEXT.format(
            total=calc.format_ks(totals.total), given=calc.format_ks(totals.money_given),
        ))
        self.payments_title.setText(
            s.PAYMENTS_TODAY if self.day == today else s.PAYMENTS_ON.format(date=calc.format_date(self.day))
        )
        options = [(None, s.filter_label(None, totals.count))] + [
            (tx_type, s.filter_label(tx_type, report.count(tx_type))) for tx_type in PAYMENT_TYPES
        ]
        self.filters.set_options(options, self.filter)
        self._show_payments()

        new = len(report.new_loans)
        self.entry_count_tile.set_count(new, s.TILE_NEW_LOAN_COUNT_DETAIL)
        self.lent_tile.set(report.money_lent, s.new_loans_detail(new))
        self.types_tile.set({item_type: report.count_of_type(item_type) for item_type in ItemType})
        self.special_tile.set_count(report.special_count, s.special_detail(report.special_count))
        self.entries_title.setText(
            s.ENTRIES_TODAY if self.day == today else s.ENTRIES_ON.format(date=calc.format_date(self.day))
        )
        self.entry_filters.set_options(
            [(None, s.record_item_type_label(None, new))]
            + [(item_type, s.record_item_type_label(item_type, report.count_of_type(item_type))) for item_type in ItemType],
            self.entry_filter,
        )
        for row in (self.filters, self.entry_filters):
            for widget in row.buttons.values():
                set_prop(widget, "variant", "small")
        self._show_entries()

        self.forfeit_note.setText(s.FORFEIT_FROM_TODAY.format(today=calc.format_date(today)))
        self.forfeit_note.setVisible(self.day != today)
        self._show_hidden()

    # -------------------------------------------------- hidden until the boss shows them

    def hideable(self) -> list[StatTile | TypesTile]:
        return [self.interest_tile, self.loan_tile, self.entry_count_tile, self.types_tile, self.special_tile]

    def eyes(self) -> list[QPushButton]:
        return [tile.eye for tile in self.hideable()] + [self.payments_eye, self.soon_card.eye, self.past_card.eye]

    def _show_hidden(self) -> None:
        """Dots and eyes, or every figure while the boss has shown them."""
        hidden = not self.figures_shown
        for tile in self.hideable():
            tile.set_hidden(hidden)
        self.payments_eye.setVisible(hidden)
        self._show_payments()
        self._show_forfeits(hidden)
        self.shown_note.setVisible(not hidden)

    def _show_forfeits(self, hidden: bool) -> None:
        """The two forfeit lists: only while the boss shows the hidden figures; else not even made."""
        report = self.report
        for card, items, batches, loans, empty in (
            (self.soon_card, self.soon_list, self.soon_batches, report.forfeit_soon, s.NO_FORFEIT_SOON),
            (self.past_card, self.past_list, self.past_batches, report.past_forfeit, s.NO_PAST_FORFEIT),
        ):
            card.hidden_row.setVisible(hidden)
            self._show_loans(items, batches, [] if hidden else loans, "" if hidden else empty)

    def ask_password(self, purpose: str) -> None:
        """An eye (SHOWING) or Export to Excel (EXPORTING): the boss's password, at the top of
        the page; the page goes back to where it was afterwards."""
        self.asking = purpose
        showing = purpose == SHOWING
        self.ask_title.setText(s.FIGURES_ASK if showing else s.EXPORT_ASK)
        self.ask_yes_button.setText(s.SHOW if showing else s.EXPORT_EXCEL)
        self.ask_password_box.clear()
        self.ask_error.hide()
        how = self.boss_ok.check(s.ACTION_SHOW_FIGURES if showing else s.ACTION_EXPORT_REPORTS)
        if how == OK:  # approved on the boss's phone
            self._go_on(purpose)
            return
        if not self.ask.isVisible():
            self._scrolled_to = self.scroll.verticalScrollBar().value()
        self.ask.show()
        self.scroll.verticalScrollBar().setValue(0)
        if how == PASSWORD:
            self.ask_password_box.setFocus()

    def _close_ask(self) -> None:
        if self.ask.isVisible():
            self.export_button.setFocus()  # first: hiding what has the focus scrolls the page to the next box
        self.asking = None
        self.ask_password_box.clear()
        self.ask_error.hide()
        self.boss_ok.close()
        self.ask.hide()

    def _back_to_where_it_was(self) -> None:
        QTimer.singleShot(0, lambda: self.scroll.verticalScrollBar().setValue(self._scrolled_to))

    def _ask_cancelled(self) -> None:
        self._close_ask()
        self._back_to_where_it_was()

    def _password_entered(self) -> None:
        purpose = self.asking
        needed = s.FIGURES_NEED_PASSWORD if purpose == SHOWING else s.EXPORT_NEEDS_PASSWORD
        problem = password_problem(self.store, self.ask_password_box.text(), needed)
        if problem:
            set_message(self.ask_error, problem, "danger")
            self.ask_password_box.clear()
            self.ask_password_box.setFocus()
            return
        self._go_on(purpose)

    def _go_on(self, purpose: str) -> None:
        """The boss said yes (the password, or his phone): show the figures, or export."""
        self._close_ask()
        if purpose == SHOWING:
            self.show_figures()
            self._back_to_where_it_was()
        else:
            self._export()

    def show_figures(self) -> None:
        """Every hidden figure, for 5 minutes at most."""
        self.figures_shown = True
        self.hide_timer.start()
        self._show_hidden()
        self.figures_changed.emit()
        log.info("Reports: hidden figures shown with the password")

    def hide_figures(self) -> None:
        """Hidden again: Reports is left, Lock is pressed, or the 5 minutes are up."""
        self.hide_timer.stop()
        self._close_ask()
        if self.figures_shown:
            self.figures_shown = False
            self._show_hidden()
            self.figures_changed.emit()

    def _show_payments(self) -> None:
        """Every payment, for everyone: its type, customer, item code and total. Its interest,
        rounding and loan paid (and theirs in the totals row) are dots until the boss shows them."""
        shown = self.report.of_type(self.filter)
        hidden = not self.figures_shown
        rows = [Row(self._payment_cells(payment, hidden), data=payment) for payment in shown]
        if shown:
            sums = totals(p for p in shown if not p.transaction.cancelled)  # a cancelled one is in no total (spec 3.15)
            totals_row = [
                s.payments_count(sums.count), "", "", calc.format_ks(sums.interest), s.signed_ks(sums.rounding),
                calc.format_ks(sums.loan_paid), calc.format_ks(sums.money_given), calc.format_ks(sums.total),
            ]
            rows.append(Row(
                [_dots() if hidden and column in HIDDEN_COLUMNS else Text(text, "cellTotal")
                 for column, text in enumerate(totals_row)],
                foot=True,
            ))
        self.table.set_rows(rows)
        if self.filter is None:
            self.payments_empty.setText(s.NO_PAYMENTS)
        else:
            self.payments_empty.setText(s.NO_PAYMENTS_OF_TYPE.format(type=s.ENGLISH.TYPE_NAMES[self.filter].lower()))
        self.table.setVisible(bool(shown))
        self.payments_empty.setVisible(not shown)

    @staticmethod
    def _item_cell(entry: Entry) -> Text | Lines:
        """The item number and type; a receipt typed in late with "Late" under it (spec 6.4)."""
        code = Text(s.item_label(entry.loan), "cellCode")
        return Lines((code, ChipCell(s.LATE, "warning"))) if entry.late else code

    def _show_entries(self) -> None:
        shown = self.report.entries(self.entry_filter)  # by item number
        rows = [
            Row(
                [
                    self._item_cell(entry),
                    Text(entry.loan.customer_name, "cellName"),
                    Text(calc.format_ks(entry.loan.original_amount), "cellAmount"),
                    Text(s.entry_rate(entry.rate, entry.special_rate)),  # on the pawn day
                    Text(entry.loan.description, "cellSoft"),
                ],
                data=entry.loan,
            )
            for entry in shown
        ]
        if shown:
            lent = sum(entry.loan.original_amount for entry in shown)
            totals_row = [s.loans_count(len(shown)), "", calc.format_ks(lent), "", ""]
            rows.append(Row([Text(text, "cellTotal") for text in totals_row], foot=True))
        self.entry_table.set_rows(rows)
        if self.entry_filter is None:
            self.entries_empty.setText(s.NO_ENTRIES)
        else:
            self.entries_empty.setText(s.NO_ENTRIES_OF_TYPE.format(type=s.ENGLISH.ITEM_TYPE_NAMES[self.entry_filter].lower()))
        self.entry_table.setVisible(bool(shown))
        self.entries_empty.setVisible(not shown)

    @staticmethod
    def _payment_cells(payment: Payment, hidden: bool) -> list:
        """`hidden`: dots for the interest, rounding and loan paid (the numbers aren't in the table).
        A cancelled payment (spec 3.15): crossed out, "Cancelled" under its type, when and why under the name."""
        t = payment.transaction
        if t.cancelled:
            return _cancelled_cells(payment, hidden)
        rounding = t.rounding_diff or 0
        direction = "cellUp" if rounding > 0 else "cellDown" if rounding < 0 else "cellNone"
        figures = [
            Text(calc.format_ks(t.interest_collected or 0)),
            Text(s.signed_ks(rounding), direction),
            Text(calc.format_ks(t.principal_paid) if t.principal_paid else "–"),
        ]
        kind = ChipCell(s.TYPE_NAMES[t.type], TYPE_CHIPS[t.type])
        names = [Text(payment.customer_name, "cellName")]
        if t.on_paper:  # stage 6: taken on paper, entered later
            kind = Lines((kind, ChipCell(s.PAPER_CHIP, "warning")))
            names.append(Text(s.paper_line(t), "small"))
        if t.note:  # staff's note (11 Dec 2026)
            names.append(Text(s.NOTE_LINE.format(note=t.note), "small"))
        name = names[0] if len(names) == 1 else Lines(tuple(names))
        return [
            kind,
            name,
            Text(s.item_label(payment), "cellCode"),
            *([_dots()] * len(figures) if hidden else figures),
            Text(calc.format_ks(t.money_given) if t.money_given else "–", "cellStrong" if t.money_given else "cellNone"),
            Text(calc.format_ks(t.total_paid or 0), "cellStrong"),
        ]

    @staticmethod
    def _show_loans(items: QVBoxLayout, batches: Batches, loans: list[Loan], empty: str) -> None:
        clear_layout(items)
        batches.reset(loans)  # a batch now, more as the page is scrolled
        if not loans and empty:
            nothing = label(empty, "listEmpty", wrap=True)
            nothing.setAlignment(Qt.AlignmentFlag.AlignCenter)
            items.addWidget(nothing)

    def _loan_item(self, loan: Loan, soon: bool) -> QFrame:
        """A loan in one of the two forfeit lists."""
        today = self.report.today
        row = QFrame()
        row.setObjectName("listItem")
        layout = QHBoxLayout(row)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(16)
        texts = QVBoxLayout()
        texts.setSpacing(2)
        texts.addWidget(label(s.NAME_AND_BOX.format(name=loan.customer_name, code=s.item_label(loan)), "itemTitle", wrap=True))
        if soon:
            detail = s.forfeit_soon_detail(loan.current_amount, loan.forfeit_date, loan.forfeitable_from)
            chip = Chip(s.days_until((loan.forfeitable_from - today).days), "warning", "medium")
        else:
            detail = s.past_forfeit_detail(loan.current_amount, loan.forfeit_date)
            chip = Chip(s.days_past((today - loan.forfeit_date).days), "danger", "medium")
        texts.addWidget(tabular(label(detail, "itemDetail", wrap=True)))
        layout.addLayout(texts, 1)
        layout.addWidget(chip, 0, Qt.AlignmentFlag.AlignVCenter)
        return row

    # ----------------------------------------------------------------- actions

    def change_date(self) -> None:
        today = self.store.today()
        self.calendar.open_at(self.day, today)
        self.calendar.show_under(self.change_button)

    def set_day(self, day: date) -> None:
        self.day = day
        self.following_today = day == self.store.today()
        self.notice.hide()
        self.refresh()

    def _filter_changed(self, tx_type: TxType | None) -> None:
        self.filter = tx_type
        self._show_payments()

    def _entry_filter_changed(self, item_type: ItemType | None) -> None:
        self.entry_filter = item_type
        self._show_entries()

    def _data_changed(self) -> None:
        if self.isVisible():
            self.refresh()

    def _day_changed(self) -> None:
        if self.following_today:
            self.day = self.store.today()
        self.refresh()

    def export(self) -> None:
        """Export to Excel: the file has every figure, so the boss's password first (not
        again while the figures are showing: it was typed for them)."""
        if self.figures_shown:
            self._export()
        else:
            self.ask_password(EXPORTING)

    def _export(self) -> None:
        """Ask where to save, then write the day's reports and every loan to one Excel file."""
        sample = self.store.repo.is_sample()
        suggested = self.export_folder() / s.export_file_name(self.day, sample)
        chosen, _ = QFileDialog.getSaveFileName(self, s.EXPORT_TITLE, str(suggested), s.EXPORT_FILE_TYPE)
        if not chosen:
            return
        path = Path(chosen)
        if path.suffix.lower() != ".xlsx":
            path = path.with_name(path.name + ".xlsx")
        self.refresh()  # the latest figures
        try:
            export.write_report(path, self.report, self.store.repo.all_loans(), sample=sample, now=datetime.now())
        except OSError as error:
            log.error("Could not export to %s", path, exc_info=True)
            self.notice.set(s.EXPORT_FAILED, "danger", s.EXPORT_FAILED_BODY.format(reason=error.strerror or error))
            return
        log.info("Exported the report for %s to %s", self.day, path)
        self.store.repo.remember("export_folder", str(path.parent))
        self.exported_path = path
        self.notice.set(s.EXPORTED, "success", f"{escape(str(path))} · {_link('open', s.OPEN_FILE)}")

    def export_folder(self) -> Path:
        return default_export_folder(self.store.repo)

    def _open_export(self, href: str) -> None:
        if href == "open":
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.exported_path)))

    def showEvent(self, event: QShowEvent) -> None:
        """Opening Reports: the figures as they are now."""
        super().showEvent(event)
        if not event.spontaneous():
            self.refresh()
