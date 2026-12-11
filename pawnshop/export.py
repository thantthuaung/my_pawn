# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""Excel export (spec 6.5): the day's report and the full loan list, in one file.

"Counter report": the Counter's figures, and every payment of the day with a totals
row. "Entry report": the new loans' figures, and the loans with that pawn date, by
item number, with a totals row. "Forfeits": the two forfeit lists. (No day summary:
removed 16 Nov 2026, as on screen.) Each is set up to print on one page width. "All loans": every loan,
with filters on the heading row.
Also History's day or search (write_history), and its Table view (write_records).

Amounts and dates are real Excel numbers and dates (not text), so they can be
added up and sorted in Excel. Every sheet ends with the app's credit line. No
ID card number is ever written. No Qt here.
"""
from __future__ import annotations

import os
import re
from collections import defaultdict
from collections.abc import Callable, Iterable, Sequence
from datetime import date, datetime
from decimal import Decimal
from functools import cache
from pathlib import Path

from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.cell.rich_text import CellRichText, TextBlock
from openpyxl.cell.text import InlineFont
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

from pawnshop import calc
from pawnshop.history import Event, EventKind
from pawnshop.records import Record, RecordList, lent
from pawnshop.reports import DayReport
from pawnshop.repo import ItemType, Loan, Payment, Status, Transaction, TxType
from pawnshop.ui import strings as s

MONEY = "#,##0"
MONEY_CENTS = "#,##0.00"
SIGNED = '+#,##0;"−"#,##0;"–"'
SIGNED_CENTS = '+#,##0.00;"−"#,##0.00;"–"'
DATE = "d mmm yyyy"
BOLD = Font(bold=True)
TITLE = Font(bold=True, size=16)
HEADING = Font(bold=True, size=13)
WARNING = Font(bold=True, color="B42318")
GREY = Font(color="566070")
STRUCK = Font(strike=True, color="7A8495")  # a payment cancelled on the wrong loan (spec 3.15): kept, crossed out
HEAD_FILL = PatternFill("solid", fgColor="F6F7F9")
TOTAL_BORDER = Border(top=Side(style="medium", color="9AA3B2"))
MAX_WIDTH = 60
# A late receipt (spec 6.4): "Late" under its item number, bold and orange, as on screen.
LATE_FONT = InlineFont(b=True, color="7A3A05")
MIDDLE = Alignment(vertical="center")
TWO_LINES = Alignment(vertical="center", wrap_text=True)
TWO_LINE_HEIGHT = 30  # points
# Burmese (28 Nov 2026): an Excel file can't bring a font with it, and for Burmese letters in a
# cell of Excel's own font (Calibri, which has none) Excel picks a font of the PC's; the shop
# laptop has Zawgyi-One and many older Burmese fonts. A cell with Burmese names Pyidaungsu, the
# Unicode font installed there (on a PC without it, Excel picks its own Burmese font, as before).
EXCEL_BURMESE_FONT = "Pyidaungsu"
BURMESE_LETTERS = re.compile("[\u1000-\u109f\ua9e0-\ua9ff\uaa60-\uaa7f]")


def write_report(path: Path, report: DayReport, loans: Sequence[Loan], *, sample: bool, now: datetime) -> None:
    """Write the workbook. It is saved under another name first and then put in
    place, so a failed save never leaves half a file (and an open file in Excel
    on Windows gives a PermissionError instead of being overwritten)."""
    book = Workbook()
    _counter_sheet(_Sheet(book.active, s.XL_COUNTER_SHEET), report, sample, now)
    _entry_sheet(_Sheet(book.create_sheet(s.XL_ENTRY_SHEET), s.XL_ENTRY_SHEET), report, sample, now)
    _forfeits_sheet(_Sheet(book.create_sheet(s.XL_FORFEITS_SHEET), s.XL_FORFEITS_SHEET), report, sample, now)
    _loans_sheet(_Sheet(book.create_sheet(s.XL_LOANS_SHEET), s.XL_LOANS_SHEET), loans, report.today)
    _save(book, path)


def write_history(
    path: Path, day: date | None, events: Sequence[Event], *, sample: bool, now: datetime, search: str = ""
) -> None:
    """The History tab's day: every event in time order, one row each (a Night entry
    save has a row, then one for each loan). With `day` None, the All days search for
    `search`, newest first, with dates. Saved like write_report."""
    book = Workbook()
    _history_sheet(_Sheet(book.active, s.XL_HISTORY_SHEET), day, events, sample, now, search)
    _save(book, path)


def _save(book: Workbook, path: Path) -> None:
    temporary = path.with_name(path.name + ".part")
    try:
        book.save(temporary)
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def _discard(book: Workbook, path: Path) -> None:
    """A cancelled export: saved and deleted at once, so the rows already written
    (kept in a temporary file until the workbook is saved) go too."""
    temporary = path.with_name(path.name + ".part")
    try:
        book.save(temporary)
    finally:
        temporary.unlink(missing_ok=True)


def _credit(out: _Sheet) -> None:
    """The last line of every sheet: who made the app."""
    out.gap()
    out.line([s.XL_CREDIT], font=GREY, fit=0)


class _Sheet:
    """Writes rows from the top down and widens each column to fit what is in it."""

    def __init__(self, sheet: Worksheet, title: str):
        self.sheet = sheet
        sheet.title = title
        self.next_row = 1
        self.widths: dict[int, int] = defaultdict(lambda: 8)

    def line(
        self,
        values: Sequence[object],
        font: Font | None = None,
        formats: dict[int, str] | None = None,
        fill: PatternFill | None = None,
        border: Border | None = None,
        fit: int | None = None,
        alignment: Alignment | None = None,
    ) -> int:
        """One row. `formats`: number format by column (0 = first). The columns are
        widened to fit it, or only the first `fit` of them (0 for none: a title)."""
        row = self.next_row
        for column, value in enumerate(values, 1):
            cell = self.sheet.cell(row=row, column=column, value=value)
            cell_font = font_for(value, font)
            if cell_font:
                cell.font = cell_font
            if fill:
                cell.fill = fill
            if border:
                cell.border = border
            if alignment:
                cell.alignment = alignment
            number_format = (formats or {}).get(column - 1) or _default_format(value)
            if number_format:
                cell.number_format = number_format
            if fit is None or column <= fit:
                self.widths[column] = max(self.widths[column], min(_shown_length(value) + 3, MAX_WIDTH))
        self.next_row += 1
        return row

    def gap(self) -> None:
        self.next_row += 1

    def heading_row(self, headings: Sequence[str]) -> None:
        self.line(headings, font=BOLD, fill=HEAD_FILL)

    def finish(self) -> None:
        for column, width in self.widths.items():
            self.sheet.column_dimensions[get_column_letter(column)].width = width


def font_for(value: object, font: Font | None) -> Font | None:
    """A cell's font: `font`, or for text with Burmese letters the same in EXCEL_BURMESE_FONT."""
    if isinstance(value, (str, CellRichText)) and BURMESE_LETTERS.search(str(value)):
        return _in_burmese_font(font or Font())
    return font


