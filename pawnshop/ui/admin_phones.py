# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""Admin → Boss's phones (spec 6.12): the phones, adding and removing one, the closing
summary's time (Boss OK 0.2.4), and this laptop on the Wi-Fi (its address now, for
information, and the port).

Adding the first phone takes the boss password once, on the PC. After that, adding or
removing a phone takes the boss's OK on his phone ("Type the password here instead"
always works). Every change is in the change log (Signin logs it). A phone is added by
scanning the QR code in the Boss OK app.
"""
from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QHideEvent
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QLineEdit, QVBoxLayout, QWidget

from pawnshop import closing, live_copy
from pawnshop.phone.signin import ADD_CODE_SECONDS, APPROVAL, BACKUP, Phone, SigninError, restore_code_problem
from pawnshop.ui import strings as s
from pawnshop.ui.boss_check import BossCheck
from pawnshop.ui.lock import password_box
from pawnshop.ui.qr import qr_pixmap
from pawnshop.ui.store import Store
from pawnshop.ui.widgets import (
    Card,
    Chip,
    ConfirmPanel,
    button,
    clear_layout,
    field,
    set_prop,
    label,
    message,
    set_message,
    tabular,
)

ADD_POLL_MS = 1000
LAPTOP_COLUMN = 640  # the laptop card's fields, notes and messages
QR_SCALE = 5


def _qr_box(scale: int = QR_SCALE) -> QLabel:
    box = QLabel()
    box.setProperty("role", "qrBox")
    box.setAlignment(Qt.AlignmentFlag.AlignCenter)
    box.scale = scale
    return box


def _hint(text: str) -> QLabel:
    return label(text, "secondary", wrap=True)


def _hide(*widgets: QWidget) -> None:
    for widget in widgets:
        widget.hide()


def _column(width: int) -> tuple[QHBoxLayout, QVBoxLayout]:
    """A column of fixed width at the left of a card (as admin.py's): with a maximum
    width instead, Qt plans wrapped text as if it were full width, and squashes the
    boxes around it."""
    holder = QWidget()
    holder.setFixedWidth(width)
    column = QVBoxLayout(holder)
    column.setContentsMargins(0, 0, 0, 0)
    column.setSpacing(16)
    line = QHBoxLayout()
    line.addWidget(holder)
    line.addStretch()
    return line, column


class PhonesSection(QWidget):
    def __init__(self, store: Store):
        super().__init__()
        self.store = store
        self.pending: tuple[str, str | None] | None = None  # what the boss's OK is for: ("add", kind), ("remove", id), ("kind", id)
        self.adding_kind = APPROVAL  # the phone being added: an approval phone or the shop's backup phone
        self.pending_kind = APPROVAL  # what a phone's kind is being changed to
        self.code_for: tuple[str, str | None] | None = None  # the restore code being typed: ("add"|"kind"|"change", id)
        self.new_code: str | None = None  # the restore code the boss typed, until it is used (never saved)
        self.phones_before = 0
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(20)
        layout.addWidget(self._phones_card())
        layout.addWidget(self._closing_card())
        layout.addWidget(self._laptop_card())
        self.add_timer = QTimer(self)
        self.add_timer.setInterval(ADD_POLL_MS)
        self.add_timer.timeout.connect(self._watch_adding)

    @property
    def service(self):
        return self.store.phones

    # ------------------------------------------------------------ the phones

    def _phones_card(self) -> Card:
        card = Card(s.PHONES_TITLE, s.PHONES_HINT)
        card.body.setSpacing(14)
        self.page_state = message("", "info")
        card.body.addWidget(self.page_state)
        self.rows = QVBoxLayout()
        self.rows.setSpacing(8)
        card.body.addLayout(self.rows)
        self.empty = _hint(s.PHONES_EMPTY)
        card.body.addWidget(self.empty)
        self.result = message("", "success")
        self.result.hide()
        card.body.addWidget(self.result)
        self.boss_check = BossCheck(self.store)
        self.boss_check.approved.connect(self._approved)
        self.boss_check.cancelled.connect(self._not_approved)
        card.body.addWidget(self.boss_check)

        self.add_button = button(s.ADD_PHONE, "primary", icon="plus")
        self.add_button.setProperty("variant", "tall")
        self.add_backup_button = button(s.ADD_BACKUP_PHONE, icon="plus")  # 24 Nov 2026: the shop's backup phone
        self.add_backup_button.setProperty("variant", "tall")
        adds = QHBoxLayout()
        adds.setSpacing(12)
        adds.addWidget(self.add_button)
        adds.addWidget(self.add_backup_button)
        adds.addStretch()
        card.body.addLayout(adds)
        card.body.addWidget(_hint(s.ADD_PHONE_HINT))

        self.first_box = QWidget()  # the first phone: the boss password once
        first = QVBoxLayout(self.first_box)
        first.setContentsMargins(0, 0, 0, 0)
        first.setSpacing(8)
        first.addWidget(_hint(s.ADD_PHONE_FIRST))
        row = QHBoxLayout()
        row.setSpacing(8)
        self.first_password = password_box()
        self.first_password.setPlaceholderText(s.PASSWORD)
        self.first_password.setMaximumWidth(320)
        self.first_button = button(s.SHOW_ADD_QR, "primary")
        row.addWidget(self.first_password)
        row.addWidget(self.first_button)
        row.addStretch()
        first.addLayout(row)
        self.first_error = message("", "danger")
        self.first_error.hide()
        first.addWidget(self.first_error)
        self.first_box.hide()
        card.body.addWidget(self.first_box)

        self.kind_box = QWidget()  # 24 Nov 2026: a phone's kind changed with no approval phone to ask: the password
        kind = QVBoxLayout(self.kind_box)
        kind.setContentsMargins(0, 0, 0, 0)
        kind.setSpacing(8)
        self.kind_question = label("", "confirmTitle", wrap=True)
        kind.addWidget(self.kind_question)
        row = QHBoxLayout()
        row.setSpacing(8)
        self.kind_password = password_box()
        self.kind_password.setPlaceholderText(s.PASSWORD)
        self.kind_password.setMaximumWidth(320)
        self.kind_ok_button = button(s.PASSWORD_INSTEAD_OK, "primary")
        self.kind_back_button = button(s.GO_BACK)
        row.addWidget(self.kind_password)
        row.addWidget(self.kind_ok_button)
        row.addWidget(self.kind_back_button)
        row.addStretch()
        kind.addLayout(row)
        self.kind_error = message("", "danger")
        self.kind_error.hide()
        kind.addWidget(self.kind_error)
        self.kind_box.hide()
        card.body.addWidget(self.kind_box)
        self.kind_ok_button.clicked.connect(self._kind_password)
        self.kind_password.returnPressed.connect(self._kind_password)
        self.kind_back_button.clicked.connect(self.kind_box.hide)

        self.code_box = QWidget()  # 24 Nov 2026: the shop's backup phone's restore code, typed twice
        code = QVBoxLayout(self.code_box)
        code.setContentsMargins(0, 0, 0, 0)
        code.setSpacing(8)
        self.code_title = label("", "confirmTitle", wrap=True)
        code.addWidget(self.code_title)
        code.addWidget(_hint(s.RESTORE_CODE_HINT))
        row = QHBoxLayout()
        row.setSpacing(8)
        self.code_input = password_box()
        self.code_input.setPlaceholderText(s.RESTORE_CODE_FIELD)
        self.code_repeat = password_box()
        self.code_repeat.setPlaceholderText(s.RESTORE_CODE_AGAIN)
        for box in (self.code_input, self.code_repeat):
            box.setMaximumWidth(260)
            box.setInputMethodHints(Qt.InputMethodHint.ImhDigitsOnly)
            box.textEdited.connect(lambda _=None: self.code_error.hide())
        self.code_next_button = button(s.RESTORE_CODE_NEXT, "primary")
        self.code_back_button = button(s.GO_BACK)
        row.addWidget(self.code_input)
        row.addWidget(self.code_repeat)
        row.addWidget(self.code_next_button)
        row.addWidget(self.code_back_button)
        row.addStretch()
        code.addLayout(row)
        self.code_error = message("", "danger")
        self.code_error.hide()
        code.addWidget(self.code_error)
        self.code_box.hide()
        card.body.addWidget(self.code_box)
        self.code_next_button.clicked.connect(self._code_typed)
        self.code_repeat.returnPressed.connect(self._code_typed)
        self.code_input.returnPressed.connect(self.code_repeat.setFocus)
        self.code_back_button.clicked.connect(self._code_back)

        self.add_box = QFrame()  # the QR the new phone scans
        self.add_box.setObjectName("phoneRow")
        inside = QHBoxLayout(self.add_box)
        inside.setContentsMargins(16, 16, 16, 16)
        inside.setSpacing(16)
        self.add_qr = _qr_box()
        inside.addWidget(self.add_qr, 0, Qt.AlignmentFlag.AlignTop)
        texts = QVBoxLayout()
        texts.setSpacing(6)
        texts.addWidget(label(s.ADD_PHONE_QR, "confirmTitle", wrap=True))
        self.add_kind_line = label("", "secondary", wrap=True)  # which kind it is added as
        texts.addWidget(self.add_kind_line)
        texts.addWidget(_hint(s.ADD_PHONE_EXPIRES))
        texts.addStretch()
        self.hide_add_button = button(s.HIDE_QR)
        texts.addWidget(self.hide_add_button, 0, Qt.AlignmentFlag.AlignLeft)
        inside.addLayout(texts, 1)
        self.add_box.hide()
        card.body.addWidget(self.add_box)

        self.add_button.clicked.connect(lambda: self.start_adding(APPROVAL))
        self.add_backup_button.clicked.connect(lambda: self.start_adding(BACKUP))
        self.first_button.clicked.connect(self._first_password)
        self.first_password.returnPressed.connect(self._first_password)
        self.first_password.textEdited.connect(self.first_error.hide)
        self.hide_add_button.clicked.connect(self.stop_adding)
        return card

    def _phone_row(self, phone: Phone) -> QFrame:
        row = QFrame()
        row.setObjectName("phoneRow")
        layout = QHBoxLayout(row)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(12)
        texts = QVBoxLayout()
        texts.setSpacing(4)
        top = QHBoxLayout()
        top.setSpacing(8)
        top.addWidget(label(phone.name, "itemTitle"))
        top.addWidget(Chip(s.PHONE_KIND_CHIP[phone.kind], "info" if phone.kind == BACKUP else "success"))
        top.addWidget(Chip(s.PHONE_APP_CHECK, "neutral"))
        top.addStretch()
        texts.addLayout(top)
        texts.addWidget(tabular(_hint(s.phone_detail(phone.added, phone.last_used))))
        row.copy_line = tabular(_hint(s.copy_detail(self.copies.get(phone.id), self.latest_change,
                                                    self.newer_notes.get(phone.name))))  # Boss OK 0.3.0
        row.copy_line.setVisible(phone.kind == BACKUP)  # an approval phone keeps no copy (24 Nov 2026)
        texts.addWidget(row.copy_line)
        state = self.backup_states.get(phone.id)
        row.state_line = tabular(_hint(s.backup_state_text(state.connected, state.up_to_date, state.since,
                                                             self.store.today()) if state else ""))
        row.state_line.setVisible(state is not None)
        texts.addWidget(row.state_line)
        row.code_line = row.code_button = None
        if phone.kind == BACKUP:  # its restore code: set or not, never the code itself (24 Nov 2026)
            line = QHBoxLayout()
            line.setSpacing(10)
            row.code_line = _hint(s.restore_code_text(phone.restore_code_at,
                                                      self.service.signin.restore_code_waiting(phone.id)))
            set_prop(row.code_line, "warn", not phone.restore_code_at)
            line.addWidget(row.code_line)
            row.code_button = button(s.CHANGE_RESTORE_CODE, "link")
            row.code_button.clicked.connect(lambda _=False, phone=phone: self.ask_code("change", phone))
            line.addWidget(row.code_button)
            line.addStretch()
            texts.addLayout(line)
        layout.addLayout(texts, 1)
        kind = button(s.MAKE_KIND[phone.kind])
        kind.clicked.connect(lambda _=False, phone=phone: self.ask_kind(phone))
        layout.addWidget(kind, 0, Qt.AlignmentFlag.AlignVCenter)
        row.kind_button = kind
        remove = button(s.REMOVE_PHONE, "dangerOutline")
        remove.phone_id = phone.id
        remove.clicked.connect(lambda _=False, phone=phone: self.ask_remove(phone))
        layout.addWidget(remove, 0, Qt.AlignmentFlag.AlignVCenter)
        row.remove_button = remove
        return row

    def _show_phones(self) -> None:
        clear_layout(self.rows)
        self.phone_rows: list[QFrame] = []
        self.copies = self.store.repo.phone_copies()  # how far each phone's copy is, and the PC's newest
        self.latest_change = live_copy.latest_change(self.store.repo.conn)
        self.newer_notes = self.store.repo.copy_newer_notes()  # phones that had newer records than this PC
        self.backup_states = {state.phone.id: state for state in self.service.backup_states()} if self.service else {}
        phones = list(self.service.signin.phones) if self.service else []
        for phone in phones:
            row = self._phone_row(phone)
            self.phone_rows.append(row)
            self.rows.addWidget(row)
        self.empty.setVisible(not phones)

    def _show_page_state(self) -> None:
        service = self.service
        if service.error:
            set_message(self.page_state, s.PAGE_FAILED.format(error=service.error), "danger")
        elif service.running:
            addresses = service.addresses()
            set_message(self.page_state, s.PAGE_RUNNING.format(addresses=" · ".join(addresses) or "–",
                                                               port=service.listening_port), "success")
        else:
            set_message(self.page_state, s.PAGE_NOT_RUNNING, "info")

    # ------------------------------------------------------------ the restore code (24 Nov 2026)

    def ask_code(self, purpose: str, phone: Phone | None = None) -> None:
        """The restore code, typed twice, before the boss's OK: to add the shop's backup phone, to make
        a phone it, or a new one for it."""
        self.result.hide()
        self.code_for = (purpose, phone.id if phone else None)
        self.new_code = None
        self.code_title.setText(s.RESTORE_CODE_TITLE[purpose].format(name=phone.name if phone else ""))
        self.code_input.clear()
        self.code_repeat.clear()
        self.code_error.hide()
        self.code_box.show()
        self.code_input.setFocus()

    def _code_typed(self) -> None:
        code, again = self.code_input.text().strip(), self.code_repeat.text().strip()
        problem = restore_code_problem(code) or (s.RESTORE_CODE_MISMATCH if code != again else None)
        if problem:
            set_message(self.code_error, problem, "danger")
            self.code_input.clear()
            self.code_repeat.clear()
            self.code_input.setFocus()
            return
        self.code_input.clear()
        self.code_repeat.clear()
        self.code_box.hide()
        self.new_code = code
        purpose, phone_id = self.code_for or ("", None)
        self.code_for = None
        phone = next((p for p in self.service.signin.phones if p.id == phone_id), None)
        if purpose == "add":
            self._ask_to_add(BACKUP)
        elif purpose == "kind" and phone is not None:
            self._ask_kind(phone)
        elif purpose == "change" and phone is not None:
            self.pending = ("code", phone.id)
            self._ask_ok(s.ACTION_RESTORE_CODE.format(name=phone.name))

    def _code_back(self) -> None:
        self.code_box.hide()
        self.code_for = None
        self.new_code = None

    def _set_code(self, phone_id: str | None) -> None:
        code, self.new_code = self.new_code, None
        phone = next((p for p in self.service.signin.phones if p.id == phone_id), None)
        if phone is None or code is None:
            self.refresh()
            return
        try:
            self.service.set_restore_code(phone.id, code)
        except SigninError as error:
            set_message(self.result, str(error), "danger")
            return
        set_message(self.result, s.RESTORE_CODE_SENT.format(name=phone.name), "success")
        self.refresh()

    def _ask_ok(self, action: str) -> None:
        """The boss's OK on an approval phone; with none added, the password here."""
        if self.service.has_approval_phones():
            self.boss_check.ask(action)
        else:
            self.kind_question.setText(action + "?")
            self.kind_password.clear()
            self.kind_error.hide()
            self.kind_box.show()
            self.kind_password.setFocus()

    def start_adding(self, kind: str = APPROVAL) -> None:
        """The first phone: the boss password once. Later ones: his OK on an approval phone he has
        (with only the shop's backup phone added, the password: it approves nothing). The shop's backup
        phone: its restore code first."""
        self.result.hide()
        if kind == BACKUP and self.new_code is None:
            self.ask_code("add")
            return
        self._ask_to_add(kind)

    def _ask_to_add(self, kind: str) -> None:
        self.adding_kind = kind
        if self.service.has_approval_phones():
            self.pending = ("add", kind)
            self.boss_check.ask(s.ACTION_ADD_BACKUP_PHONE if kind == BACKUP else s.ACTION_ADD_PHONE)
        else:
            self.first_box.show()
            self.first_password.setFocus()

    def _first_password(self) -> None:
        password = self.first_password.text()
        if not password:
            set_message(self.first_error, s.TYPE_PASSWORD, "danger")
            return
        try:
            code = self.service.signin.start_adding(password, self.adding_kind,
                                                    self.new_code if self.adding_kind == BACKUP else None)
        except SigninError as error:
            set_message(self.first_error, str(error), "danger")
            self.first_password.clear()
            self.first_password.setFocus()
            return
        self.first_password.clear()
        self.first_box.hide()
        self.new_code = None  # with the code being added now (in memory only)
        self._show_add_qr(code)

    def _show_add_qr(self, code: str) -> None:
        if not self.service.start():
            self.service.signin.stop_adding()
            self._show_page_state()
            return
        url = self.service.add_url(code)
        self.add_qr_text = url  # what the QR code holds
        self.add_qr.setPixmap(qr_pixmap(url, self.add_qr.scale))
        self.add_kind_line.setText(s.ADD_KIND_LINE[self.adding_kind])
        self.add_box.show()
        self.add_button.hide()
        self.add_backup_button.hide()
        self.phones_before = len(self.service.signin.phones)
        self.add_timer.start()
        self._show_page_state()
        self.hide_add_button.setFocus()

    def _watch_adding(self) -> None:
        """A new phone in the list: added. Its code used or run out: the QR goes."""
        signin = self.service.signin
        phones = signin.phones
        if len(phones) > self.phones_before:
            self.stop_adding()
            set_message(self.result, s.PHONE_ADDED_IN_APP.format(name=phones[-1].name), "success")
            self.refresh()
            return
        adding = next(iter(signin.adding.values()), None)
        if adding is None or signin.clock() - adding.started > ADD_CODE_SECONDS:
            self.stop_adding()

    def stop_adding(self) -> None:
        self.add_timer.stop()
        if self.service is not None:
            self.service.signin.stop_adding()
        self.add_box.hide()
        self.add_button.show()
        self.add_backup_button.show()

    def ask_kind(self, phone: Phone) -> None:
        """An approval phone becomes the shop's backup phone (its restore code first), or the other way:
        the boss's OK (the password with no approval phone added)."""
        self.result.hide()
        if phone.kind == APPROVAL and self.new_code is None:
            self.ask_code("kind", phone)
            return
        self._ask_kind(phone)

    def _ask_kind(self, phone: Phone) -> None:
        new = APPROVAL if phone.kind == BACKUP else BACKUP
        self.pending = ("kind", phone.id)
        self.pending_kind = new
        self._ask_ok(s.ACTION_PHONE_KIND.format(name=phone.name, kind=s.PHONE_KIND_NAMES[new]))

    def _kind_password(self) -> None:
        try:
            self.service.signin.check_password(self.kind_password.text(), "PC", self.kind_question.text().rstrip("?"))
        except SigninError as error:
            set_message(self.kind_error, str(error), "danger")
            self.kind_password.clear()
            self.kind_password.setFocus()
            return
        self.kind_box.hide()
        pending, self.pending = self.pending, None
        if pending is not None and pending[0] == "code":
            self._set_code(pending[1])
        elif pending is not None:
            self._change_kind(pending[1])

    def _change_kind(self, phone_id: str | None) -> None:
        phone = next((p for p in self.service.signin.phones if p.id == phone_id), None)
        if phone is None:  # removed meanwhile
            self.refresh()
            return
        code, self.new_code = self.new_code, None
        try:
            self.service.set_kind(phone.id, self.pending_kind, code if self.pending_kind == BACKUP else None)
        except SigninError as error:
            set_message(self.result, str(error), "danger")
            return
        set_message(self.result, s.PHONE_KIND_CHANGED[self.pending_kind].format(name=phone.name), "success")
        self.refresh()

    def ask_remove(self, phone: Phone) -> None:
        self.result.hide()
        self.pending = ("remove", phone.id)
        self.boss_check.ask(s.ACTION_REMOVE_PHONE.format(name=phone.name))

    def _approved(self) -> None:
        pending, self.pending = self.pending, None
        if pending is None:
            return
        kind, phone_id = pending
        if kind == "add":  # here phone_id is the kind
            code, self.new_code = self.new_code, None
            self._show_add_qr(self.service.signin.new_add_code(phone_id or APPROVAL, code if phone_id == BACKUP else None))
        elif kind == "code":
            self._set_code(phone_id)
        elif kind == "kind":
            self._change_kind(phone_id)
        elif kind == "remove":
            try:
                phone = self.service.remove_phone(phone_id)  # the last one: the phone link stops too
            except StopIteration:  # removed meanwhile
                self.refresh()
                return
            set_message(self.result, s.PHONE_REMOVED_RESULT.format(name=phone.name), "success")
            self.refresh()

    def _not_approved(self) -> None:
        self.pending = None
        self.new_code = None

    # ------------------------------------------------------------ the closing summary (Boss OK 0.2.4)

    def _closing_card(self) -> Card:
        card = Card(s.CLOSING_TITLE, s.CLOSING_HINT)
        card.body.setSpacing(16)
        line, column = _column(LAPTOP_COLUMN)
        self.opening_input = QLineEdit()  # Boss OK 0.3.0
        tabular(self.opening_input)
        self.closing_input = QLineEdit()
        tabular(self.closing_input)
        times = QHBoxLayout()
        times.setSpacing(16)
        for title, box in ((s.OPENING_TIME_FIELD, self.opening_input), (s.CLOSING_TIME_FIELD, self.closing_input)):
            holder = QWidget()
            holder.setFixedWidth(160)
            inner = QVBoxLayout(holder)
            inner.setContentsMargins(0, 0, 0, 0)
            inner.addLayout(field(title, box))
            times.addWidget(holder)
        times.addStretch()
        column.addLayout(times)
        column.addWidget(_hint(s.OPENING_TIME_HINT))
        self.closing_error = message("", "danger")
        self.closing_saved = message("", "success")
        for widget in (self.closing_error, self.closing_saved):
            widget.hide()
            column.addWidget(widget)
        self.closing_today = message("", "info")
        column.addWidget(self.closing_today)
        card.body.addLayout(line)
        self.closing_button = button(s.SAVE_CLOSING_TIME, "primary")
        self.closing_button.setProperty("variant", "tall")
        card.body.addWidget(self.closing_button, 0, Qt.AlignmentFlag.AlignLeft)
        self.closing_button.clicked.connect(self.save_closing_time)
        for box in (self.opening_input, self.closing_input):
            box.returnPressed.connect(self.save_closing_time)
            box.textEdited.connect(lambda: _hide(self.closing_error, self.closing_saved))
        return card

    def save_closing_time(self) -> None:
        """Logged (the change log); a time already past today makes today's summary at once."""
        _hide(self.closing_error, self.closing_saved)
        opens = closing.parse_time(self.opening_input.text())
        at = closing.parse_time(self.closing_input.text())
        for value, box in ((opens, self.opening_input), (at, self.closing_input)):
            if value is None:
                set_message(self.closing_error, s.CLOSING_TIME_NOT_READ, "danger")
                box.setFocus()
                return
        if opens >= at:
            set_message(self.closing_error, s.OPENING_AFTER_CLOSING, "danger")
            self.opening_input.setFocus()
            return
        opened = self.store.repo.set_opening_time(opens, s.CLOSING_TIME_REASON)
        changed = self.store.set_closing_time(at, s.CLOSING_TIME_REASON)
        self._show_closing()
        if changed:
            set_message(self.closing_saved, s.CLOSING_TIME_SAVED.format(time=self.closing_input.text()), "success")
        elif opened:
            set_message(self.closing_saved, s.OPENING_TIME_SAVED.format(opening=self.opening_input.text(),
                                                                        closing=self.closing_input.text()), "success")
        else:
            set_message(self.closing_saved, s.NOTHING_CHANGED, "info")

    def _show_closing(self) -> None:
        """The time, and today's summary: not made yet, or made and which phones have it."""
        repo = self.store.repo
        at = s.clock_time(datetime.combine(self.store.today(), repo.closing_time()))
        self.closing_input.setText(at)
        self.opening_input.setText(s.clock_time(datetime.combine(self.store.today(), repo.opening_time())))
        summary = repo.latest_closing_summary(self.store.today())
        if not self.service.has_phones():
            text = s.CLOSING_NO_PHONE
        elif summary is None:
            text = s.CLOSING_NOT_YET.format(time=at)
        else:
            phones = repo.closing_summary_phones(summary.id)
            sent = s.CLOSING_SENT_TO.format(phones=", ".join(
                f"{phone} ({s.clock_time(datetime.fromisoformat(when))})" for phone, when in phones))
            made = s.clock_time(datetime.fromisoformat(summary.made_at))
            text = s.CLOSING_MADE.format(time=made, phones=sent if phones else s.CLOSING_NO_PHONE_YET)
        set_message(self.closing_today, text, "info")

    # ------------------------------------------------------------ this laptop on the Wi-Fi

    def _laptop_card(self) -> Card:
        card = Card(s.LAPTOP_TITLE, s.LAPTOP_HINT)
        card.body.setSpacing(16)
        line, column = _column(LAPTOP_COLUMN)
        self.address_now = tabular(label("", "itemTitle"))
        self.address_now.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        column.addLayout(field(s.LAPTOP_ADDRESS_FIELD, self.address_now))
        self.port_input = QLineEdit()
        tabular(self.port_input)
        port_line, port_column = _column(160)
        port_column.addLayout(field(s.PHONE_PORT_FIELD, self.port_input))
        column.addLayout(port_line)
        self.port_confirm = ConfirmPanel(s.YES_SAVE, s.GO_BACK)
        column.addWidget(self.port_confirm)
        self.port_error = message("", "danger")
        self.port_saved = message("", "success")
        for widget in (self.port_error, self.port_saved):
            widget.hide()
            column.addWidget(widget)
        card.body.addLayout(line)
        self.save_button = button(s.SAVE_PORT, "primary")
        self.save_button.setProperty("variant", "tall")
        card.body.addWidget(self.save_button, 0, Qt.AlignmentFlag.AlignLeft)

        self.save_button.clicked.connect(self.save_port)
        self.port_confirm.confirmed.connect(self._save_port)
        self.port_input.textEdited.connect(self._port_edited)
        return card

    def _port_edited(self) -> None:
        for widget in (self.port_error, self.port_saved, self.port_confirm):
            widget.hide()

    def _show_address(self) -> None:
        """For information: Boss OK finds the laptop by itself when it changes."""
        mine = self.service.addresses()
        self.address_now.setText(" · ".join(mine) if mine else s.ADDRESS_NO_NETWORK)

    def _port(self) -> int | None:
        text = self.port_input.text().strip()
        return int(text) if text.isdigit() and 1024 <= int(text) <= 65535 else None

    def save_port(self) -> None:
        """Each phone saved the port when it was added: with phones, a new one is asked first."""
        self.port_saved.hide()
        port = self._port()
        if port is None:
            set_message(self.port_error, s.PORT_NOT_NUMBER, "danger")
            self.port_input.setFocus()
            return
        if self.service.has_phones() and port != self.service.signin.settings.port:
            self.port_confirm.ask(s.NEW_PORT_QUESTION.format(port=port), s.NEW_PORT_DETAIL)
            return
        self._save_port()

    def _save_port(self) -> None:
        try:
            self.service.set_port(self._port())
        except SigninError as error:
            set_message(self.port_error, str(error), "danger")
            return
        self.refresh()
        set_message(self.port_saved, s.PORT_SAVED, "success")

    # ------------------------------------------------------------ the section

    def refresh(self) -> None:
        if self.service is None:
            return
        self._show_phones()
        self._show_page_state()
        self._show_address()
        self.port_input.setText(str(self.service.signin.settings.port))
        self._port_edited()
        _hide(self.closing_error, self.closing_saved)
        self._show_closing()

    def hideEvent(self, event: QHideEvent) -> None:
        """Left (another section, tab, or Lock): the QR code goes."""
        super().hideEvent(event)
        if not event.spontaneous():
            self.stop_adding()
            self.first_box.hide()
            self.first_password.clear()
            self.kind_box.hide()
            self.kind_password.clear()
            self._code_back()  # a restore code typed is never kept
            self.code_input.clear()
            self.code_repeat.clear()
            self.pending = None
