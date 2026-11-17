# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""The PC side of the test: which address the phones open, the shop certificate's QR,
Add a phone, and a test request with "Use your phone" (or the password typed here)."""
from __future__ import annotations

import argparse
import sys
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from pawnshop.phone import certs as certs_module
from pawnshop.phone.signin import CERT_PORT, Signin, SigninError, Waiting
from pawnshop.phone.web import Server, certificate_server, phone_server
from pawnshop.ui.lock import password_box
from pawnshop.ui.qr import lan_addresses, qr_pixmap
from pawnshop.ui.widgets import Card, button, label, message, set_message
from phone_signin_test import folder as folder_module
from phone_signin_test.storage import FileStorage

ACTIONS = [  # what the app will ask the boss for (PHONE_SIGNIN_PLAN.md): a few to try
    "Open Admin",
    "Allow a payment past the 1-year date · B-1 · U Hla Maung",
    "Cancel an Add money · W-21 · ဦးကျော်မင်း",
    "Redeem without receipt · LR-4 · U Mya",
    "Show the hidden figures in Reports",
]
RESULTS = {
    "approved": "Approved",
    "refused": "Refused by the boss",
    "expired": "Expired: no answer in 60 seconds",
    "cancelled": "Cancelled on the PC",
}


class TestWindow(QWidget):
    def __init__(self, signin: Signin, cert_port: int = CERT_PORT, listen: str = "0.0.0.0"):
        super().__init__()
        self.signin, self.cert_port, self.listen = signin, cert_port, listen
        self.storage: FileStorage = signin.storage
        self.server: Server | None = None
        self.cert_server: Server | None = None
        self.certs: certs_module.Certs | None = None
        self.request_id: str | None = None
        self.adding_code: str | None = None
        self.adding_started = 0.0
        self.phone_count = len(signin.phones)
        self.setWindowTitle("Phone sign-in test")
        self.resize(1280, 860)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        outer.addWidget(scroll)
        page = QWidget()
        page.setObjectName("page")
        scroll.setWidget(page)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(28, 22, 28, 28)
        layout.setSpacing(16)
        title = QVBoxLayout()
        title.setSpacing(2)
        title.addWidget(label("Phone sign-in test", "pageTitle"))
        title.addWidget(label(
            "Stage 1 of PHONE_SIGNIN_PLAN.md. A separate test: it never touches the shop's records. "
            f"Its own folder: {signin.storage.folder}",
            "pageHint", wrap=True,
        ))
        layout.addLayout(title)
        columns = QHBoxLayout()
        columns.setSpacing(20)
        left = QVBoxLayout()
        left.setSpacing(16)
        left.addWidget(self._build_address())
        left.addWidget(self._build_password())
        left.addWidget(self._build_phones())
        left.addStretch()
        columns.addLayout(left, 5)
        right = QVBoxLayout()
        right.setSpacing(16)
        right.addWidget(self._build_actions())
        right.addWidget(self._build_log())
        right.addStretch()
        columns.addLayout(right, 6)
        layout.addLayout(columns)

        self.timer = QTimer(self)
        self.timer.setInterval(250)
        self.timer.timeout.connect(self.tick)
        self.timer.start()
        self.start_server()
        self._fill_phones()
        self._fill_log()
        self._show_password_state()

    # ------------------------------------------------------------ the address

    def _build_address(self) -> Card:
        card = Card("The address the phones open", "Big and clear, so you can check it on the phone.")
        self.address = label("", "addressBig", wrap=True)
        self.address.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        card.body.addWidget(self.address)
        self.server_state = message("", "info")
        card.body.addWidget(self.server_state)
        self.computer = label("", "secondary", wrap=True)
        card.body.addWidget(self.computer)
        row = QHBoxLayout()
        row.setSpacing(10)
        self.name_box = QComboBox()
        self.name_box.setEditable(True)
        self.name_box.setMinimumWidth(260)
        row.addWidget(self.name_box, 1)
        self.use_name_button = button("Use this name")
        row.addWidget(self.use_name_button)
        card.body.addWidget(label("Name to try (pawnshop.lan, the PC's own NAME.local, …):", "fieldLabel"))
        card.body.addLayout(row)
        card.body.addWidget(label("The laptop's fixed address (if no name works: the password only):", "fieldLabel"))
        address_row = QHBoxLayout()
        address_row.setSpacing(10)
        self.address_box = QComboBox()
        self.address_box.setEditable(True)
        self.address_box.addItems([""] + lan_addresses())
        self.address_box.setCurrentText(self.signin.settings.address)
        address_row.addWidget(self.address_box, 1)
        self.use_address_button = button("Use this address")
        address_row.addWidget(self.use_address_button)
        card.body.addLayout(address_row)
        self.qr_by_address = QCheckBox("QR codes open the address (no name works: the password only)")
        self.qr_by_address.setChecked(self.signin.settings.use_address)
        card.body.addWidget(self.qr_by_address)
        self.discoverable = QCheckBox("Ask for a discoverable passkey (try this if Add a phone fails)")
        self.discoverable.setChecked(self.signin.settings.discoverable)
        card.body.addWidget(self.discoverable)
        self.name_note = message("", "warning")
        self.name_note.hide()
        card.body.addWidget(self.name_note)
        self.use_name_button.clicked.connect(self.use_name)
        self.use_address_button.clicked.connect(self.use_address)
        self.qr_by_address.toggled.connect(self._qr_by_address)
        self.discoverable.toggled.connect(self._discoverable)
        return card

    def _fill_address(self) -> None:
        settings = self.signin.settings
        self.address.setText(settings.qr_origin)
        addresses = lan_addresses()
        self.computer.setText(
            f"This computer: {self.signin.computer} · IP: {', '.join(addresses) or 'not on a network'} · "
            f"phone pages on port {settings.port}, certificate download on port {self.cert_port}"
        )
        self.name_box.clear()
        self.name_box.addItems(settings.names)
        self.name_box.setCurrentText(settings.name)

    def start_server(self) -> None:
        if self.server is not None:
            self.server.stop()
            self.server = None
        settings = self.signin.settings
        self.certs = certs_module.ensure(self.storage.load_pem, self.storage.save_pem, settings.names,
                                         settings.address or None)
        try:
            self.server = phone_server(self.signin, self.certs, host=self.listen)
            where = " and ".join(settings.origins)
            set_message(self.server_state, f"Waiting for phones at {where}", "success")
        except OSError as error:
            set_message(self.server_state, f"Can't listen on port {settings.port}: {error}", "danger")
        self._fill_address()

    def use_name(self) -> None:
        try:
            new_authority = self.signin.use_name(self.name_box.currentText())
        except SigninError as error:
            set_message(self.name_note, str(error), "danger")
            return
        self.start_server()
        if new_authority:
            set_message(self.name_note, "A new shop certificate was made for this name: every phone must install it "
                                        "again (Get the shop certificate), and be added again.", "warning")
        else:
            set_message(self.name_note, f"Now using {self.signin.settings.name}. Phones added with another name "
                                        "must be added again for this one (a passkey belongs to one name).", "info")

    def use_address(self) -> None:
        try:
            new_authority = self.signin.use_address(self.address_box.currentText())
        except SigninError as error:
            set_message(self.name_note, str(error), "danger")
            return
        self.start_server()
        if new_authority:
            set_message(self.name_note, "A new shop certificate was made for this address: every phone must "
                                        "install it again (Get the shop certificate).", "warning")
        else:
            self.name_note.hide()

    def _qr_by_address(self, on: bool) -> None:
        try:
            self.signin.set_options(use_address=on)
        except SigninError as error:
            set_message(self.name_note, str(error), "danger")
            self.qr_by_address.setChecked(False)
            return
        self._fill_address()

    def _discoverable(self, on: bool) -> None:
        self.signin.set_options(discoverable=on)

    # ------------------------------------------------------------ the test password

    def _build_password(self) -> Card:
        card = Card("Test password", "The test's own password, not the shop's. Asked when adding a phone, "
                                     "and for the PC's backup link.")
        row = QHBoxLayout()
        row.setSpacing(10)
        self.new_password = password_box()
        self.new_password.setPlaceholderText("New test password")
        row.addWidget(self.new_password, 1)
        self.set_password_button = button("Set", "primary")
        row.addWidget(self.set_password_button)
        card.body.addLayout(row)
        self.password_note = message("", "info")
        card.body.addWidget(self.password_note)
        self.set_password_button.clicked.connect(self.set_password)
        self.new_password.returnPressed.connect(self.set_password)
        return card

    def _show_password_state(self) -> None:
        if self.storage.has_password():
            set_message(self.password_note, "A test password is set.", "success")
        else:
            set_message(self.password_note, "Set a test password first.", "warning")

    def set_password(self) -> None:
        try:
            self.storage.set_password(self.new_password.text())
        except SigninError as error:
            set_message(self.password_note, str(error), "danger")
            return
        self.new_password.clear()
        self._show_password_state()

    # ------------------------------------------------------------ phones

    def _build_phones(self) -> Card:
        card = Card("Boss's phones", "Removing a phone stops its token at once.")
        self.phones_layout = QVBoxLayout()
        self.phones_layout.setSpacing(8)
        card.body.addLayout(self.phones_layout)
        return card

    def _fill_phones(self) -> None:
        while self.phones_layout.count():
            widget = self.phones_layout.takeAt(0).widget()
            if widget is not None:
                widget.setParent(None)  # gone at once, not drawn under the new list
                widget.deleteLater()
        if not self.signin.phones:
            self.phones_layout.addWidget(label("No phone yet: everything uses the password, as now.", "secondary"))
        for phone in self.signin.phones:
            row = QWidget()
            line = QHBoxLayout(row)
            line.setContentsMargins(0, 0, 0, 0)
            used = f" · last used {phone.last_used}" if phone.last_used else ""
            line.addWidget(label(f"{phone.name} · added {phone.added}{used}", None, wrap=True), 1)
            remove = button("Remove")
            remove.clicked.connect(lambda _, phone_id=phone.id: self._remove(phone_id))
            line.addWidget(remove)
            self.phones_layout.addWidget(row)

    def _remove(self, phone_id: str) -> None:
        self.signin.remove_phone(phone_id)
        self.phone_count = len(self.signin.phones)
        self._fill_phones()

    # ------------------------------------------------------------ certificate, add a phone, a request

    def _build_actions(self) -> Card:
        card = Card("Try it")
        row = QHBoxLayout()
        row.setSpacing(10)
        self.cert_button = button("Get the shop certificate")
        self.add_button = button("Add a phone")
        row.addWidget(self.cert_button)
        row.addWidget(self.add_button)
        row.addStretch()
        card.body.addLayout(row)
        ask = QHBoxLayout()
        ask.setSpacing(10)
        self.action_box = QComboBox()
        self.action_box.addItems(ACTIONS)
        ask.addWidget(self.action_box, 1)
        self.ask_button = button("Ask the boss", "primary")
        ask.addWidget(self.ask_button)
        card.body.addLayout(ask)
        self.stack = QStackedWidget()
        card.body.addWidget(self.stack)
        self.stack.addWidget(label(
            "1. Get the shop certificate onto the phone.  2. Add a phone.  3. Ask the boss: the phone approves, "
            "refuses, or lets it run out.", "secondary", wrap=True,
        ))
        for panel in (self._build_cert_panel(), self._build_add_panel(), self._build_request_panel()):
            panel.layout().addStretch()  # what it shows stays at the top, however tall the others are
            self.stack.addWidget(panel)
        self.cert_button.clicked.connect(self.show_certificate)
        self.add_button.clicked.connect(self.start_adding)
        self.ask_button.clicked.connect(self.ask)
        return card

    def _panel(self) -> tuple[QWidget, QVBoxLayout]:
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(0, 8, 0, 0)
        layout.setSpacing(10)
        return widget, layout

    def _build_cert_panel(self) -> QWidget:
        widget, layout = self._panel()
        layout.addWidget(label("Get the shop certificate", "h2"))
        layout.addWidget(label(
            "Scan with the phone's camera, download it, then install it as a CA certificate (see the steps). "
            "This download only works while this QR is showing.", "secondary", wrap=True,
        ))
        self.cert_qr = QLabel()
        layout.addWidget(self.cert_qr)
        self.cert_url = label("", "addressSmall", wrap=True)
        layout.addWidget(self.cert_url)
        self.fingerprint = label("", "small", wrap=True)
        self.fingerprint.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self.fingerprint)
        self.cert_done = button("Done", "primary")
        layout.addWidget(self.cert_done, 0, Qt.AlignmentFlag.AlignLeft)
        self.cert_done.clicked.connect(self.hide_certificate)
        return widget

    def show_certificate(self) -> None:
        self._stop_cert_server()
        addresses = lan_addresses()
        address = addresses[0] if addresses else "127.0.0.1"
        try:
            self.cert_server = certificate_server(self.signin, self.certs, self.cert_port, host=self.listen)
        except OSError as error:
            self.cert_url.setText(f"Can't listen on port {self.cert_port}: {error}")
            self.stack.setCurrentIndex(1)
            return
        url = f"http://{address}:{self.cert_server.port}/"
        self.cert_qr.setPixmap(qr_pixmap(url))
        self.cert_url.setText(url)
        self.fingerprint.setText(f"Certificate code (SHA-256): {self.certs.fingerprint}")
        self.signin.log("certificate download: on", url=url)
        self.stack.setCurrentIndex(1)

    def _stop_cert_server(self) -> None:
        if self.cert_server is not None:
            self.cert_server.stop()
            self.cert_server = None
            self.signin.log("certificate download: off")

    def hide_certificate(self) -> None:
        self._stop_cert_server()
        self.stack.setCurrentIndex(0)

    def _build_add_panel(self) -> QWidget:
        widget, layout = self._panel()
        layout.addWidget(label("Add a phone", "h2"))
        self.add_ask = QWidget()
        ask = QHBoxLayout(self.add_ask)
        ask.setContentsMargins(0, 0, 0, 0)
        ask.setSpacing(10)
        self.add_password = password_box()
        self.add_password.setPlaceholderText("Test password, once")
        ask.addWidget(self.add_password, 1)
        self.add_go = button("Show the QR", "primary")
        ask.addWidget(self.add_go)
        layout.addWidget(self.add_ask)
        self.add_qr = QLabel()
        layout.addWidget(self.add_qr)
        self.add_text = label("", "secondary", wrap=True)
        layout.addWidget(self.add_text)
        self.add_error = message("", "danger")
        self.add_error.hide()
        layout.addWidget(self.add_error)
        self.add_go.clicked.connect(self.show_add_qr)
        self.add_password.returnPressed.connect(self.show_add_qr)
        return widget

    def start_adding(self) -> None:
        self._stop_cert_server()
        self.adding_code = None
        self.add_ask.show()
        self.add_qr.clear()
        self.add_qr.hide()
        self.add_text.setText("The test password once, then the phone scans the QR.")
        self.add_error.hide()
        self.add_password.clear()
        self.stack.setCurrentIndex(2)
        self.add_password.setFocus()

    def show_add_qr(self) -> None:
        try:
            self.adding_code = self.signin.start_adding(self.add_password.text())
        except SigninError as error:
            set_message(self.add_error, str(error), "danger")
            self.add_password.clear()
            return
        self.adding_started = self.signin.clock()
        self.phone_count = len(self.signin.phones)
        url = f"{self.signin.settings.qr_origin}/add/{self.adding_code}"
        self.add_ask.hide()
        self.add_error.hide()
        self.add_qr.setPixmap(qr_pixmap(url, 5))
        self.add_qr.show()
        self.add_text.setText(f"Scan with the phone (one time, 5 minutes): {url}")

    def _build_request_panel(self) -> QWidget:
        widget, layout = self._panel()
        self.use_phone = label("Use your phone", "useYourPhone")
        layout.addWidget(self.use_phone)
        self.request_action = label("", "h2", wrap=True)
        layout.addWidget(self.request_action)
        self.request_left = label("", "secondaryStrong")
        layout.addWidget(self.request_left)
        self.request_qr = QLabel()
        layout.addWidget(self.request_qr)
        self.request_result = message("", "info")
        self.request_result.hide()
        layout.addWidget(self.request_result)
        buttons = QHBoxLayout()
        buttons.setSpacing(10)
        self.cancel_button = button("Cancel")
        buttons.addWidget(self.cancel_button)
        buttons.addStretch()
        self.pc_link = button("Type the password here instead", "link")
        buttons.addWidget(self.pc_link)
        layout.addLayout(buttons)
        self.pc_ask = QWidget()
        pc = QHBoxLayout(self.pc_ask)
        pc.setContentsMargins(0, 0, 0, 0)
        pc.setSpacing(10)
        self.pc_password = password_box()
        self.pc_password.setPlaceholderText("Test password (logged)")
        pc.addWidget(self.pc_password, 1)
        self.pc_yes = button("Approve", "primary")
        pc.addWidget(self.pc_yes)
        self.pc_ask.hide()
        layout.addWidget(self.pc_ask)
        self.pc_error = message("", "danger")
        self.pc_error.hide()
        layout.addWidget(self.pc_error)
        self.cancel_button.clicked.connect(self.cancel)
        self.pc_link.clicked.connect(self._show_pc_password)
        self.pc_yes.clicked.connect(self.approve_on_pc)
        self.pc_password.returnPressed.connect(self.approve_on_pc)
        return widget

    def ask(self) -> None:
        self._stop_cert_server()
        request = self.signin.ask(self.action_box.currentText())
        self.request_id = request.id
        self.request_action.setText(f"{request.action} · on {request.computer}")
        self.request_qr.setPixmap(qr_pixmap(f"{self.signin.settings.qr_origin}/r/{request.id}", 5))
        self.request_qr.show()
        self.request_result.hide()
        self.pc_ask.hide()
        self.pc_error.hide()
        self.use_phone.show()
        self.cancel_button.show()
        self.pc_link.show()
        self.stack.setCurrentIndex(3)
        self.tick()

    def cancel(self) -> None:
        if self.request_id:
            self.signin.cancel(self.request_id)
            self.tick()

    def _show_pc_password(self) -> None:
        self.pc_ask.show()
        self.pc_password.setFocus()

    def approve_on_pc(self) -> None:
        try:
            self.signin.approve_on_pc(self.request_id, self.pc_password.text())
        except (SigninError, Waiting) as error:
            set_message(self.pc_error, str(error), "danger")
            self.pc_password.clear()
            return
        self.tick()

    # ------------------------------------------------------------ keeping up

    def tick(self) -> None:
        if self.request_id and self.stack.currentIndex() == 3:
            request = self.signin.status(self.request_id)
            if request.status == "waiting":
                self.request_left.setText(f"{self.signin.seconds_left(request)} seconds left")
            else:
                result = RESULTS[request.status]
                if request.status == "approved":
                    result += f" · {request.how}" + (f" · {request.by}" if request.by else "")
                elif request.by:
                    result += f" · {request.by}"
                kind = {"approved": "success", "refused": "danger"}.get(request.status, "warning")
                set_message(self.request_result, result, kind)
                for widget in (self.use_phone, self.request_qr, self.cancel_button, self.pc_link, self.pc_ask):
                    widget.hide()
                self.request_left.setText("")
        if self.adding_code and self.stack.currentIndex() == 2 and len(self.signin.phones) > self.phone_count:
            phone = self.signin.phones[-1]
            self.phone_count = len(self.signin.phones)
            self.add_qr.hide()
            self.add_text.setText(f"Added: {phone.name}. Now try Ask the boss.")
            self.adding_code = None
            self._fill_phones()
        if len(self.storage.log_lines) != self._log_shown:
            self._fill_log()

    def _build_log(self) -> Card:
        card = Card("Log", "Every request, approval, refusal, expiry and wrong password (also in log.jsonl).")
        self.log_view = label("", "logText", wrap=True)
        self.log_view.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        card.body.addWidget(self.log_view)
        self._log_shown = -1
        return card

    def _fill_log(self) -> None:
        lines = self.storage.log_lines[-14:]
        self._log_shown = len(self.storage.log_lines)
        text = []
        for line in reversed(lines):
            details = " · ".join(f"{key} {value}" for key, value in line.items() if key not in ("at", "event") and value)
            text.append(f"{line['at'][11:]}  {line['event']}" + (f"  ({details})" if details else ""))
        self.log_view.setText("\n".join(text) or "Nothing yet.")

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt's name
        self._stop_cert_server()
        if self.server is not None:
            self.server.stop()
        super().closeEvent(event)


STYLE = """
QLabel[role="addressBig"] { font-size: 30px; font-weight: 800; color: #1B4AA8; }
QLabel[role="addressSmall"] { font-size: 18px; font-weight: 700; color: #1B4AA8; }
QLabel[role="useYourPhone"] { font-size: 30px; font-weight: 800; color: #16233F; }
QLabel[role="logText"] { font-family: Menlo, Consolas, monospace; font-size: 13px; color: #3B4453; }
"""


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Phone sign-in test (Stage 1, PHONE_SIGNIN_PLAN.md)")
    parser.add_argument("--folder", type=Path, default=None, help="its own folder (default: ~/PawnShopPhoneTest)")
    parser.add_argument("--name", help="the name the phones open, e.g. pawnshop.lan or PAWNSHOP.local")
    parser.add_argument("--port", type=int, help="the phone pages' port (default 8443)")
    parser.add_argument("--address", help="the laptop's fixed address, e.g. 192.168.1.50 (password only there)")
    args = parser.parse_args(argv)
    try:
        folder = folder_module.check(args.folder or folder_module.default_folder())
    except folder_module.NotThisFolder as error:
        print(error, file=sys.stderr)
        return 1
    app = QApplication(sys.argv[:1])
    from pawnshop import app as app_module

    app_module.apply_style(app)
    app.setStyleSheet(app.styleSheet() + STYLE)
    signin = Signin(FileStorage(folder), now=datetime.now)
    if args.port:
        signin.set_options(port=args.port)
    if args.name:
        signin.use_name(args.name)
    if args.address is not None:
        signin.use_address(args.address)
    window = TestWindow(signin)
    window.show()
    return app.exec()