@cache
def _in_burmese_font(font: Font) -> Font:
    return Font(name=EXCEL_BURMESE_FONT, sz=font.sz, b=font.b, i=font.i, strike=font.strike, color=font.color,
                u=font.u)


def _default_format(value: object) -> str | None:
    if isinstance(value, date):
        return DATE
    if isinstance(value, Decimal) and value != value.to_integral_value():
        return MONEY_CENTS
    if isinstance(value, (int, Decimal)) and not isinstance(value, bool):
        return MONEY
    return None


def _shown_length(value: object) -> int:
    if value is None:
        return 0
    if isinstance(value, CellRichText):  # lines one under the other: the longest
        return max(len(line) for line in str(value).split("\n"))
    if isinstance(value, date):
        return 11
    if isinstance(value, (int, Decimal)):
        return len(f"{value:,}") + 1
    return len(str(value))


def _signed_format(value: Decimal) -> str:
    return SIGNED if value == value.to_integral_value() else SIGNED_CENTS


def _rate(rate: Decimal | None) -> tuple[Decimal | None, str]:
    """3 -> 0.03 shown as 3%; 2.5 -> 0.025 shown as 2.5%."""
    if rate is None:
        return None, "General"
    return rate / 100, "0%" if rate == rate.to_integral_value() else "0.0%"


