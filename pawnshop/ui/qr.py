# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""QR codes for the boss's phones (spec 6.12), and this computer's addresses on the shop network."""
from __future__ import annotations

from io import BytesIO

import segno
from PySide6.QtGui import QPixmap
from PySide6.QtNetwork import QAbstractSocket, QNetworkInterface


def qr_pixmap(text: str, scale: int = 6) -> QPixmap:
    buffer = BytesIO()
    segno.make(text, error="m").save(buffer, kind="png", scale=scale, border=2)
    pixmap = QPixmap()
    pixmap.loadFromData(buffer.getvalue(), "PNG")
    return pixmap


def lan_addresses() -> list[str]:
    """This computer's IPv4 addresses on the local network (no internet needed), shop-like ones first."""
    found = []
    for address in QNetworkInterface.allAddresses():
        if address.protocol() != QAbstractSocket.NetworkLayerProtocol.IPv4Protocol or address.isLoopback():
            continue
        text = address.toString()
        if not text.startswith("169.254."):
            found.append(text)
    private = ("192.168.", "10.", "172.")
    return sorted(found, key=lambda ip: (not ip.startswith(private), ip))
