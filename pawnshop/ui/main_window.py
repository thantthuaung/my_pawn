"""Main window (spec 6): one header row with the tabs, today's date, Lock and the
Boss screen button. Night entry, Reports, Admin and History sit behind the one password
(lock.py); a tab locks again when the user leaves it or presses Lock."""
from __future__ import annotations

import logging
import sqlite3
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QCloseEvent, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QMainWindow,
    QMessageBox,
    QStackedWidget,
    QTabBar,
    QVBoxLayout,
    QWidget,
)

from pawnshop.ui import icons
from pawnshop.ui import strings as s
from pawnshop.ui.admin import AdminScreen
from pawnshop.ui.boss_screen import BossScreen
from pawnshop.ui.counter import CounterScreen
from pawnshop.ui.history import HistoryScreen
from pawnshop.ui.lock import LockGate
from pawnshop.ui.night_entry import NightEntryScreen
from pawnshop.ui.reports import ReportsScreen
from pawnshop.ui.store import Store
from pawnshop.ui.widgets import TEXT_2, WHITE, Chip, button, label

log = logging.getLogger("pawnshop")

# The smallest screen is 1366×768. Less the Windows taskbar (40px, 48 on Windows 11)
# that leaves about 728; a maximized window's title bar takes about 30 more.
MIN_WIDTH, MIN_HEIGHT = 1366, 690


