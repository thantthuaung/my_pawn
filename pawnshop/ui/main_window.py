"""Main window (spec 6): one header row with the tabs, today's date and the Boss screen button."""
from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QMainWindow,
    QStackedWidget,
    QTabBar,
    QVBoxLayout,
    QWidget,
)

from pawnshop.ui import icons
from pawnshop.ui import strings as s
from pawnshop.ui.boss_screen import BossScreen
from pawnshop.ui.counter import CounterScreen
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
        self, store: Store, boss_screen: BossScreen, show_boss_screen: Callable[[], None], is_sample: bool
    ):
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
        self.pages.addWidget(_coming_later(s.SCREEN_NIGHT_ENTRY, 4))
        self.pages.addWidget(_coming_later(s.SCREEN_REPORTS, 5))
        self.pages.addWidget(_coming_later(s.SCREEN_ADMIN, 6))
        layout.addWidget(self.pages, 1)
        self.setCentralWidget(page)

        self.tab_bar.currentChanged.connect(self.pages.setCurrentIndex)
        self.boss_button.clicked.connect(show_boss_screen)
        store.day_changed.connect(self._show_today)
        self._show_today()

    def _show_today(self) -> None:
        self.today_label.setText(s.today_header(self.store.today()))

    def closeEvent(self, event: QCloseEvent) -> None:
        self.boss_screen.close()
        super().closeEvent(event)
