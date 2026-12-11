# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""A test shop for the screen tests: a fresh database with the windows open (drawn off screen).
And a pretend Boss OK app, for the boss's phones (spec 6.12)."""
import base64
import http.client
import json
import ssl
from datetime import date, datetime

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

from PySide6 import QtGui
from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, Qt
from PySide6.QtGui import QFontMetricsF, QPainterPath, QTextLayout
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QAbstractButton,
    QAbstractScrollArea,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QStyle,
    QStyleOptionButton,
    QStyleOptionFrame,
    QStyleOptionTab,
    QTabBar,
    QWidget,
)

from pawnshop import db, security
from pawnshop.phone import certs as certs_module
from pawnshop.phone.signin import app_add_message, app_approve_message
from pawnshop.repo import CaseStep, NewLoan, Repo
from pawnshop.ui.boss_screen import BossScreen
from pawnshop.ui.fast_table import BURMESE_LETTERS, FastTable, line_height
from pawnshop.ui.lock import new_password_problem
from pawnshop.ui.main_window import MIN_HEIGHT, MIN_WIDTH, MainWindow, TabBar, weighed
from pawnshop.ui.phone_service import PhoneService
from pawnshop.ui.store import Store
from pawnshop.ui.widgets import Label, letters

TODAY = date(2026, 10, 21)
PASSWORD = "gold-1234"
LAPTOP_ADDRESS = "192.168.77.7"  # the test laptop's address on the shop network


