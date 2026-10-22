"""Main window (spec 6): one header row with the tabs, today's date and the Boss screen button."""
from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QCloseEvent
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
from pawnshop.ui.boss_screen import BossScreen
from pawnshop.ui.counter import CounterScreen
from pawnshop.ui.night_entry import NightEntryScreen
from pawnshop.ui.reports import ReportsScreen
from pawnshop.ui.store import Store
from pawnshop.ui.widgets import TEXT_2, WHITE, Chip, button, label


def _coming_later(screen: str, phase: int) -> QWidget:
    page = QWidget()
    layout = QVBoxLayout(page)
    text = label(s.COMING_LATER.format(screen=screen, phase=phase), "secondary")
    text.setAlignment(Qt.AlignmentFlag.AlignCenter)
    layout.addWidget(text)
    return page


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
        self.setMinimumSize(1280, 800)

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
        row.setSpacing(24)
        self.tab_bar = QTabBar()
        self.tab_bar.setDrawBase(False)
        self.tab_bar.setExpanding(False)
        self.tab_bar.setIconSize(QSize(16, 16))
        self.tab_bar.addTab(s.TAB_COUNTER)
        lock = icons.icon("lock", TEXT_2, 16, on_color=WHITE)
        for title in (s.TAB_NIGHT_ENTRY, s.TAB_REPORTS, s.TAB_ADMIN):
            self.tab_bar.addTab(lock, title)
        row.addWidget(self.tab_bar)
        row.addStretch()
        if is_sample:
            row.addWidget(Chip(s.SAMPLE_BANNER, "sample"))
        self.today_label = label("", "today")
        row.addWidget(self.today_label)
        self.boss_button = button(s.OPEN_BOSS_SCREEN, icon="monitor")
        row.addWidget(self.boss_button)
        layout.addWidget(header)

        self.pages = QStackedWidget()
        self.counter = CounterScreen(store)
        self.pages.addWidget(self.counter)
        self.night_entry = NightEntryScreen(store, night_draft)  # unlocked until the password (phase 6)
        self.pages.addWidget(self.night_entry)
        self.reports = ReportsScreen(store)  # unlocked until the password (phase 6)
        self.pages.addWidget(self.reports)
        self.admin = _coming_later(s.SCREEN_ADMIN, 6)
        self.pages.addWidget(self.admin)
        layout.addWidget(self.pages, 1)
        self.setCentralWidget(page)

        self.tab_bar.currentChanged.connect(self.pages.setCurrentIndex)
        self.boss_button.clicked.connect(show_boss_screen)
        self.reports.open_admin.connect(lambda: self.tab_bar.setCurrentIndex(self.pages.indexOf(self.admin)))
        store.day_changed.connect(self._show_today)
        self._show_today()
        if self.night_entry.restored:  # unsaved loans from last time: show them first
            self.tab_bar.setCurrentIndex(self.pages.indexOf(self.night_entry))

    def _show_today(self) -> None:
        self.today_label.setText(s.today_header(self.store.today()))

    def closeEvent(self, event: QCloseEvent) -> None:
        unsaved = self.night_entry.unsaved_count()
        if unsaved and not self.close_anyway(unsaved):
            event.ignore()
            return
        self.boss_screen.close()
        super().closeEvent(event)

    def close_anyway(self, unsaved: int) -> bool:
        """Night entry has loans that are not saved: show them and ask before closing."""
        self.tab_bar.setCurrentIndex(self.pages.indexOf(self.night_entry))
        answer = QMessageBox.question(
            self, s.UNSAVED_TITLE, s.unsaved_question(unsaved),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        return answer == QMessageBox.StandardButton.Yes
