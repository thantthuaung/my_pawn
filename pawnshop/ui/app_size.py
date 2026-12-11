# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""How large the main window is drawn (spec 6.11): Admin → Screens → App size.

The shop laptop is 1920 × 1080 at 150%, so Windows gives programs 1280 × 720 of room,
less the taskbar, and the main window needs MIN_WIDTH × MIN_HEIGHT inside it. The owner
keeps 150% for the other programs, so the app draws its main window smaller by itself.

Qt draws it: a smaller scale factor for the main screen, so text, lines and icons are drawn
sharp at the smaller size, not shrunk like a picture. Qt reads its scale factors only when
the app object is made, so start() measures the main screen with the app object it is
given, and makes a new one with the new factor only when the size changes. Admin's choice
therefore applies the next time the app starts.

Qt never gives a screen less than 1 by its own factor (QT_SCREEN_SCALE_FACTORS): enough at
150% (1.5 × 93%), but not for 90% on a screen at 100%, or on the Mac, where the system scales
and Qt's factor is 1. Then the whole app is scaled (QT_SCALE_FACTOR) and every other screen
gets the opposite factor, so the Boss screen and the Customer screen keep their size. Nor does
it take a factor of exactly 1 (it leaves the screen at the system's): at 125%, 80% is exactly
1, and changed nothing until 11 Dec 2026; so 1 goes the whole-app way too.
"""
from __future__ import annotations

import logging
import os
import sqlite3
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtGui import QGuiApplication, QScreen
from PySide6.QtWidgets import QApplication, QWidget

from pawnshop.repo import APP_SIZE, APP_SIZE_FIT, APP_SIZES

log = logging.getLogger("pawnshop")

# The smallest screen is 1366×768. Less the Windows taskbar (40px, 48 on Windows 11)
# that leaves about 728; a maximized window's title bar takes about 30 more.
MIN_WIDTH, MIN_HEIGHT = 1366, 690
SMALLEST = 50  # percent: Fit to screen never goes below it

SCALE_FACTOR, SCREEN_FACTORS = "QT_SCALE_FACTOR", "QT_SCREEN_SCALE_FACTORS"
# Platforms where the system scales each screen and Qt's own factor is 1.
SYSTEM_SCALES = {"cocoa", "ios", "wayland"}


@dataclass(frozen=True)
class Size:
    """The size this run of the app draws its main window at."""

    choice: str  # what Admin had picked when the app started (APP_SIZES)
    percent: int | None  # None: left to QT_SCALE_FACTOR / QT_SCREEN_SCALE_FACTORS set on this computer
    room: tuple[int, int] | None = None  # the main screen's room at 100%, inside a maximized window
    own: int | None = None  # the main screen's own scale, in percent (Windows' 125%), before App size


in_use = Size(APP_SIZE_FIT, 100)  # set by start(); the tests' windows are never made smaller


def fit_percent(width: int, height: int) -> int:
    """The largest whole percent, 100 at most, at which MIN_WIDTH × MIN_HEIGHT fits in this
    room (pixels at 100%). Worked out as Qt does it, rounding the new size down."""
    for percent in range(100, SMALLEST, -1):
        if width * 100 // percent >= MIN_WIDTH and height * 100 // percent >= MIN_HEIGHT:
            return percent
    return SMALLEST


def percent_for(choice: str, room: tuple[int, int]) -> int:
    return fit_percent(*room) if choice == APP_SIZE_FIT else int(choice)


def saved_setting(db_path: Path, key: str) -> str | None:
    """A setting about this computer, read from the database file before the app opens it
    (read-only: a missing file is not made). None when it is not set or can't be read. Also
    Admin → Screens → Words, which the screens must know before they are built (app.py)."""
    if not db_path.is_file():
        return None
    try:
        conn = sqlite3.connect(f"{db_path.resolve().as_uri()}?mode=ro", uri=True)
        try:
            row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        finally:
            conn.close()
    except sqlite3.Error:  # not a database yet, no settings table, locked: start as usual
        return None
    return row[0] if row else None


def saved_choice(db_path: Path) -> str:
    """Admin's choice, read before the app opens the database. Fit to screen when it is not set or can't be read."""
    value = saved_setting(db_path, APP_SIZE)
    return value if value in APP_SIZES else APP_SIZE_FIT


def title_bar() -> int:
    """A maximized window's title bar here, from a window that is made but never shown.
    Maximized, a window's side and bottom borders are off the screen, and the top border
    is as thick as they are, so what is left of the frame is the title bar."""
    probe = QWidget()
    probe.winId()
    margins = probe.windowHandle().frameMargins()
    probe.destroy()
    return max(0, margins.top() - margins.bottom())


def room(screen: QScreen, title: int) -> tuple[int, int]:
    """The inside of a maximized window on `screen`, in pixels at 100%: less the taskbar and the title bar."""
    available = screen.availableGeometry()
    return available.width(), available.height() - title


def own_factor(screen: QScreen) -> float:
    """The scale factor Qt itself gives this screen (1 where the system scales it, as on the Mac)."""
    return 1.0 if QGuiApplication.platformName() in SYSTEM_SCALES else screen.devicePixelRatio()


def _number(factor: float) -> str:
    return f"{factor:.10g}"


def qt_environment(percent: int, screens: Sequence[tuple[str, float]], main: int) -> dict[str, str]:
    """What tells Qt to draw screen `main` at `percent` and every other screen as now.
    `screens`: each screen's name and own factor (own_factor), in Qt's order."""
    zoom = percent / 100
    names = [name for name, _ in screens]
    by_name = len(set(names)) == len(names) and all(name and ";" not in name for name in names)

    def factors(changed: dict[int, float]) -> str:
        if by_name:
            return ";".join(f"{names[index]}={_number(factor)}" for index, factor in sorted(changed.items()))
        # Two screens with one name: by place instead, so every screen is listed (its own factor if unchanged).
        return ";".join(_number(changed.get(index, own)) for index, (_, own) in enumerate(screens))

    main_factor = screens[main][1] * zoom
    if main_factor > 1.001:  # only the main screen changes (Qt ignores a screen factor of 1)
        return {SCREEN_FACTORS: factors({main: main_factor})}
    others = {index: own / zoom for index, (_, own) in enumerate(screens) if index != main}
    environment = {SCALE_FACTOR: _number(zoom)}
    if others:
        environment[SCREEN_FACTORS] = factors(others)
    return environment


def start(app: QApplication, db_path: Path, make_app: Callable[[], QApplication]) -> QApplication:
    """Draw the main window at Admin's App size: measure the main screen with `app` and, if the
    size changes, make the app again with `make_app`. Returns the app to use (spec 6.11)."""
    global in_use
    choice = saved_choice(db_path)
    for name in (SCALE_FACTOR, SCREEN_FACTORS):
        if os.environ.get(name):
            in_use = Size(choice, None)
            log.info("App size: %s is set on this computer (%s), so it is left to it", name, os.environ[name])
            return app
    screens = QGuiApplication.screens()
    main = QGuiApplication.primaryScreen()  # the main window opens there (ui/screens.py)
    measured = room(main, title_bar())
    percent = percent_for(choice, measured)
    in_use = Size(choice, percent, measured, round(own_factor(main) * 100))
    log.info(
        "App size: %s gives %d%% (room %d × %d on %s, which needs %d × %d)",
        choice, percent, *measured, main.name(), MIN_WIDTH, MIN_HEIGHT,
    )
    if percent == 100:
        return app
    environment = qt_environment(percent, [(screen.name(), own_factor(screen)) for screen in screens], screens.index(main))
    log.info("App size: made again with %s", environment)
    app.shutdown()
    before = {name: os.environ.get(name) for name in environment}
    os.environ.update(environment)
    try:
        return make_app()
    finally:  # Qt keeps what it read: nothing started later inherits it
        for name, value in before.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value
