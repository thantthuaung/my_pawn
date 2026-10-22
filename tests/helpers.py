"""A test shop for the screen tests: a fresh database with the windows open (drawn off screen)."""
from datetime import date, datetime

from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QLabel

from pawnshop import db
from pawnshop.repo import NewLoan, Repo
from pawnshop.ui.boss_screen import BossScreen
from pawnshop.ui.main_window import MainWindow
from pawnshop.ui.store import Store

TODAY = date(2026, 10, 21)


class Shop:
    """A test database with the main window (1280×800) and the Boss screen open."""

    def __init__(self, tmp_path, qapp):
        self.qapp = qapp
        self.conn = db.connect(tmp_path / "pawnshop.db")
        self.repo = Repo(self.conn, now=lambda: datetime(2026, 10, 21, 10, 0))
        self.today = TODAY
        self.store = Store(self.repo, today=lambda: self.today)
        self.boss = BossScreen(self.store)
        self.draft_path = tmp_path / "pawnshop_night_draft.json"
        self.window = MainWindow(
            self.store, self.boss, lambda: None, is_sample=False, night_draft=self.draft_path
        )
        self.window.resize(1280, 800)
        self.window.show()
        self.boss.show()
        self.counter = self.window.counter
        self.night = self.window.night_entry
        self.settle()

    def settle(self):
        self.qapp.processEvents()
        self.qapp.processEvents()

    def close(self):
        self.night.entries.clear()  # closing would otherwise ask about unsaved loans
        self.window.close()
        self.boss.close()
        self.conn.close()

    def add_loan(self, pawn_date, amount, code="B-14", name="U Aung Kyaw"):
        [loan] = self.repo.add_loans(
            [NewLoan(pawn_date, code, name, "No. 12, Bogyoke Road", amount, "Gold necklace, 1 kyattha")]
        )
        return loan

    def find(self, loan):
        """Search by the receipt's first line, then click the customer's card."""
        c = self.counter
        c.date_input.set_value(loan.pawn_date)
        c.amount_input.set_value(loan.original_amount)
        c.search_button.click()
        card = next(card for card in c.result_cards if card.loan_id == loan.id)
        QTest.mouseClick(card, Qt.MouseButton.LeftButton)
        self.settle()
        return c

    def collect(self):
        self.counter.main_button.click()
        self.counter.confirm.yes_button.click()
        self.settle()

    def set_today(self, day):
        self.today = day
        self.store.check_day()


def fully_visible(window, widget):
    corner = widget.mapTo(window, QPoint(0, 0))
    return widget.isVisible() and window.rect().contains(QRect(corner, widget.size()))


def texts(widget):
    return [child.text() for child in widget.findChildren(QLabel)]


def visible_texts(widget):
    """Labels on screen now (replaced ones are hidden straight away, deleted later)."""
    return [child.text() for child in widget.findChildren(QLabel) if child.isVisible()]
