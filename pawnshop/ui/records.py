# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""History's Table view (spec 6.8): every loan, or every payment, in one long table.

The database filters and sorts (pawnshop.records); the table reads 200 rows, and
the next 200 each time it is scrolled to the bottom, so it stays quick with
millions of rows. Read-only: nothing here can change a record.
"""
from __future__ import annotations

import logging
from datetime import date, datetime
from html import escape
from pathlib import Path

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QPersistentModelIndex, QRectF, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QBrush, QColor, QDesktopServices, QFont, QFontMetrics, QPainter
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLineEdit,
    QProgressDialog,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from pawnshop import calc, export
from pawnshop import records as r
from pawnshop.records import Filters, RecordList, Row, Sort
from pawnshop.repo import ItemType, Loan, Status, Transaction, TxType
from pawnshop.ui import strings as s
from pawnshop.ui.date_picker import DateInput
from pawnshop.ui.reports import LINK_STYLE, default_export_folder
from pawnshop.ui.store import Store
from pawnshop.ui.widgets import (
    SECONDARY,
    TONES,
    ButtonRow,
    Card,
    Chip,
    Notice,
    button,
    field,
    keyboard_links,
    label,
    set_prop,
)

log = logging.getLogger("pawnshop")

ROW_HEIGHT = 44
CHIP_ROLE = Qt.ItemDataRole.UserRole + 1  # a cell drawn as a chip: its kind
STATUS_CHIPS = {Status.ACTIVE: "active", Status.DONE: "done", Status.FORFEITED: "danger"}
TYPE_CHIPS = {
    TxType.PAWN: "info", TxType.REDEEM: "active", TxType.RENEW: "renew", TxType.PARTIAL: "partial",
    TxType.FORFEIT: "danger",
}
# Column widths (None: shares the spare room), the amount columns, and the bold ones.
WIDTHS = {
    RecordList.LOANS: (132, 172, None, None, None, 112, 112, 112, 132),
    RecordList.PAYMENTS: (132, 156, None, 172, 112, 112, 124, 112),
}
AMOUNTS = {RecordList.LOANS: {5, 6}, RecordList.PAYMENTS: {4, 5, 6, 7}}
BOLD = {RecordList.LOANS: {1, 2}, RecordList.PAYMENTS: {2, 3, 6}}
HEADINGS = {RecordList.LOANS: s.LOAN_TABLE_COLUMNS, RecordList.PAYMENTS: s.PAYMENT_TABLE_COLUMNS}
SEARCH_PAUSE_MS = 300  # the search runs once typing pauses


def _day(day: date | None) -> str:
    return calc.format_date(day) if day else "–"


def _ks(amount: int | None) -> str:
    return calc.format_ks(amount) if amount is not None else "–"


def loan_cells(loan: Loan) -> tuple[str, ...]:
    return (
        calc.format_date(loan.pawn_date), s.item_label(loan), loan.customer_name, loan.address, loan.description,
        _ks(loan.original_amount), _ks(loan.current_amount), s.STATUS_NAMES[loan.status], _day(loan.done_date),
    )


def payment_cells(t: Transaction) -> tuple[str, ...]:
    lent = t.new_amount if t.type is TxType.PAWN else None
    return (
        calc.format_date(t.business_date), s.TYPE_NAMES[t.type], t.snapshot.customer_name, s.item_label(t.snapshot),
        _ks(t.interest_collected), _ks(t.principal_paid or None), _ks(t.total_paid), _ks(lent),
    )


class RecordsModel(QAbstractTableModel):
    """The rows read so far; the table asks for more (fetchMore) as it is scrolled down."""

    def __init__(self, store: Store):
        super().__init__()
        self.store = store
        self.which = RecordList.LOANS
        self.filters = Filters()
        self.sort = r.NEWEST_FIRST
        self.ordered = True  # how the pages are read (records.in_order)
        self.rows: list[Row] = []
        self.cells: list[tuple[str, ...]] = []
        self.done = True  # every row is read

    def reload(self, which: RecordList, filters: Filters, sort: Sort, ordered: bool) -> None:
        """From the top again, with these filters and this order."""
        self.beginResetModel()
        self.which, self.filters, self.sort, self.ordered = which, filters, sort, ordered
        self.rows, self.cells = [], []
        self._add(self._next_page())
        self.endResetModel()

    def _next_page(self) -> list[Row]:
        after = self.rows[-1].after if self.rows else None
        rows = r.page(self.store.repo, self.which, self.filters, self.sort, after, ordered=self.ordered)
        self.done = len(rows) < r.PAGE
        return rows

    def _add(self, rows: list[Row]) -> None:
        cells = loan_cells if self.which is RecordList.LOANS else payment_cells
        self.rows += rows
        self.cells += [cells(row.record) for row in rows]

    def canFetchMore(self, parent: QModelIndex | QPersistentModelIndex = QModelIndex()) -> bool:
        return not parent.isValid() and not self.done

    def fetchMore(self, parent: QModelIndex | QPersistentModelIndex = QModelIndex()) -> None:
        if parent.isValid() or self.done:
            return
        more = self._next_page()
        if more:
            self.beginInsertRows(QModelIndex(), len(self.rows), len(self.rows) + len(more) - 1)
            self._add(more)
            self.endInsertRows()

    def rowCount(self, parent: QModelIndex | QPersistentModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent: QModelIndex | QPersistentModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(HEADINGS[self.which])

    def data(self, index: QModelIndex | QPersistentModelIndex, role: int = Qt.ItemDataRole.DisplayRole) -> object:
        if not index.isValid():
            return None
        text = self.cells[index.row()][index.column()]
        column = index.column()
        if role in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.ToolTipRole):
            return text
        if role == Qt.ItemDataRole.TextAlignmentRole:
            side = Qt.AlignmentFlag.AlignRight if column in AMOUNTS[self.which] else Qt.AlignmentFlag.AlignLeft
            return side | Qt.AlignmentFlag.AlignVCenter
        if role == Qt.ItemDataRole.ForegroundRole and text == "–":
            return QBrush(QColor(SECONDARY))
        if role == CHIP_ROLE:
            record = self.rows[index.row()].record
            if self.which is RecordList.LOANS and column == 7:
                return STATUS_CHIPS[record.status]
            if self.which is RecordList.PAYMENTS and column == 1:
                return TYPE_CHIPS[record.type]
        return None

    def headerData(self, section: int, orientation: Qt.Orientation, role: int = Qt.ItemDataRole.DisplayRole) -> object:
        if orientation != Qt.Orientation.Horizontal:
            return None
        if role == Qt.ItemDataRole.DisplayRole:
            heading = HEADINGS[self.which][section]
            if section == self.sort.column:  # the order it is sorted in
                return f"{heading}  {'↓' if self.sort.descending else '↑'}"
            return heading
        if role == Qt.ItemDataRole.TextAlignmentRole:
            side = Qt.AlignmentFlag.AlignRight if section in AMOUNTS[self.which] else Qt.AlignmentFlag.AlignLeft
            return side | Qt.AlignmentFlag.AlignVCenter
        return None

    def loan_id(self, row: int) -> int:
        record = self.rows[row].record
        return record.id if isinstance(record, Loan) else record.loan_id


class CellDelegate(QStyledItemDelegate):
    """Names and codes in bold; the Status and Type cells as the app's coloured chips."""

    def __init__(self, view: QTableView):
        super().__init__(view)
        self.view = view

    def initStyleOption(self, option: QStyleOptionViewItem, index: QModelIndex) -> None:
        super().initStyleOption(option, index)
        model = index.model()
        if index.column() in BOLD[model.which]:
            option.font.setWeight(QFont.Weight.DemiBold)

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex) -> None:
        kind = index.data(CHIP_ROLE)
        if kind is None:
            super().paint(painter, option, index)
            return
        item = QStyleOptionViewItem(option)
        self.initStyleOption(item, index)
        item.text = ""
        style = self.view.style()
        style.drawControl(QStyle.ControlElement.CE_ItemViewItem, item, painter, self.view)
        font = QFont(option.font)
        font.setPixelSize(13)
        font.setWeight(QFont.Weight.DemiBold)
        metrics = QFontMetrics(font)
        text = index.data()
        width, height = metrics.horizontalAdvance(text) + 20, metrics.height() + 6
        box = QRectF(option.rect.left() + 14, option.rect.center().y() - height / 2 + 1, width, height)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(Chip.BACKGROUNDS.get(kind, Chip.BACKGROUNDS["neutral"])))
        painter.drawRoundedRect(box, height / 2, height / 2)
        painter.setPen(QColor(TONES.get(kind, SECONDARY)))
        painter.setFont(font)
        painter.drawText(box, Qt.AlignmentFlag.AlignCenter, text)
        painter.restore()


