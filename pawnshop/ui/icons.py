# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""Line icons from the design mockups, drawn in any colour and size."""
from __future__ import annotations

from PySide6.QtCore import QByteArray, QRectF, QSize, Qt
from PySide6.QtGui import QIcon, QImage, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QLabel

# The inside of each <svg viewBox="0 0 24 24">, as in design/mockup/*.html.
SHAPES = {
    "tray": '<path d="M3 13h5l2 3h4l2-3h5"/>'
    '<path d="M5 5h14l2 8v6a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1v-6z"/>',
    "lock": '<rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/>',
    "search": '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/>',
    "check": '<circle cx="12" cy="12" r="9"/><path d="m8 12 3 3 5-6"/>',
    "alert": '<circle cx="12" cy="12" r="9"/><path d="M12 8v5"/><path d="M12 16h.01"/>',
    "receipt": '<path d="M6 3h12v18l-3-2-3 2-3-2-3 2z"/><path d="M9 8h6"/><path d="M9 12h6"/>',
    "package": '<path d="M21 8 12 3 3 8v8l9 5 9-5z"/><path d="M3 8l9 5 9-5"/><path d="M12 13v8"/>',
    "monitor": '<rect x="3" y="4" width="18" height="12" rx="2"/><path d="M8 20h8"/><path d="M12 16v4"/>',
    "plus": '<path d="M12 5v14"/><path d="M5 12h14"/>',
    "x": '<path d="M6 6l12 12"/><path d="M18 6 6 18"/>',
    "download": '<path d="M12 3v12"/><path d="m7 10 5 5 5-5"/><path d="M5 21h14"/>',
    # Tick boxes (Admin, Forfeit items). The ticked one is filled in the colour asked for.
    "box": '<rect x="3" y="3" width="18" height="18" rx="5"/>',
    "box_ticked": '<rect x="3" y="3" width="18" height="18" rx="5" fill="currentColor"/>'
    '<path d="m7.5 12 3 3 6-6.5" stroke="#FFFFFF"/>',
    # Not in the mockups; drawn in the same line style.
    "calendar": '<rect x="3" y="4" width="18" height="18" rx="2"/><path d="M16 2v4"/><path d="M8 2v4"/>'
    '<path d="M3 10h18"/>',
    "chevron_left": '<path d="m15 18-6-6 6-6"/>',
    "chevron_right": '<path d="m9 18 6-6-6-6"/>',
    "chevron_down": '<path d="m6 9 6 6 6-6"/>',
    "chevron_up": '<path d="m6 15 6-6 6 6"/>',
    "info": '<circle cx="12" cy="12" r="9"/><path d="M12 11v5"/><path d="M12 8h.01"/>',
    "eye": '<path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
    "phone": '<rect x="6" y="2" width="12" height="20" rx="2.5"/><path d="M11 18h2"/>',
    "users": '<path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/>'
             '<path d="M22 21v-2a4 4 0 0 0-3-3.87"/><path d="M16 3.13a4 4 0 0 1 0 7.75"/>',
}

SCALE = 2  # drawn at twice the size, so they stay sharp on high-resolution screens


def pixmap(name: str, color: str, size: int, stroke: float = 2) -> QPixmap:
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
        f'stroke="{color}" stroke-width="{stroke}" stroke-linecap="round" '
        f'stroke-linejoin="round">{SHAPES[name].replace("currentColor", color)}</svg>'
    )
    renderer = QSvgRenderer(QByteArray(svg.encode()))
    image = QImage(size * SCALE, size * SCALE, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    renderer.render(painter, QRectF(0, 0, size * SCALE, size * SCALE))
    painter.end()
    result = QPixmap.fromImage(image)
    result.setDevicePixelRatio(SCALE)
    return result


def icon(name: str, color: str, size: int, on_color: str | None = None) -> QIcon:
    """A button or tab icon; `on_color` is used when the tab or button is selected."""
    result = QIcon(pixmap(name, color, size))
    if on_color:
        result.addPixmap(pixmap(name, on_color, size), QIcon.Mode.Normal, QIcon.State.On)
    return result


def icon_label(name: str, color: str, size: int, stroke: float = 2) -> QLabel:
    widget = QLabel()
    widget.setPixmap(pixmap(name, color, size, stroke))
    widget.setFixedSize(QSize(size, size))
    return widget
