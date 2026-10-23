# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""About (the header's ⓘ button) and the start-up screen: the app's name and version,
who made it, the copyright, and the shop it is licensed to (Admin → Shop name)."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QDialog, QFrame, QHBoxLayout, QVBoxLayout, QWidget

from pawnshop import about
from pawnshop.ui import icons
from pawnshop.ui import strings as s
from pawnshop.ui.store import Store
from pawnshop.ui.widgets import ACCENT, button, label

START_SCREEN_MS = 1500  # the start-up screen stays at least this long


def _credit_lines(layout: QVBoxLayout) -> None:
    layout.addWidget(label(s.MADE_BY.format(author=about.AUTHOR), "aboutMadeBy", wrap=True))
    layout.addWidget(label(about.COPYRIGHT, "aboutCopyright", wrap=True))


def _name_block(layout: QVBoxLayout) -> None:
    row = QHBoxLayout()
    row.setSpacing(14)
    row.addWidget(icons.icon_label("receipt", ACCENT, 40, 1.6), 0, Qt.AlignmentFlag.AlignTop)
    names = QVBoxLayout()
    names.setSpacing(2)
    names.addWidget(label(about.APP_NAME, "aboutName"))
    names.addWidget(label(s.ABOUT_VERSION.format(version=about.VERSION), "aboutVersion"))
    row.addLayout(names, 1)
    layout.addLayout(row)


def _rule() -> QFrame:
    line = QFrame()
    line.setObjectName("aboutRule")
    line.setFixedHeight(1)
    return line


class AboutDialog(QDialog):
    def __init__(self, store: Store, parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle(s.ABOUT)
        self.setObjectName("aboutDialog")
        self.setFixedWidth(460)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(32, 32, 32, 28)
        layout.setSpacing(18)
        _name_block(layout)
        layout.addWidget(_rule())
        lines = QVBoxLayout()
        lines.setSpacing(6)
        _credit_lines(lines)
        layout.addLayout(lines)
        shop = store.repo.shop_name()
        self.licensed = label(s.LICENSED_TO.format(shop=shop or s.NO_SHOP_NAME), "aboutLicence", wrap=True)
        self.licensed.setProperty("unset", shop is None)
        layout.addWidget(self.licensed)
        self.close_button = button(s.CLOSE, "primary")
        self.close_button.setProperty("variant", "tall")
        self.close_button.setDefault(True)
        self.close_button.clicked.connect(self.accept)
        layout.addWidget(self.close_button, 0, Qt.AlignmentFlag.AlignRight)


class StartScreen(QWidget):
    """Shown while the app opens: the name, the version and the credit line."""

    def __init__(self):
        super().__init__(
            None,
            Qt.WindowType.SplashScreen | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowDoesNotAcceptFocus,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setObjectName("startScreen")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedSize(640, 300)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(40, 40, 40, 32)
        layout.setSpacing(0)
        _name_block(layout)
        layout.addStretch()
        layout.addWidget(label(s.STARTING, "secondary"))
        layout.addSpacing(18)
        layout.addWidget(_rule())
        layout.addSpacing(14)
        self.credit = label(f"{s.MADE_BY.format(author=about.AUTHOR)} · {about.COPYRIGHT}", "startCredit")
        layout.addWidget(self.credit)

    def show_centred(self) -> None:
        screen = QGuiApplication.primaryScreen().availableGeometry()
        self.move(screen.center() - self.rect().center())
        self.show()