def _months(months: Decimal | None) -> tuple[Decimal | None, str]:
    if months is None:
        return None, "General"
    return months, "0" if months == months.to_integral_value() else "0.0"


# ------------------------------------------------------------ day report


def _report_top(out: _Sheet, report: DayReport, sample: bool, now: datetime) -> None:
    """Each report sheet starts the same: its title and day, when it was exported, and
    the note that only loans in the app count, so it can be printed on its own."""
    out.line([s.XL_TITLE.format(report=out.sheet.title, date=s.long_date(report.day))], font=TITLE, fit=0)
    if sample:
        out.line([s.XL_SAMPLE], font=WARNING, fit=0)
    out.line([s.XL_EXPORTED.format(when=f"{calc.format_date(now.date())} {now:%H:%M}")], font=GREY, fit=0)
    out.line([s.app_only_note(report.go_live)], font=GREY, fit=0)
    out.gap()


def _print_setup(out: _Sheet) -> None:
    out.finish()
    setup = out.sheet.page_setup
    setup.orientation = "landscape"
    setup.fitToWidth, setup.fitToHeight = 1, 0
    out.sheet.sheet_properties.pageSetUpPr.fitToPage = True


def _counter_sheet(out: _Sheet, report: DayReport, sample: bool, now: datetime) -> None:
    _report_top(out, report, sample, now)
    totals = report.totals
    out.line([s.XL_SUMMARY], font=HEADING, fit=0)
    out.line([s.TILE_INTEREST, totals.interest, s.interest_detail(totals.count, totals.rounding)], fit=2)
    out.line([s.XL_NET_ROUNDING, totals.rounding], formats={1: _signed_format(totals.rounding)}, fit=2)
    loan_detail = s.loan_detail(report.count(TxType.REDEEM), report.count(TxType.PARTIAL))
    out.line([s.TILE_LOAN, totals.loan_paid, loan_detail], fit=2)
    out.line([s.TILE_TOTAL, totals.total, s.TILE_TOTAL_DETAIL], fit=2)
    out.line([s.TILE_GIVEN, totals.money_given, s.ENGLISH.TILE_GIVEN_DETAIL.format(n=report.count(TxType.ADD_MONEY))], fit=2)
    out.line([s.NET_CASH, totals.net_cash, s.NET_CASH_TEXT.format(
        total=calc.format_ks(totals.total), given=calc.format_ks(totals.money_given),
    )], font=BOLD, fit=2)
    out.gap()

    out.line([s.XL_PAYMENTS], font=HEADING, fit=0)
    out.heading_row(s.XL_PAYMENT_COLUMNS)
    for payment in report.payments:
        _payment_line(out, payment)
    if report.payments:
        out.line(
            [f"{s.XL_TOTAL} · {s.payments_count(totals.count)}", None, None, None, totals.interest,
             totals.rounding, totals.loan_paid, totals.money_given, totals.total],
            font=BOLD, border=TOTAL_BORDER, formats={5: _signed_format(totals.rounding)},
        )
    else:
        out.line([s.NO_PAYMENTS], font=GREY)
    _credit(out)
    _print_setup(out)


