"""Start the app.

    python -m pawnshop.app            the real database
    python -m pawnshop.app --sample   the sample database (scripts/seed_sample_data.py)
"""
from __future__ import annotations

import argparse
import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

from PySide6.QtGui import QFont, QFontDatabase, QGuiApplication
from PySide6.QtWidgets import QApplication, QMessageBox

from pawnshop import db, paths
from pawnshop.repo import Repo
from pawnshop.ui import strings as s
from pawnshop.ui.boss_screen import BossScreen
from pawnshop.ui.main_window import MainWindow
from pawnshop.ui.store import Store

# Segoe UI on Windows (Inter or Helvetica Neue elsewhere), then Burmese fonts
# for names: Myanmar Text on Windows, Myanmar Sangam MN on the Mac.
FONT_FAMILIES = [
    "Segoe UI", "Inter", "Helvetica Neue", "Myanmar Text", "Myanmar Sangam MN", "Noto Sans Myanmar",
]
THEME = Path(__file__).parent / "ui" / "theme.qss"

log = logging.getLogger("pawnshop")


def apply_style(app: QApplication) -> None:
    installed = set(QFontDatabase.families())
    font = QFont()
    font.setFamilies([family for family in FONT_FAMILIES if family in installed] or FONT_FAMILIES)
    font.setPixelSize(16)
    app.setFont(font)
    app.setStyleSheet(THEME.read_text(encoding="utf-8"))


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
    apply_style(app)

    db_path = paths.sample_db_path() if args.sample else paths.real_db_path()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    log_path = db_path.with_suffix(".log")
    setup_error_log(log_path)

    if args.sample and not db_path.exists():
        QMessageBox.information(None, s.APP_TITLE, s.NO_SAMPLE_DATABASE)
        return 1
    try:
        conn = db.connect(db_path)
    except db.DatabaseTooNew:
        QMessageBox.critical(None, s.APP_TITLE, s.DATABASE_TOO_NEW)
        return 1
    repo = Repo(conn)
    if not args.sample and repo.is_sample():
        QMessageBox.critical(None, s.APP_TITLE, s.DATABASE_IS_SAMPLE)
        return 1

    store = Store(repo)
    boss = BossScreen(store)
    window = MainWindow(store, boss, lambda: show_boss_screen(boss), is_sample=repo.is_sample())
    window.show()
    if len(QGuiApplication.screens()) > 1:
        show_boss_screen(boss)
    log.info("Started with %s", db_path)
    code = app.exec()
    conn.close()
    return code


if __name__ == "__main__":
    sys.exit(main())
