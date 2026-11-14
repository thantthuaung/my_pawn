# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""The password in front of Night entry, Reports, Admin and History (spec 6.1).

LockGate holds a screen behind a LockPage. The main window locks the gate again
when the user leaves its tab or presses Lock. Before the owner has set the
password (first use), the lock page asks for a new one instead.
The look follows the locked state in design/mockup/*.html.
"""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QShowEvent
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QSizePolicy,
    QSpacerItem,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from pawnshop import security
from pawnshop.ui import icons
from pawnshop.ui import strings as s
from pawnshop.ui.store import Store
from pawnshop.ui.widgets import ACCENT, Notice, button, field, label, message, set_message


CARD_WIDTH = 420
NOTE_WIDTH = 560  # the most a note above the card grows to, then it wraps


def password_box() -> QLineEdit:
    box = QLineEdit()
    box.setEchoMode(QLineEdit.EchoMode.Password)
    box.setProperty("variant", "password")
    return box


def new_password_problem(new: str, again: str) -> str | None:
    """Why a new password can't be used, or None."""
    if len(new) < security.MIN_LENGTH:
        return s.PASSWORD_TOO_SHORT.format(n=security.MIN_LENGTH)
    if new != again:
        return s.PASSWORDS_DIFFER
    return None


def password_problem(store: Store, password: str, empty: str = s.TYPE_PASSWORD) -> str | None:
    """Why `password` is not the password (`empty`: what to say when nothing was typed), or None.
    Also for the steps that ask for it in place (Lost receipts: proof, redeem, not found)."""
    if not password:
        return empty
    stored = store.repo.password()
    if stored is None or not security.check_password(password, *stored):
        return s.WRONG_PASSWORD
    return None


class LockPage(QWidget):
    accepted = Signal()  # the right password, or a new one was set

    def __init__(self, store: Store, screen_name: str):
        super().__init__()
        self.store = store
        self.screen_name = screen_name
        outer = QVBoxLayout(self)
        outer.setContentsMargins(32, 0, 32, 32)
        outer.setSpacing(20)
        # 72 above the card (with the spacing), less when a long note needs the room, so the
        # password box never goes off the bottom of a short window.
        outer.addSpacerItem(QSpacerItem(0, 72 - 20, QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Preferred))
        # e.g. Night entry's list was brought back. In a row of its own, between stretches,
        # as the card: added to the page with an alignment, it was given one line's height
        # for its wrapped text, so its lines were drawn on top of each other.
        self.note = Notice("info")
        self.note.setMinimumWidth(CARD_WIDTH)  # at least as wide as the card under it
        self.note.setMaximumWidth(NOTE_WIDTH)
        note_row = QHBoxLayout()
        note_row.addStretch()
        note_row.addWidget(self.note)
        note_row.addStretch()
        outer.addLayout(note_row)

        card = QFrame()
        card.setObjectName("card")
        card.setFixedWidth(CARD_WIDTH)
        self.card = card
        layout = QVBoxLayout(card)
        layout.setContentsMargins(32, 32, 32, 32)
        layout.setSpacing(16)
        badge = QLabel()
        badge.setObjectName("lockBadge")
        badge.setFixedSize(56, 56)
        badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        badge.setPixmap(icons.pixmap("lock", ACCENT, 28))
        layout.addWidget(badge)
        self.title = label("", "lockTitle", wrap=True)
        self.hint = label("", "lockHint", wrap=True)
        layout.addWidget(self.title)
        layout.addWidget(self.hint)
        self.password_input = password_box()
        self.repeat_input = password_box()
        self.password_field = QWidget()
        self.password_layout = field(s.PASSWORD, self.password_input)
        self.password_layout.setContentsMargins(0, 0, 0, 0)
        self.password_field.setLayout(self.password_layout)
        layout.addWidget(self.password_field)
        self.repeat_field = QWidget()
        repeat_layout = field(s.REPEAT_PASSWORD, self.repeat_input)
        repeat_layout.setContentsMargins(0, 0, 0, 0)
        self.repeat_field.setLayout(repeat_layout)
        layout.addWidget(self.repeat_field)
        self.error = message("", "danger")
        self.error.hide()
        layout.addWidget(self.error)
        self.unlock_button = button(s.UNLOCK, "primary")
        self.unlock_button.setProperty("variant", "tall")
        layout.addWidget(self.unlock_button)
        row = QHBoxLayout()
        row.addStretch()
        row.addWidget(card)
        row.addStretch()
        outer.addLayout(row)
        outer.addStretch()

        self.password_input.returnPressed.connect(self.submit)
        self.repeat_input.returnPressed.connect(self.submit)
        self.unlock_button.clicked.connect(self.submit)
        for box in (self.password_input, self.repeat_input):
            box.textEdited.connect(self.error.hide)
        self.reset()

    def first_use(self) -> bool:
        return self.store.repo.password() is None

    def reset(self) -> None:
        """Empty boxes, in the right mode: unlock, or set the password on first use."""
        first = self.first_use()
        self.title.setText(s.SET_PASSWORD_TITLE if first else s.LOCKED_TITLE.format(screen=self.screen_name))
        self.hint.setText(s.SET_PASSWORD_HINT if first else s.LOCKED_HINT)
        self.password_layout.itemAt(0).widget().setText(s.NEW_PASSWORD if first else s.PASSWORD)
        self.repeat_field.setVisible(first)
        self.unlock_button.setText(s.SET_PASSWORD if first else s.UNLOCK)
        self.password_input.clear()
        self.repeat_input.clear()
        self.error.hide()

    def submit(self) -> None:
        password = self.password_input.text()
        if self.first_use():
            problem = new_password_problem(password, self.repeat_input.text())
            if problem:
                self._problem(problem)
                return
            self.store.repo.set_password(*security.hash_password(password), s.PASSWORD_SET_REASON)
        else:
            problem = password_problem(self.store, password)
            if problem:
                self._problem(problem)
                return
        self.reset()
        self.accepted.emit()

    def _problem(self, text: str) -> None:
        set_message(self.error, text, "danger")
        self.password_input.clear()
        self.repeat_input.clear()
        self.password_input.setFocus()

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        if not event.spontaneous():
            self.reset()  # the mode changes once the password is set on another tab
            self.password_input.setFocus()


class LockGate(QStackedWidget):
    """`screen` behind the lock page; locked until the password is typed."""

    unlocked = Signal()
    locked = Signal()  # left, or Lock pressed (Night entry's date goes back to today)

    def __init__(self, store: Store, screen: QWidget, screen_name: str):
        super().__init__()
        self.screen = screen
        self.lock_page = LockPage(store, screen_name)
        self.addWidget(self.lock_page)
        self.addWidget(screen)
        self.lock_page.accepted.connect(self.unlock)

    def is_unlocked(self) -> bool:
        return self.currentWidget() is self.screen

    def unlock(self) -> None:
        self.lock_page.note.hide()
        self.setCurrentWidget(self.screen)
        self.unlocked.emit()

    def lock(self) -> None:
        self.lock_page.reset()
        self.setCurrentWidget(self.lock_page)
        self.locked.emit()