def _entry_sheet(out: _Sheet, report: DayReport, sample: bool, now: datetime) -> None:
    _report_top(out, report, sample, now)
    out.line([s.XL_SUMMARY], font=HEADING, fit=0)
    out.line([s.TILE_NEW_LOAN_COUNT, len(report.new_loans)], formats={1: "0"}, fit=2)
    out.line([s.TILE_MONEY_LENT, report.money_lent], fit=2)
    for item_type in ItemType:
        out.line([s.ENGLISH.ITEM_TYPE_NAMES[item_type], report.count_of_type(item_type)], formats={1: "0"}, fit=2)
    out.line([s.TILE_SPECIAL, report.special_count], formats={1: "0"}, fit=2)
    out.gap()

    out.line([s.ENTRY_REPORT], font=HEADING, fit=0)
    out.heading_row(s.XL_ENTRY_COLUMNS)
    for entry in report.new_loans:  # by item number; the rate as it was on the pawn day
        loan = entry.loan
        rate, rate_format = _rate(entry.rate)
        item = CellRichText(s.item_label_en(loan), "\n", TextBlock(LATE_FONT, s.LATE)) if entry.late else s.item_label_en(loan)
        row = out.line(
            [item, loan.customer_name, loan.address, loan.original_amount, rate,
             s.XL_YES if entry.special_rate else None, loan.description],
            formats={4: rate_format}, alignment=MIDDLE if entry.late else None,
        )
        if entry.late:  # typed in late: "Late" under the item number, as on screen
            out.sheet.cell(row=row, column=1).alignment = TWO_LINES
            out.sheet.row_dimensions[row].height = TWO_LINE_HEIGHT
    if report.new_loans:
        out.line(
            [s.XL_LOANS_TOTAL.format(loans=s.loans_count(len(report.new_loans))), None, None, report.money_lent],
            font=BOLD, border=TOTAL_BORDER,
        )
    else:
        out.line([s.NO_ENTRIES], font=GREY)
    _credit(out)
    _print_setup(out)


def _forfeits_sheet(out: _Sheet, report: DayReport, sample: bool, now: datetime) -> None:
    _report_top(out, report, sample, now)
    out.line([s.FORFEIT_SOON_TITLE], font=HEADING, fit=0)
    out.line([s.FORFEIT_FROM_TODAY.format(today=calc.format_date(report.today))], font=GREY, fit=0)
    out.heading_row(s.XL_FORFEIT_SOON_COLUMNS)
    for loan in report.forfeit_soon:
        days = (loan.forfeitable_from - report.today).days
        out.line([loan.customer_name, s.item_label_en(loan), loan.current_amount, loan.forfeit_from_date,
                  loan.forfeit_date, loan.forfeitable_from, days], formats={6: "0"})
    if not report.forfeit_soon:
        out.line([s.XL_NOTHING], font=GREY)
    out.gap()

    out.line([s.PAST_FORFEIT_TITLE], font=HEADING, fit=0)
    out.heading_row(s.XL_PAST_FORFEIT_COLUMNS)
    for loan in report.past_forfeit:
        days = (report.today - loan.forfeit_date).days
        out.line([loan.customer_name, s.item_label_en(loan), loan.current_amount, loan.forfeit_from_date,
                  loan.forfeit_date, days], formats={5: "0"})
    if not report.past_forfeit:
        out.line([s.XL_NOTHING], font=GREY)
    _credit(out)
    _print_setup(out)


def _payment_line(out: _Sheet, payment: Payment) -> None:
    t = payment.transaction
    rounding = t.rounding_diff if t.rounding_diff is not None else Decimal(0)
    rate, rate_format = _rate(t.rate_used)
    months, months_format = _months(t.months_paid)
    out.line(
        [
            s.ENGLISH.TYPE_NAMES[t.type], payment.customer_name, s.item_label_en(payment), t.interest_exact,
            t.interest_collected, rounding, t.principal_paid, t.money_given, t.total_paid, months, rate,
            t.new_amount, t.new_start_date, t.note,
        ],
        formats={5: _signed_format(rounding), 9: months_format, 10: rate_format},
        font=STRUCK if t.cancelled else None,
    )
    if t.cancelled:  # when and why, under it, not crossed out (it is in no total)
        out.line([s.CANCELLED_CHIP, s.cancelled_line(t.cancelled_at, t.cancel_reason)], font=GREY)
    if t.on_paper:  # stage 6: taken on paper, entered later
        out.line([s.PAPER_CHIP, s.paper_line(t)], font=GREY)


