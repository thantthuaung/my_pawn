# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
""""Use your phone" (spec 6.12): the boss's OK for one action, asked on his phone.

Shown only once a phone is added (until then each place asks for the password on the
PC, as before). The PC shows what is asking, a 60-second countdown, Stop asking, and the
link "Type the password here instead", which always works: the phone link down, no phone
at hand, the 60 seconds over. No QR code: the boss opens Boss OK on his phone (QR codes
are only in Admin, to set a phone up). The Boss screen shows the request too.
Everything is logged (Signin): approved (on which phone, how), refused, expired,
cancelled, every wrong password.

The approval is acted on once only (Signin.use), for this one action.
"""
from __future__ import annotations

from collections.abc import Callable, Sequence

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QHideEvent
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QScrollArea, QVBoxLayout, QWidget

from pawnshop.phone.signin import Request, SigninError, Waiting, WrongPassword
from pawnshop.ui import icons
from pawnshop.ui import strings as s
from pawnshop.ui.store import Store
from pawnshop.ui.widgets import ACCENT, button, label, message, password_box, set_message, set_prop, tabular

POLL_MS = 250


class BossCheck(QFrame):
    approved = Signal()  # once, for the action asked
    cancelled = Signal()
    resized = Signal()  # a line was shown or hidden: a place short of room lays itself out again

    def __init__(self, store: Store, narrow: bool = False, compact: bool = False):
        """`narrow`: "Type the password here instead" on a line of its own (the lock page's card).
        `compact`: one line and one row, as a receipt card's password ask (a short window has
        room for no more): no hint, what went wrong in place of "Use your phone", and the
        password box in the row."""
        super().__init__()
        self.store = store
        self.setObjectName("bossCheck")
        self.request: Request | None = None
        self.approved_request: Request | None = None  # the last one approved: who gave the OK, and how
        self.action, self.loan_id, self.shown = "", None, None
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

        self.hint = label(s.BOSS_CHECK_HINT, "secondary", wrap=True)
        layout.addWidget(self.hint)
        self.compact = compact
        if compact:
            for widget in (self.hint, self.what):
                widget.hide()
            badge.hide()
            self.title.setProperty("role", "cancelNote")
            layout.setContentsMargins(10, 10, 10, 12)
            layout.setSpacing(8)
        self.state = message("", "info")
        self.state.hide()
        layout.addWidget(self.state)

        buttons = QHBoxLayout()
        buttons.setSpacing(10)
        # Not "Cancel": on an Add money card that is the boss's own Cancel, just above it.
        self.stop_button = button(s.STOP_ASKING)
        self.again_button = button(s.ASK_AGAIN, "primary")
        self.instead_button = button(s.PASSWORD_INSTEAD, "link")
        if compact:  # a receipt card at the narrowest window: the row has room for the link only
            buttons.setSpacing(8)
            # Ask again and Stop asking on the first line, beside the countdown, as links.
            self.again_button = button(s.ASK_AGAIN, "link")
            self.stop_button = button(s.STOP_ASKING, "link")
            for widget in (self.again_button, self.stop_button):
                widget.setProperty("variant", "compact")
                top.addWidget(widget, 0, Qt.AlignmentFlag.AlignVCenter)
        else:
            buttons.addWidget(self.stop_button)
            buttons.addWidget(self.again_button)

        self.password_row = QWidget()
        row = QHBoxLayout(self.password_row)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        self.password_input = password_box()
        self.password_input.setPlaceholderText(s.PASSWORD)
        self.ok_button = button(s.PASSWORD_INSTEAD_OK, "primary")
        row.addWidget(self.password_input, 1)
        row.addWidget(self.ok_button)
        if compact:  # the row: the link, under "Use your phone"; then the password box in its place
            buttons.addWidget(self.instead_button)
            buttons.addWidget(self.password_row, 1)
        buttons.addStretch()
        layout.addLayout(buttons)
        if narrow:
            layout.addWidget(self.instead_button, 0, Qt.AlignmentFlag.AlignLeft)
        elif not compact:
            buttons.addWidget(self.instead_button)
        if not compact:
            layout.addWidget(self.password_row)
        self.error = message("", "danger")
        self.error.hide()
        layout.addWidget(self.error)

        self.timer = QTimer(self)
        self.timer.setInterval(POLL_MS)
        self.timer.timeout.connect(self.poll)
        self.stop_button.clicked.connect(self.cancel)
        self.again_button.clicked.connect(lambda: self.ask(self.action, self.loan_id, self.shown))
        self.instead_button.clicked.connect(self.show_password)
        self.ok_button.clicked.connect(self.with_password)
        self.password_input.returnPressed.connect(self.with_password)
        self.password_input.textEdited.connect(lambda _: self._say_error(""))
        self.hide()

    def _say_state(self, text: str, kind: str = "warning") -> None:
        """How the request ended, or the page being down ("" for nothing)."""
        if self.compact:
            self.title.setText(text or s.USE_YOUR_PHONE)
            set_prop(self.title, "error", bool(text))
        else:
            set_message(self.state, text, kind)

    def _say_error(self, text: str) -> None:
        """What was wrong with the password typed instead ("" for nothing)."""
        if self.compact:
            self._say_state(text)
        else:
            set_message(self.error, text, "danger")

    @property
    def phones(self):
        return self.store.phones

    def ask(self, action: str, loan_id: int | None = None, shown: str | None = None) -> None:
        """Asks the boss's phone for `action` (what the phone shows), and shows the panel. `shown`:
        what the PC's screen says instead (the Counter: no item number before the money is in)."""
        self.action, self.loan_id, self.shown = action, loan_id, shown
        service = self.phones
        service.start()
        self.request = service.signin.ask(action, loan_id)
        self.what.setText(shown or action)
        self._say_error("")  # first: on a receipt card it is the same line as the state
        if service.error:
            self._say_state(s.BOSS_CHECK_PAGE_DOWN_SHORT if self.compact else
                            s.BOSS_CHECK_PAGE_DOWN.format(error=service.error))
        else:
            self._say_state("")
        self.password_row.hide()
        self.password_input.clear()
        self.again_button.hide()
        self.instead_button.show()
        self.show()
        self.poll()
        self.timer.start()
        self.stop_button.setFocus()
        self.resized.emit()
        QTimer.singleShot(0, self, self._scroll_into_view)  # once the page has made room for it

    def _scroll_into_view(self) -> None:
        """On a short screen the panel can open below the edge: scroll to it."""
        area = self.parentWidget()
        while area is not None and not isinstance(area, QScrollArea):
            area = area.parentWidget()
        if area is not None and self.isVisible():
            area.ensureWidgetVisible(self, 0, 16)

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
            self.clock.show()
            return
        self.timer.stop()
        self.clock.hide()  # its room goes to what happened
        if request.status == "approved":
            self._done()
            return
        if self.compact:
            texts = {"refused": s.BOSS_CHECK_REFUSED_SHORT, "expired": s.BOSS_CHECK_EXPIRED_SHORT,
                     "cancelled": s.BOSS_CHECK_CANCELLED_SHORT}
        else:
            texts = {"refused": s.BOSS_CHECK_REFUSED.format(phone=request.by), "expired": s.BOSS_CHECK_EXPIRED,
                     "cancelled": s.BOSS_CHECK_CANCELLED}
        text = texts.get(request.status, request.status)
        self._say_state(text, "danger" if request.status == "refused" else "warning")
        self.again_button.show()
        self.again_button.setFocus()
        self.resized.emit()

    def _done(self) -> None:
        """Approved: acted on once only."""
        if self.request is not None and self._status().status == "approved" and self.phones.signin.use(self.request.id):
            self.approved_request = self._status()
            self.request = None
            self.timer.stop()
            self.hide()
            self.approved.emit()

    def show_password(self) -> None:
        """The backup: always works, logged, 5 wrong tries then a 1-minute wait."""
        self.instead_button.hide()
        self.password_row.show()
        self.password_input.setFocus()
        self.resized.emit()
        QTimer.singleShot(0, self, self._scroll_into_view)

    def with_password(self) -> None:
        password = self.password_input.text()
        if not password:
            self._say_error(s.TYPE_PASSWORD)
            return
        signin = self.phones.signin
        if self.request is None or self._status().status != "waiting":
            self.request = signin.ask(self.action, self.loan_id)  # the 60 seconds were over: a new one
        try:
            signin.approve_on_pc(self.request.id, password)
        except SigninError as error:
            text = str(error)
            if self.compact and isinstance(error, Waiting):
                text = s.BOSS_CHECK_WAIT_SHORT.format(seconds=error.seconds)
            elif self.compact and isinstance(error, WrongPassword):
                text = s.BOSS_CHECK_WRONG_SHORT
            self._say_error(text)
            self.password_input.clear()
            self.password_input.setFocus()
            self.resized.emit()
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


