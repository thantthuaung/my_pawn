# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""Reports (spec 6.5): one day's money, the payments, and the loans close to or
past their 1-year date, with Export to Excel.

The figures come from pawnshop.reports and the Excel file from pawnshop.export.
Unlocked for now: the password comes in phase 6. The look follows
design/mockup/reports.html.
"""
from __future__ import annotations

import logging
from datetime import date, datetime
from html import escape
from pathlib import Path

from PySide6.QtCore import QStandardPaths, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QShowEvent
from PySide6.QtWidgets import QFileDialog, QFrame, QGridLayout, QHBoxLayout, QVBoxLayout, QWidget

from pawnshop import calc, export
from pawnshop.repo import Loan, Payment, Repo, TxType
from pawnshop.reports import PAYMENT_TYPES, DayReport, day_report, totals
from pawnshop.ui import strings as s
from pawnshop.ui.date_picker import CalendarPopup
from pawnshop.ui.fast_table import ChipCell, FastTable, Row, Text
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
    page_scroll,
    rich,
    set_prop,
    tabular,
)

# Payments table, like the mockup's grid: (width without the cell padding, stretch).
PAYMENT_WIDTHS = [(122, 8), (132, 10), (156, 0), (92, 0), (82, 0), (102, 0), (102, 0)]
MONEY_COLUMNS = [3, 4, 5, 6]  # right-aligned
TYPE_CHIPS = {TxType.REDEEM: "active", TxType.RENEW: "renew", TxType.PARTIAL: "partial"}
LINK_STYLE = "color: #1B4AA8; font-weight: 600;"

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


class StatTile(QFrame):
    """A white tile with a caption, a big amount in Ks and a line under it."""

    def __init__(self, caption: str):
        super().__init__()
        self.setObjectName("statTile")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(4)
        layout.addWidget(label(caption, "statCaption"))
        self.value = tabular(rich("", "statValue", wrap=False))
        layout.addWidget(self.value)
        self.detail = label("", "statDetail", wrap=True)
        layout.addWidget(self.detail)
        layout.addStretch()
        self._amount = ""

    def set(self, amount: int, detail: str) -> None:
        self._amount = calc.format_ks(amount)
        self.value.setText(
            f'{self._amount} <span style="font-size: 16px; font-weight: 600; color: #3B4453;">{s.KS}</span>'
        )
        self.detail.setText(detail)

    def text(self) -> str:
        """61,000 Ks · From 4 payments · rounding −130 Ks"""
        return f"{self._amount} {s.KS} · {self.detail.text()}"


class ReportsScreen(QWidget):
    open_admin = Signal()  # "Mark them in Admin"

    def __init__(self, store: Store):
        super().__init__()
        self.store = store
        self.day = store.today()
        self.following_today = True  # moves to the new day at midnight, unless a day was picked
        self.filter: TxType | None = None
        self.report: DayReport | None = None

        content = QWidget()
        page = QVBoxLayout(content)
        page.setContentsMargins(32, 24, 32, 48)
        page.setSpacing(20)
        page.addLayout(self._build_header())
        self.notice = Notice("success")  # after Export to Excel
        self.notice.body.setTextFormat(Qt.TextFormat.RichText)
        keyboard_links(self.notice.body)
        self.notice.body.linkActivated.connect(self._open_export)
        page.addWidget(self.notice)
        page.addLayout(self._build_tiles())
        self.app_only_note = label("", "secondary", wrap=True)  # not the paper book (spec 10.6)
        page.addWidget(self.app_only_note)
        page.addWidget(self._build_payments())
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
        scroll = page_scroll(content)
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

    def _build_tiles(self) -> QGridLayout:
        grid = QGridLayout()
        grid.setSpacing(14)
        self.interest_tile = StatTile(s.TILE_INTEREST)
        self.loan_tile = StatTile(s.TILE_LOAN)
        self.total_tile = StatTile(s.TILE_TOTAL)
        self.new_loans_tile = StatTile(s.TILE_NEW_LOANS)
        for column, tile in enumerate((self.interest_tile, self.loan_tile, self.total_tile, self.new_loans_tile)):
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
        card.body.addLayout(header)
        columns = [(heading, width, stretch) for heading, (width, stretch) in zip(s.PAYMENT_COLUMNS, PAYMENT_WIDTHS)]
        self.table = FastTable(columns, right=MONEY_COLUMNS)
        card.body.addWidget(self.table)
        self.payments_empty = label("", "listEmpty")
        self.payments_empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        card.body.addWidget(self.payments_empty)
        return card

    @staticmethod
    def _list_card(title: str, hint: str) -> tuple[Card, QVBoxLayout]:
        card = Card(title, hint)
        items = QVBoxLayout()
        items.setSpacing(10)
        card.body.addLayout(items)
        return card, items

    # ------------------------------------------------------------- the figures

    def refresh(self) -> None:
        today = self.store.today()
        self.report = report = day_report(self.store.repo, self.day, today)
        self.date_text.setText(s.long_date(self.day))
        totals = report.totals
        self.interest_tile.set(totals.interest, s.interest_detail(totals.count, totals.rounding))
        self.loan_tile.set(
            totals.loan_paid, s.loan_detail(report.count(TxType.REDEEM), report.count(TxType.PARTIAL))
        )
        self.total_tile.set(totals.total, s.TILE_TOTAL_DETAIL)
        self.new_loans_tile.set(report.new_loans_total, s.new_loans_detail(len(report.new_loans)))
        self.app_only_note.setText(s.app_only_note(report.go_live))
        self.payments_title.setText(
            s.PAYMENTS_TODAY if self.day == today else s.PAYMENTS_ON.format(date=calc.format_date(self.day))
        )
        options = [(None, s.filter_label(None, totals.count))] + [
            (tx_type, s.filter_label(tx_type, report.count(tx_type))) for tx_type in PAYMENT_TYPES
        ]
        self.filters.set_options(options, self.filter)
        for widget in self.filters.buttons.values():
            set_prop(widget, "variant", "small")
        self._show_payments()
        self.forfeit_note.setText(s.FORFEIT_FROM_TODAY.format(today=calc.format_date(today)))
        self.forfeit_note.setVisible(self.day != today)
        self._show_loans(self.soon_list, self.soon_batches, report.forfeit_soon, s.NO_FORFEIT_SOON)
        self._show_loans(self.past_list, self.past_batches, report.past_forfeit, s.NO_PAST_FORFEIT)

    def _show_payments(self) -> None:
        shown = self.report.of_type(self.filter)
        rows = [Row(self._payment_cells(payment), data=payment) for payment in shown]
        if shown:
            sums = totals(shown)
            totals_row = [
                s.payments_count(sums.count), "", "", calc.format_ks(sums.interest), s.signed_ks(sums.rounding),
                calc.format_ks(sums.loan_paid), calc.format_ks(sums.total),
            ]
            rows.append(Row([Text(text, "cellTotal") for text in totals_row], foot=True))
        self.table.set_rows(rows)
        if self.filter is None:
            self.payments_empty.setText(s.NO_PAYMENTS)
        else:
            self.payments_empty.setText(s.NO_PAYMENTS_OF_TYPE.format(type=s.TYPE_NAMES[self.filter].lower()))
        self.table.setVisible(bool(shown))
        self.payments_empty.setVisible(not shown)

    @staticmethod
    def _payment_cells(payment: Payment) -> list:
        t = payment.transaction
        rounding = t.rounding_diff or 0
        direction = "cellUp" if rounding > 0 else "cellDown" if rounding < 0 else "cellNone"
        return [
            ChipCell(s.TYPE_NAMES[t.type], TYPE_CHIPS[t.type]),
            Text(payment.customer_name, "cellName"),
            Text(s.item_label(payment), "cellCode"),
            Text(calc.format_ks(t.interest_collected or 0)),
            Text(s.signed_ks(rounding), direction),
            Text(calc.format_ks(t.principal_paid) if t.principal_paid else "–"),
            Text(calc.format_ks(t.total_paid or 0), "cellStrong"),
        ]

    @staticmethod
    def _show_loans(items: QVBoxLayout, batches: Batches, loans: list[Loan], empty: str) -> None:
        clear_layout(items)
        batches.reset(loans)  # a batch now, more as the page is scrolled
        if not loans:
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

    def _data_changed(self) -> None:
        if self.isVisible():
            self.refresh()

    def _day_changed(self) -> None:
        if self.following_today:
            self.day = self.store.today()
        self.refresh()

    def export(self) -> None:
        """Ask where to save, then write the day's report and every loan to one Excel file."""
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