# ------------------------------------------------------------ history

TIME = "h:mm AM/PM"
DATE_TIME = "d mmm yyyy h:mm AM/PM"


def _history_sheet(
    out: _Sheet, day: date | None, events: Sequence[Event], sample: bool, now: datetime, search: str
) -> None:
    title = s.XL_HISTORY_TITLE.format(date=s.long_date(day)) if day else s.XL_HISTORY_SEARCH_TITLE.format(text=search)
    out.line([title], font=TITLE, fit=0)
    if sample:
        out.line([s.XL_SAMPLE], font=WARNING, fit=0)
    out.line([s.XL_EXPORTED.format(when=f"{calc.format_date(now.date())} {now:%H:%M}")], font=GREY, fit=0)
    out.line([s.HISTORY_NAMES_AS_THEN], font=GREY, fit=0)
    out.gap()
    out.heading_row(s.XL_HISTORY_COLUMNS)
    heading = out.next_row - 1
    for event in events:
        if event.kind is EventKind.NIGHT_ENTRY:
            out.line(
                [event.at, s.ENGLISH.EVENT_NAMES[event.kind], s.loans_count(len(event.loans)), *[None] * 10, event.lent],
                font=BOLD, formats={0: TIME if day else DATE_TIME},
            )
            for loan in event.loans:
                _history_line(out, loan, day)
        else:
            _history_line(out, event, day)
    if not events:
        out.line([s.NO_EVENTS if day else s.NOTHING_FOUND], font=GREY)
    _credit(out)
    out.finish()
    out.sheet.freeze_panes = f"A{heading + 1}"
    setup = out.sheet.page_setup
    setup.orientation = "landscape"
    setup.fitToWidth, setup.fitToHeight = 1, 0
    out.sheet.sheet_properties.pageSetUpPr.fitToPage = True


def _history_line(out: _Sheet, event: Event, day: date | None) -> None:
    snapshot, t = event.snapshot, event.transaction
    # A lost receipt's "redeemed" step has its redeem too, but the money is on the redeem's own row.
    money = event.kind in (EventKind.REDEEM, EventKind.RENEW, EventKind.PARTIAL, EventKind.ADD_MONEY)
    rounding = (t.rounding_diff or Decimal(0)) if money and t.interest_collected is not None else None
    months, months_format = _months(t.months_paid if money else None)
    receipt = event.receipt.number if event.receipt else None
    if event.kind is EventKind.ADMIN:
        changes = [s.change_text(c.what, c.old_value, c.new_value) for c in event.changes]
        reason = s.history_reason(changes, event.reason)
        details = "; ".join(changes) + (f" · {reason}" if reason else "")
    elif event.kind is EventKind.GIVEN_BACK:
        details = s.HISTORY_GIVEN_BACK.format(
            n=receipt, day=s.receipt_day(event.receipt.day, day or event.at.date()),
            line=calc.paper_line(t.new_start_date, t.new_amount),
        )
    elif event.kind is EventKind.LOST:
        details = s.lost_event_text(event, s.IdNumber.NONE)  # never an ID number in Excel
    elif event.kind is EventKind.ADD_MONEY:
        details = " · ".join(s.add_money_lines(t, None))
    elif event.case is not None:
        details = s.HISTORY_NO_RECEIPT.format(number=event.case.number)
    else:
        details = event.reason
    if money and t.note:  # staff's note on the payment (11 Dec 2026)
        details = " · ".join(filter(None, [details, s.NOTE_LINE.format(note=t.note)]))
    if snapshot is None and event.kind is EventKind.LOST:  # no loan linked yet: who reported it
        name, address = event.case.customer_name, event.case.address
    else:
        name = snapshot.customer_name if snapshot else s.HISTORY_SETTINGS
        address = snapshot.address if snapshot else None
    out.line(
        [
            event.at if event.kind is not EventKind.PAWN else None,
            ("  " if event.kind is EventKind.PAWN else "") + s.ENGLISH.EVENT_NAMES[event.kind],
            name,
            s.item_label_en(snapshot) if snapshot else None,
            address,
            snapshot.first_line_date if snapshot else None,
            snapshot.first_line_amount if snapshot else None,
            months,
            t.interest_exact if money else None,
            t.interest_collected if money else None,
            rounding,
            (t.principal_paid or None) if money else None,
            t.total_paid if money else None,
            event.lent if event.kind is EventKind.PAWN else t.money_given if event.kind is EventKind.ADD_MONEY else None,
            t.new_amount if money and t.type in (TxType.PARTIAL, TxType.ADD_MONEY) else None,
            t.new_start_date if money and t.type is not TxType.REDEEM else None,
            receipt,
            details,
        ],
        formats={0: TIME if day else DATE_TIME, 7: months_format, 10: _signed_format(rounding or Decimal(0)), 16: "0"},
        font=STRUCK if money and t.cancelled else None,
    )
    if money and t.cancelled:  # spec 3.15: when and why, under it
        out.line([None, s.CANCELLED_CHIP, None, None, None, None, None, None, None, None, None, None, None, None, None,
                  None, None, s.cancelled_line(t.cancelled_at, t.cancel_reason)], font=GREY)
    if money and t.on_paper:  # stage 6: taken on paper, entered later
        out.line([None, s.PAPER_CHIP, None, None, None, None, None, None, None, None, None, None, None, None, None,
                  None, None, s.paper_line(t)], font=GREY)


