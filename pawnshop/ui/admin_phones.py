# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""Admin → Boss's phones (spec 6.12): the phones, adding and removing one, the shop
certificate's QR code, and where the phone page is found (the name, with a Check button,
the laptop's fixed address, the port, and the two choices from the phone test).

Adding the first phone takes the boss password once, on the PC. After that, adding or
removing a phone takes the boss's OK on his phone ("Type the password here instead"
always works). Every change is in the change log (Signin logs it). The one QR code adds a
phone either way: scanned in the Boss OK app, or with the camera for the web page. Each
phone's row says which it uses.
"""
from __future__ import annotations

from concurrent.futures import Future

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QHideEvent
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QLineEdit, QVBoxLayout, QWidget

from pawnshop.phone.signin import ADD_CODE_SECONDS, Phone, SigninError
from pawnshop.ui import strings as s
from pawnshop.ui.boss_check import BossCheck
from pawnshop.ui.lock import password_box
from pawnshop.ui.phone_service import NameCheck
from pawnshop.ui.qr import qr_pixmap
from pawnshop.ui.store import Store
from pawnshop.ui.widgets import (
    Card,
    Chip,
    ConfirmPanel,
    Switch,
    button,
    clear_layout,
    field,
    label,
    message,
    set_message,
    tabular,
)

ADD_POLL_MS = 1000
PAGE_COLUMN = 640  # the Phone page card's fields, notes and messages
CHECK_POLL_MS = 100
QR_SCALE = 5


def _qr_box(scale: int = QR_SCALE) -> QLabel:
    box = QLabel()
    box.setProperty("role", "qrBox")
    box.setAlignment(Qt.AlignmentFlag.AlignCenter)
    box.scale = scale
    return box


def _hint(text: str) -> QLabel:
    return label(text, "secondary", wrap=True)


def _column(width: int) -> tuple[QHBoxLayout, QVBoxLayout]:
    """A column of fixed width at the left of a card (as admin.py's): with a maximum
    width instead, Qt plans wrapped text as if it were full width, and squashes the
    boxes around it (a Check result under the name did)."""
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
        self.pending: tuple[str, str | None] | None = None  # what the boss's OK is for: ("add", None), ("remove", id)
        self.phones_before = 0
        self.check_future: Future | None = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(20)
        layout.addWidget(self._phones_card())
        layout.addWidget(self._certificate_card())
        layout.addWidget(self._page_card())
        self.add_timer = QTimer(self)
        self.add_timer.setInterval(ADD_POLL_MS)
        self.add_timer.timeout.connect(self._watch_adding)
        self.check_timer = QTimer(self)
        self.check_timer.setInterval(CHECK_POLL_MS)
        self.check_timer.timeout.connect(self._watch_check)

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
        card.body.addWidget(self.add_button, 0, Qt.AlignmentFlag.AlignLeft)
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
        texts.addWidget(_hint(s.ADD_PHONE_EXPIRES))
        self.add_url = _hint("")
        self.add_url.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        texts.addWidget(self.add_url)
        texts.addStretch()
        self.hide_add_button = button(s.HIDE_QR)
        texts.addWidget(self.hide_add_button, 0, Qt.AlignmentFlag.AlignLeft)
        inside.addLayout(texts, 1)
        self.add_box.hide()
        card.body.addWidget(self.add_box)

        self.add_button.clicked.connect(self.start_adding)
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
        top.addWidget(Chip(s.PHONE_WAY_APP if phone.is_app else s.PHONE_WAY_WEB, "info" if phone.is_app else "neutral"))
        if phone.is_app:
            top.addWidget(Chip(s.PHONE_APP_CHECK, "success"))
        else:
            top.addWidget(Chip(s.PHONE_PASSKEY if phone.has_passkey else s.PHONE_PASSWORD_ONLY,
                               "success" if phone.has_passkey else "neutral"))
        if not self.service.signin.works_here(phone):
            top.addWidget(Chip(s.PHONE_ELSEWHERE, "warning"))
        top.addStretch()
        texts.addLayout(top)
        texts.addWidget(tabular(_hint(s.phone_detail(phone.added, phone.last_used, phone.origin))))
        layout.addLayout(texts, 1)
        remove = button(s.REMOVE_PHONE, "dangerOutline")
        remove.phone_id = phone.id
        remove.clicked.connect(lambda _=False, phone=phone: self.ask_remove(phone))
        layout.addWidget(remove, 0, Qt.AlignmentFlag.AlignVCenter)
        row.remove_button = remove
        return row

    def _show_phones(self) -> None:
        clear_layout(self.rows)
        self.phone_rows: list[QFrame] = []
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
            set_message(self.page_state, s.PAGE_RUNNING.format(origins=" · ".join(service.signin.settings.origins)), "success")
        else:
            set_message(self.page_state, s.PAGE_NOT_RUNNING, "info")

    def start_adding(self) -> None:
        """The first phone: the boss password once. Later ones: his OK on a phone he has."""
        self.result.hide()
        if self.service.has_phones():
            self.pending = ("add", None)
            self.boss_check.ask(s.ACTION_ADD_PHONE)
        else:
            self.first_box.show()
            self.first_password.setFocus()

    def _first_password(self) -> None:
        password = self.first_password.text()
        if not password:
            set_message(self.first_error, s.TYPE_PASSWORD, "danger")
            return
        try:
            code = self.service.signin.start_adding(password)
        except SigninError as error:
            set_message(self.first_error, str(error), "danger")
            self.first_password.clear()
            self.first_password.setFocus()
            return
        self.first_password.clear()
        self.first_box.hide()
        self._show_add_qr(code)

    def _show_add_qr(self, code: str) -> None:
        if not self.service.start():
            self.service.signin.stop_adding()
            self._show_page_state()
            return
        url = self.service.add_url(code)
        self.add_qr_text = url  # what the QR code holds
        self.add_qr.setPixmap(qr_pixmap(url, self.add_qr.scale))
        self.add_url.setText(url.split("#")[0])  # what Chrome opens; the app reads the rest from the QR
        self.add_box.show()
        self.add_button.hide()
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
            added = phones[-1]
            text = s.PHONE_ADDED_IN_APP if added.is_app else s.PHONE_ADDED_RESULT
            set_message(self.result, text.format(name=added.name), "success")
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

    def ask_remove(self, phone: Phone) -> None:
        self.result.hide()
        self.pending = ("remove", phone.id)
        self.boss_check.ask(s.ACTION_REMOVE_PHONE.format(name=phone.name))

    def _approved(self) -> None:
        pending, self.pending = self.pending, None
        if pending is None:
            return
        kind, phone_id = pending
        if kind == "add":
            self._show_add_qr(self.service.signin.new_add_code())
        elif kind == "remove":
            try:
                phone = self.service.remove_phone(phone_id)  # the last one: the page stops too
            except StopIteration:  # removed meanwhile
                self.refresh()
                return
            set_message(self.result, s.PHONE_REMOVED_RESULT.format(name=phone.name), "success")
            self.refresh()

    def _not_approved(self) -> None:
        self.pending = None

    # ------------------------------------------------------------ the shop certificate

    def _certificate_card(self) -> Card:
        card = Card(s.CERT_TITLE, s.CERT_HINT)
        card.body.setSpacing(14)
        self.cert_button = button(s.SHOW_CERT_QR)
        self.cert_button.setProperty("variant", "tall")
        card.body.addWidget(self.cert_button, 0, Qt.AlignmentFlag.AlignLeft)
        self.cert_box = QFrame()
        self.cert_box.setObjectName("phoneRow")
        inside = QHBoxLayout(self.cert_box)
        inside.setContentsMargins(16, 16, 16, 16)
        inside.setSpacing(16)
        self.cert_qr = _qr_box()
        inside.addWidget(self.cert_qr, 0, Qt.AlignmentFlag.AlignTop)
        texts = QVBoxLayout()
        texts.setSpacing(6)
        texts.addWidget(label(s.CERT_QR_TEXT, "confirmDetail", wrap=True))
        self.cert_url = _hint("")
        self.cert_url.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        texts.addWidget(self.cert_url)
        self.cert_fingerprint = _hint("")
        self.cert_fingerprint.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        texts.addWidget(self.cert_fingerprint)
        texts.addStretch()
        self.hide_cert_button = button(s.HIDE_CERT_QR)
        texts.addWidget(self.hide_cert_button, 0, Qt.AlignmentFlag.AlignLeft)
        inside.addLayout(texts, 1)
        self.cert_box.hide()
        card.body.addWidget(self.cert_box)
        self.cert_error = message("", "danger")
        self.cert_error.hide()
        card.body.addWidget(self.cert_error)
        self.cert_button.clicked.connect(self.show_certificate)
        self.hide_cert_button.clicked.connect(self.hide_certificate)
        return card

    def show_certificate(self) -> None:
        """The download runs only while this QR shows (port 8080)."""
        self.cert_error.hide()
        try:
            certs = self.service.show_certificate()
        except OSError as error:
            set_message(self.cert_error, s.CERT_FAILED.format(error=error.strerror or error), "danger")
            return
        url = self.service.certificate_address()
        self.cert_qr.setPixmap(qr_pixmap(url, self.cert_qr.scale))
        self.cert_url.setText(s.CERT_OPENS.format(url=url))
        self.cert_fingerprint.setText(s.CERT_FINGERPRINT.format(fingerprint=certs.fingerprint))
        self.cert_box.show()
        self.cert_button.hide()
        self.hide_cert_button.setFocus()

    def hide_certificate(self) -> None:
        if self.service is not None:
            self.service.hide_certificate()
        self.cert_box.hide()
        self.cert_button.show()

    # ------------------------------------------------------------ where the page is found

    def _page_card(self) -> Card:
        card = Card(s.PHONE_PAGE_TITLE, s.PHONE_PAGE_HINT)
        card.body.setSpacing(16)
        line, column = _column(PAGE_COLUMN)

        self.name_input = QLineEdit()
        self.check_button = button(s.CHECK_NAME)
        name_row = QHBoxLayout()
        name_row.setSpacing(8)
        name_row.addWidget(self.name_input, 1)
        name_row.addWidget(self.check_button)
        name_row.setContentsMargins(0, 0, 0, 0)
        name = field(s.PHONE_NAME_FIELD, QWidget())
        name.itemAt(1).widget().setLayout(name_row)
        name.addWidget(_hint(s.PHONE_NAME_HINT))
        self.check_result = message("", "info")
        self.check_result.hide()
        name.addWidget(self.check_result)
        column.addLayout(name)

        self.address_input = QLineEdit()
        self.address_input.setPlaceholderText("192.168.1.50")
        self.use_address_button = button("")
        address_row = QHBoxLayout()
        address_row.setContentsMargins(0, 0, 0, 0)
        address_row.setSpacing(8)
        address_row.addWidget(self.address_input, 1)
        address_row.addWidget(self.use_address_button)
        address = field(s.PHONE_ADDRESS_FIELD, QWidget())
        address.itemAt(1).widget().setLayout(address_row)
        address.addWidget(_hint(s.PHONE_ADDRESS_HINT))
        self.address_note = message("", "warning")
        self.address_note.hide()
        address.addWidget(self.address_note)
        column.addLayout(address)

        self.port_input = QLineEdit()
        tabular(self.port_input)
        port_line, port_column = _column(160)
        port_column.addLayout(field(s.PHONE_PORT_FIELD, self.port_input))
        column.addLayout(port_line)

        self.address_switch = Switch(s.USE_ADDRESS_SWITCH)
        self.discoverable_switch = Switch(s.DISCOVERABLE_SWITCH)
        for switch, hint in ((self.address_switch, s.USE_ADDRESS_HINT), (self.discoverable_switch, s.DISCOVERABLE_HINT)):
            box = QVBoxLayout()
            box.setSpacing(2)
            box.addWidget(switch, 0, Qt.AlignmentFlag.AlignLeft)
            note = _hint(hint)
            note.setContentsMargins(Switch.TRACK_WIDTH + Switch.GAP, 0, 0, 0)
            box.addWidget(note)
            column.addLayout(box)
            switch.clicked.connect(lambda _=False, switch=switch: switch.set_on(not switch.on))

        self.page_confirm = ConfirmPanel(s.YES_SAVE, s.GO_BACK)
        column.addWidget(self.page_confirm)
        self.page_error = message("", "danger")
        self.page_saved = message("", "success")
        for widget in (self.page_error, self.page_saved):
            widget.hide()
            column.addWidget(widget)
        card.body.addLayout(line)
        self.save_button = button(s.SAVE_PHONE_PAGE, "primary")
        self.save_button.setProperty("variant", "tall")
        card.body.addWidget(self.save_button, 0, Qt.AlignmentFlag.AlignLeft)

        self.check_button.clicked.connect(self.check_name)
        self.use_address_button.clicked.connect(self._use_this_address)
        self.save_button.clicked.connect(self.save_page)
        self.page_confirm.confirmed.connect(self._save_page)
        for box in (self.name_input, self.address_input, self.port_input):
            box.textEdited.connect(self._page_edited)
        return card

    def _page_edited(self) -> None:
        for widget in (self.page_error, self.page_saved, self.page_confirm):
            widget.hide()
        self._show_address_note()

    def _show_address_note(self) -> None:
        mine = self.service.addresses()
        typed = self.address_input.text().strip()
        if not mine:
            set_message(self.address_note, s.ADDRESS_NO_NETWORK, "warning")
        elif typed and typed not in mine:
            set_message(self.address_note, s.ADDRESS_NOT_HERE.format(address=typed, mine=", ".join(mine)), "warning")
        else:
            self.address_note.hide()
        self.use_address_button.setText(s.USE_THIS_ADDRESS.format(ip=mine[0]) if mine else "")
        self.use_address_button.setVisible(bool(mine) and typed != mine[0])

    def _use_this_address(self) -> None:
        mine = self.service.addresses()
        if mine:
            self.address_input.setText(mine[0])
            self._page_edited()

    def check_name(self) -> None:
        name = self.name_input.text()
        try:
            self.check_future = self.service.check(name)
        except SigninError as error:
            set_message(self.check_result, str(error), "danger")
            return
        set_message(self.check_result, s.CHECKING_NAME.format(name=name.strip().lower()), "info")
        self.check_button.setEnabled(False)
        self.check_timer.start()
        self._show_page_state()

    def _watch_check(self) -> None:
        if self.check_future is None or not self.check_future.done():
            return
        self.check_timer.stop()
        self.check_button.setEnabled(True)
        result: NameCheck = self.check_future.result()
        self.check_future = None
        set_message(self.check_result, *self.check_text(result))

    def check_text(self, result: NameCheck) -> tuple[str, str]:
        if not result.found:
            return s.CHECK_NOT_FOUND.format(name=result.name), "danger"
        if result.here is None:
            return s.CHECK_ELSEWHERE.format(name=result.name, found=", ".join(result.found),
                                            mine=", ".join(result.mine) or "–"), "danger"
        if not result.answered:
            return s.CHECK_NO_ANSWER.format(name=result.name, ip=result.here, error=result.error), "warning"
        port = self.service.signin.settings.port
        url = f"https://{result.name}" + ("" if port == 443 else f":{port}")
        return s.CHECK_OK.format(name=result.name, ip=result.here, url=url), "success"

    def _port(self) -> int | None:
        text = self.port_input.text().strip()
        return int(text) if text.isdigit() and 1024 <= int(text) <= 65535 else None

    def save_page(self) -> None:
        """A new name means each phone is added again; a name or address new to the shop
        certificate means each phone installs it again: asked first, if there are phones."""
        self.page_saved.hide()
        if self._port() is None:
            set_message(self.page_error, s.PORT_NOT_NUMBER, "danger")
            self.port_input.setFocus()
            return
        settings = self.service.signin.settings
        name = self.name_input.text().strip().lower()
        if self.service.has_phones():
            if name != settings.name:
                self.page_confirm.ask(s.NEW_NAME_QUESTION.format(name=name), s.NEW_NAME_DETAIL.format(old=settings.name))
                return
            if self.service.new_authority_needed(name, self.address_input.text()):
                self.page_confirm.ask(s.NEW_CA_QUESTION, s.NEW_CA_DETAIL)
                return
        self._save_page()

    def _save_page(self) -> None:
        try:
            new_authority = self.service.save_settings(
                self.name_input.text(), self.address_input.text(), self._port(),
                use_address=self.address_switch.on, discoverable=self.discoverable_switch.on,
            )
        except SigninError as error:
            set_message(self.page_error, str(error), "danger")
            return
        self.refresh()
        set_message(self.page_saved, s.PHONE_PAGE_NEW_CA if new_authority else s.PHONE_PAGE_SAVED, "success")

    # ------------------------------------------------------------ the section

    def refresh(self) -> None:
        if self.service is None:
            return
        self._show_phones()
        self._show_page_state()
        settings = self.service.signin.settings
        self.name_input.setText(settings.name)
        self.address_input.setText(settings.address)
        self.port_input.setText(str(settings.port))
        self.address_switch.set_on(settings.use_address)
        self.discoverable_switch.set_on(settings.discoverable)
        for widget in (self.page_error, self.page_saved, self.page_confirm):
            widget.hide()
        self._show_address_note()

    def hideEvent(self, event: QHideEvent) -> None:
        """Left (another section, tab, or Lock): the QR codes go, and the download stops."""
        super().hideEvent(event)
        if not event.spontaneous():
            self.stop_adding()
            self.hide_certificate()
            self.first_box.hide()
            self.first_password.clear()
            self.pending = None
