# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
""""Use your phone" (spec 6.12): the boss's OK for one action, asked on his phone.

Shown only once a phone is added (until then each place asks for the password on the
PC, as before). The PC shows what is asking, a 60-second countdown, a QR code to the
request, Cancel, and the link "Type the password here instead", which always works: the
phone page down, no phone at hand, the 60 seconds over. Everything is logged (Signin):
approved (on which phone, how), refused, expired, cancelled, every wrong password.

The approval is acted on once only (Signin.use), for this one action.
"""
from __future__ import annotations

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QHideEvent
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from pawnshop.phone.signin import Request, SigninError
from pawnshop.ui import icons
from pawnshop.ui import strings as s
from pawnshop.ui.lock import password_box
from pawnshop.ui.qr import qr_pixmap
from pawnshop.ui.store import Store
from pawnshop.ui.widgets import ACCENT, button, label, message, set_message, tabular

POLL_MS = 250


class BossCheck(QFrame):
    approved = Signal()  # once, for the action asked
    cancelled = Signal()

    def __init__(self, store: Store, qr_scale: int = 3):
        super().__init__()
        self.store = store
        self.setObjectName("bossCheck")
        self.request: Request | None = None
        self.action, self.loan_id = "", None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)

        top = QHBoxLayout()
        top.setSpacing(10)
        badge = QLabel()
        badge.setPixmap(icons.pixmap("lock", ACCENT, 20))
        top.addWidget(badge, 0, Qt.AlignmentFlag.AlignTop)
        texts = QVBoxLayout()
        texts.setSpacing(2)
        self.title = label(s.USE_YOUR_PHONE, "confirmTitle")
        self.what = label("", "secondary", wrap=True)
        texts.addWidget(self.title)
        texts.addWidget(self.what)
        top.addLayout(texts, 1)
        self.clock = tabular(label("", "bossCheckClock"))
        top.addWidget(self.clock, 0, Qt.AlignmentFlag.AlignTop)
        layout.addLayout(top)

        middle = QHBoxLayout()
        middle.setSpacing(12)
        self.qr = QLabel()
        self.qr_scale = qr_scale
        middle.addWidget(self.qr, 0, Qt.AlignmentFlag.AlignTop)
        self.hint = label(s.BOSS_CHECK_HINT, "secondary", wrap=True)
        middle.addWidget(self.hint, 1, Qt.AlignmentFlag.AlignTop)
        layout.addLayout(middle)
        self.state = message("", "info")
        self.state.hide()
        layout.addWidget(self.state)

        buttons = QHBoxLayout()
        buttons.setSpacing(10)
        self.cancel_button = button(s.CANCEL)
        self.again_button = button(s.ASK_AGAIN, "primary")
        self.instead_button = button(s.PASSWORD_INSTEAD, "link")
        buttons.addWidget(self.cancel_button)
        buttons.addWidget(self.again_button)
        buttons.addStretch()
        buttons.addWidget(self.instead_button)
        layout.addLayout(buttons)

        self.password_row = QWidget()
        row = QHBoxLayout(self.password_row)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        self.password_input = password_box()
        self.password_input.setPlaceholderText(s.PASSWORD)
        self.ok_button = button(s.PASSWORD_INSTEAD_OK, "primary")
        row.addWidget(self.password_input, 1)
        row.addWidget(self.ok_button)
        layout.addWidget(self.password_row)
        self.error = message("", "danger")
        self.error.hide()
        layout.addWidget(self.error)

        self.timer = QTimer(self)
        self.timer.setInterval(POLL_MS)
        self.timer.timeout.connect(self.poll)
        self.cancel_button.clicked.connect(self.cancel)
        self.again_button.clicked.connect(lambda: self.ask(self.action, self.loan_id))
        self.instead_button.clicked.connect(self.show_password)
        self.ok_button.clicked.connect(self.with_password)
        self.password_input.returnPressed.connect(self.with_password)
        self.password_input.textEdited.connect(self.error.hide)
        self.hide()

    @property
    def phones(self):
        return self.store.phones

    def ask(self, action: str, loan_id: int | None = None) -> None:
        """Asks the boss's phone for `action` (what the phone shows), and shows the panel."""
        self.action, self.loan_id = action, loan_id
        service = self.phones
        service.start()
        self.request = service.signin.ask(action, loan_id)
        self.what.setText(action)
        url = f"{service.signin.settings.qr_origin}/r/{self.request.id}"
        self.qr.setPixmap(qr_pixmap(url, self.qr_scale))
        self.qr.setToolTip(url)
        if service.error:
            set_message(self.state, s.BOSS_CHECK_PAGE_DOWN.format(error=service.error), "warning")
        else:
            self.state.hide()
        self.password_row.hide()
        self.password_input.clear()
        self.error.hide()
        self.again_button.hide()
        self.instead_button.show()
        self.show()
        self.poll()
        self.timer.start()
        self.cancel_button.setFocus()

    def _status(self) -> Request:
        """The request as it is now (after a restore the phones are read again: it is gone, cancelled)."""
        try:
            return self.phones.signin.status(self.request.id)
        except KeyError:
            self.request.status = "cancelled"
            return self.request

    def poll(self) -> None:
        if self.request is None:
            return
        signin = self.phones.signin
        request = self._status()
        if request.status == "waiting":
            self.clock.setText(s.countdown(signin.seconds_left(request)))
            return
        self.timer.stop()
        self.clock.setText("")
        if request.status == "approved":
            self._done()
            return
        text = {
            "refused": s.BOSS_CHECK_REFUSED.format(phone=request.by),
            "expired": s.BOSS_CHECK_EXPIRED,
            "cancelled": s.BOSS_CHECK_CANCELLED,
        }.get(request.status, request.status)
        set_message(self.state, text, "danger" if request.status == "refused" else "warning")
        self.again_button.show()
        self.again_button.setFocus()

    def _done(self) -> None:
        """Approved: acted on once only."""
        if self.request is not None and self._status().status == "approved" and self.phones.signin.use(self.request.id):
            self.request = None
            self.timer.stop()
            self.hide()
            self.approved.emit()

    def show_password(self) -> None:
        """The backup: always works, logged, 5 wrong tries then a 1-minute wait."""
        self.instead_button.hide()
        self.password_row.show()
        self.password_input.setFocus()

    def with_password(self) -> None:
        password = self.password_input.text()
        if not password:
            set_message(self.error, s.TYPE_PASSWORD, "danger")
            return
        signin = self.phones.signin
        if self.request is None or self._status().status != "waiting":
            self.request = signin.ask(self.action, self.loan_id)  # the 60 seconds were over: a new one
        try:
            signin.approve_on_pc(self.request.id, password)
        except SigninError as error:
            set_message(self.error, str(error), "danger")
            self.password_input.clear()
            self.password_input.setFocus()
            return
        self._done()

    def _cancel_request(self) -> None:
        self.timer.stop()
        if self.request is not None and self._status().status == "waiting":
            self.phones.signin.cancel(self.request.id)
        self.request = None

    def cancel(self) -> None:
        self._cancel_request()
        self.hide()
        self.cancelled.emit()

    def hideEvent(self, event: QHideEvent) -> None:
        """Left (another tab, the screen locked): the request is cancelled, not left waiting."""
        super().hideEvent(event)
        if not event.spontaneous() and self.request is not None:
            self._cancel_request()
