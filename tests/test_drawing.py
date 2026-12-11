# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""Drawing (11 Dec 2026). On the shop laptop, History → Table → Payments with an Add money
payment opened the error message again and again: the table's chips had no Add money, and every
repaint failed again. Now every screen is really drawn here with a record of every kind, and an
error while drawing shows the message once, then is only written to the log; the cell that
failed is left empty and the rest of the app keeps working."""
import inspect
import logging
import sys
from datetime import date, timedelta
from itertools import cycle

import pytest
from PySide6.QtCore import QRect
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QMessageBox, QStyle, QStyleOptionViewItem

from helpers import PASSWORD, TODAY
from pawnshop import app as app_module
from pawnshop.records import RecordList
from pawnshop.repo import ItemType, NewLoan, Status, TxType
from pawnshop.ui import drawing
from pawnshop.ui import records as records_screen
from pawnshop.ui.fast_table import ChipCell, FastTable, Row, Text
from pawnshop.ui import strings as s

LOANS, PAYMENTS = RecordList.LOANS, RecordList.PAYMENTS
REPORTS, HISTORY = 2, 4  # the tabs
PAPER = TODAY - timedelta(days=3)  # the PC was off: one payment taken on paper
NAMES = ("U Mya", "Daw Hla Hla", "ဒေါ်ခင်မာ", "Ko Zaw Lin", "ဦးအောင်ကျော်", "Daw Mya")


def message_shown(shown):
    """Counts the message instead of showing it, and says if it came while drawing (a modal box
    there draws the table again, and the error came back: the shop laptop's loop)."""
    painting = {"paint", "paintEvent", "_paint_row", "_paint_cell", "grab", "repaint"}
    return lambda: shown.append("while drawing" if painting & {f.function for f in inspect.stack()} else "the message")


def every_kind(repo):
    """A loan of every item type and every status, and a payment of every type, one of them
    cancelled and one taken on paper. Gives the loans, W-1 … W-6 and F-1."""
    loans = repo.add_loans([
        NewLoan(date(2026, 9, 10), f"W-{i}", name, "No. 12, Bogyoke Road", 300_000 + 50_000 * i, "Gold ring", kind)
        for i, (name, kind) in enumerate(zip(NAMES, cycle(ItemType)), start=1)
    ] + [NewLoan(date(2025, 9, 1), "F-1", "U Tun Tun", "Thaketa", 200_000, "Gold chain")])
    w1, w2, w3, w4, w5, w6, f1 = loans
    repo.redeem(w1.id, today=TODAY, expected_total=repo.quote_redeem(w1, TODAY).total)
    repo.renew(w2.id, today=TODAY, months_paid=1, expected_total=repo.quote_renew(w2, TODAY, 1).total)
    repo.partial_payment(w3.id, today=TODAY, principal_paid=100_000,
                         expected_total=repo.quote_partial(w3, TODAY, 100_000).total)
    repo.add_money(w4.id, today=TODAY, added=100_000, pay_now=True,
                   expected_total=repo.quote_add_money(w4, TODAY, 100_000, True).total)
    wrong = repo.renew(w5.id, today=TODAY, months_paid=1, expected_total=repo.quote_renew(w5, TODAY, 1).total)
    repo.cancel_payment(wrong.transaction.id, today=TODAY, reason="Wrong receipt")
    ok = repo.allow_paper_day(PAPER, today=TODAY, by="the password on the PC")
    repo.paper_payment(w6.id, TxType.REDEEM, day=PAPER, today=TODAY,
                       written_total=repo.quote_redeem(w6, PAPER).total, ok=ok)
    repo.forfeit_loans([f1.id], today=TODAY)
    assert {loan.status for loan in repo.all_loans()} == set(Status)
    assert {loan.item_type for loan in repo.all_loans()} == set(ItemType)
    assert {row[0] for row in repo.conn.execute("SELECT type FROM transactions")} == {t.value for t in TxType}
    return loans


def open_table(shop, which):
    """History's Table, tall enough for every row of these tests at once."""
    shop.window.resize(shop.window.width(), 1500)
    history = shop.open_tab(HISTORY)
    history.view_switch.buttons[True].click()
    shop.settle()
    view = history.records
    view.lists.buttons[which].click()
    shop.settle()
    return view


def cell_image(view, row, column, background_only=False):
    """One cell drawn by the table's own delegate (or only its background, as the style draws it)."""
    image = QImage(320, 40, QImage.Format.Format_ARGB32)
    image.fill(QColor("#FFFFFF"))
    painter = QPainter(image)
    option = QStyleOptionViewItem()
    option.rect = QRect(0, 0, 320, 40)
    index = view.model.index(row, column)
    if background_only:
        view.delegate.initStyleOption(option, index)
        option.text = ""
        view.table.style().drawControl(QStyle.ControlElement.CE_ItemViewItem, option, painter, view.table)
    else:
        view.delegate.paint(painter, option, index)
    assert painter.end()
    return image


def draw_every_cell(view):
    """Every cell, on screen or not, then the whole table as it shows."""
    for row in range(view.model.rowCount()):
        for column in range(view.model.columnCount()):
            cell_image(view, row, column)
    view.grab()


def type_cells(view):
    return [view.model.cell(view.model.index(row, 1)) for row in range(view.model.rowCount())]


def row_of(view, text):
    return type_cells(view).index(text)


# ============================================================== every kind, really drawn


def test_history_table_draws_a_payment_of_every_type_and_a_loan_of_every_status(shop):
    every_kind(shop.repo)
    view = open_table(shop, LOANS)
    model = view.model
    statuses = {model.cell(model.index(row, 7)) for row in range(model.rowCount())}
    assert statuses == {s.STATUS_NAMES[status] for status in Status}
    draw_every_cell(view)

    view = open_table(shop, PAYMENTS)
    kinds = type_cells(view)
    assert {kind.split(" · ")[0] for kind in kinds} == {s.TYPE_NAMES[t] for t in TxType}
    assert f"{s.TYPE_NAMES[TxType.RENEW]} · {s.CANCELLED_CHIP}" in kinds
    assert f"{s.TYPE_NAMES[TxType.REDEEM]} · {s.PAPER_CHIP}" in kinds
    draw_every_cell(view)
    for row in range(view.model.rowCount()):  # every type's chip is drawn: never only its background
        assert cell_image(view, row, 1) != cell_image(view, row, 1, background_only=True)
    assert list(drawing.ERRORS) == []


def test_the_diary_reports_and_the_other_screens_draw_every_kind(shop):
    every_kind(shop.repo)
    history = shop.open_tab(HISTORY)
    for day in (TODAY, PAPER):
        history.set_day(day)
        shop.settle()
        assert history.table.rows
        history.table.grab()
        history.grab()
    reports = shop.open_tab(REPORTS)
    reports.interest_tile.eye.click()  # every figure shown (the boss's OK)
    reports.ask_password_box.setText(PASSWORD)
    reports.ask_yes_button.click()
    for day in (TODAY, PAPER):
        reports.set_day(day)
        shop.settle()
        assert reports.table.rows
        reports.table.grab()
        reports.grab()
    shop.window.grab()
    shop.boss.grab()
    shop.window.customer_screen.grab()
    assert list(drawing.ERRORS) == []


# ============================================================== an error while drawing


@pytest.fixture
def no_add_money_chip(monkeypatch):
    """The shop laptop's crash, put back on purpose: the History table's chips without Add money."""
    chips = dict(records_screen.TYPE_CHIPS)
    del chips[TxType.ADD_MONEY]
    monkeypatch.setattr(records_screen, "TYPE_CHIPS", chips)
    yield
    drawing.forget()  # caught on purpose: not this test's failure (conftest)


def test_an_error_while_drawing_shows_the_message_once_then_only_the_log(shop, monkeypatch, caplog, no_add_money_chip):
    every_kind(shop.repo)
    shown = []
    monkeypatch.setattr(drawing, "show_message", message_shown(shown))
    with caplog.at_level(logging.ERROR, logger="pawnshop"):
        view = open_table(shop, PAYMENTS)
        for _ in range(5):  # the repaints that opened the message again each time
            view.grab()
            shop.settle()
        view.table.viewport().repaint()
        shop.settle()
    assert view.table.rowAt(view.table.viewport().height() - 1) == -1  # every row is on screen
    assert shown == ["the message"]  # once, after the drawing (never inside it)
    assert len(drawing.ERRORS) >= 5
    assert all(error.startswith("KeyError: <TxType.ADD_MONEY") and "records.py" in error for error in drawing.ERRORS)
    full = [record for record in caplog.records if record.getMessage().startswith("Error while drawing")]
    assert len(full) == 1  # in the log once, in full
    assert "Traceback" in full[0].getMessage() and "TYPE_CHIPS[record.type]" in full[0].getMessage()

    added = row_of(view, s.TYPE_NAMES[TxType.ADD_MONEY])
    assert cell_image(view, added, 1) == cell_image(view, added, 1, background_only=True)  # that cell: empty
    assert cell_image(view, added, 2) != cell_image(view, added, 2, background_only=True)  # its name: drawn
    redeemed = row_of(view, s.TYPE_NAMES[TxType.REDEEM])
    assert cell_image(view, redeemed, 1) != cell_image(view, redeemed, 1, background_only=True)  # other rows: drawn

    # A different error while drawing: the message once more. The same one again: only the log.
    monkeypatch.setattr(records_screen, "STATUS_CHIPS", {})
    view = open_table(shop, LOANS)
    view.grab()
    shop.settle()
    view = open_table(shop, PAYMENTS)
    view.grab()
    shop.settle()
    assert shown == ["the message"] * 2

    # The rest of the app keeps working: a redeem at the Counter.
    shop.window.tab_bar.setCurrentIndex(0)
    shop.settle()
    loan = shop.add_loan(date(2026, 9, 10), 455_000, code="W-7")
    shop.find(loan)
    shop.collect()
    assert shop.repo.get_loan(loan.id).status is Status.DONE
    assert shown == ["the message"] * 2


def test_a_cell_of_the_diary_or_reports_that_fails_is_left_empty_and_the_rest_drawn(qapp, monkeypatch):
    """The Diary's and Reports' tables (fast_table): the failed cell is empty, every other cell
    is drawn exactly as before, even when the failed one had changed how the painter draws."""

    def table(last):
        drawn = FastTable([("When", 70, 0), ("Type", 140, 0), ("Customer", 200, 10)])
        drawn.set_rows([Row([Text("10:00 AM"), ChipCell("Renew", "renew"), Text(last)]),
                        Row([Text("10:05 AM"), ChipCell("Add money", "add"), Text("ဒေါ်ခင်မာ", "cellName")])])
        drawn.resize(600, 200)
        return drawn

    expected = table("").grab().toImage()  # that cell with nothing in it
    paint_text = FastTable._paint_text

    def breaks(self, painter, text, *args, **kwargs):
        if text.text == "U Mya":
            painter.translate(40, 40)  # what it changed is given back, so the next cells are drawn as before
            painter.setOpacity(0.2)
            raise KeyError("no colour for this chip")
        return paint_text(self, painter, text, *args, **kwargs)

    monkeypatch.setattr(FastTable, "_paint_text", breaks)
    shown = []
    monkeypatch.setattr(drawing, "show_message", message_shown(shown))
    broken = table("U Mya")
    for _ in range(3):
        image = broken.grab().toImage()
        qapp.processEvents()
    assert image == expected
    assert shown == ["the message"]
    assert len(drawing.ERRORS) == 3 and all(error.startswith("KeyError: 'no colour") for error in drawing.ERRORS)
    drawing.forget()  # caught on purpose: not this test's failure (conftest)


@pytest.fixture
def error_log(tmp_path, monkeypatch):
    """The app's own error handling (app.setup_error_log), its messages counted instead of shown."""
    monkeypatch.setattr(sys, "excepthook", sys.excepthook)  # given back afterwards
    log = logging.getLogger("pawnshop")
    handlers, level = list(log.handlers), log.level
    messages = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: messages.append(args[2]))
    app_module.setup_error_log(tmp_path / "pawnshop.log")
    yield messages
    for handler in set(log.handlers) - set(handlers):
        log.removeHandler(handler)
        handler.close()
    log.setLevel(level)
    drawing.forget()


def test_errors_while_collecting_money_still_show_the_message_each_time(shop, monkeypatch, error_log):
    loan = shop.add_loan(date(2026, 9, 10), 455_000)

    def disk_full(*args, **kwargs):
        raise OSError("the disk is full")

    monkeypatch.setattr(shop.repo, "redeem", disk_full)
    for _ in range(2):
        shop.find(loan)
        shop.collect()
    assert len(error_log) == 2  # the message each time, as before
    assert shop.repo.get_loan(loan.id).status is Status.ACTIVE

    error = KeyError("drawing")  # while drawing, through the app's own message: once
    for _ in range(3):
        try:
            raise error
        except KeyError as caught:
            drawing.report(caught)
        shop.settle()
    assert len(error_log) == 3