class MainWindow(QMainWindow):
    def __init__(
        self,
        store: Store,
        boss_screen: BossScreen,
        show_boss_screen: Callable[[], None],
        is_sample: bool,
        night_draft: Path,
    ):
        """`night_draft`: the file that keeps Night entry's unsaved list (pawnshop.night_draft)."""
        super().__init__()
        self.store = store
        self.boss_screen = boss_screen
        self.setWindowTitle(s.APP_TITLE)
        self.setMinimumSize(MIN_WIDTH, MIN_HEIGHT)

        page = QWidget()
        page.setObjectName("page")
        page.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        header = QFrame()
        header.setObjectName("header")
        row = QHBoxLayout(header)
        row.setContentsMargins(32, 12, 32, 12)
        row.setSpacing(12)
        self.tab_bar = QTabBar()
        self.tab_bar.setDrawBase(False)
        self.tab_bar.setExpanding(False)
        self.tab_bar.setIconSize(QSize(16, 16))
        self.tab_bar.addTab(s.TAB_COUNTER)
        lock = icons.icon("lock", TEXT_2, 16, on_color=WHITE)
        for title in (s.TAB_NIGHT_ENTRY, s.TAB_REPORTS, s.TAB_ADMIN, s.TAB_HISTORY):
            self.tab_bar.addTab(lock, title)
        # Ctrl+1 to Ctrl+5 open the tabs from anywhere (Cmd on the Mac).
        for index in range(self.tab_bar.count()):
            keys = QKeySequence(f"Ctrl+{index + 1}")
            self.tab_bar.setTabToolTip(index, keys.toString(QKeySequence.SequenceFormat.NativeText))
            QShortcut(keys, self, lambda index=index: self.tab_bar.setCurrentIndex(index))
        row.addWidget(self.tab_bar)
        row.addStretch()
        # The Counter's slim "3 receipts for the boss · Show" bar sits here, so short screens keep its row.
        self.strip_slot = QWidget()
        slot = QHBoxLayout(self.strip_slot)
        slot.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self.strip_slot)
        # Today's date, with the sample label under it (one column: five tabs fill the row at 1366 wide).
        when = QVBoxLayout()
        when.setSpacing(2)
        when.addStretch()
        self.today_label = label("", "today")
        when.addWidget(self.today_label, 0, Qt.AlignmentFlag.AlignRight)
        if is_sample:
            when.addWidget(Chip(s.SAMPLE_BANNER, "sample"), 0, Qt.AlignmentFlag.AlignRight)
        when.addStretch()
        row.addLayout(when)
        self.lock_button = button(s.LOCK, icon="lock")
        self.lock_button.hide()
        row.addWidget(self.lock_button)
        self.boss_button = button(s.OPEN_BOSS_SCREEN, icon="monitor")
        row.addWidget(self.boss_button)
        layout.addWidget(header)

        self.pages = QStackedWidget()
        self.counter = CounterScreen(store)
        self.pages.addWidget(self.counter)
        self.counter.strip.move_bar_to(slot)
        QWidget.setTabOrder(self.tab_bar, self.counter.strip.bar)  # in its place on screen, not last
        self.night_entry = NightEntryScreen(store, night_draft)
        self.reports = ReportsScreen(store)
        self.admin = AdminScreen(store)
        self.history = HistoryScreen(store)
        self.night_gate = LockGate(store, self.night_entry, s.TAB_NIGHT_ENTRY)
        self.reports_gate = LockGate(store, self.reports, s.TAB_REPORTS)
        self.admin_gate = LockGate(store, self.admin, s.TAB_ADMIN)
        self.history_gate = LockGate(store, self.history, s.TAB_HISTORY)
        self.gates = (self.night_gate, self.reports_gate, self.admin_gate, self.history_gate)
        for gate in self.gates:
            self.pages.addWidget(gate)
            gate.unlocked.connect(self._show_lock_button)
        layout.addWidget(self.pages, 1)
        self.setCentralWidget(page)

        self.tab_bar.currentChanged.connect(self._tab_changed)
        self.lock_button.clicked.connect(self.lock)
        self.boss_button.clicked.connect(show_boss_screen)
        self.reports.open_admin.connect(self.open_forfeit_items)
        store.day_changed.connect(self._show_today)
        store.restored.connect(self.counter.next_customer)
        self._show_today()
        self._open_first()

    def _open_first(self) -> None:
        """Night entry's list from last time first; on first use, Admin to set the password."""
        notice = self.night_entry.notice
        if self.night_entry.restored or notice.isVisibleTo(self.night_entry):
            self.night_gate.lock_page.note.set(notice.title.text(), notice.property("kind"), s.UNLOCK_TO_SAVE)
            self.show_tab(self.night_gate)
        elif self.store.repo.password() is None:
            self.show_tab(self.admin_gate)

    def show_tab(self, page: QWidget) -> None:
        self.tab_bar.setCurrentIndex(self.pages.indexOf(page))

    def _tab_changed(self, index: int) -> None:
        """A tab locks again when the user leaves it (spec 6.1)."""
        leaving = self.pages.currentWidget()
        if leaving in self.gates and leaving is not self.pages.widget(index):
            leaving.lock()
        self.pages.setCurrentIndex(index)
        self.strip_slot.setVisible(self.pages.currentWidget() is self.counter)
        self._show_lock_button()

    def _show_lock_button(self) -> None:
        current = self.pages.currentWidget()
        self.lock_button.setVisible(current in self.gates and current.is_unlocked())

    def lock(self) -> None:
        current = self.pages.currentWidget()
        if current in self.gates:
            current.lock()
        self._show_lock_button()

    def open_forfeit_items(self) -> None:
        """Reports → "Mark them in Admin": Admin's Forfeit items, after the password."""
        self.admin.show_section("forfeit")
        self.show_tab(self.admin_gate)

    def _show_today(self) -> None:
        self.today_label.setText(s.today_header(self.store.today()))

    def closeEvent(self, event: QCloseEvent) -> None:
        unsaved = self.night_entry.unsaved_count()
        if unsaved and not self.close_anyway(unsaved):
            event.ignore()
            return
        try:
            path = self.store.auto_backup()
            if path:
                log.info("Automatic backup when closing: %s", path)
        except (OSError, sqlite3.Error):
            log.error("The automatic backup when closing failed", exc_info=True)
        self.boss_screen.close()
        super().closeEvent(event)

    def close_anyway(self, unsaved: int) -> bool:
        """Night entry has loans that are not saved: show them and ask before closing."""
        self.show_tab(self.night_gate)
        answer = QMessageBox.question(
            self, s.UNSAVED_TITLE, s.unsaved_question(unsaved),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        return answer == QMessageBox.StandardButton.Yes
