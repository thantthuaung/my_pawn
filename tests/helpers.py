# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""A test shop for the screen tests: a fresh database with the windows open (drawn off screen)."""
from datetime import date, datetime

from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QLabel

from pawnshop import db, security
from pawnshop.repo import NewLoan, Repo
from pawnshop.ui.boss_screen import BossScreen
from pawnshop.ui.fast_table import FastTable
from pawnshop.ui.main_window import MIN_HEIGHT, MIN_WIDTH, MainWindow
from pawnshop.ui.store import Store

TODAY = date(2026, 10, 21)
PASSWORD = "gold-1234"


class Shop:
    """A test database with the main window (at its minimum, 1366×690) and the Boss screen open.

    The password is set (PASSWORD) unless `password` is False (first use)."""

    def __init__(self, tmp_path, qapp, password=True):
        self.qapp = qapp
        self.db_path = tmp_path / "pawnshop.db"
        self.conn = db.connect(self.db_path)
        self.repo = Repo(self.conn, now=lambda: datetime(2026, 10, 21, 10, 0))
        if password and self.repo.password() is None:
            self.repo.set_password(*security.hash_password(PASSWORD), "Set for the test")
        self.today = TODAY
        self.store = Store(self.repo, today=lambda: self.today, db_path=self.db_path)
        self.boss = BossScreen(self.store)
        self.draft_path = tmp_path / "pawnshop_night_draft.json"
        self.window = MainWindow(
            self.store, self.boss, lambda: None, is_sample=False, night_draft=self.draft_path
        )
        self.window.resize(MIN_WIDTH, MIN_HEIGHT)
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
        for job in self.repo.waiting_count_jobs():  # ... or about money still to count
            self.repo.cancel_count_job(job.id)
        self.window.close()
        self.boss.close()
        self.conn.close()

    def open_tab(self, index, password=PASSWORD):
        """Click a tab and, for Night entry, Reports, Admin and History, type the password.
        Returns the tab's screen (Lost receipts has no lock page in front of it)."""
        self.window.tab_bar.setCurrentIndex(index)
        self.window.activateWindow()
        self.settle()
        gate = self.window.pages.currentWidget()
        if hasattr(gate, "lock_page") and not gate.is_unlocked():
            gate.lock_page.password_input.setText(password)
            gate.lock_page.unlock_button.click()
            self.settle()
            return gate.screen
        return gate.screen if hasattr(gate, "lock_page") else gate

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
    """On screen in full: inside the window and not cut off by a scroll area (or any other parent)."""
    if not widget.isVisible():
        return False
    shown = window.rect()
    parent = widget.parentWidget()
    while parent is not None and parent is not window:
        shown &= QRect(parent.mapTo(window, QPoint(0, 0)), parent.size())
        parent = parent.parentWidget()
    return shown.contains(QRect(widget.mapTo(window, QPoint(0, 0)), widget.size()))


def texts(widget):
    return [child.text() for child in widget.findChildren(QLabel)]


def visible_texts(widget):
    """Labels on screen now (replaced ones are hidden straight away, deleted later), and
    the text in the tables on screen (drawn, so not labels), a line each."""
    labels = [child.text() for child in widget.findChildren(QLabel) if child.isVisible()]
    tables = [widget] if isinstance(widget, FastTable) else widget.findChildren(FastTable)
    cells = [
        line for table in tables if table.isVisible()
        for index in range(len(table.rows)) for text in table.texts(index) for line in text.split("\n")
    ]
    return labels + cells