# ------------------------------------------------------------ all loans


def _loans_sheet(out: _Sheet, loans: Sequence[Loan], today: date) -> None:
    out.heading_row(s.XL_LOAN_COLUMNS)
    for loan in sorted(loans, key=lambda loan: (loan.pawn_date, loan.id)):
        values, formats = _loan_values(loan)
        out.line(values, formats=formats)
    out.sheet.auto_filter.ref = out.sheet.dimensions  # the loans only, not the credit under them
    _credit(out)
    out.finish()
    out.sheet.freeze_panes = "A2"


def _loan_values(loan: Loan) -> tuple[list[object], dict[int, str]]:
    """One loan's row (XL_LOAN_COLUMNS), and the number formats that differ from the usual."""
    rate, rate_format = _rate(loan.current_rate)
    values = [
        s.item_label_en(loan), loan.customer_name, loan.address, loan.description, loan.pawn_date,
        loan.original_amount, loan.current_amount, rate, loan.current_start_date,
        loan.forfeit_date if loan.status is Status.ACTIVE else None,  # only active loans forfeit
        s.XL_STATUS[loan.status], loan.done_date,
        s.XL_YES if loan.has_open_job else None, s.xl_case(loan),
    ]
    return values, {7: rate_format}


def _payment_values(t: Transaction) -> tuple[list[object], dict[int, str]]:
    """One payment's row (XL_PAYMENT_TABLE_COLUMNS): a pawn, redeem, renew, partial payment or forfeit."""
    snapshot = t.snapshot
    money = t.type in (TxType.REDEEM, TxType.RENEW, TxType.PARTIAL, TxType.ADD_MONEY)
    rounding = (t.rounding_diff or Decimal(0)) if money and t.interest_collected is not None else None
    months, months_format = _months(t.months_paid)
    rate, rate_format = _rate(t.rate_used)
    values = [
        t.business_date, datetime.fromisoformat(t.created_at), s.ENGLISH.TYPE_NAMES[t.type], snapshot.customer_name,
        s.item_label_en(snapshot), snapshot.address, snapshot.first_line_date, snapshot.first_line_amount, months, rate,
        t.interest_exact, t.interest_collected, rounding, (t.principal_paid or None) if money else None,
        t.total_paid, lent(t),
        t.new_amount if t.type in (TxType.PARTIAL, TxType.ADD_MONEY) else None,
        t.new_start_date if t.type in (TxType.RENEW, TxType.PARTIAL, TxType.ADD_MONEY) else None,
        " · ".join(filter(None, [s.cancelled_line(t.cancelled_at, t.cancel_reason) if t.cancelled else None, t.note])) or None,
    ]
    formats = {1: DATE_TIME, 8: months_format, 9: rate_format, 12: _signed_format(rounding or Decimal(0))}
    return values, formats