class RecordsView(QWidget):
    """Loans | Payments, the filters, the table, and Export to Excel."""

    open_loan = Signal(int)  # double-click or Enter on a row: that loan's history

    def __init__(self, store: Store):
        super().__init__()
        self.store = store
        self.which = RecordList.LOANS
        self.sort = r.NEWEST_FIRST
        self.choice: Status | TxType | None = None
        self.item_type: ItemType | None = None
        self.special = False  # only the loans with the special rate
        self.found: r.Counts | None = None  # the counts of what the list shows
        self.exported_path: Path | None = None
        self.search_timer = QTimer(self)
        self.search_timer.setSingleShot(True)
        self.search_timer.setInterval(SEARCH_PAUSE_MS)

        page = QVBoxLayout(self)
        page.setContentsMargins(32, 24, 32, 24)
        page.setSpacing(16)
        header = QHBoxLayout()
        header.setSpacing(12)
        heading = QVBoxLayout()
        heading.setSpacing(4)
        title = QHBoxLayout()
        title.setSpacing(16)
        title.addWidget(label(s.HISTORY_TITLE, "pageTitle"))
        self.view_switch = ButtonRow("segment")  # Diary | Table, kept the same as the diary's
        title.addWidget(self.view_switch, 0, Qt.AlignmentFlag.AlignVCenter)
        title.addStretch()
        heading.addLayout(title)
        heading.addWidget(label(s.RECORDS_HINT, "pageHint", wrap=True))
        header.addLayout(heading, 1)
        self.export_button = button(s.EXPORT_EXCEL, "primary", icon="download")
        self.export_button.setProperty("variant", "large")
        header.addWidget(self.export_button, 0, Qt.AlignmentFlag.AlignBottom)
        page.addLayout(header)

        self.notice = Notice("success")  # after Export to Excel, or when the list is too long for it
        self.notice.body.setTextFormat(Qt.TextFormat.RichText)
        keyboard_links(self.notice.body)
        self.notice.body.linkActivated.connect(self._open_export)
        page.addWidget(self.notice)

        card = Card()
        card.body.setSpacing(14)
        top = QHBoxLayout()
        top.setSpacing(12)
        self.lists = ButtonRow("segment")
        self.lists.set_options([(which, s.RECORD_LISTS[which]) for which in RecordList], self.which)
        top.addWidget(self.lists, 0, Qt.AlignmentFlag.AlignBottom)
        top.addSpacing(8)
        self.item_types = ButtonRow("segment")  # All, Normal, Small box, Package, with counts
        top.addLayout(field(s.ITEM_TYPE, self.item_types))
        top.addStretch()
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText(s.RECORDS_SEARCH)
        self.search_input.setClearButtonEnabled(True)
        self.search_input.setFixedWidth(300)
        top.addWidget(self.search_input, 0, Qt.AlignmentFlag.AlignBottom)
        card.body.addLayout(top)

        filters = QHBoxLayout()
        filters.setSpacing(12)
        self.start_input = DateInput(None, today=store.today)
        self.end_input = DateInput(None, today=store.today)
        for caption, box in ((s.DATE_FROM, self.start_input), (s.DATE_TO, self.end_input)):
            box.edit.setPlaceholderText(s.ANY_DATE)
            box.setFixedWidth(196)
            filters.addLayout(field(caption, box))
        self.clear_dates_button = button(s.CLEAR_DATES, "link")
        filters.addWidget(self.clear_dates_button, 0, Qt.AlignmentFlag.AlignBottom)
        filters.addSpacing(8)
        self.choices = ButtonRow("segment")  # Status (loans) or Type (payments), with counts
        filters.addWidget(self.choices, 0, Qt.AlignmentFlag.AlignBottom)
        filters.addSpacing(8)
        self.rates = ButtonRow("segment")  # All rates | Special rate, with counts (Loans only)
        filters.addWidget(self.rates, 0, Qt.AlignmentFlag.AlignBottom)
        filters.addStretch()
        card.body.addLayout(filters)

        self.summary = label("", "secondary", wrap=True)
        card.body.addWidget(self.summary)
        self.model = RecordsModel(store)
        self.table = QTableView()
        self.table.setObjectName("recordsTable")
        self.table.setModel(self.model)
        self.table.setItemDelegate(CellDelegate(self.table))
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setShowGrid(False)
        self.table.setWordWrap(False)
        self.table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.table.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        self.table.verticalHeader().setDefaultSectionSize(ROW_HEIGHT)
        header_view = self.table.horizontalHeader()
        header_view.setSectionsClickable(True)
        header_view.setHighlightSections(False)
        header_view.setFixedHeight(42)
        header_view.setCursor(Qt.CursorShape.PointingHandCursor)
        self.table.setMinimumHeight(ROW_HEIGHT * 4 + 42)
        card.body.addWidget(self.table, 1)
        self.empty = label("", "listEmpty")
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        card.body.addWidget(self.empty)
        page.addWidget(card, 1)

        self.lists.changed.connect(self._list_changed)
        self.choices.changed.connect(self._choice_changed)
        self.item_types.changed.connect(self._item_type_changed)
        self.rates.changed.connect(self._rate_changed)
        self.search_input.textChanged.connect(lambda _: self.search_timer.start())
        self.search_timer.timeout.connect(self.refresh)
        for box in (self.start_input, self.end_input):
            box.picked.connect(self.refresh)
            box.submitted.connect(self.refresh)
            box.edit.editingFinished.connect(self._dates_edited)
        self.clear_dates_button.clicked.connect(self.clear_dates)
        header_view.sectionClicked.connect(self.sort_by)
        self.table.activated.connect(self._row_opened)
        self.table.doubleClicked.connect(self._row_opened)
        self.export_button.clicked.connect(self.export)
        self._dates = (None, None)

    # ------------------------------------------------------------ reading

    def filters(self) -> Filters:
        return Filters(
            self.start_input.value(), self.end_input.value(), self.choice, self.search_input.text(), self.item_type,
            self.special,
        )

    def refresh(self) -> None:
        """Read the list again from the top: the counts, then the first page."""
        self.search_timer.stop()
        filters = self.filters()
        self._dates = (filters.start, filters.end)
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            every_rate = r.counts(self.store.repo, self.which, filters)
            self.found = every_rate.only_special() if self.special else every_rate
            shown = self.found.total(self.choice, self.item_type)
            ordered = r.in_order(self.store.repo, self.which, filters, self.sort, shown)
            self.model.reload(self.which, filters, self.sort, ordered)
        finally:
            QApplication.restoreOverrideCursor()
        choices = self.found.by_choice(self.item_type)
        self.choices.set_options(
            [(None, s.record_choice_label(None, sum(choices.values())))]
            + [(choice, s.record_choice_label(choice, n)) for choice, n in choices.items()],
            self.choice,
        )
        item_types = self.found.by_item_type(self.choice)
        self.item_types.set_options(
            [(None, s.record_item_type_label(None, sum(item_types.values())))]
            + [(item_type, s.record_item_type_label(item_type, n)) for item_type, n in item_types.items()],
            self.item_type,
        )
        self.rates.set_options(
            [
                (False, s.record_rate_label(False, every_rate.total(self.choice, self.item_type))),
                (True, s.record_rate_label(True, every_rate.only_special().total(self.choice, self.item_type))),
            ],
            self.special,
        )
        self.rates.setVisible(self.which is RecordList.LOANS)
        for row in (self.choices, self.item_types, self.rates):
            for widget in row.buttons.values():
                set_prop(widget, "variant", "small")
        self._set_widths()
        self._show_summary(filters)
        shown = self.model.rowCount() > 0
        self.table.setVisible(shown)
        self.empty.setText(s.RECORDS_EMPTY[self.which])
        self.empty.setVisible(not shown)
        self.table.scrollToTop()

    def total(self) -> int:
        return self.found.total(self.choice, self.item_type) if self.found else 0

    def _show_summary(self, filters: Filters) -> None:
        if filters.start and filters.end and filters.start > filters.end:
            self.summary.setText(s.RECORDS_DATES_BACKWARDS)
            return
        column = r.COLUMNS[self.which][self.sort.column]
        if column.key == "item_code":  # by the year and number, so not "A to Z"
            kind = "code"
        else:
            kind = "date" if column.key.endswith("date") else "amount" if column.newest_first else "text"
        direction = s.SORT_DIRECTIONS[kind][self.sort.descending]
        self.summary.setText(s.RECORDS_SORTED.format(
            rows=s.record_rows(self.which, self.total()), column=HEADINGS[self.which][self.sort.column],
            direction=direction,
        ))

    def _set_widths(self) -> None:
        header = self.table.horizontalHeader()
        for column, width in enumerate(WIDTHS[self.which]):
            if width is None:
                header.setSectionResizeMode(column, QHeaderView.ResizeMode.Stretch)
            else:
                header.setSectionResizeMode(column, QHeaderView.ResizeMode.Fixed)
                header.resizeSection(column, width)

    # ------------------------------------------------------------ choosing

    def _list_changed(self, which: RecordList) -> None:
        """Loans | Payments: the other list, newest first, with the same dates and search."""
        self.which, self.sort, self.choice, self.special = which, r.NEWEST_FIRST, None, False
        self.notice.hide()
        self.refresh()

    def _choice_changed(self, choice: Status | TxType | None) -> None:
        self.choice = choice
        self.refresh()

    def _item_type_changed(self, item_type: ItemType | None) -> None:
        self.item_type = item_type
        self.refresh()

    def _rate_changed(self, special: bool) -> None:
        self.special = special
        self.refresh()

    def _dates_edited(self) -> None:
        if (self.start_input.value(), self.end_input.value()) != self._dates:
            self.refresh()

    def clear_dates(self) -> None:
        self.start_input.clear()
        self.end_input.clear()
        self.refresh()

    def sort_by(self, column: int) -> None:
        """A click on a heading: sort by it; a second click turns the order round."""
        if column == self.sort.column:
            self.sort = Sort(column, not self.sort.descending)
        else:
            self.sort = Sort(column, r.COLUMNS[self.which][column].newest_first)
        self.refresh()

    def _row_opened(self, index: QModelIndex) -> None:
        if index.isValid():
            self.open_loan.emit(self.model.loan_id(index.row()))

    # ------------------------------------------------------------ Excel

    def export(self) -> None:
        """Everything the filters show, in the order shown. Too many rows for one Excel
        sheet: say so, and ask for a shorter date range instead."""
        self.refresh()  # the latest records
        total = self.total()
        if total > r.EXPORT_LIMIT:
            self.notice.set(
                s.RECORDS_TOO_MANY_TITLE, "warning", s.RECORDS_TOO_MANY.format(rows=s.record_rows(self.which, total))
            )
            return
        sample = self.store.repo.is_sample()
        suggested = default_export_folder(self.store.repo) / s.records_file_name(self.which, self.store.today(), sample)
        chosen, _ = QFileDialog.getSaveFileName(self, s.EXPORT_TITLE, str(suggested), s.EXPORT_FILE_TYPE)
        if not chosen:
            return
        path = Path(chosen)
        if path.suffix.lower() != ".xlsx":
            path = path.with_name(path.name + ".xlsx")
        filters = self.filters()
        progress = QProgressDialog(s.EXPORTING.format(n=f"{total:,}"), s.CANCEL, 0, max(total, 1), self)
        progress.setWindowModality(Qt.WindowModality.WindowModal)
        progress.setMinimumDuration(800)  # only for a long list

        def written(n: int) -> bool:
            progress.setValue(n)
            return not progress.wasCanceled()

        try:
            export.write_records(
                path, self.which, r.every_row(self.store.repo, self.which, filters, self.sort, self.model.ordered),
                filters=s.records_filter_text(
                    filters.start, filters.end, filters.choice, filters.text, filters.item_type, filters.special,
                ),
                sample=sample, now=datetime.now(), progress=written,
            )
        except export.ExportCancelled:
            self.notice.set(s.EXPORT_CANCELLED, "info")
            return
        except OSError as error:
            log.error("Could not export the %s list to %s", self.which, path, exc_info=True)
            self.notice.set(s.EXPORT_FAILED, "danger", s.EXPORT_FAILED_BODY.format(reason=error.strerror or error))
            return
        finally:
            progress.close()
        log.info("Exported %s %s to %s", total, self.which, path)
        self.store.repo.remember("export_folder", str(path.parent))
        self.exported_path = path
        link = f'<a href="open" style="{LINK_STYLE}">{escape(s.OPEN_FILE)}</a>'
        self.notice.set(s.EXPORTED, "success", f"{escape(str(path))} · {link}")

    def _open_export(self, href: str) -> None:
        if href == "open" and self.exported_path:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.exported_path)))
