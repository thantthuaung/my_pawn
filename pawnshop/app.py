# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""Start the app.

    python -m pawnshop.app            the real database
    python -m pawnshop.app --sample   the sample database (scripts/seed_sample_data.py)
"""
from __future__ import annotations

import argparse
import logging
import sys
import time
from logging.handlers import RotatingFileHandler
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, Qt, QTimer
from PySide6.QtGui import QFont, QFontDatabase, QFontInfo, QGuiApplication, QKeyEvent
from PySide6.QtWidgets import QApplication, QMessageBox, QPushButton

from pawnshop import db, night_draft, paths
from pawnshop import ui as ui_package
from pawnshop.repo import Repo
from pawnshop.ui import strings as s
from pawnshop.ui.about import START_SCREEN_MS, StartScreen
from pawnshop.ui.boss_screen import BossScreen
from pawnshop.ui.main_window import MainWindow
from pawnshop.ui.store import Store

# Found from the package, not this file, so they are also found in the
# PyInstaller build (pawnshop.spec copies them there).
UI_DIR = Path(ui_package.__file__).parent
THEME = UI_DIR / "theme.qss"
FONT_DIR = UI_DIR / "fonts"  # Inter, with its licence (SIL Open Font License)

# Inter (bundled) for everything; Inter has no Burmese letters, so Burmese names
# fall back to Myanmar Text on Windows or Myanmar Sangam MN on the Mac. Segoe UI
# and Helvetica Neue are only used if Inter could not be loaded.
FONT_FAMILIES = [
    "Inter", "Segoe UI", "Helvetica Neue", "Myanmar Text", "Myanmar Sangam MN", "Noto Sans Myanmar",
]

log = logging.getLogger("pawnshop")


def load_fonts() -> None:
    """Add the bundled Inter font files to the app (once)."""
    if "Inter" in QFontDatabase.families():
        return
    for path in sorted(FONT_DIR.glob("*.ttf")):
        if QFontDatabase.addApplicationFont(str(path)) < 0:
            log.warning("Could not load the font %s", path)


def apply_style(app: QApplication) -> None:
    # Light colours even when the Mac or Windows is set to dark mode (spec section 7),
    # so pop-ups and message boxes that the theme does not cover never turn dark.
    app.styleHints().setColorScheme(Qt.ColorScheme.Light)
    load_fonts()
    installed = set(QFontDatabase.families())
    font = QFont()
    font.setFamilies([family for family in FONT_FAMILIES if family in installed] or FONT_FAMILIES)
    font.setPixelSize(16)
    app.setFont(font)
    app.setStyleSheet(THEME.read_text(encoding="utf-8"))


class EnterPressesButtons(QObject):
    """Enter on a focused button presses it, like Space. Qt only does this in
    dialogs, but staff at the counter press Enter (keyboard-only use, phase 7)."""

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if (
            event.type() == QEvent.Type.KeyPress
            and isinstance(event, QKeyEvent)
            and event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter)
            and not event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier
            and isinstance(watched, QPushButton)
            and watched.hasFocus()
            and watched.isEnabled()
        ):
            watched.click()
            return True
        return False


def setup_keyboard(app: QApplication) -> None:
    app._enter_presses_buttons = EnterPressesButtons(app)  # kept alive with the app
    app.installEventFilter(app._enter_presses_buttons)


def setup_error_log(log_path: Path) -> None:
    """Errors go to a file next to the database; staff see a friendly message."""
    handler = RotatingFileHandler(log_path, maxBytes=1_000_000, backupCount=3, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    log.addHandler(handler)
    log.setLevel(logging.INFO)

    def handle(exc_type, exc, tb):
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc, tb)
            return
        log.error("Unexpected error", exc_info=(exc_type, exc, tb))
        QMessageBox.warning(None, s.ERROR_TITLE, s.UNEXPECTED_ERROR.format(log=log_path))

    sys.excepthook = handle


def show_boss_screen(boss: BossScreen) -> None:
    """Full screen on the second monitor if there is one, otherwise a normal window."""
    if boss.isVisible():
        boss.raise_()
        boss.activateWindow()
        return
    primary = QGuiApplication.primaryScreen()
    others = [screen for screen in QGuiApplication.screens() if screen != primary]
    if others:
        boss.winId()  # create the native window so it can be put on a screen
        boss.windowHandle().setScreen(others[0])
        boss.setGeometry(others[0].geometry())
        boss.showFullScreen()
    else:
        boss.show()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Pawn shop counter app")
    parser.add_argument("--sample", action="store_true", help="open the sample database")
    args = parser.parse_args(argv)

    app = QApplication(sys.argv[:1])
    app.setApplicationName(paths.APP_NAME)

    db_path = paths.sample_db_path() if args.sample else paths.real_db_path()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    log_path = db_path.with_suffix(".log")
    setup_error_log(log_path)
    apply_style(app)  # after the log, so a font that fails to load is written there
    setup_keyboard(app)

    if args.sample and not db_path.exists():
        QMessageBox.information(None, s.APP_TITLE, s.NO_SAMPLE_DATABASE)
        return 1
    # The name and the credit line while the database opens (an update may take a moment).
    start = StartScreen()
    start.show_centred()
    app.processEvents()
    started = time.monotonic()
    try:
        conn = db.connect(db_path)
    except db.DatabaseTooNew:
        start.close()
        QMessageBox.critical(None, s.APP_TITLE, s.DATABASE_TOO_NEW)
        return 1
    repo = Repo(conn)
    if not args.sample and repo.is_sample():
        start.close()
        QMessageBox.critical(None, s.APP_TITLE, s.DATABASE_IS_SAMPLE)
        return 1

    store = Store(repo, db_path=db_path)
    boss = BossScreen(store)
    window = MainWindow(
        store, boss, lambda: show_boss_screen(boss),
        is_sample=repo.is_sample(), night_draft=night_draft.draft_path(db_path),
    )
    # Maximized: on a 1366×768 screen a normal window would reach under the taskbar.
    window.showMaximized()
    if len(QGuiApplication.screens()) > 1:
        show_boss_screen(boss)
        window.activateWindow()  # the keyboard stays on the Counter, not the boss's screen
    shown_for = int((time.monotonic() - started) * 1000)
    QTimer.singleShot(max(START_SCREEN_MS - shown_for, 0), start.close)
    if paths.is_overridden():
        log.warning("%s is set: using %s, not the shop's data folder", paths.DATA_DIR_VARIABLE, paths.data_folder())
    log.info("Started with %s, font %s", db_path, QFontInfo(app.font()).family())
    code = app.exec()
    conn.close()
    return code


if __name__ == "__main__":
    sys.exit(main())