class PhoneClock:
    """Seconds, for phone sign-in: moved by the tests."""

    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def b64u(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def unb64u(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


class SoftApp:
    """A pretend Boss OK app, doing what the real one does (PHONE_APP_PLAN.md): it reads
    Admin's QR code, trusts the laptop only by its key's pin (no certificate authority,
    name or address), keeps an EC P-256 key of its own (the phone keeps it in its secure
    chip and uses it only after the fingerprint or its PIN) and signs with it."""

    def __init__(self, name: str = "Boss's Samsung"):
        self.name = name
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.token: str | None = None
        self.pin = self.port = None
        self.addresses: list[str] = []

    @property
    def public(self) -> str:
        return b64u(self.key.public_key().public_bytes(serialization.Encoding.DER,
                                                       serialization.PublicFormat.SubjectPublicKeyInfo))

    def sign(self, message: bytes) -> str:
        return b64u(self.key.sign(message, ec.ECDSA(hashes.SHA256())))

    def scan(self, qr: str) -> str:
        """Reads Admin's QR code as the app does: the code, the pin, the addresses, the port."""
        page, _, extra = qr.partition("#")
        parts = extra.split("&")
        assert parts[0] == "boss-ok"
        fields = dict(part.split("=", 1) for part in parts[1:])
        self.pin, self.port, self.addresses = fields["k"], int(fields["p"]), fields["a"].split(",")
        return page.rsplit("/add/", 1)[1]

    def scan_restore(self, qr: str) -> str:
        """Admin → Backup → Restore from the boss's phone's QR code (Boss OK 0.3.0): the same form, /restore/."""
        page, _, extra = qr.partition("#")
        fields = dict(part.split("=", 1) for part in extra.split("&")[1:])
        self.pin, self.port, self.addresses = fields["k"], int(fields["p"]), fields["a"].split(",")
        return page.rsplit("/restore/", 1)[1]

    def send_copy(self, query: str, body: bytes) -> tuple[int, dict]:
        """POST /app/restore/copy: the copy itself, gzip, with what it is in the query (as Boss OK sends it)."""
        connection = Pinned(self.port, self.pin)
        connection.timeout = 30
        connection.request("POST", f"/app/restore/copy?{query}", body,
                           {"Content-Type": "application/gzip", "Content-Length": str(len(body))})
        response = connection.getresponse()
        data = response.read()
        connection.close()
        return response.status, json.loads(data or b"{}")

    def add_body(self, code: str) -> dict:
        return {"code": code, "name": self.name, "key": self.public, "proof": self.sign(app_add_message(code))}

    def signature(self, request_id: str, challenge: bytes) -> str:
        """After the fingerprint (or the phone's PIN): the key signs that one request."""
        return self.sign(app_approve_message(request_id, challenge))

    def approval(self, request: dict) -> dict:
        return {"id": request["id"], "signature": self.signature(request["id"], unb64u(request["challenge"]))}

    def call(self, method: str, path: str, body: dict | None = None, token: str | None = "mine",
             origin: str | None = None, raw: bool = False) -> tuple[int, dict]:
        """`raw`: the answer's bytes (a full copy), not its JSON."""
        token = self.token if token == "mine" else token
        return app_call(self.port, self.pin, method, path, body, token, origin, raw)


class Pinned(http.client.HTTPSConnection):
    """Connects as the app does: the laptop is trusted only if its certificate's key has the
    QR code's pin (not by any certificate authority, name or address)."""

    def __init__(self, port: int, pin: str):
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE  # the pin is the check
        super().__init__("127.0.0.1", port, context=context, timeout=5)
        self.pin = pin

    def connect(self) -> None:
        super().connect()
        cert = x509.load_der_x509_certificate(self.sock.getpeercert(binary_form=True))
        if certs_module.key_pin(cert.public_key()) != self.pin:
            self.sock.close()
            raise ssl.SSLError("not the shop's laptop: its key has another pin")


def app_call(port, pin, method, path, body=None, token=None, origin=None, raw=False):
    """One call to the phone link, as the app makes it: (status, its JSON); `raw`: its bytes."""
    connection = Pinned(port, pin)
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if origin:
        headers["Origin"] = origin
    connection.request(method, path, json.dumps(body) if body is not None else None, headers)
    response = connection.getresponse()
    data = response.read()
    connection.close()
    return response.status, data if raw else json.loads(data or b"{}")


RESTORE_CODE = "59031472"  # the shop's backup phone's restore code in the tests (24 Nov 2026)


def add_app(shop_or_service, name: str = "Boss's Samsung", kind: str = "approval") -> SoftApp:
    """The app added with a one-time code, as from Admin's QR code (the boss said yes),
    with the phone link running. `kind`: an approval phone, or "backup", the shop's backup
    phone (24 Nov 2026: only that one keeps a copy of the records)."""
    service = getattr(shop_or_service, "phones", shop_or_service)
    assert service.start()
    app = SoftApp(name)
    code = app.scan(service.add_url(service.signin.new_add_code(kind, RESTORE_CODE if kind == "backup" else None)))
    status, data = app.call("POST", "/app/add", app.add_body(code), token=None)
    assert status == 200, data
    app.token = data["token"]
    return app


def app_approves(signin, app: SoftApp, request_id: str):
    """On his phone the boss presses Approve, with his fingerprint: the app's signature."""
    request = signin.requests[request_id]
    return signin.approve_in_app(app.token, request_id, app.signature(request_id, request.challenge))


class Shop:
    """A test database with the main window (at its minimum, 1366×690) and the Boss screen open.

    The password is set (PASSWORD) unless `password` is False (first use)."""

    def __init__(self, tmp_path, qapp, password=True):
        self.qapp = qapp
        self.db_path = tmp_path / "pawnshop.db"
        self.conn = db.connect(self.db_path)
        self.repo = Repo(self.conn, now=lambda: datetime(2026, 10, 21, 10, 0))
        if password and self.repo.password() is None:
            self.repo.set_password(*security.hash_password(PASSWORD), "Set for the test")
        self.today = TODAY
        # The boss's phones (spec 6.12): the phone link only on this computer, on a free
        # port; a clock the tests move (a request lasts 60 seconds of it).
        self.phone_clock = PhoneClock()
        self.phones = PhoneService(
            self.db_path, lambda: self.repo.now(), host="127.0.0.1", port=0, clock=self.phone_clock,
            new_password_problem=new_password_problem, addresses=lambda: [LAPTOP_ADDRESS],
        )
        self.store = Store(self.repo, today=lambda: self.today, db_path=self.db_path, phones=self.phones)
        self.boss = BossScreen(self.store)
        self.draft_path = tmp_path / "pawnshop_night_draft.json"
        self.window = MainWindow(
            self.store, self.boss, lambda: None, is_sample=False, night_draft=self.draft_path
        )
        self.window.resize(MIN_WIDTH, MIN_HEIGHT)
        self.window.show()
        self.boss.show()
        self.counter = self.window.counter
        self.night = self.window.night_entry
        self.settle()

    def settle(self):
        self.qapp.processEvents()
        self.qapp.processEvents()

    def close(self):
        self.night.entries.clear()  # closing would otherwise ask about unsaved loans
        for job in self.repo.waiting_count_jobs():  # ... or about money still to count
            self.repo.cancel_count_job(job.id)
        self.window.close()
        self.boss.close()
        self.phones.close()
        self.conn.close()

    def open_tab(self, index, password=PASSWORD):
        """Click a tab and, for Night entry, Reports, Admin and History, type the password.
        Returns the tab's screen (Lost receipts has no lock page in front of it)."""
        self.window.tab_bar.setCurrentIndex(index)
        self.window.activateWindow()
        self.settle()
        gate = self.window.pages.currentWidget()
        if hasattr(gate, "lock_page") and not gate.is_unlocked():
            page = gate.lock_page
            if page.phone_mode():  # the boss's phone is asked: the password on the PC instead (spec 6.12)
                panel = page.boss_ok.panel
                panel.instead_button.click()
                panel.password_input.setText(password)
                panel.ok_button.click()
            else:
                page.password_input.setText(password)
                page.unlock_button.click()
            self.settle()
            return gate.screen
        return gate.screen if hasattr(gate, "lock_page") else gate

    def add_loan(self, pawn_date, amount, code="B-14", name="U Aung Kyaw"):
        [loan] = self.repo.add_loans(
            [NewLoan(pawn_date, code, name, "No. 12, Bogyoke Road", amount, "Gold necklace, 1 kyattha")]
        )
        return loan

    def find(self, loan):
        """Search by the receipt's first line, then click the customer's card."""
        c = self.counter
        c.date_input.set_value(loan.pawn_date)
        c.amount_input.set_value(loan.original_amount)
        c.search_button.click()
        card = next(card for card in c.result_cards if card.loan_id == loan.id)
        QTest.mouseClick(card, Qt.MouseButton.LeftButton)
        self.settle()
        return c

    def collect(self):
        self.counter.main_button.click()
        self.counter.confirm.yes_button.click()
        self.settle()

    def set_today(self, day):
        self.today = day
        self.store.check_day()


def old_proof(repo, case_id, id_name="U Mya", id_number="12/KaMaYa(N)123456", head="U Tin Maung",
              village="Ward 5, Kamayut", letter=date(2026, 10, 19)):
    """The proof as staff recorded it on screen before 16 Nov 2026 (the ID card and the
    village head's letter), saved as that version saved it; kept, read-only, since."""
    repo.conn.execute(
        """
        UPDATE lost_cases SET status = 'proof', proof_id_name = ?, proof_id_number = ?, proof_village_head = ?,
            proof_village = ?, proof_letter_date = ?, proof_signed = 1
        WHERE id = ?
        """,
        (id_name, id_number, head, village, letter.isoformat(), case_id),
    )
    repo._lost_step(case_id, CaseStep.PROOF)
    return repo.get_lost_case(case_id)


def fully_visible(window, widget):
    """On screen in full: inside the window and not cut off by a scroll area (or any other parent)."""
    if not widget.isVisible():
        return False
    shown = window.rect()
    parent = widget.parentWidget()
    while parent is not None and parent is not window:
        shown &= QRect(parent.mapTo(window, QPoint(0, 0)), parent.size())
        parent = parent.parentWidget()
    return shown.contains(QRect(widget.mapTo(window, QPoint(0, 0)), widget.size()))


def texts(widget):
    return [child.text() for child in widget.findChildren(QLabel)]


def visible_texts(widget):
    """Labels on screen now (replaced ones are hidden straight away, deleted later), and
    the text in the tables on screen (drawn, so not labels), a line each."""
    labels = [child.text() for child in widget.findChildren(QLabel) if child.isVisible()]
    tables = [widget] if isinstance(widget, FastTable) else widget.findChildren(FastTable)
    cells = [
        line for table in tables if table.isVisible()
        for index in range(len(table.rows)) for text in table.texts(index) for line in text.split("\n")
    ]
    return labels + cells


# ------------------------------------------------------ nothing cut off (spec 6.11)


def _named(widget):
    text = widget.text() if isinstance(widget, (QLabel, QAbstractButton, QLineEdit)) else ""
    if isinstance(widget, QLineEdit) and not text:
        text = widget.placeholderText()
    return f"{type(widget).__name__} {text[:40]!r}"


def _cut_by(window, widget):
    """The parent that cuts `widget` off where no scrolling can bring it into view, or None.
    Inside a scroll area, only the directions it can't scroll are checked."""
    rect, child, parent = widget.rect(), widget, widget.parentWidget()
    while parent is not None:
        rect = QRect(child.mapTo(parent, rect.topLeft()), rect.size())
        bounds = parent.rect().adjusted(-1, -1, 1, 1)
        area = parent.parentWidget()
        if isinstance(area, QAbstractScrollArea) and area.viewport() is parent:
            off = Qt.ScrollBarPolicy.ScrollBarAlwaysOff
            if area.horizontalScrollBarPolicy() == off and (rect.left() < bounds.left() or rect.right() > bounds.right()):
                return parent
            if area.verticalScrollBarPolicy() == off and (rect.top() < bounds.top() or rect.bottom() > bounds.bottom()):
                return parent
            rect = parent.rect()  # scrolled into view: the viewport itself must be in view
        elif not bounds.contains(rect):
            return parent
        if parent is window:
            return None
        child, parent = parent, parent.parentWidget()
    return None


def _text_cut(widget):
    """Why the widget's text doesn't fit in it, or None."""
    if isinstance(widget, QLabel) and widget.text() and widget.pixmap().isNull():
        if widget.wordWrap():
            need = widget.heightForWidth(widget.width())
            return f"needs {need} high, has {widget.height()}" if need > widget.height() + 1 else None
        ignored = widget.sizePolicy().horizontalPolicy() == QSizePolicy.Policy.Ignored
        need = widget.sizeHint().width()
        return f"needs {need} wide, has {widget.width()}" if not ignored and need > widget.width() + 1 else None
    if isinstance(widget, QAbstractButton) and widget.text():
        need = widget.sizeHint().width()
        return f"needs {need} wide, has {widget.width()}" if need > widget.width() + 1 else None
    if isinstance(widget, QLineEdit) and widget.property("scrollsText") and widget.text():
        return None  # a note box: a long note scrolls along in it as it is typed (11 Dec 2026)
    if isinstance(widget, QLineEdit) and (widget.text() or widget.placeholderText()):
        # Where QLineEdit draws its text: inside the style's padding and its text margins, less 2px a side.
        option = QStyleOptionFrame()
        option.initFrom(widget)
        option.lineWidth = widget.style().pixelMetric(QStyle.PixelMetric.PM_DefaultFrameWidth, option, widget)
        inside = widget.style().subElementRect(QStyle.SubElement.SE_LineEditContents, option, widget)
        margins = widget.textMargins()
        room = inside.width() - margins.left() - margins.right() - 2 * 2
        need = widget.fontMetrics().horizontalAdvance(widget.text() or widget.placeholderText())
        return f"needs {need} wide, has {room}" if need > room else None
    return None


def _ink(text, font):
    """One line of `text` in `font` as Qt lays it out: (the line's height, its ascent, the ink's
    top and bottom from the baseline). With Burmese the line is Noto Sans Myanmar's (35 px for
    16 px letters), far taller than Inter's, which Qt sizes buttons, tabs and boxes by."""
    layout = QTextLayout(text, font)
    layout.beginLayout()
    line = layout.createLine()
    layout.endLayout()
    path = QPainterPath()
    path.addText(QPointF(0, 0), font, text)
    ink = path.boundingRect()
    return line.height(), line.ascent(), ink.top(), ink.bottom()


def _ink_outside(text, font, rect, align, clip=None):
    """How far the letters of one line, drawn by Qt in `rect` (cut off at its edges, or at
    `clip`'s), reach past its top or bottom, in pixels: 0 when the whole of them is drawn. As Qt
    draws a label's or a button's text (drawItemText): the line centred, or at the top or the bottom."""
    height, ascent, top, bottom = _ink(text, font)
    rect = QRectF(rect)
    if align & Qt.AlignmentFlag.AlignTop:
        line_top = rect.top()
    elif align & Qt.AlignmentFlag.AlignBottom:
        line_top = rect.bottom() - height
    else:
        line_top = rect.top() + (rect.height() - height) / 2
    baseline = line_top + ascent
    edges = rect if clip is None else rect & QRectF(clip)
    return max(0.0, edges.top() - (baseline + top), baseline + bottom - edges.bottom())


def _burmese_cut(widget):
    """Why the widget's Burmese letters are cut at the top or the bottom, or None (11 Dec 2026).
    Qt gives buttons, tabs and boxes the height of an Inter line; Burmese marks reach far above
    and below it, so this measures the letters themselves, where Qt draws them."""
    if isinstance(widget, QTabBar):
        for index in range(widget.count()):
            text = widget.tabText(index)
            option = QStyleOptionTab()
            widget.initStyleOption(option, index)
            room = widget.style().subElementRect(QStyle.SubElement.SE_TabBarTabText, option, widget).width()
            # Its name in each weight theme.qss draws it in (a chosen tab's is bolder): it must fit,
            # or the Mac's style cuts it short with "…" ("ကောင်…", 11 Dec 2026) and others clip it.
            for weight in TabBar.WEIGHTS:
                need = QFontMetricsF(weighed(widget.font(), weight)).horizontalAdvance(text)
                if need > room + 0.5:
                    return f"tab {text!r}: needs {need:.1f} wide in weight {weight.value}, has {room}"
            if BURMESE_LETTERS.search(text):
                option = QStyleOptionTab()
                widget.initStyleOption(option, index)
                rect = widget.style().subElementRect(QStyle.SubElement.SE_TabBarTabText, option, widget)
                # The style lays the text out at the tab's usual height; the tab itself cuts it.
                outside = _ink_outside(text, widget.font(), rect, Qt.AlignmentFlag.AlignVCenter, widget.tabRect(index))
                if outside > 0.25:
                    return f"tab {text!r}: letters cut by {outside:.1f}px"
        return None
    if isinstance(widget, QLineEdit):
        # A box draws its text in its own way: it needs a whole Burmese line inside it.
        text = widget.text() or widget.placeholderText()
        if not BURMESE_LETTERS.search(text):
            return None
        option = QStyleOptionFrame()
        option.initFrom(widget)
        option.lineWidth = widget.style().pixelMetric(QStyle.PixelMetric.PM_DefaultFrameWidth, option, widget)
        inside = widget.style().subElementRect(QStyle.SubElement.SE_LineEditContents, option, widget)
        need = line_height(text, widget.font())
        return f"Burmese needs {need} high, the box has {inside.height()}" if inside.height() < need else None
    if isinstance(widget, Label) and widget.draws_letters():
        # Drawn by the app, its letters centred (widgets.Label): they need their own height.
        _, top, bottom = letters(widget.text(), widget.font())
        outside = (bottom - top + Label.EDGE - widget.height()) / 2  # they may use its padding too
        return f"letters cut by {outside:.1f}px" if outside > 0.01 else None
    if isinstance(widget, QLabel) and not widget.wordWrap() and widget.pixmap().isNull():
        text = widget.text()
        if not BURMESE_LETTERS.search(text) or widget.textFormat() == Qt.TextFormat.RichText or QtGui.Qt.mightBeRichText(text):
            return None  # rich text: laid out as a document, which its size already allows for
        rect = widget.contentsRect().adjusted(widget.margin(), widget.margin(), -widget.margin(), -widget.margin())
        outside = _ink_outside(text, widget.font(), rect, widget.alignment())
        return f"letters cut by {outside:.1f}px" if outside > 0.25 else None
    if isinstance(widget, QPushButton) and BURMESE_LETTERS.search(widget.text()):
        option = QStyleOptionButton()
        widget.initStyleOption(option)
        rect = widget.style().subElementRect(QStyle.SubElement.SE_PushButtonContents, option, widget)
        outside = _ink_outside(widget.text(), widget.font(), rect, Qt.AlignmentFlag.AlignVCenter)
        return f"letters cut by {outside:.1f}px" if outside > 0.25 else None
    return None


def _drawn_over(widget):
    """The widgets beside `widget` (in the same parent) that it is drawn over, or across."""
    parent = widget.parentWidget()
    if parent is None or isinstance(parent, QStackedWidget) or widget.isWindow():
        return []
    area = parent.parentWidget()
    if isinstance(area, QAbstractScrollArea) and area.viewport() is parent:
        return []
    mine = widget.geometry()
    return [
        other for other in parent.children()
        if isinstance(other, QWidget) and other is not widget and other.isVisible() and not other.isWindow()
        and not other.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        and not widget.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        and (mine & other.geometry()).width() > 1 and (mine & other.geometry()).height() > 1
        and parent.children().index(other) > parent.children().index(widget)  # each pair once
    ]


def cut_off(window):
    """Everything in `window` that is cut off: outside it, clipped where no scrolling reaches,
    text that doesn't fit its label, button or box (Burmese letters too, at the top and the
    bottom), and widgets drawn over one beside them. Empty when all is well."""
    found = []
    for widget in window.findChildren(QWidget):
        if not widget.isVisible() or widget.window() is not window:
            continue
        parent = _cut_by(window, widget)
        if parent is not None:
            found.append(f"{_named(widget)} cut off by {_named(parent)}")
        why = _text_cut(widget) or _burmese_cut(widget)
        if why:
            found.append(f"{_named(widget)}: {why}")
        found += [f"{_named(widget)} drawn over {_named(other)}" for other in _drawn_over(widget)]
    return found
