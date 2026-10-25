# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""About (the header's ⓘ button): the crystal A, the app's name and version, who made
it, the copyright, and the shop it is licensed to (Admin → Shop name). The start-up
screen is the intro (intro.py)."""
from __future__ import annotations

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QPixmap, QResizeEvent, QShowEvent
from PySide6.QtWidgets import QDialog, QFrame, QLabel, QVBoxLayout, QWidget

from pawnshop import about
from pawnshop.ui import axora
from pawnshop.ui import strings as s
from pawnshop.ui.store import Store
from pawnshop.ui.widgets import button, label

CRYSTAL_SIZE = 56  # the small crystal A above the name


class AboutDialog(QDialog):
    def __init__(self, store: Store, parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle(s.ABOUT)
        self.setObjectName("aboutDialog")
        self.setFixedWidth(460)
        # The A with its drop shadow. Its place in the column is crystal_room; the
        # picture is bigger (the shadow's room) and may spread into the margins.
        self.crystal = QLabel(self)
        self.crystal.setObjectName("aboutCrystal")
        self.crystal.setAccessibleName(s.INTRO_WORD)
        ratio = self.devicePixelRatioF()
        pixmap = QPixmap.fromImage(axora.crystal_image(CRYSTAL_SIZE, ratio))
        pixmap.setDevicePixelRatio(ratio)
        self.crystal.setPixmap(pixmap)
        self.crystal.adjustSize()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(32, 32, 32, 28)
        layout.setSpacing(18)
        self.crystal_room = QWidget()
        self.crystal_room.setFixedSize(CRYSTAL_SIZE, CRYSTAL_SIZE)
        layout.addWidget(self.crystal_room)
        names = QVBoxLayout()
        names.setSpacing(2)
        names.addWidget(label(about.APP_NAME, "aboutName"))
        names.addWidget(label(s.ABOUT_VERSION.format(version=about.VERSION), "aboutVersion"))
        layout.addLayout(names)
        rule = QFrame()
        rule.setObjectName("aboutRule")
        rule.setFixedHeight(1)
        layout.addWidget(rule)
        lines = QVBoxLayout()
        lines.setSpacing(6)
        lines.addWidget(label(s.MADE_BY.format(author=about.AUTHOR), "aboutMadeBy", wrap=True))
        lines.addWidget(label(about.COPYRIGHT, "aboutCopyright", wrap=True))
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

    def _place_crystal(self) -> None:
        margin = round(axora.crystal_margin(CRYSTAL_SIZE))
        self.crystal.move(self.crystal_room.pos() - QPoint(margin, margin))
        self.crystal.lower()  # under the name, should the shadow reach it

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._place_crystal()

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        self._place_crystal()
