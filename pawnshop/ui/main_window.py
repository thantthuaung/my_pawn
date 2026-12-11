# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""Main window (spec 6): one header row with the tabs, today's date, Lock, the Boss
screen and Customer screen buttons and About. Night entry, Admin and History sit behind the one password
(lock.py); a tab locks again when the user leaves it or presses Lock. Reports is open to
all, with some figures hidden until the boss shows them (Lock hides them again). Lost
receipts is open to staff, with a count of the customers due back today."""
from __future__ import annotations

import logging
import math
import sqlite3
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QCloseEvent, QFont, QFontMetricsF, QKeySequence, QResizeEvent, QShortcut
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

from pawnshop.repo import CUSTOMER_SCREEN_OPEN
from pawnshop.ui import icons, screens
from pawnshop.ui import strings as s
from pawnshop.ui.about import AboutDialog
from pawnshop.ui.admin import AdminScreen
from pawnshop.ui.app_size import MIN_HEIGHT, MIN_WIDTH  # 1366 × 690; a smaller screen draws it smaller (6.11)
from pawnshop.ui.boss_screen import BossScreen
from pawnshop.ui.counter import CounterScreen
from pawnshop.ui.customer_screen import CustomerScreen
from pawnshop.ui.history import HistoryScreen
from pawnshop.ui.lock import LockGate
from pawnshop.ui.lost_receipts import LostReceiptsScreen
from pawnshop.ui.night_entry import NightEntryScreen, remind_year_letter
from pawnshop.ui.reports import ReportsScreen
from pawnshop.ui.store import Store
from pawnshop.ui.widgets import TEXT_2, WHITE, Chip, button, label, set_prop

log = logging.getLogger("pawnshop")

# Narrower than this, the Boss screen button shows only its icon (its name is the tooltip),
# so the six tabs, the receipts bar, the date and About fit in one row.
BOSS_TEXT_FROM = 1500
CUSTOMER_TEXT_FROM = 1700  # and the Customer screen button


def weighed(font: QFont, weight: QFont.Weight) -> QFont:
    heavier = QFont(font)
    heavier.setWeight(weight)
    return heavier


class TabBar(QTabBar):
    """The header's tabs. The last one, Lost receipts, can carry a count pill (the
    customers due back today): while it does, theme.qss gives that tab room on the
    right, and the pill is put there. A tab button would land where each platform's
    style puts it, not inside the tab's padding."""

    PILL_RIGHT = 10 + 2  # the tab's right padding and the gap after it (theme.qss)
    # The weights theme.qss draws a tab's name in: 500, and 600 for the chosen tab. Qt measures a
    # tab with the plain font, so a name was a pixel or two wider than its room, and the Mac's
    # style cut it short: "ကောင်…" (11 Dec 2026). Each tab is as wide as its widest name.
    WEIGHTS = (QFont.Weight.Medium, QFont.Weight.DemiBold)

    def __init__(self):
        super().__init__()
        self.setElideMode(Qt.TextElideMode.ElideNone)  # a name is never cut short, on any computer
        self.badge = Chip("", "tabBadge")
        self.badge.setParent(self)
        self.badge.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.badge.hide()

    def set_count(self, n: int) -> None:
        self.badge.setText(str(n))
        self.badge.adjustSize()
        set_prop(self, "badge", n > 0)
        self.badge.setVisible(n > 0)
        self._place_badge()

    def tabSizeHint(self, index: int) -> QSize:
        size = super().tabSizeHint(index)
        text = self.tabText(index)
        plain = QFontMetricsF(self.font()).horizontalAdvance(text)
        widest = max(QFontMetricsF(weighed(self.font(), weight)).horizontalAdvance(text) for weight in self.WEIGHTS)
        return QSize(size.width() + max(0, math.ceil(widest - plain)) + 1, size.height())

    def tabLayoutChange(self) -> None:
        super().tabLayoutChange()
        self._place_badge()
        # The chosen tab's letters are bolder, so the row's width changes with the choice (in
        # Burmese by 2 px): the header must hear of it, or Qt shows its scroll arrows (11 Dec 2026).
        self.updateGeometry()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._place_badge()

    def _place_badge(self) -> None:
        if self.count():
            tab = self.tabRect(self.count() - 1)
            self.badge.move(tab.right() + 1 - self.PILL_RIGHT - self.badge.width(), tab.center().y() + 1 - self.badge.height() // 2)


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
        self.customer_screen = CustomerScreen(store)
        self.closing = False
        self.starting = False
        # Started again by the app itself (Admin → Screens → App size): the note it shows, and which
        # other windows were open, for app.py to start it again with (11 Dec 2026).
        self.restart_note: str | None = None
        self.reopen: list[str] = []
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
        row.setSpacing(7)
        self.tab_bar = TabBar()
        self.tab_bar.setDrawBase(False)
        self.tab_bar.setExpanding(False)
        self.tab_bar.setIconSize(QSize(16, 16))
        self.tab_bar.addTab(s.TAB_COUNTER)
        lock = icons.icon("lock", TEXT_2, 16, on_color=WHITE)
        self.tab_bar.addTab(lock, s.TAB_NIGHT_ENTRY)
        self.tab_bar.addTab(s.TAB_REPORTS)  # open to all; some figures wait for the password (spec 6.5)
        for title in (s.TAB_ADMIN, s.TAB_HISTORY):
            self.tab_bar.addTab(lock, title)
        self.tab_bar.addTab(s.TAB_LOST)  # last: its count pill goes on the last tab
        self.lost_badge = self.tab_bar.badge
        # Ctrl+1 to Ctrl+6 open the tabs from anywhere (Cmd on the Mac).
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
        # 24 Nov 2026: the shop's backup phone away 30 minutes in shop hours (looked at every 30 seconds)
        self.backup_warning = Chip("", "warning")
        self.backup_warning.hide()
        when.addWidget(self.backup_warning, 0, Qt.AlignmentFlag.AlignRight)
        self.note_chip = Chip("", "success")  # after the app started again: "Size changed to 80%"
        self.note_chip.hide()
        when.addWidget(self.note_chip, 0, Qt.AlignmentFlag.AlignRight)
        when.addStretch()
        row.addLayout(when)
        self.lock_button = button(s.LOCK, icon="lock")
        self.lock_button.hide()
        row.addWidget(self.lock_button)
        self.boss_button = button(s.OPEN_BOSS_SCREEN, icon="monitor")
        self.boss_button.setToolTip(s.OPEN_BOSS_SCREEN)
        self.boss_button.setAccessibleName(s.OPEN_BOSS_SCREEN)
        row.addWidget(self.boss_button)
        self.customer_button = button(s.OPEN_CUSTOMER_SCREEN, icon="users")
        self.customer_button.setToolTip(s.OPEN_CUSTOMER_SCREEN)
        self.customer_button.setAccessibleName(s.OPEN_CUSTOMER_SCREEN)
        row.addWidget(self.customer_button)
        self.about_button = button("", icon="info")
        self.about_button.setText("")  # only its icon, in a square button
        self.about_button.setProperty("variant", "icon")
        self.about_button.setToolTip(s.ABOUT)
        self.about_button.setAccessibleName(s.ABOUT)
        row.addWidget(self.about_button)
        self.about: AboutDialog | None = None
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
        self.admin_gate = LockGate(store, self.admin, s.TAB_ADMIN)
        self.history_gate = LockGate(store, self.history, s.TAB_HISTORY)
        self.gates = (self.night_gate, self.admin_gate, self.history_gate)
        self.pages.addWidget(self.night_gate)
        self.pages.addWidget(self.reports)
        for gate in self.gates:
            if gate is not self.night_gate:
                self.pages.addWidget(gate)
            gate.unlocked.connect(self._show_lock_button)
        self.reports.figures_changed.connect(self._show_lock_button)
        self.lost = LostReceiptsScreen(store)
        self.pages.addWidget(self.lost)
        layout.addWidget(self.pages, 1)
        self.setCentralWidget(page)

        self.tab_bar.currentChanged.connect(self._tab_changed)
        self.lock_button.clicked.connect(self.lock)
        self.boss_button.clicked.connect(show_boss_screen)
        self.customer_button.clicked.connect(self.toggle_customer_screen)
        self.customer_screen.open_changed.connect(self._customer_screen_changed)
        store.screens_changed.connect(self._move_other_screens)
        self.about_button.clicked.connect(self.show_about)
        self.reports.open_admin.connect(self.open_forfeit_items)
        self.counter.open_case.connect(self.open_lost_case)
        store.day_changed.connect(self._show_today)
        for signal in (store.lost_changed, store.loans_changed, store.day_changed):
            signal.connect(self._show_lost_count)
        store.restored.connect(self.counter.next_customer)
        self.night_gate.locked.connect(self.night_entry.back_to_today)  # the boss's date lasts only while open
        store.day_timer.timeout.connect(self._show_backup_warning)  # every 30 seconds
        self._show_today()
        self._show_lost_count()
        self._show_backup_warning()
        self.starting = True  # a tab the app opens by itself asks nobody's phone
        self._open_first()
        self.starting = False

    def _open_first(self) -> None:
        """Night entry's list from last time first; on first use, Admin to set the password."""
        notice = self.night_entry.notice
        if self.night_entry.restored or notice.isVisibleTo(self.night_entry):
            # The list brought back (or why it could not be): what to do, for one entry or more.
            body = s.unlock_to_save(len(self.night_entry.entries)) if self.night_entry.restored else ""
            self.night_gate.lock_page.note.set(notice.title.text(), notice.property("kind"), body)
            self.show_tab(self.night_gate)
        elif self.store.repo.password() is None:
            self.show_tab(self.admin_gate)

    def show_tab(self, page: QWidget) -> None:
        self.tab_bar.setCurrentIndex(self.pages.indexOf(page))

    def _tab_changed(self, index: int) -> None:
        """A tab locks again when the user leaves it (spec 6.1), and Reports hides its figures."""
        leaving = self.pages.currentWidget()
        if leaving in self.gates and leaving is not self.pages.widget(index):
            leaving.lock()
        if leaving is self.reports and leaving is not self.pages.widget(index):
            self.reports.hide_figures()
        self.pages.setCurrentIndex(index)
        opened = self.pages.currentWidget()
        if opened in self.gates and opened is not leaving and not opened.is_unlocked() and not self.starting:
            opened.lock_page.ask_phone()  # once the boss has a phone: asked as the tab opens (spec 6.12)
        self.strip_slot.setVisible(self.pages.currentWidget() is self.counter)
        set_prop(self.lost_badge, "chip", "tabBadgeOn" if self.pages.currentWidget() is self.lost else "tabBadge")
        self._show_lock_button()

    def _show_lock_button(self) -> None:
        current = self.pages.currentWidget()
        unlocked = current in self.gates and current.is_unlocked()
        self.lock_button.setVisible(unlocked or (current is self.reports and self.reports.figures_shown))

    def lock(self) -> None:
        current = self.pages.currentWidget()
        if current in self.gates:
            current.lock()
        if current is self.reports:
            self.reports.hide_figures()
        self._show_lock_button()

    def open_forfeit_items(self) -> None:
        """Reports → "Mark them in Admin": Admin's Forfeit items, after the password."""
        self.admin.show_section("forfeit")
        self.show_tab(self.admin_gate)

    def remind_year_letter(self) -> None:
        """When the app starts, after the intro: a new year with no letter yet (spec 3.11)."""
        remind_year_letter(self, self.store)

    # ------------------------------------------------------- the other screens

    def toggle_customer_screen(self) -> None:
        """The header button: opens it, and closes it again, so staff need not reach for
        a window on another screen, with no keyboard or mouse near it."""
        if self.customer_screen.isVisible():
            self.customer_screen.close()
            return
        screens.place(self.customer_screen, screens.targets(self.store.repo).customer)
        self.activateWindow()  # the keyboard stays on the Counter

    def reopen_customer_screen(self) -> None:
        """When the app starts: if it was open when the app closed, it opens again."""
        if self.store.repo.get_setting(CUSTOMER_SCREEN_OPEN) == "1":
            self.toggle_customer_screen()

    def _customer_screen_changed(self, is_open: bool) -> None:
        """Remembered as soon as it changes, so a power cut doesn't lose it. The app
        closing it (closeEvent) is not someone closing it."""
        tip = s.CLOSE_CUSTOMER_SCREEN if is_open else s.OPEN_CUSTOMER_SCREEN
        self.customer_button.setToolTip(tip)
        self.customer_button.setAccessibleName(tip)
        set_prop(self.customer_button, "open", is_open)
        if not self.closing:
            self.store.repo.remember(CUSTOMER_SCREEN_OPEN, "1" if is_open else "0")

    def _move_other_screens(self) -> None:
        """Admin → Screens: what is open moves at once."""
        now = screens.targets(self.store.repo)
        if self.boss_screen.isVisible():
            screens.place(self.boss_screen, now.boss)
        if self.customer_screen.isVisible():
            screens.place(self.customer_screen, now.customer)
        self.activateWindow()

    def show_about(self) -> None:
        """The ⓘ button: the app, who made it and the shop it is licensed to."""
        self.about = AboutDialog(self.store, self)
        self.about.open()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        wide = self.width() >= BOSS_TEXT_FROM
        self.boss_button.setText(f" {s.OPEN_BOSS_SCREEN}" if wide else "")
        set_prop(self.boss_button, "variant", None if wide else "icon")
        wide = self.width() >= CUSTOMER_TEXT_FROM
        self.customer_button.setText(f" {s.OPEN_CUSTOMER_SCREEN}" if wide else "")
        set_prop(self.customer_button, "variant", None if wide else "icon")

    def open_lost_case(self, case_id: int) -> None:
        """The Counter's "Open case LR-12": that case in Lost receipts."""
        self.show_tab(self.lost)
        self.lost.open_case(case_id)

    def _show_lost_count(self) -> None:
        self.tab_bar.set_count(len(self.store.repo.lost_cases_due(self.store.today())))

    def _show_today(self) -> None:
        self.today_label.setText(s.today_header(self.store.today()))

    def _show_backup_warning(self) -> None:
        """The shop's backup phone away 30 minutes in shop hours: said in the header (24 Nov 2026)."""
        self.backup_warning.set(self.store.backup_phone_warning(), "warning")

    # ------------------------------------------------------- the size (11 Dec 2026)

    NOTE_MS = 30_000  # how long "Size changed to 80%" shows

    def what_is_open(self) -> list[str]:
        """Everything half done, which starting the app again would lose: each screen says."""
        found = [*self.counter.what_is_open(), *self.night_entry.what_is_open()]
        waiting = len(self.store.repo.waiting_count_jobs())
        if waiting:
            found.append(s.open_money_to_count(waiting))
        found += [*self.lost.what_is_open(), *self.admin.what_is_open()]
        if self.store.phones is not None and self.store.phones.signin.asking() is not None:
            found.append(s.OPEN_BOSS_ASKED)
        return found

    def change_size(self, choice: str) -> bool:
        """Admin → Screens → App size: Qt sets the size as the app starts, so the app starts again,
        by itself: only once nothing is open, and after a Yes. True if it is starting again."""
        open_now = self.what_is_open()
        if open_now:
            QMessageBox.warning(self, s.SIZE_NOT_CHANGED_TITLE, s.finish_first(open_now))
            return False
        size = s.APP_SIZE_NAMES[choice]
        answer = QMessageBox.question(
            self, s.SIZE_RESTART_TITLE, s.size_restart_question(size),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return False
        self.store.set_app_size(choice)
        self.restart(s.SIZE_CHANGED.format(size=size))
        return True

    def restart(self, note: str) -> None:
        """Close as usual (its backup), but as one going to start again: no closing summary to the
        boss's phones, and the windows open now open again (app.py starts it, with the same command
        and the same records)."""
        log.info("Starting again: %s", note)
        self.restart_note = note
        self.reopen = ["boss"] if self.boss_screen.isVisible() else []
        self.close()

    def show_note(self, note: str) -> None:
        """After starting again: what changed, under the date, for a while."""
        self.note_chip.set(note, "success")
        QTimer.singleShot(self.NOTE_MS, self.note_chip.hide)

    def closeEvent(self, event: QCloseEvent) -> None:
        unsaved = self.night_entry.unsaved_count()
        if unsaved and not self.close_anyway(unsaved):
            event.ignore()
            return
        waiting = len(self.store.repo.waiting_count_jobs())
        if waiting and not self.close_with_money_to_count(waiting):
            event.ignore()
            return
        try:
            path = self.store.auto_backup()
            if path:
                log.info("Automatic backup when closing: %s", path)
        except (OSError, sqlite3.Error):
            log.error("The automatic backup when closing failed", exc_info=True)
        self.closing = True
        if self.restart_note is None:  # starting again is not closing for the day: no summary then
            self.store.check_closing(app_closing=True)  # before closing time: the closing summary goes now (0.2.4)
        self.store.day_timer.stop()  # the app is ending: no more looks at the clock
        self.boss_screen.close()
        self.customer_screen.close()
        if self.store.phones is not None:
            self.store.phones.close()  # what waits for the boss's phone is cancelled (logged); the page stops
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

    def close_with_money_to_count(self, waiting: int) -> bool:
        """Payments are waiting to be counted (spec 3.12): show them and ask before closing."""
        self.tab_bar.setCurrentIndex(self.pages.indexOf(self.counter))
        answer = QMessageBox.question(
            self, s.COUNTS_WAITING_TITLE, s.counts_waiting_question(waiting),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        return answer == QMessageBox.StandardButton.Yes
