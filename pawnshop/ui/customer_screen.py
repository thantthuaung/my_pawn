# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""Customer screen (spec 6.10): the Money to count list, for customers to read from a few
metres away. A read-only window, like the Boss screen.

Customers see only names and amounts, so that is all this window is ever given
(Repo.waiting_lines): it has no item code, address or payment type that it could show.
All its text is in strings.py, so it can be changed to Burmese.
"""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QCloseEvent, QKeySequence, QResizeEvent, QShortcut, QShowEvent
from PySide6.QtWidgets import QFrame, QHBoxLayout, QVBoxLayout, QWidget

from pawnshop import calc
from pawnshop.repo import WaitingLine
from pawnshop.ui import strings as s
from pawnshop.ui.store import Store
from pawnshop.ui.widgets import clear_layout, label, tabular


class LineCard(QFrame):
    """One waiting line: the customer's full name and the amount to collect."""

    def __init__(self, line: WaitingLine):
        super().__init__()
        self.setObjectName("customerLine")
        row = QHBoxLayout(self)
        row.setContentsMargins(32, 12, 32, 12)
        row.setSpacing(32)
        self.name = label(line.customer_name, "customerName", wrap=True)
        self.amount = tabular(label(s.CUSTOMER_AMOUNT.format(amount=calc.format_ks(line.total)), "customerAmount"))
        row.addWidget(self.name, 1)
        row.addWidget(self.amount, 0, Qt.AlignmentFlag.AlignVCenter)

    def height_at(self, width: int) -> int:
        """Its height at this width (its size hint would allow for a name wrapping when it needn't)."""
        self.ensurePolished()
        return self.heightForWidth(width)


class CustomerScreen(QWidget):
    GAP = 14
    MARGIN_X, MARGIN_Y = 56, 36
    open_changed = Signal(bool)  # the window was opened (True) or closed

    def __init__(self, store: Store):
        super().__init__()
        self.store = store
        self.setObjectName("customerScreen")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setWindowTitle(s.CUSTOMER_WINDOW_TITLE)
        self.setMinimumSize(800, 480)
        self.resize(1100, 680)
        self.lines: list[WaitingLine] = []
        self.cards: list[LineCard] = []  # the lines that fit

        layout = QVBoxLayout(self)
        layout.setContentsMargins(self.MARGIN_X, self.MARGIN_Y, self.MARGIN_X, self.MARGIN_Y)
        layout.setSpacing(24)
        self.title = label("", "customerTitle", wrap=True)
        self.title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.title)
        self.rows_widget = QWidget()
        self.rows = QVBoxLayout(self.rows_widget)
        self.rows.setContentsMargins(0, 0, 0, 0)
        self.rows.setSpacing(self.GAP)
        layout.addWidget(self.rows_widget, 1)
        self.more = label("", "customerMore")
        self.more.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.more.setParent(self.rows_widget)
        self.more.hide()
        self.shop_name = label("", "customerShop", wrap=True)
        self.shop_name.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.shop_name, 1)

        QShortcut(QKeySequence(Qt.Key.Key_F11), self, self.toggle_full_screen)
        QShortcut(QKeySequence(Qt.Key.Key_Escape), self, self.showNormal)
        store.counts_changed.connect(self.refresh)
        store.shop_name_changed.connect(self.refresh)

    def refresh(self) -> None:
        """Read the lines again. Closed, it does nothing: opening it reads them."""
        if not self.isVisible():
            return
        self.lines = self.store.repo.waiting_lines()  # oldest first
        waiting = bool(self.lines)
        self.title.setText(s.CUSTOMER_TITLE)
        self.title.setVisible(waiting)
        self.rows_widget.setVisible(waiting)
        self.shop_name.setText("" if waiting else self.store.repo.shop_name() or "")
        self.shop_name.setVisible(not waiting)
        self._fill()

    def _fill(self) -> None:
        """As many lines as fit, oldest first; and "+ 3 more" for the rest. The cards are
        made only until the space runs out, however long the list is."""
        self.rows.removeWidget(self.more)  # kept: everything else in the list is made again
        self.more.hide()
        clear_layout(self.rows)
        self.cards = []
        if not self.lines:
            return
        width = self.width() - 2 * self.MARGIN_X
        room = self._room(width)
        self.more.setText(s.CUSTOMER_MORE.format(n=len(self.lines)))
        self.more.ensurePolished()
        more_height = self.more.sizeHint().height()
        used = 0
        for index, line in enumerate(self.lines):
            card = LineCard(line)
            self.rows.addWidget(card)
            after = used + (self.GAP if self.cards else 0) + card.height_at(width)
            needed = after if index == len(self.lines) - 1 else after + self.GAP + more_height
            if needed > room and self.cards:  # the oldest line always shows
                self.rows.removeWidget(card)
                card.hide()
                card.deleteLater()
                break
            self.cards.append(card)
            used = after
        hidden = len(self.lines) - len(self.cards)
        self.more.setText(s.CUSTOMER_MORE.format(n=hidden))
        if hidden:
            self.rows.addWidget(self.more)
        self.more.setVisible(bool(hidden))
        self.rows.addStretch()

    def _room(self, width: int) -> int:
        """The height for the lines: worked out from the window, as the title may have
        only just been shown or changed, so not laid out yet."""
        self.title.ensurePolished()
        return self.height() - 2 * self.MARGIN_Y - self.title.heightForWidth(width) - self.layout().spacing()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        if self.lines:
            self._fill()

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        self.refresh()
        if not event.spontaneous():
            self.open_changed.emit(True)

    def closeEvent(self, event: QCloseEvent) -> None:
        super().closeEvent(event)
        self.open_changed.emit(False)

    def toggle_full_screen(self) -> None:
        if self.isFullScreen():
            self.showNormal()
        else:
            self.showFullScreen()
