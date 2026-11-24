# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""Admin → Backup → Restore from the boss's phone (spec 6.12, Boss OK 0.3.0, stage 5).

A QR code with a one-time code: the boss scans it in Boss OK (More → Restore a PC from this
phone), picks a copy and confirms with his fingerprint. The copy is checked here while he
waits (pawnshop.phone.restore); then this PC says what it is, and only Yes, restore replaces
the records (a copy of them is made first, as for a backup file). The phone that sent it is
added to this PC; the others are added again (their keys never leave a PC).

Also the warning before a backup file is restored when a phone has newer records than it.
"""
from __future__ import annotations

import logging
import sqlite3

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout

from pawnshop import live_copy
from pawnshop.phone import restore as phone_restore
from pawnshop.repo import RepoError
from pawnshop.ui import strings as s
from pawnshop.ui.qr import qr_pixmap
from pawnshop.ui.store import Store
from pawnshop.ui.widgets import button, label, message, set_message

log = logging.getLogger("pawnshop")
WATCH_MS = 300
QR_SCALE = 5


class PhoneRestorePanel(QFrame):
    """The QR code, what the phone's copy is once checked, and Yes, restore."""

    finished = Signal(str, str)  # what happened (the Backup section's message), and its kind

    def __init__(self, store: Store):
        super().__init__()
        self.store = store
        self.setObjectName("phoneRow")
        inside = QHBoxLayout(self)
        inside.setContentsMargins(16, 16, 16, 16)
        inside.setSpacing(16)
        self.qr = QLabel()
        self.qr.setProperty("role", "qrBox")
        self.qr.setAlignment(Qt.AlignmentFlag.AlignCenter)
        inside.addWidget(self.qr, 0, Qt.AlignmentFlag.AlignTop)
        texts = QVBoxLayout()
        texts.setSpacing(6)
        self.title = label(s.RESTORE_PHONE_SCAN, "confirmTitle", wrap=True)
        self.detail = label(s.RESTORE_PHONE_EXPIRES, "secondary", wrap=True)
        self.status = label(s.RESTORE_PHONE_WAITING, "secondary", wrap=True)
        self.older = message("", "danger")  # the copy is older than this PC's records: what goes
        self.older.hide()
        for widget in (self.title, self.detail, self.older, self.status):
            texts.addWidget(widget)
        texts.addStretch()
        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        self.cancel_button = button(s.CANCEL)
        self.yes_button = button(s.YES_RESTORE, "primary")
        self.yes_button.setProperty("kind", "danger")
        buttons.addWidget(self.cancel_button)
        buttons.addWidget(self.yes_button)
        buttons.addStretch()
        texts.addLayout(buttons)
        inside.addLayout(texts, 1)
        self.timer = QTimer(self)
        self.timer.setInterval(WATCH_MS)
        self.timer.timeout.connect(self._watch)
        self.cancel_button.clicked.connect(self.cancel)
        self.yes_button.clicked.connect(self.restore)
        self.qr_text = ""  # what the QR code holds
        self.hide()

    @property
    def service(self):
        return self.store.phones

    def begin(self) -> None:
        """A new one-time code, on the screen."""
        url = self.service.start_restore()
        if url is None:
            self.finished.emit(s.RESTORE_PHONE_NO_LINK.format(error=self.service.error), "danger")
            return
        self.qr_text = url
        self.qr.setPixmap(qr_pixmap(url, QR_SCALE))
        self.qr.show()
        self.older.hide()
        self.title.setText(s.RESTORE_PHONE_SCAN)
        self.detail.setText(s.RESTORE_PHONE_EXPIRES)
        self.status.setText(s.RESTORE_PHONE_WAITING)
        self.status.show()
        self.yes_button.hide()
        self.show()
        self.timer.start()
        self.cancel_button.setFocus()

    def _watch(self) -> None:
        session = self.service.restore.session()
        if session is None:
            return self._close()
        if session.state == phone_restore.CHECKING:
            self.status.setText(s.RESTORE_PHONE_CHECKING.format(phone=session.phone))
        elif session.state == phone_restore.READY and not self.yes_button.isVisible():
            info = session.info
            self.qr.hide()
            self.title.setText(s.RESTORE_PHONE_QUESTION.format(phone=session.phone))
            when = s.log_time(info.newest) if info.newest else s.NEVER
            self.detail.setText(s.RESTORE_PHONE_DETAIL.format(
                loans=s.loans_count(info.loans), when=when, phone=session.phone,
                which=s.copy_kind_text(session.kind, session.made)))
            self.status.hide()
            set_message(self.older, older_text(self.store.repo.conn, info.newest, s.RESTORE_OLDER_COPY), "danger")
            self.yes_button.show()
            self.yes_button.setFocus()
        elif session.state == phone_restore.FAILED:
            self._close(s.RESTORE_PHONE_FAILED.format(phone=session.phone or s.NEVER, problem=session.problem), "danger")
        elif session.state == phone_restore.CANCELLED:
            if session.problem == "time":
                self._close(s.RESTORE_PHONE_RAN_OUT, "info")
            else:
                self._close(s.RESTORE_PHONE_CANCELLED if session.by_phone else "", "info")

    def restore(self) -> None:
        """Yes, restore: the records replaced (a copy of them first), and the phone added."""
        session = self.service.restore.session()
        if session is None or session.state != phone_restore.READY:
            return
        self.timer.stop()
        label_text = s.restore_phone_label(session.phone, session.kind, session.made)
        try:
            before = self.store.restore(session.built, s.RESTORE_PHONE_REASON, label_text, "restore_phone")
        except (OSError, sqlite3.Error, RepoError) as error:
            log.error("Restore from %s's copy failed", session.phone, exc_info=True)
            self.service.restore.failed(str(error))
            self._close(s.RESTORE_FAILED.format(reason=error), "danger")
            return
        phone = self.service.finish_restore(session)
        log.info("Restored from %s; the records from before are in %s", label_text, before)
        self.hide()
        self.finished.emit(s.RESTORED_FROM_PHONE.format(label=label_text, copy=before, phone=phone.name), "success")

    def cancel(self) -> None:
        """Cancel, or Admin left the page: nothing restored, the code opens nothing."""
        if self.isVisible() or self.timer.isActive():
            self.service.stop_restore()
        self._close()

    def _close(self, text: str = "", kind: str = "info") -> None:
        self.timer.stop()
        if self.service is not None:
            self.service.stop_restore()
        self.hide()
        if text:
            self.finished.emit(text, kind)


