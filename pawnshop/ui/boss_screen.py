# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""Boss screen (spec 6.3): a read-only window for the second monitor.

The boss reads it from a distance and writes on the receipts; they never
need to touch the computer. It updates through Store.jobs_changed.
The look follows design/mockup/boss_screen.html.
"""
from __future__ import annotations

from datetime import date

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence, QResizeEvent, QShortcut
from PySide6.QtWidgets import QFrame, QGridLayout, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from pawnshop import calc
from pawnshop.repo import TxType, WriteJob
from pawnshop.ui import icons
from pawnshop.ui import strings as s
from pawnshop.ui.store import Store
from pawnshop.ui.widgets import Batches, Chip, clear_layout, label, scroll_area, set_prop, tabular

TYPE_CHIPS = {TxType.RENEW: "renew", TxType.PARTIAL: "partial", TxType.ADD_MONEY: "add"}


class BossCard(QFrame):
    def __init__(self, job: WriteJob, today: date, newest: bool):
        super().__init__()
        self.setObjectName("bossCard")
        self.setProperty("newest", newest)
        self.job = job
        layout = QVBoxLayout(self)
        layout.setContentsMargins(33, 33, 33, 33)  # 28px inside the 5px border
        layout.setSpacing(20)

        top = QHBoxLayout()
        top.setSpacing(12)
        number = label(str(job.job_number), "bossNumber")
        number.setAlignment(Qt.AlignmentFlag.AlignCenter)
        top.addWidget(number, 0, Qt.AlignmentFlag.AlignTop)
        top.addSpacing(6)
        who = QVBoxLayout()
        who.setSpacing(2)
        who.addWidget(label(job.customer_name, "bossName", wrap=True))
        who.addWidget(label(s.item_label(job), "bossBox"))
        top.addLayout(who, 1)
        tags = QVBoxLayout()
        tags.setSpacing(8)
        chip = Chip(s.TYPE_NAMES[job.type], TYPE_CHIPS.get(job.type, "neutral"), "boss")
        tags.addWidget(chip, 0, Qt.AlignmentFlag.AlignRight)
        if newest:
            tags.addWidget(label(s.BOSS_NEWEST, "bossNewest"), 0, Qt.AlignmentFlag.AlignRight)
        if job.job_date != today:
            day = label(s.JOB_FROM_DAY.format(date=calc.format_date(job.job_date)), "bossDay")
            tags.addWidget(day, 0, Qt.AlignmentFlag.AlignRight)
        tags.addStretch()
        top.addLayout(tags)
        layout.addLayout(top)

        first = QVBoxLayout()
        first.setSpacing(4)
        first.addWidget(label(s.BOSS_FIRST_LINE, "bossCaption"))
        first_line = calc.paper_line(job.first_line_date, job.first_line_amount)
        first.addWidget(tabular(label(first_line, "bossFirst", wrap=True)))
        layout.addLayout(first)

        box = QFrame()
        box.setObjectName("bossWriteBox")
        write = QVBoxLayout(box)
        write.setContentsMargins(22, 18, 22, 18)
        write.setSpacing(4)
        write.addWidget(label(s.BOSS_WRITE_THIS, "bossWriteCaption"))
        self.line = tabular(label(calc.paper_line(job.line_date, job.line_amount), "bossLine", wrap=True), 99)
        write.addWidget(self.line)
        layout.addWidget(box)
        self.give = None
        if job.type is TxType.ADD_MONEY:  # the boss gives the money with the line (spec 3.14)
            self.give = tabular(label(s.JOB_GIVE.format(money=calc.format_ks(job.money_given)), "bossGive", wrap=True), 99)
            layout.addWidget(self.give)
        layout.addStretch()


class BossScreen(QWidget):
    MIN_CARD_WIDTH = 460
    GAP = 24

    def __init__(self, store: Store):
        super().__init__()
        self.store = store
        self.setObjectName("bossScreen")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setWindowTitle(s.BOSS_WINDOW_TITLE)
        self.resize(1280, 800)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(48, 40, 48, 40)
        layout.setSpacing(32)
        header = QHBoxLayout()
        header.setSpacing(20)
        tray = QLabel()
        tray.setObjectName("bossIconBox")
        tray.setFixedSize(72, 72)
        tray.setAlignment(Qt.AlignmentFlag.AlignCenter)
        tray.setPixmap(icons.pixmap("tray", "#1F1300", 40))
        header.addWidget(tray)
        heading = QVBoxLayout()
        heading.setSpacing(4)
        heading.addWidget(label(s.BOSS_TITLE, "bossTitle"))
        heading.addWidget(label(s.BOSS_SUBTITLE, "bossSubtitle", wrap=True))
        header.addLayout(heading, 1)
        self.today_label = label("", "bossDate")
        header.addWidget(self.today_label)
        self.pill = label("", "bossPill")
        self.pill.setAlignment(Qt.AlignmentFlag.AlignCenter)
        header.addWidget(self.pill)
        layout.addLayout(header)

        self.empty = QFrame()
        self.empty.setObjectName("bossEmpty")
        self.empty.setMinimumHeight(420)
        empty = QVBoxLayout(self.empty)
        empty.setContentsMargins(40, 40, 40, 40)
        empty.setSpacing(16)
        empty.addStretch()
        empty.addWidget(icons.icon_label("check", "#7FD1A3", 88, 1.8), 0, Qt.AlignmentFlag.AlignHCenter)
        for text, role in ((s.BOSS_EMPTY, "bossEmptyTitle"), (s.BOSS_EMPTY_HINT, "bossEmptyHint")):
            widget = label(text, role, wrap=True)
            widget.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty.addWidget(widget)
        empty.addStretch()
        layout.addWidget(self.empty, 1)

        content = QWidget()
        self.grid = QGridLayout(content)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setSpacing(self.GAP)
        self.scroll = scroll_area(content)
        layout.addWidget(self.scroll, 1)
        self.cards: list[BossCard] = []
        self._columns = 0
        self._newest: int | None = None
        # Cards a batch at a time as the screen is scrolled (a busy day has hundreds).
        self.batches = Batches(self.scroll, self._card, self._place_card)
        self.batches.added.connect(self._stretch_below)

        QShortcut(QKeySequence(Qt.Key.Key_F11), self, self.toggle_full_screen)
        QShortcut(QKeySequence(Qt.Key.Key_Escape), self, self.showNormal)
        store.jobs_changed.connect(self.refresh)
        store.day_changed.connect(self.refresh)
        self.refresh()

    def refresh(self) -> None:
        jobs = self.store.repo.open_write_jobs()  # oldest first
        newest = max((job.id for job in jobs), default=None)
        today = self.store.today()
        self.today_label.setText(s.today_header(today))
        clear_layout(self.grid)
        self.cards = []
        self._newest = newest
        self._columns = 0
        self._place_cards()
        self.batches.reset(jobs)
        self.pill.setText(s.BOSS_WAITING.format(n=len(jobs)) if jobs else s.BOSS_ALL_DONE)
        set_prop(self.pill, "done", not jobs)
        self.empty.setVisible(not jobs)
        self.scroll.setVisible(bool(jobs))

    def _place_cards(self) -> None:
        """As many columns as fit at 460px or more each, like the mockup's grid."""
        width = self.scroll.viewport().width() if self.scroll.isVisible() else self.width() - 96
        columns = max(1, (width + self.GAP) // (self.MIN_CARD_WIDTH + self.GAP))
        if columns == self._columns:
            return
        self._columns = columns
        for card in self.cards:
            self.grid.removeWidget(card)
        for index in range(max(columns, self.grid.columnCount())):
            self.grid.setColumnStretch(index, 1 if index < columns else 0)
        for index, card in enumerate(self.cards):
            self.grid.addWidget(card, index // columns, index % columns)
        self._stretch_below()

    def _card(self, job: WriteJob) -> BossCard:
        card = BossCard(job, self.store.today(), job.id == self._newest)
        self.cards.append(card)
        return card

    def _place_card(self, card: BossCard, index: int) -> None:
        self.grid.addWidget(card, index // self._columns, index % self._columns)

    def _stretch_below(self) -> None:
        """The spare height goes under the last row of cards."""
        for index in range(self.grid.rowCount()):
            self.grid.setRowStretch(index, 0)
        columns = max(self._columns, 1)
        self.grid.setRowStretch((len(self.cards) + columns - 1) // columns, 1)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._place_cards()

    def toggle_full_screen(self) -> None:
        if self.isFullScreen():
            self.showNormal()
        else:
            self.showFullScreen()
