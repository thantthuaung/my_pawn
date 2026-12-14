# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""Start the app.

    python -m pawnshop.app            the real database
    python -m pawnshop.app --sample   the sample database (scripts/seed_sample_data.py)
"""
from __future__ import annotations

import argparse
import logging
import os
import sqlite3
import sys
import threading
import time
from collections.abc import Callable, Sequence
from logging.handlers import RotatingFileHandler
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, QProcess, Qt, QTimer
from PySide6.QtGui import QFont, QFontDatabase, QFontInfo, QKeyEvent, QTextLayout
from PySide6.QtWidgets import QApplication, QMessageBox, QPushButton, QWidget

from pawnshop import db, night_draft, paths
from pawnshop import ui as ui_package
from pawnshop.repo import WORDS, WORDS_BURMESE, Repo
from pawnshop.ui import app_size, drawing, one_copy, screens
from pawnshop.ui import strings as s
from pawnshop.ui.boss_screen import BossScreen
from pawnshop.ui.intro import Intro
from pawnshop.ui.lock import new_password_problem
from pawnshop.ui.main_window import MIN_HEIGHT, MIN_WIDTH, MainWindow
from pawnshop.ui.phone_service import PhoneService
from pawnshop.ui.store import Store

# Found from the package, not this file, so they are also found in the
# PyInstaller build (pawnshop.spec copies them there).
UI_DIR = Path(ui_package.__file__).parent
THEME = UI_DIR / "theme.qss"
FONT_DIR = UI_DIR / "fonts"  # Inter and Noto Sans Myanmar, each with its licence (SIL Open Font License 1.1)

# Both bundled: Inter for everything, and for Burmese (Inter has no Burmese letters) Noto Sans
# Myanmar, a Unicode font (the same files as Boss OK's), never a font of the PC's own. The shop
# laptop (28 Nov 2026) has Zawgyi-One and many older Burmese fonts, and the app's Burmese came
# out much wider there than in any Unicode font here (names cut short in History's Table): with
# Segoe UI and Myanmar Text in this list, Windows had a say in which font drew it. With only
# these two, Burmese goes to the second, whatever the PC has.
BURMESE_FONT = "Noto Sans Myanmar"
FONT_FAMILIES = ["Inter", BURMESE_FONT]
BURMESE_SAMPLE = "ဦးကြို့"  # marks above and below

log = logging.getLogger("pawnshop")
_loaded: list[str] = []  # the bundled font files added to the app


def load_fonts() -> None:
    """Add the bundled font files to the app (once)."""
    if _loaded:
        return
    for path in sorted(FONT_DIR.glob("*.ttf")):
        if QFontDatabase.addApplicationFont(str(path)) < 0:
            log.warning("Could not load the font %s", path)
        else:
            _loaded.append(path.name)


def burmese_families(font: QFont, text: str = BURMESE_SAMPLE) -> set[str]:
    """The fonts that draw Burmese `text` in `font`: only the bundled Noto Sans Myanmar, if all is well."""
    layout = QTextLayout(text, font)
    layout.beginLayout()
    layout.createLine()
    layout.endLayout()
    return {run.rawFont().familyName() for run in layout.glyphRuns()}


def apply_style(app: QApplication) -> None:
    # Light colours even when the Mac or Windows is set to dark mode (spec section 7),
    # so pop-ups and message boxes that the theme does not cover never turn dark.
    app.styleHints().setColorScheme(Qt.ColorScheme.Light)
    load_fonts()
    font = QFont()
    font.setFamilies(FONT_FAMILIES)
    font.setPixelSize(16)
    app.setFont(font)
    app.setStyleSheet(THEME.read_text(encoding="utf-8") + font_rule(font.families()))


def font_rule(families: list[str]) -> str:
    """Every widget in the app's fonts, named in the style sheet (spec section 7). The Mac
    gives labels, buttons and tables a font of its own (the system font, whose Burmese
    falls back to another font), and Windows gives tables one; both give it back again
    after the app has set its own as it starts. A font named in the style sheet stays."""
    names = ", ".join(f'"{family}"' for family in families)
    return f"\nQWidget {{ font-family: {names}; }}\n"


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

    def show_message() -> None:
        QMessageBox.warning(None, s.ERROR_TITLE, s.UNEXPECTED_ERROR.format(log=log_path))

    def handle(exc_type, exc, tb):
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc, tb)
            return
        log.error("Unexpected error", exc_info=(exc_type, exc, tb))
        show_message()  # every time: collecting money, saving, a button (drawing errors: ui/drawing.py)

    sys.excepthook = handle
    drawing.show_message = show_message  # an error while drawing: this message once, then the log only


def show_boss_screen(boss: BossScreen) -> None:
    """Full screen on its own screen if it has one (Admin → Screens), otherwise a normal window."""
    if boss.isVisible():
        boss.raise_()
        boss.activateWindow()
        return
    screens.place(boss, screens.targets(boss.store.repo).boss)


class IsSample(Exception):
    """The real database is marked as sample data."""


class Startup(QObject):
    """Opens the app behind the intro (spec 6.9).

    The intro shows at once, in the main window's place. The database is brought up to
    date in a thread meanwhile (an upgrade, new indexes), so the intro never waits for it
    and it never waits for the intro. Building the main window takes a moment that
    stops the picture, so it is built while nothing moves: before the intro starts
    moving (the usual case: the database is ready within GRACE_MS), at the logo's hold
    at 6.8 s (a long upgrade), or as soon as someone skips."""

    GRACE_MS = 300  # how long the first frame waits for the database before moving
    POLL_MS = 15

    def __init__(self, db_path: Path, sample: bool, clock: Callable[[], float] = time.monotonic,
                 restarted: str | None = None, reopen: Sequence[str] = ()):
        """`restarted`: started again by the app itself (App size, 11 Dec 2026), with this note to
        show; no intro then. `reopen`: the other windows open before ("boss")."""
        super().__init__()
        self.db_path, self.sample = db_path, sample
        self.restarted, self.reopen = restarted, list(reopen)
        # Admin → Screens → Words (11 Dec 2026): the shop's Burmese words, or English everywhere.
        # The screens read their texts as they are built, so before any of them is.
        s.use_words(app_size.saved_setting(db_path, WORDS) or WORDS_BURMESE)
        self.conn: sqlite3.Connection | None = None
        self.window: MainWindow | None = None
        self.boss: BossScreen | None = None
        self.failed = False
        self.intro = Intro(clock)
        self.intro.show_alone(s.APP_TITLE, (MIN_WIDTH, MIN_HEIGHT))
        self._error: BaseException | None = None
        self._loading = threading.Thread(target=self._load, name="open the database")
        self._loading.start()
        self._poll = QTimer(self)
        self._poll.setInterval(self.POLL_MS)
        self._poll.timeout.connect(self._check)
        self._poll.start()
        QTimer.singleShot(self.GRACE_MS, self.intro.start)

    def _load(self) -> None:
        """In the thread: open the database (bringing it up to date), check it, close it."""
        try:
            conn = db.connect(self.db_path)
            try:
                if not self.sample and Repo(conn).is_sample():
                    raise IsSample
            finally:
                conn.close()
        except BaseException as error:  # handed to the main thread
            self._error = error

    def _check(self) -> None:
        if self._loading.is_alive() or not self.intro.has_painted:
            return  # still loading, or the first frame isn't on screen yet
        if self.intro.running and not self.intro.waiting:
            return  # moving: wait for a still moment (the logo's hold, or a skip)
        self._poll.stop()
        try:
            if self._error is not None:
                raise self._error
            self._open()
        except Exception as error:  # noqa: BLE001 - shown to the user; the app can't start
            self._fail(error)

    def _open(self) -> None:
        """Build the main window beneath the intro (the database is up to date: quick to open)."""
        self.conn = db.connect(self.db_path)
        repo = Repo(self.conn)
        phones = PhoneService(self.db_path, lambda: repo.now(), new_password_problem=new_password_problem)
        store = Store(repo, db_path=self.db_path, phones=phones)
        phones.start_if_phones()  # the boss's phones (spec 6.12): their page runs once one is added
        self.boss = boss = BossScreen(store)
        self.window = window = MainWindow(
            store, boss, lambda: show_boss_screen(boss),
            is_sample=repo.is_sample(), night_draft=night_draft.draft_path(self.db_path),
        )
        self.intro.finished.connect(window.remind_year_letter)
        self.intro.over(window)
        # Maximized: on a 1366×768 screen a normal window would reach under the taskbar.
        window.showMaximized()
        if screens.targets(repo).boss is not None or "boss" in self.reopen:
            show_boss_screen(boss)
        window.reopen_customer_screen()
        window.activateWindow()  # the keyboard stays on the Counter, not the other screens
        if self.restarted:  # started again by the app itself: straight to the Counter, saying why
            self.intro.finish()
            window.show_note(self.restarted)
            log.info("Started again: %s", self.restarted)
        else:
            self.intro.start()
        font = QApplication.instance().font()
        burmese = ", ".join(sorted(burmese_families(font))) or "nothing"
        log.info("Started with %s, font %s, Burmese in %s", self.db_path, QFontInfo(font).family(), burmese)
        if burmese != BURMESE_FONT:
            log.warning("Burmese is not drawn with the app's own %s", BURMESE_FONT)

    def _fail(self, error: BaseException) -> None:
        self.failed = True
        self.intro.finish()
        if isinstance(error, db.DatabaseTooNew):
            QMessageBox.critical(None, s.APP_TITLE, s.DATABASE_TOO_NEW)
        elif isinstance(error, db.NoCopyBeforeUpgrade):
            log.error("Not upgraded: %s", error)
            QMessageBox.critical(None, s.APP_TITLE, s.DATABASE_NO_COPY)
        elif isinstance(error, IsSample):
            QMessageBox.critical(None, s.APP_TITLE, s.DATABASE_IS_SAMPLE)
        else:
            sys.excepthook(type(error), error, error.__traceback__)  # logged, with a friendly message
        QApplication.instance().exit(1)


def new_app() -> QApplication:
    app = QApplication(sys.argv[:1])
    app.setApplicationName(paths.APP_NAME)
    return app


# What the app adds to its own command when it starts itself again (Admin → Screens → App size,
# 11 Dec 2026): the note to show, the records it had open (it opens no others), the windows to open.
RESTARTED, RECORDS, REOPEN = "--restarted", "--records", "--reopen"


def own_arguments(argv: Sequence[str]) -> list[str]:
    """The arguments the app was started with, without what a restart added to them."""
    own, skip = [], False
    for arg in argv:
        if skip:
            skip = False
        elif arg in (RESTARTED, RECORDS, REOPEN):
            skip = True
        elif arg.split("=", 1)[0] not in (RESTARTED, RECORDS, REOPEN):
            own.append(arg)
    return own


def restart_command(argv: Sequence[str], note: str, reopen: Sequence[str], records: Path, *,
                    frozen: bool | None = None, executable: str | None = None,
                    module: str | None = None) -> tuple[str, list[str]]:
    """How to start the app again exactly as it was started: the same program and arguments (the
    practice icon's --sample too), with the note, the records it has open and the windows to open
    again. It runs with this app's own environment, so the same records folder (PAWNSHOP_DATA_DIR).
    The built app is its own program; from the source, Python runs the same module (`python -m`)."""
    frozen = getattr(sys, "frozen", False) if frozen is None else frozen
    executable = sys.executable if executable is None else executable
    if module is None:
        spec = getattr(sys.modules.get("__main__"), "__spec__", None)
        module = spec.name if spec is not None else None
    start = [] if frozen else (["-m", module] if module else [sys.argv[0]])
    extra = [RESTARTED, note, RECORDS, str(records)] + ([REOPEN, ",".join(reopen)] if reopen else [])
    return executable, [*start, *own_arguments(argv), *extra]


def start_again(argv: Sequence[str], window: MainWindow, records: Path) -> bool:
    """Once the app has closed (its records and the phones' port free): start it again."""
    program, arguments = restart_command(argv, window.restart_note or "", window.reopen, records)
    started = QProcess.startDetached(program, arguments, os.getcwd())
    ok = started[0] if isinstance(started, tuple) else bool(started)
    if ok:
        log.info("Started again with: %s %s", program, " ".join(arguments))
    else:
        log.error("Could not start again with: %s %s", program, " ".join(arguments))
    return ok


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    parser = argparse.ArgumentParser(description="Pawn shop counter app")
    parser.add_argument("--sample", action="store_true", help="open the sample database")
    parser.add_argument(RESTARTED, help=argparse.SUPPRESS)
    parser.add_argument(RECORDS, help=argparse.SUPPRESS)
    parser.add_argument(REOPEN, default="", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)

    app = new_app()
    db_path = paths.sample_db_path() if args.sample else paths.real_db_path()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    log_path = db_path.with_suffix(".log")
    setup_error_log(log_path)
    if args.records and Path(args.records).resolve() != db_path.resolve():
        # Started again by itself, but it would open other records: never (11 Dec 2026)
        log.error("Started again with other records: %s, not %s. Nothing was opened.", db_path, args.records)
        QMessageBox.critical(None, s.ERROR_TITLE, s.RESTART_OTHER_RECORDS.format(found=db_path, wanted=args.records))
        return 1
    # One copy at a time (14 Dec 2026): already open, that window comes to the front and this ends.
    # Started again by itself (App size), it waits for the old copy to close instead.
    held = one_copy.claim(db_path.parent, one_copy.PRACTICE if args.sample else one_copy.REAL,
                          wait_ms=one_copy.RESTART_WAIT_MS if args.restarted else 0,
                          tell=lambda text: tell(app, text))
    if not isinstance(held, one_copy.Held):
        return 1 if held == one_copy.NOT_ANSWERING else 0
    try:
        # Admin's App size (spec 6.11): on a screen with too little room, the app is made again,
        # drawing the main window smaller. Before anything else uses the app.
        app = app_size.start(app, db_path, new_app)
        apply_style(app)  # after the log, so a font that fails to load is written there
        setup_keyboard(app)
        opened: list[Startup] = []
        held.listen(lambda: front_window(opened))  # a second start brings this one forward

        if args.sample and not db_path.exists():
            QMessageBox.information(None, s.APP_TITLE, s.NO_SAMPLE_DATABASE)
            return 1
        if paths.is_overridden():
            log.warning("%s is set: using %s, not the shop's data folder", paths.DATA_DIR_VARIABLE, paths.data_folder())
        startup = Startup(db_path, args.sample, restarted=args.restarted, reopen=[w for w in args.reopen.split(",") if w])
        opened.append(startup)
        code = app.exec()
        if startup.conn is not None:
            startup.conn.close()
    finally:
        held.release()  # before it starts itself again: the new copy takes the lock
    if startup.window is not None and startup.window.restart_note:
        start_again(argv, startup.window, db_path)
    return code


def tell(app: QApplication, text: str) -> None:
    """A second start's message (the other icon's app is open, or the open one isn't answering)."""
    apply_style(app)
    QMessageBox.information(None, s.APP_TITLE, text)


def front_window(opened: list[Startup]) -> QWidget | None:
    """The window a second start brings forward: the main window, or the intro's while it is still the only one."""
    if not opened:
        return None
    startup = opened[0]
    return startup.window if startup.window is not None else startup.intro.alone


if __name__ == "__main__":
    sys.exit(main())