# ------------------------------------------------------------ History's Table view

RECORD_WIDTHS = {  # Excel column widths: one sheet can have a million rows, so not measured
    RecordList.LOANS: (20, 26, 34, 26, 12, 15, 15, 7, 13, 12, 10, 12, 10, 26),
    RecordList.PAYMENTS: (12, 19, 16, 26, 20, 34, 13, 14, 8, 7, 13, 11, 10, 12, 14, 12, 12, 13, 30),
}


class ExportCancelled(Exception):
    """Cancel was pressed while the rows were being written."""


def write_records(
    path: Path,
    which: RecordList,
    records: Iterable[Record],
    *,
    filters: str,
    sample: bool,
    now: datetime,
    progress: Callable[[int], bool] | None = None,
) -> int:
    """The Table view's list, as filtered and sorted (`filters`: what it was filtered by, in
    words). Written a row at a time, so a list of any length takes little memory.
    `progress` is told how many rows are written so far, now and then; when it returns
    False the export stops (ExportCancelled) and no file is left. Returns the rows written."""
    book = Workbook(write_only=True)
    sheet = book.create_sheet(s.XL_RECORDS_SHEETS[which])
    headings = s.XL_LOAN_COLUMNS if which is RecordList.LOANS else s.XL_PAYMENT_TABLE_COLUMNS
    for column, width in enumerate(RECORD_WIDTHS[which], 1):
        sheet.column_dimensions[get_column_letter(column)].width = width
    # The heading row: under the title, the sample warning, the export time, the
    # filters and (payments) the note on names, and a gap. Set before the first row,
    # as a sheet written a row at a time starts with it.
    heading = 5 + sample + (which is RecordList.PAYMENTS)
    sheet.freeze_panes = f"A{heading + 1}"
    rows = 0

    def line(values: Sequence[object], font: Font | None = None, formats: dict[int, str] | None = None,
             fill: PatternFill | None = None) -> None:
        nonlocal rows
        cells = []
        for column, value in enumerate(values):
            cell = WriteOnlyCell(sheet, value=value)
            number_format = (formats or {}).get(column) or _default_format(value)
            if number_format:
                cell.number_format = number_format
            cell_font = font_for(value, font)
            if cell_font:
                cell.font = cell_font
            if fill:
                cell.fill = fill
            cells.append(cell)
        sheet.append(cells)
        rows += 1

    line([s.XL_RECORDS_TITLES[which]], font=TITLE)
    if sample:
        line([s.XL_SAMPLE], font=WARNING)
    line([s.XL_EXPORTED.format(when=f"{calc.format_date(now.date())} {now:%H:%M}")], font=GREY)
    line([filters], font=GREY)
    if which is RecordList.PAYMENTS:
        line([s.HISTORY_NAMES_AS_THEN], font=GREY)
    line([])
    line(headings, font=BOLD, fill=HEAD_FILL)
    values_of = _loan_values if which is RecordList.LOANS else _payment_values
    for record in records:
        values, formats = values_of(record)
        line(values, formats=formats)
        if progress is not None and (rows - heading) % 2000 == 0 and not progress(rows - heading):
            _discard(book, path)
            raise ExportCancelled
    written = rows - heading
    sheet.auto_filter.ref = f"A{heading}:{get_column_letter(len(headings))}{rows}"
    line([])
    line([s.XL_CREDIT], font=GREY)
    setup = sheet.page_setup
    setup.orientation = "landscape"
    setup.fitToWidth, setup.fitToHeight = 1, 0
    sheet.sheet_properties.pageSetUpPr.fitToPage = True
    _save(book, path)
    return written