ASK, OK, PASSWORD = "ask", "ok", "password"


class BossOk:
    """For a place that asks for the boss password in place (spec 6.1, 6.12). Its step calls
    `check()` where it checked the password:

    - PASSWORD: no phone is added: the password, as before (its boxes are shown).
    - ASK: the boss's phone is asked (the panel shows where the boxes were): wait.
    - OK: he approved: the step goes on, once (`go` is called again on approval).
    """

    def __init__(self, store: Store, go: Callable[[], None], cancelled: Callable[[], None] | None = None,
                 password_widgets: Sequence[QWidget] = (), narrow: bool = False, compact: bool = False):
        self.store = store
        self.go = go
        self.password_widgets = list(password_widgets)
        self.panel = BossCheck(store, narrow=narrow, compact=compact)
        self._ok = False
        self.panel.approved.connect(self._approved)
        if cancelled is not None:
            self.panel.cancelled.connect(cancelled)

    def phones(self) -> bool:
        return self.store.has_phones()

    def prepare(self) -> None:
        """The place opens its step: the password boxes only while no phone is added."""
        self.panel.hide()
        for widget in self.password_widgets:
            widget.setVisible(not self.phones())

    def check(self, action: str, loan_id: int | None = None, shown: str | None = None) -> str:
        """`shown`: what the PC's screen says, if not `action` (the phone's)."""
        if self._ok:
            self._ok = False
            return OK
        self.prepare()
        if not self.phones():
            return PASSWORD
        self.panel.ask(action, loan_id, shown)
        return ASK

    def _approved(self) -> None:
        self._ok = True
        try:
            self.go()
        finally:
            self._ok = False  # for that one step only

    def who(self) -> str:
        """Who gave the OK just given: on his phone, or the password (with no phone, on the PC)."""
        request = self.panel.approved_request if self.phones() else None
        return s.ok_by(request.how, request.by) if request is not None else s.ok_by("password on the PC", "")

    def close(self) -> None:
        """The place closed its step: a waiting request is cancelled."""
        self.panel.hide()