def older_text(conn, restored_newest: str, template: str) -> str:
    """"This PC has records up to 21 Nov 2026 · 5:40 PM. Restoring this copy removes everything after
    20 Nov 2026 · 6:00 PM." when what is restored is older than this PC's records; else ""."""
    mine = live_copy.newest(conn)
    if not mine or (restored_newest and restored_newest >= mine):
        return ""
    return template.format(pc=s.log_time(mine), copy=s.log_time(restored_newest) if restored_newest else s.NEVER)


class NewerOnPhoneBox(QFrame):
    """Before a backup file is restored: "Boss's Samsung has newer records (2:14 PM today). Restore
    from the phone instead?" (Restore from the phone / Restore the file anyway / Go back)."""

    from_phone = Signal()
    anyway = Signal()

    def __init__(self):
        super().__init__()
        self.setObjectName("confirmPanel")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)
        self.question = label("", "confirmTitle", wrap=True)
        self.detail = label("", "confirmDetail", wrap=True)
        layout.addWidget(self.question)
        layout.addWidget(self.detail)
        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        self.back_button = button(s.GO_BACK)
        self.anyway_button = button(s.RESTORE_FILE_ANYWAY)
        self.phone_button = button(s.RESTORE_FROM_THE_PHONE, "primary")
        for widget in (self.back_button, self.anyway_button, self.phone_button):
            buttons.addWidget(widget, 1)
        layout.addLayout(buttons)
        self.back_button.clicked.connect(self.hide)
        self.anyway_button.clicked.connect(lambda: (self.hide(), self.anyway.emit()))
        self.phone_button.clicked.connect(lambda: (self.hide(), self.from_phone.emit()))
        self.hide()

    def ask(self, question: str, detail: str) -> None:
        self.question.setText(question)
        self.detail.setText(detail)
        self.show()
        self.phone_button.setFocus()
