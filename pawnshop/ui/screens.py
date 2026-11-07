# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""Which screen shows the Boss screen and which the Customer screen (spec 6.10).

The main screen stays with the Counter. Each of the other two windows goes on the screen
picked in Admin, or else on the first free one, or else opens as a normal window.
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from PySide6.QtCore import QCoreApplication, QEventLoop, QPoint, Qt
from PySide6.QtGui import QGuiApplication, QScreen
from PySide6.QtWidgets import QWidget

from pawnshop.repo import BOSS_SCREEN_ON, CUSTOMER_SCREEN_ON, Repo

NORMAL = "normal"  # picked in Admin: a normal window, not a screen of its own


def other_screens() -> list[QScreen]:
    """Every screen but the main one, left to right."""
    primary = QGuiApplication.primaryScreen()
    others = [screen for screen in QGuiApplication.screens() if screen != primary]
    return sorted(others, key=lambda screen: (screen.geometry().x(), screen.geometry().y()))


def screen_key(screen: QScreen, screens: Sequence[QScreen]) -> str:
    """What the app remembers a screen by. Two identical monitors can have the same name and
    no serial number, so their place among such screens (left to right) is part of it."""
    same = [other for other in screens if (other.name(), other.serialNumber()) == (screen.name(), screen.serialNumber())]
    return f"{screen.name()}|{screen.serialNumber()}|{same.index(screen)}"


def key_or_normal(screen: QScreen | None, screens: Sequence[QScreen]) -> str:
    return NORMAL if screen is None else screen_key(screen, screens)


@dataclass(frozen=True)
class Targets:
    """Where each window goes. None: a normal window."""

    boss: QScreen | None
    customer: QScreen | None


def targets(repo: Repo) -> Targets:
    """The picked screens that are connected; a window with nothing picked, or whose screen is
    not connected now, takes the first free one. Picked as a normal window, it stays one."""
    others = other_screens()
    by_key = {screen_key(screen, others): screen for screen in others}
    boss_key, customer_key = repo.get_setting(BOSS_SCREEN_ON), repo.get_setting(CUSTOMER_SCREEN_ON)
    boss, customer = by_key.get(boss_key), by_key.get(customer_key)
    if customer is boss:  # never one screen for both (Admin swaps them; this is for anything else)
        customer = None
    free = [screen for screen in others if screen is not boss and screen is not customer]
    if boss is None and boss_key != NORMAL and free:
        boss = free.pop(0)
    if customer is None and customer_key != NORMAL and free:
        customer = free.pop(0)
    return Targets(boss, customer)


def place(window: QWidget, screen: QScreen | None) -> None:
    """Full screen on `screen`; with None, a normal window on the main screen. A window already
    open is hidden first, and what that sets off is let through, so moving it works just like
    opening it: otherwise it lands in the right spot, then belongs to the old screen again."""
    if window.isVisible():
        window.hide()
        window.setWindowState(Qt.WindowState.WindowNoState)
        QCoreApplication.processEvents(QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents)
    window.winId()  # create the native window so it can be put on a screen
    if screen is None:
        main = QGuiApplication.primaryScreen()
        window.windowHandle().setScreen(main)
        window.move(main.availableGeometry().topLeft() + QPoint(40, 40))
        window.show()
        window.raise_()
        return
    window.windowHandle().setScreen(screen)
    window.setGeometry(screen.geometry())
    window.showFullScreen()
