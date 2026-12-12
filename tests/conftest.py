# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
import atexit
import os
import shutil
import tempfile
from pathlib import Path

import guard

# Draw the screens off screen, so the UI tests need no monitor.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

# The tests never touch the shop's data folder: anything that asks pawnshop.paths
# for it gets this temporary folder instead. The guard (guard.py) catches the rest:
# from here on, writing anything there or opening a database there fails the test.
# That is the app's own folder, and the folder PAWNSHOP_DATA_DIR named before the
# tests changed it (the shop laptop's D:\PawnShop\Data, 28 Nov 2026): passed on in
# guard.ALSO_VARIABLE, so the processes the tests start guard it too.
guard.also_guard(os.environ.get("PAWNSHOP_DATA_DIR", ""))
TEST_DATA_DIR = Path(tempfile.mkdtemp(prefix="pawnshop-tests-"))
os.environ["PAWNSHOP_DATA_DIR"] = str(TEST_DATA_DIR)
atexit.register(shutil.rmtree, TEST_DATA_DIR, ignore_errors=True)

import pytest  # noqa: E402
from PySide6.QtCore import QCoreApplication, QEvent  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from pawnshop import paths  # noqa: E402

guard.install(paths.real_data_folder())

PROJECT = Path(__file__).resolve().parent.parent
TOOLS_FOLDERS = {".git", "venv", ".venv", "__pycache__", ".pytest_cache", ".ruff_cache", ".mypy_cache"}
# The phone app's build (thousands of files): Gradle's, not the tests'.
TOOLS_PATHS = {str(PROJECT / "android" / name) for name in (".gradle", ".kotlin", "build", "app/build")}


def files_under(folder: Path) -> set[str]:
    """Every file under `folder`, but for what tools and the Mac keep there by themselves."""
    found = set()
    for here, folders, names in os.walk(folder):
        folders[:] = [name for name in folders
                      if name not in TOOLS_FOLDERS and os.path.join(here, name) not in TOOLS_PATHS]
        found.update(os.path.join(here, name) for name in names if name != ".DS_Store")
    return found


PROJECT_FILES = files_under(PROJECT)  # as the test run starts


@pytest.fixture(scope="session")
def qapp():
    from pawnshop import app as app_module

    app = QApplication.instance() or QApplication([])
    app_module.apply_style(app)
    app_module.setup_keyboard(app)
    return app


@pytest.fixture(autouse=True)
def nothing_new_in_the_project_folder():
    """A test run never leaves new files in the project folder. Looked at after each test,
    so the failure names the test that did it, and git ignoring the file can't hide it."""
    yield
    left = files_under(PROJECT) - PROJECT_FILES
    if left:
        PROJECT_FILES.update(left)  # fails this test, not every one after it
        names = ", ".join(sorted(os.path.relpath(path, PROJECT) for path in left))
        pytest.fail(f"this test left new files in the project folder: {names}. Use tmp_path.")


@pytest.fixture(autouse=True)
def quick_passwords(monkeypatch):
    """Fewer hashing rounds, so the many unlocks in the tests stay fast."""
    from pawnshop import security

    monkeypatch.setattr(security, "ROUNDS", 1_000)


@pytest.fixture(autouse=True)
def windows_freed():
    """Every window a test leaves is destroyed when it ends (after `shop` has closed its own).
    Closing only hides a window, and Python alone can't free a main window (its shortcuts'
    lambdas are held on Qt's side): they stayed in memory, hundreds by the end of a run, and
    the shop laptop's full run crashed at about 55% (28 Nov 2026). The app makes its windows
    once, so it never piles them up."""
    yield
    app = QApplication.instance()
    if app is None:
        return
    for window in app.topLevelWidgets():
        window.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


@pytest.fixture(autouse=True)
def nothing_fails_while_drawing():
    """No error while drawing, in any test. The app leaves a cell or widget that can't be drawn
    empty and carries on (pawnshop/ui/drawing.py, 11 Dec 2026), so a test would not notice it by
    itself. A test that breaks drawing on purpose calls drawing.forget() before it ends."""
    from pawnshop.ui import drawing

    drawing.forget()
    yield
    errors = list(drawing.ERRORS)
    drawing.forget()
    drawing.show_message = None
    if errors:
        pytest.fail(f"{len(errors)} error(s) while drawing (the app leaves that part empty): {errors[0]}")


@pytest.fixture(autouse=True)
def no_real_dialogs(monkeypatch):
    """A file dialog or message box that waits for an answer, opened in a test that didn't stand
    in for it, fails that test at once instead of waiting for ever: off screen nobody can answer
    it. A deliberate break made Reports' Export open the real "Save as" box, and the break check
    waited 15 hours (12 Dec 2026). Here it answers Cancel / No, so the test goes on to its end
    and fails there, naming the box. A test that means to open one replaces it itself, as before."""
    from PySide6.QtWidgets import QFileDialog, QMessageBox

    opened = []

    def stand_in(kind, answer):
        def opens(*args, **kwargs):
            title = args[1] if len(args) > 1 else kwargs.get("caption", kwargs.get("title", ""))
            opened.append(f"{kind} '{title}'")
            return answer
        return staticmethod(opens)

    for name, answer in (("getSaveFileName", ("", "")), ("getOpenFileName", ("", "")),
                         ("getOpenFileNames", ([], "")), ("getExistingDirectory", "")):
        monkeypatch.setattr(QFileDialog, name, stand_in(f"QFileDialog.{name}", answer))
    for name in ("question", "warning", "critical", "information"):
        answer = QMessageBox.StandardButton.No if name == "question" else QMessageBox.StandardButton.Ok
        monkeypatch.setattr(QMessageBox, name, stand_in(f"QMessageBox.{name}", answer))
    yield opened  # a test of this check empties it before it ends
    if opened:
        pytest.fail(f"a real {opened[0]} opened in this test: off screen nobody can answer it, so the "
                    f"run would wait for ever. Stand in for it (monkeypatch) if the test means to open it.")


@pytest.fixture
def shop(tmp_path, qapp):
    from helpers import Shop

    shop = Shop(tmp_path, qapp)
    yield shop
    shop.close()


# The kinds of widget the Mac (and, for tables, Windows) gives a font of its own.
SYSTEM_FONT_CLASSES = (
    "QLabel", "QPushButton", "QToolButton", "QAbstractButton", "QAbstractItemView", "QHeaderView", "QListView",
    "QMenu", "QMessageBox", "QTipLabel", "QLineEdit",
)


@pytest.fixture
def system_fonts(qapp):
    """As the Mac does: each kind of widget gets a font of its own from the system (the Mac's
    system font, whose Burmese falls back to another font), even after the app has set its
    own. Asked for before `shop`, so the window is made with it."""
    from PySide6.QtGui import QFont

    for class_name in SYSTEM_FONT_CLASSES:
        QApplication.setFont(QFont("Courier New", 13), class_name)
    yield
    QApplication.setFont(QApplication.font())  # the app's font for everything again
    assert all(QApplication.font(name).families() == QApplication.font().families() for name in SYSTEM_FONT_CLASSES)
